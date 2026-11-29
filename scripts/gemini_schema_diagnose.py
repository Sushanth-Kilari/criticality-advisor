"""Find out WHY Gemini rejects the application's output schema (HTTP 400), by sending variants of it.

Usage (key from the environment, never printed):
    $env:GEMINI_API_KEY = Read-Host "Gemini API key"
    $env:GEMINI_MODEL = "gemini-3.6-flash"        # optional; defaults to the application's model setting
    python scripts/gemini_schema_diagnose.py

For each variant of the Task 1/2 schema (DomainAssessmentLLM) it sends ONE tiny request with output capped at 300 tokens (so it is cheap and
the answer is cut off on purpose) and reports one of:
    ACCEPTED  - Gemini took the request (the cut-off answer is not parsed or used)
    REJECTED  - HTTP 400; Google's own reason is printed, with the API key and anything key-shaped removed, capped at 400 characters
    OTHER     - a different failure (for example 503); the variant says nothing about the schema
The prompt is a fixed harmless sentence. No application data and no user text is sent.
"""

from __future__ import annotations

import asyncio
import copy
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from anywhere: the repo root holds the `app` package

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import SecretStr

from app.config import Settings
from app.schemas import DomainAssessmentLLM

STRING_BOUNDS = ("minLength", "maxLength")
ARRAY_BOUNDS = ("minItems", "maxItems")


def strip_keys(node, keys):
    if isinstance(node, dict):
        return {k: strip_keys(v, keys) for k, v in node.items() if k not in keys}
    if isinstance(node, list):
        return [strip_keys(v, keys) for v in node]
    return node


def inline_refs(schema):
    """Replace every {"$ref": "#/$defs/X"} by the definition itself and drop $defs (the schemas here are not recursive)."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].rsplit("/", 1)[-1]]))
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def variants() -> dict:
    base = DomainAssessmentLLM.model_json_schema()
    inlined = inline_refs(base)
    return {
        "the application's schema, as built from the Pydantic class": DomainAssessmentLLM,
        "same schema as a plain dict": base,
        "without string minLength/maxLength": strip_keys(base, STRING_BOUNDS),
        "without array minItems/maxItems": strip_keys(base, ARRAY_BOUNDS),
        "without any length or item bounds": strip_keys(base, STRING_BOUNDS + ARRAY_BOUNDS),
        "$ref/$defs inlined (bounds kept)": inlined,
        "$ref/$defs inlined, no bounds": strip_keys(inlined, STRING_BOUNDS + ARRAY_BOUNDS),
    }


def reason_of(exc: BaseException, secrets: tuple[str, ...]) -> tuple[int | None, str]:
    """Walk the exception chain for the provider's HTTP status and message; scrub secrets and key-shaped strings."""
    status, message = None, ""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        code = getattr(exc, "code", None)
        if isinstance(code, int):
            status = code
            message = getattr(exc, "message", None) or str(exc)
        exc = exc.__cause__ or exc.__context__
    for s in secrets:
        if s:
            message = message.replace(s, "[key]")
    message = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[key]", message)
    return status, " ".join(message.split())[:400]


async def main() -> int:
    settings = Settings()
    if not settings.gemini_configured:
        print("No key found. Set it first:  $env:GEMINI_API_KEY = Read-Host 'Gemini API key'")
        return 1
    key = settings.gemini_api_key.get_secret_value()
    print(f"model: {settings.gemini_model}")
    for name, schema in variants().items():
        model = ChatGoogleGenerativeAI(
            model=settings.gemini_model, api_key=SecretStr(key), timeout=60, max_retries=0, max_output_tokens=300
        )
        try:
            await model.with_structured_output(schema, method="json_schema").ainvoke(
                "Assess whether a shop may automate order-status messages."
            )
            print(f"ACCEPTED  {name}")
        except Exception as exc:
            status, message = reason_of(exc, (key,))
            if status == 400:
                print(f"REJECTED  {name}\n          Google says: {message}")
            elif status is not None:
                print(f"OTHER     {name}  (HTTP {status}; says nothing about the schema)")
            else:
                print(f"ACCEPTED  {name}  (request accepted; the deliberately cut-off answer could not be parsed: {type(exc).__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
