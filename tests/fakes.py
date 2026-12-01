"""Deterministic stand-ins shared by the resilience, concurrency, cache, observability and security tests (no network, no key)."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Callable
from typing import Any

from langchain_core.runnables import RunnableLambda

from app.config import Settings
from app.llm import GeminiGateway
from app.metrics import Metrics
from tests.conftest import valid_domain_payload, valid_quantum_level_payload


def payload_for(schema_title: str) -> dict[str, Any]:
    """A valid reply for the schema Gemini was asked for (the gateway sends a plain JSON schema, whose `title` names the class)."""
    if schema_title == "DomainAssessmentLLM":
        return copy.deepcopy(valid_domain_payload())
    if schema_title == "QuantumLevelLLM":
        return copy.deepcopy(valid_quantum_level_payload())
    return {
        "answer": "Quantum computers cannot replace LLMs today; that claim is exaggerated.",
        "claim_assessment": "misleading_or_exaggerated",
        "corrections": ["Not today."],
        "source_ids": ["oecd-quantum-2025"],
    }


class ScriptedModel:
    """Stands in for ChatGoogleGenerativeAI.

    Each call takes the next item of `script`: an exception is raised, a dict is returned as the model's raw reply, a callable is
    awaited/called with the schema title; once the script is exhausted a valid reply is returned. `delay` makes every call take time,
    and `max_inflight` records the most calls that were ever running at once.
    """

    def __init__(self, script: list[Any] | None = None, delay: float = 0.0, hang: bool = False) -> None:
        self.script = list(script or [])
        self.delay = delay
        self.hang = hang
        self.calls = 0
        self.completed = 0
        self.inflight = 0
        self.max_inflight = 0
        self.titles: list[str] = []
        self.messages: list[Any] = []

    def with_structured_output(self, schema, method="json_schema", **_: Any):
        title = schema.get("title", "") if isinstance(schema, dict) else getattr(schema, "__name__", "")

        async def run(prompt_value, config=None):
            self.calls += 1
            self.titles.append(title)
            self.messages.append(prompt_value.to_messages())
            self.inflight += 1
            self.max_inflight = max(self.max_inflight, self.inflight)
            try:
                if self.hang:
                    await asyncio.sleep(3600)
                if self.delay:
                    await asyncio.sleep(self.delay)
                item = self.script.pop(0) if self.script else None
                if isinstance(item, BaseException):
                    raise item
                if callable(item):
                    item = item(title)
                    if asyncio.iscoroutine(item):
                        item = await item
                self.completed += 1
                return item if item is not None else payload_for(title)
            finally:
                self.inflight -= 1

        return RunnableLambda(run)


class Sleeps:
    """Injected backoff sleep: records the delays instead of waiting."""

    def __init__(self) -> None:
        self.delays: list[float] = []

    async def __call__(self, delay: float) -> None:
        self.delays.append(delay)


def make_gateway(
    model: ScriptedModel,
    metrics: Metrics | None = None,
    sleeps: Callable | None = None,
    fallback: ScriptedModel | None = None,
    **settings_kw: Any,
):
    """A real GeminiGateway around scripted models. Passing `fallback` configures GEMINI_FALLBACK_MODEL=gemini-backup and serves it from that model."""
    settings_kw.setdefault("cache_ttl_seconds", 0)
    if fallback is not None:
        settings_kw["GEMINI_FALLBACK_MODEL"] = "gemini-backup"
    settings = Settings(_env_file=None, GEMINI_API_KEY="test-key-not-real-0123456789", GEMINI_MODEL="gemini-test", **settings_kw)
    sleeps = sleeps or Sleeps()
    metrics = metrics or Metrics()
    gateway = GeminiGateway(
        settings,
        model_factory=lambda: model,
        sleep=sleeps,
        metrics=metrics,
        fallback_factory=(lambda: fallback) if fallback is not None else None,
    )
    return gateway, settings, metrics, sleeps


class HttpStatusError(Exception):
    """A provider error that carries only an HTTP status, like google-genai's APIError (`.code`)."""

    def __init__(self, code: int) -> None:
        super().__init__(f"HTTP {code}")
        self.code = code
