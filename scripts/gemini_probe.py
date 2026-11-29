"""Tiny live probe: does this key work, and which model ids answer right now? Costs a few tokens per model.

Usage (key from the environment, never printed):
    $env:GEMINI_API_KEY = Read-Host "Gemini API key"
    python scripts/gemini_probe.py                                  # the configured/default model
    python scripts/gemini_probe.py gemini-3.8-flash gemini-3.6-flash gemini-3.5-flash-lite

It sends one small structured-output request per model through the application's own GeminiGateway (same LangChain path, one attempt,
60 s timeout) and prints only: model id, OK/FAILED, seconds taken, and the application's safe error code. It never prints the key,
request text or raw provider messages. A 5xx result (gemini_unavailable) means Google's side was overloaded or slow, not that the key is bad;
gemini_auth_failed means the key or model access is wrong; gemini_rate_limited means wait and retry.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from anywhere: the repo root holds the `app` package

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from app.config import Settings
from app.errors import AdvisorError
from app.llm import GeminiGateway


class Probe(BaseModel):
    answer: str = Field(min_length=1, max_length=40, description="The single word asked for")


PROMPT = ChatPromptTemplate.from_messages([("human", "Reply with the single word: {word}")])


async def probe(model: str) -> bool:
    settings = Settings(GEMINI_MODEL=model, gemini_max_attempts=1, gemini_timeout_seconds=60, gemini_max_output_tokens=512)
    if not settings.gemini_configured:
        print("No key found. Set it first:  $env:GEMINI_API_KEY = Read-Host 'Gemini API key'")
        return False
    started = time.monotonic()
    try:
        result = await GeminiGateway(settings).ainvoke_structured(PROMPT, {"word": "ready"}, Probe)
    except AdvisorError as err:
        print(f"{model}: FAILED in {time.monotonic() - started:.1f}s  code={err.code}")
        return False
    print(f"{model}: OK in {time.monotonic() - started:.1f}s  (structured output parsed: {len(result.answer)} chars)")
    return True


async def main(models: list[str]) -> int:
    ok = [await probe(m) for m in models]
    return 0 if all(ok) else 1


if __name__ == "__main__":
    chosen = sys.argv[1:] or [Settings().gemini_model]
    sys.exit(asyncio.run(main(chosen)))
