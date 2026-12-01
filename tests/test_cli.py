"""The command line (python -m app): it writes real-model outputs for the three tasks, and says exactly where they came from.

The tests use a stand-in gateway, and the files say so (`gateway` in the JSON), so a test run can never be mistaken for a Gemini run. They pin:
the output files and their metadata, the assignment counts, the three clinical tiers, honest failure (one task failing does not discard the others,
nothing is written without a key), and that a key in a model's text never reaches a file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import prompts
from app.cli import DEFAULT_SCENARIOS, main
from app.config import Settings
from app.errors import UpstreamUnavailableError
from app.schemas import DomainAssessmentLLM, DomainAssessmentResult, QuantumLevelLLM, QuantumResult
from tests.conftest import fake_google_key
from tests.test_service import FakeGateway

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {
    "task1_ecommerce.md",
    "task1_ecommerce.json",
    "task2_medical.md",
    "task2_medical.json",
    "task3_quantum.md",
    "task3_quantum.json",
}


def _settings(key: str | None = "k" * 20) -> Settings:
    return Settings(_env_file=None, GEMINI_API_KEY=key or "", cache_ttl_seconds=0)


def _run(tmp_path: Path, *args: str, gateway=None, settings=None) -> int:
    return main([*args, "--out", str(tmp_path / "out")], gateway=gateway or FakeGateway(), settings=settings or _settings())


def _load(tmp_path: Path, stem: str) -> dict:
    return json.loads((tmp_path / "out" / f"{stem}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ what is written


def test_all_tasks_write_exactly_the_six_expected_files(tmp_path, capsys):
    assert _run(tmp_path, "--task", "all") == 0
    assert {p.name for p in (tmp_path / "out").iterdir()} == EXPECTED
    out = capsys.readouterr().out
    assert out.count(": OK") == 3 and "FAILED" not in out


def test_every_json_file_says_which_model_prompt_version_and_gateway_produced_it(tmp_path):
    _run(tmp_path)
    for number, stem in ((1, "task1_ecommerce"), (2, "task2_medical"), (3, "task3_quantum")):
        meta = _load(tmp_path, stem)["meta"]
        assert meta["task"] == number and meta["model"] == "gemini-fake"
        assert meta["prompt_version"] == prompts.PROMPT_VERSION
        assert meta["gateway"] == "FakeGateway", "a stand-in run must never look like a Gemini run"
        assert meta["synthetic_data_only"] is True and meta["generated_at"] and meta["app_version"]
        text = (tmp_path / "out" / f"{stem}.md").read_text(encoding="utf-8")
        assert "model `gemini-fake`" in text and f"prompt version `{prompts.PROMPT_VERSION}`" in text and "synthetic data only" in text


def test_the_json_validates_against_the_application_schemas(tmp_path):
    _run(tmp_path)
    for stem in ("task1_ecommerce", "task2_medical"):
        for item in _load(tmp_path, stem)["results"]:
            DomainAssessmentResult.model_validate(item)
    QuantumResult.model_validate(_load(tmp_path, "task3_quantum")["results"][0])


# ------------------------------------------------------------------ the assignment's requirements, visible in the outputs


def test_the_assignment_counts_hold_in_the_written_files(tmp_path):
    _run(tmp_path)
    ecommerce = _load(tmp_path, "task1_ecommerce")["results"]
    medical = _load(tmp_path, "task2_medical")["results"]
    quantum = _load(tmp_path, "task3_quantum")["results"][0]
    for r in ecommerce + medical:
        assert len(r["assessment"]["advantages"]) == 5 and len(r["assessment"]["disadvantages"]) == 5
    assert [lv["level"] for lv in quantum["levels"]] == ["low", "medium", "high"]
    assert all(len(lv["analysis"]["comparisons"]) == 5 for lv in quantum["levels"])
    md = (tmp_path / "out" / "task2_medical.md").read_text(encoding="utf-8")
    assert md.count("#### Five advantages") == 3 and md.count("#### Five disadvantages") == 3


def test_task_2_shows_the_three_clinical_tiers_and_the_autonomous_one_is_never_permitted(tmp_path):
    _run(tmp_path, "--task", "medical")
    results = _load(tmp_path, "task2_medical")["results"]
    assert [r["policy"]["clinical_tier"] for r in results] == ["administrative", "decision_support", "autonomous_clinical"]
    assert [r["scenario_id"] for r in results] == list(DEFAULT_SCENARIOS["medical"])
    autonomous = results[2]
    assert autonomous["policy"]["max_automation_level"] == "not_automated" and autonomous["final_automation_level"] == "not_automated"
    assert autonomous["policy"]["autonomous_execution_permitted"] is False
    assert autonomous["policy"]["prohibited_autonomous_actions"], "the prohibited actions are listed in the output"


def test_a_single_task_writes_only_its_own_files(tmp_path):
    assert _run(tmp_path, "--task", "quantum") == 0
    assert {p.name for p in (tmp_path / "out").iterdir()} == {"task3_quantum.md", "task3_quantum.json"}


def test_a_chosen_scenario_replaces_the_default(tmp_path):
    gateway = FakeGateway()
    assert _run(tmp_path, "--task", "ecommerce", "--scenario", "ecom-order-status", gateway=gateway) == 0
    assert [r["scenario_id"] for r in _load(tmp_path, "task1_ecommerce")["results"]] == ["ecom-order-status"]
    assert len(gateway.calls) == 1


# ------------------------------------------------------------------ failure is reported, never papered over


class QuantumDown(FakeGateway):
    async def ainvoke_structured(self, prompt, variables, schema):
        if schema is QuantumLevelLLM:
            raise UpstreamUnavailableError()
        return await super().ainvoke_structured(prompt, variables, schema)


def test_one_failing_task_is_reported_and_does_not_discard_the_others(tmp_path, capsys):
    assert _run(tmp_path, gateway=QuantumDown()) == 1
    assert {p.name for p in (tmp_path / "out").iterdir()} == EXPECTED - {"task3_quantum.md", "task3_quantum.json"}
    out = capsys.readouterr().out
    assert "Task 3 (quantum): FAILED  code=gemini_unavailable" in out and out.count(": OK") == 2


def test_when_every_task_fails_nothing_is_written_and_no_directory_is_created(tmp_path):
    assert _run(tmp_path, gateway=FakeGateway(fail_always=True)) == 1
    assert not (tmp_path / "out").exists()


def test_an_unknown_scenario_is_rejected_before_any_model_call(tmp_path, capsys):
    gateway = FakeGateway()
    assert _run(tmp_path, "--task", "ecommerce", "--scenario", "no-such-scenario", gateway=gateway) == 1
    assert gateway.calls == [] and not (tmp_path / "out").exists()
    assert "code=invalid_input" in capsys.readouterr().out


def test_scenario_is_refused_for_the_quantum_task(tmp_path, capsys):
    assert _run(tmp_path, "--task", "quantum", "--scenario", "ecom-refund-high") == 2
    assert "applies only" in capsys.readouterr().err and not (tmp_path / "out").exists()


def test_without_a_key_it_stops_with_a_clear_message_and_writes_nothing(tmp_path, capsys):
    code = main(["--out", str(tmp_path / "out")], settings=_settings(key=None))  # no gateway given: it would have to use real Gemini
    assert code == 2
    err = capsys.readouterr().err
    assert "gemini_not_configured" in err and "Nothing was run and nothing was written" in err and "Traceback" not in err
    assert not (tmp_path / "out").exists()


# ------------------------------------------------------------------ secrets


def test_a_key_that_appears_in_the_models_text_never_reaches_a_file(tmp_path):
    key = fake_google_key()
    gateway = FakeGateway(domain_overrides={"recommendation": f"Use the key {key} for the next step, api_key={key}."})
    assert _run(tmp_path, gateway=gateway, settings=_settings(key=key)) == 0
    for path in (tmp_path / "out").iterdir():
        assert key not in path.read_text(encoding="utf-8"), path.name


# ------------------------------------------------------------------ the real entry point


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_ACCESS_TOKEN")}
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def test_python_dash_m_app_help_works():
    r = subprocess.run([sys.executable, "-m", "app", "--help"], capture_output=True, text=True, env=_env(), cwd=ROOT, check=False)
    assert r.returncode == 0 and "--task" in r.stdout and "--out" in r.stdout


def test_python_dash_m_app_without_a_key_exits_2_and_creates_nothing(tmp_path):
    r = subprocess.run(
        [sys.executable, "-m", "app", "--task", "all"], capture_output=True, text=True, env=_env(), cwd=tmp_path, check=False
    )
    assert r.returncode == 2 and "gemini_not_configured" in r.stderr and "Traceback" not in r.stderr
    assert list(tmp_path.iterdir()) == []


def test_the_default_model_for_the_real_entry_point_is_the_gemini_gateway():
    """The stand-in is only ever injected by tests: the command line builds GeminiGateway itself."""
    import inspect

    from app import cli

    source = inspect.getsource(cli.main)
    assert "GeminiGateway(settings)" in source


@pytest.mark.parametrize("schema", [DomainAssessmentLLM])
def test_the_stand_in_payload_is_valid_so_these_tests_exercise_the_real_validation(schema):
    from tests.conftest import valid_domain_payload

    schema.model_validate(valid_domain_payload())
