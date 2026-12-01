"""Command line: run the three assignment tasks without the web server and write their outputs.

    python -m app --task all                      # Task 1, Task 2 and Task 3, written to ./outputs
    python -m app --task medical --out my_outputs

It needs a real Gemini key (GEMINI_API_KEY in the environment or .env) and calls the same service, safety policy and validation as the web
application. There is NO offline or mock mode here: a file written by this command always came from a real model run, and its header and JSON
say which model, when, and with which prompt version. Without a key it stops with a clear message and writes nothing.

Exit status: 0 every requested task was written; 1 at least one task failed (the others are still written); 2 Gemini is not configured.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import prompts
from app.config import Settings
from app.errors import AdvisorError, ConfigurationError
from app.llm import GeminiGateway, ModelGateway
from app.main import VERSION
from app.report import build_task_report
from app.safety import scrub_secrets
from app.schemas import Domain as DomainEnum
from app.schemas import DomainAssessmentResult, DomainRequest, QuantumResult
from app.service import AdvisorService

# Task 2 is shown at all three clinical tiers, because the distinction between administrative work, clinical decision support and
# autonomous clinical decisions is the point of the task; each tier is its own analysis with exactly five advantages and five disadvantages.
DEFAULT_SCENARIOS: dict[str, tuple[str, ...]] = {
    "ecommerce": ("ecom-refund-high",),
    "medical": ("med-doc-draft", "med-record-summary", "med-diagnosis"),
}


@dataclass(frozen=True)
class TaskSpec:
    """One assignment task: its number, heading and the fixed output file stem (never built from user input)."""

    key: str
    number: int
    heading: str
    stem: str  # the output file name, without extension: fixed, never built from user input


TASKS: dict[str, TaskSpec] = {
    "ecommerce": TaskSpec("ecommerce", 1, "Medium-criticality automation (e-commerce)", "task1_ecommerce"),
    "medical": TaskSpec("medical", 2, "High-criticality automation (medical, synthetic data)", "task2_medical"),
    "quantum": TaskSpec("quantum", 3, "Classical AI vs quantum computing at low, medium and high criticality", "task3_quantum"),
}


@dataclass
class TaskOutput:
    """The rendered result of one task: its Markdown, its JSON payload and how long it took."""

    spec: TaskSpec
    markdown: str
    payload: dict[str, Any]
    seconds: float


async def _run_task(service: AdvisorService, spec: TaskSpec, scenarios: tuple[str, ...], gateway_name: str) -> TaskOutput:
    started = time.monotonic()
    domain_results: list[DomainAssessmentResult] = []
    quantum: QuantumResult | None = None
    if spec.key == "quantum":
        quantum = await service.quantum()
        generated, model = quantum.generated_at, quantum.model
        results_json: list[Any] = [quantum.model_dump(mode="json")]
    else:
        domain = DomainEnum.ECOMMERCE if spec.key == "ecommerce" else DomainEnum.MEDICAL
        domain_results = list(await asyncio.gather(*(service.assess(domain, DomainRequest(scenario_id=s)) for s in scenarios)))
        generated, model = domain_results[0].generated_at, domain_results[0].model
        results_json = [r.model_dump(mode="json") for r in domain_results]
    markdown = build_task_report(
        spec.number, spec.heading, domain_results, quantum, generated=generated, prompt_version=prompts.PROMPT_VERSION
    )
    payload = {
        "meta": {
            "task": spec.number,
            "heading": spec.heading,
            "generated_at": generated,
            "model": model,
            "prompt_version": prompts.PROMPT_VERSION,
            "app_version": VERSION,
            "gateway": gateway_name,
            "synthetic_data_only": True,
            "note": "One run of a stochastic model: a rerun can word things differently. Counts, policy ceilings and citations are enforced by code.",
        },
        "results": results_json,
    }
    return TaskOutput(spec, markdown, payload, time.monotonic() - started)


def _write(out_dir: Path, task: TaskOutput, secrets: tuple[str, ...]) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)  # only when there is something to write
    md_path, json_path = out_dir / f"{task.spec.stem}.md", out_dir / f"{task.spec.stem}.json"
    md_path.write_text(scrub_secrets(task.markdown, *secrets), encoding="utf-8", newline="\n")
    json_path.write_text(
        scrub_secrets(json.dumps(task.payload, indent=2, ensure_ascii=False), *secrets) + "\n", encoding="utf-8", newline="\n"
    )
    return [md_path, json_path]


async def _run(
    selected: list[str],
    scenarios: dict[str, tuple[str, ...]],
    out_dir: Path,
    service: AdvisorService,
    gateway_name: str,
    secrets: tuple[str, ...],
) -> int:
    outcomes = await asyncio.gather(
        *(_run_task(service, TASKS[k], scenarios.get(k, ()), gateway_name) for k in selected), return_exceptions=True
    )
    failed = 0
    for key, outcome in zip(selected, outcomes, strict=True):
        spec = TASKS[key]
        if isinstance(outcome, asyncio.CancelledError):
            raise outcome
        if isinstance(outcome, AdvisorError):
            failed += 1
            print(f"Task {spec.number} ({key}): FAILED  code={outcome.code}  {outcome.user_message}")
        elif isinstance(outcome, BaseException):
            failed += 1
            print(f"Task {spec.number} ({key}): FAILED  an unexpected {type(outcome).__name__}; nothing was written for this task")
        else:
            files = _write(out_dir, outcome, secrets)
            print(f"Task {spec.number} ({key}): OK  {outcome.seconds:.1f}s  " + ", ".join(str(f) for f in files))
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    """The argument parser for `python -m app`."""
    p = argparse.ArgumentParser(
        prog="python -m app", description="Run the assignment tasks with Gemini and write Markdown and JSON outputs."
    )
    p.add_argument("--task", choices=["all", *TASKS], default="all", help="which task to run (default: all)")
    p.add_argument("--out", default="outputs", help="directory for the output files (default: outputs)")
    p.add_argument(
        "--scenario",
        action="append",
        default=[],
        metavar="ID",
        help="catalogue scenario id for --task ecommerce or medical (repeatable); the defaults show the three clinical tiers for medical",
    )
    return p


def main(argv: list[str] | None = None, *, gateway: ModelGateway | None = None, settings: Settings | None = None) -> int:
    """Run the selected tasks against Gemini and write their outputs. Returns 0 if every task was written, 1 if any failed (the others
    are still written) and 2 if Gemini is not configured. `gateway` and `settings` can be injected (tests do).
    """
    args = build_parser().parse_args(argv)
    logging.getLogger("advisor").setLevel(logging.WARNING)  # retries and repairs still show; routine INFO lines are noise here
    settings = settings or Settings()
    if gateway is None and not settings.gemini_configured:
        print(f"[{ConfigurationError.code}] {ConfigurationError.user_message}\nNothing was run and nothing was written.", file=sys.stderr)
        return 2
    selected = list(TASKS) if args.task == "all" else [args.task]
    scenarios = dict(DEFAULT_SCENARIOS)
    if args.scenario:
        if args.task not in ("ecommerce", "medical"):
            print("--scenario applies only to --task ecommerce or --task medical", file=sys.stderr)
            return 2
        scenarios[args.task] = tuple(args.scenario)
    gw = gateway or GeminiGateway(settings)
    service = AdvisorService(gw, settings)
    key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    try:
        return asyncio.run(_run(selected, scenarios, Path(args.out), service, type(gw).__name__, (key,)))
    except AdvisorError as err:  # e.g. an unknown scenario id is rejected before any model call
        print(f"[{err.code}] {err.user_message}", file=sys.stderr)
        return 1
