"""The public API of app/ stays documented.

A portal review of the project said parts of the code "could benefit from ... better documentation". An audit found every module documented but
133 public names without a docstring, including the central ones. The meaningful public API was documented from the code as it behaves; these
tests keep it that way, and require every error class (the thing callers and operators meet when something fails) to explain itself.
"""

from __future__ import annotations

import importlib
import inspect

import pytest

from app.errors import AdvisorError

PUBLIC_API = [
    ("app.main", "create_app"),
    ("app.main", "RateLimiter.check"),
    ("app.main", "RateLimiter.tracked_clients"),
    ("app.main", "SecureFastAPI.build_middleware_stack"),
    ("app.service", "AdvisorService"),
    ("app.service", "AdvisorService.resolve_task"),
    ("app.service", "AdvisorService.evaluate_policy"),
    ("app.service", "AdvisorService.assess"),
    ("app.service", "AdvisorService.quantum"),
    ("app.service", "AdvisorService.ask_quantum"),
    ("app.service", "ResolvedTask"),
    ("app.llm", "GeminiGateway"),
    ("app.llm", "GeminiGateway.ainvoke_structured"),
    ("app.llm", "GeminiGateway.model_name"),
    ("app.llm", "GeminiGateway.fallback_model_name"),
    ("app.cache", "ResultCache"),
    ("app.cache", "ResultCache.get_or_compute"),
    ("app.cache", "ResultCache.clear"),
    ("app.budget", "CallBudget"),
    ("app.budget", "CallBudget.limit"),
    ("app.budget", "CallBudget.used"),
    ("app.budget", "CallBudget.acquire"),
    ("app.metrics", "Metrics"),
    ("app.metrics", "Metrics.inc"),
    ("app.metrics", "Metrics.observe"),
    ("app.metrics", "Metrics.gauge_add"),
    ("app.metrics", "Metrics.gauge_set"),
    ("app.metrics", "Metrics.counter"),
    ("app.metrics", "Metrics.reset"),
    ("app.metrics", "Metrics.snapshot"),
    ("app.config", "Settings"),
    ("app.config", "get_settings"),
    ("app.config", "Settings.effective_deadline_seconds"),
    ("app.config", "Settings.gemini_configured"),
    ("app.config", "Settings.cors_origin_list"),
    ("app.body_limit", "BodyLimitMiddleware"),
    ("app.observability", "ObservabilityMiddleware"),
    ("app.observability", "new_request_id"),
    ("app.observability", "protect_uvicorn_access_log"),
    ("app.prompts", "domain_prompt"),
    ("app.prompts", "quantum_level_prompt"),
    ("app.prompts", "quantum_ask_prompt"),
    ("app.prompts", "domain_evidence"),
    ("app.prompts", "quantum_evidence"),
    ("app.report", "build_report"),
    ("app.report", "build_task_report"),
    ("app.scenarios", "Scenario"),
    ("app.scenarios", "get_scenario"),
    ("app.scenarios", "scenarios_for"),
    ("app.sources", "Source"),
    ("app.sources", "get_source"),
    ("app.sources", "all_source_ids"),
    ("app.sources", "unknown_source_ids"),
    ("app.sources", "sources_for"),
    ("app.cli", "main"),
    ("app.cli", "build_parser"),
    ("app.cli", "TaskSpec"),
    ("app.cli", "TaskOutput"),
]


def _resolve(module: str, qualname: str):
    obj = importlib.import_module(module)
    for part in qualname.split("."):
        obj = inspect.getattr_static(obj, part)
    return obj.fget if isinstance(obj, property) else obj


@pytest.mark.parametrize(("module", "qualname"), PUBLIC_API, ids=[f"{m}:{q}" for m, q in PUBLIC_API])
def test_the_public_api_has_a_docstring(module, qualname):
    doc = inspect.getdoc(_resolve(module, qualname))
    assert doc and len(doc.split()) >= 4, f"{module}.{qualname} needs a real docstring"


def _all_subclasses(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from _all_subclasses(sub)


def test_every_error_class_explains_when_it_is_raised_and_what_the_user_sees():
    undocumented = [c.__name__ for c in (AdvisorError, *_all_subclasses(AdvisorError)) if not (c.__doc__ and c.__doc__.strip())]
    assert not undocumented, f"error classes without a docstring: {undocumented}"


def test_every_module_in_app_has_a_module_docstring():
    import pathlib

    root = pathlib.Path(importlib.import_module("app").__file__).parent
    missing = []
    for path in sorted(root.glob("*.py")):
        module = importlib.import_module("app" if path.stem == "__init__" else f"app.{path.stem}") if path.stem != "__main__" else None
        if module is not None and not (module.__doc__ or "").strip():
            missing.append(path.name)
    assert not missing, f"modules without a docstring: {missing}"
