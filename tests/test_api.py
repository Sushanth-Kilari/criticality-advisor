"""HTTP-level tests: error handling, secrecy, headers, rate limiting, input rejection."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import GeminiGateway
from app.main import RateLimiter, create_app
from app.errors import RateLimitedError
from tests.test_service import FakeGateway

KEY = "REDACTED_FAKE_KEY"
ROOT = Path(__file__).resolve().parent.parent


def _client(gateway=None, **kw) -> TestClient:
    s = Settings(_env_file=None, GEMINI_API_KEY=KEY, GEMINI_MODEL="gemini-test", cache_ttl_seconds=0,
                 rate_limit_per_minute=kw.pop("rate", 100), **kw)
    return TestClient(create_app(s, gateway or FakeGateway()), raise_server_exceptions=False)


# ------------------------------------------------------------------------ happy paths


def test_health_reports_status_but_never_the_key():
    r = _client().get("/api/health")
    assert r.status_code == 200 and r.json()["gemini_configured"] is True and KEY not in r.text


def test_scenarios_and_sources_endpoints():
    c = _client()
    sc = c.get("/api/scenarios").json()
    assert len(sc["ecommerce"]) >= 8 and len(sc["medical"]) >= 8 and sc["ecommerce"][0]["policy"]["criticality"]
    assert len(c.get("/api/sources").json()["sources"]) >= 12


def test_assess_endpoint_returns_five_and_five():
    r = _client().post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"})
    body = r.json()
    assert r.status_code == 200 and len(body["assessment"]["advantages"]) == 5 and len(body["assessment"]["disadvantages"]) == 5
    assert body["policy"]["max_automation_level"] == "human_approval"


def test_quantum_endpoint_has_three_levels_of_five():
    body = _client().post("/api/quantum").json()
    assert [len(lv["analysis"]["comparisons"]) for lv in body["levels"]] == [5, 5, 5]


def test_policy_endpoint_needs_no_model_or_key():
    s = Settings(_env_file=None, GEMINI_API_KEY="")
    c = TestClient(create_app(s, GeminiGateway(s)))
    r = c.post("/api/policy/medical", json={"scenario_id": "med-prescription"})
    assert r.status_code == 200 and r.json()["policy"]["max_automation_level"] == "not_automated"
    assert c.post("/api/actions/authorize", json={"domain": "ecommerce", "action": "issue_refund", "amount_usd": 900}).json()["allowed"] is False


def test_action_gate_over_http_medical_prescribe_denied_with_all_approvals():
    r = _client().post("/api/actions/authorize", json={"domain": "medical", "action": "prescribe_medication", "user_confirmed": True,
                                                       "approvals": ["licensed_clinician", "clinic_staff"]})
    assert r.json()["decision"] == "deny" and r.json()["allowed"] is False


# ------------------------------------------------------------------------ acceptance 8: missing credentials


def test_missing_gemini_config_gives_useful_error_not_a_crash():
    s = Settings(_env_file=None, GEMINI_API_KEY="")
    c = TestClient(create_app(s, GeminiGateway(s)))
    r = c.post("/api/assess/ecommerce", json={"scenario_id": "ecom-order-status"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "gemini_not_configured"
    assert "GEMINI_API_KEY" in r.json()["error"]["message"] and "Traceback" not in r.text
    assert c.get("/api/health").json()["gemini_configured"] is False


# ------------------------------------------------------------------------ input handling


MARK = "ZZ-MARKER-9137"


@pytest.mark.parametrize("body", [{}, {"task": "   "}, {"scenario_id": "x", "task": MARK, "extra": MARK},
                                  {"task": MARK, "factors": {"severity_of_harm": 9}}])
def test_invalid_bodies_rejected_without_echoing_submitted_values(body):
    r = _client().post("/api/assess/ecommerce", json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"
    assert MARK not in r.text


def test_oversized_task_rejected_clearly():
    r = _client().post("/api/assess/ecommerce", json={"task": "a" * 3000})
    assert r.status_code == 422 and "too long" in r.json()["error"]["message"]


def test_huge_request_body_rejected_early():
    r = _client().post("/api/assess/ecommerce", content=b"{" + b" " * 70_000 + b"}", headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_unknown_domain_and_unknown_route():
    c = _client()
    assert c.post("/api/assess/finance", json={"task": "x"}).status_code == 422
    assert c.get("/api/does-not-exist").status_code == 404


# ------------------------------------------------------------------------ rate limiting


def test_rate_limit_returns_429_then_recovers_with_clock():
    t = [0.0]
    rl = RateLimiter(3, 60, clock=lambda: t[0])
    for _ in range(3):
        rl.check("a")
    with pytest.raises(RateLimitedError):
        rl.check("a")
    rl.check("b")  # other clients unaffected
    t[0] = 61
    rl.check("a")


def test_rate_limit_enforced_over_http():
    c = _client(rate=2)
    codes = [c.post("/api/assess/ecommerce", json={"scenario_id": "ecom-order-status"}).status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[2:] == [429, 429]
    assert c.post("/api/quantum").status_code == 429  # costs 3 > remaining
    assert c.get("/api/health").status_code == 200  # cheap routes unaffected


# ------------------------------------------------------------------------ secrecy (acceptance 9)


class ExplodingGateway(FakeGateway):
    async def ainvoke_structured(self, prompt, variables, schema):
        raise RuntimeError(f"upstream blew up: https://x/?key={KEY} at C:\\Users\\secret\\path.py")


def test_unexpected_errors_are_sanitised_and_key_never_logged(caplog):
    c = _client(ExplodingGateway())
    with caplog.at_level(logging.DEBUG, logger="advisor"):
        r = c.post("/api/assess/ecommerce", json={"scenario_id": "ecom-order-status"})
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal_error"
    for leaked in (KEY, "secret", "Traceback", "path.py", "blew up"):
        assert leaked not in r.text
    assert KEY not in caplog.text


def test_key_not_in_any_api_response_or_log(caplog):
    c = _client()
    with caplog.at_level(logging.DEBUG):
        texts = [c.get("/api/health").text, c.get("/api/scenarios").text, c.get("/api/sources").text,
                 c.post("/api/assess/medical", json={"task": f"my key is {KEY}, diagnose me"}).text,
                 c.post("/api/quantum/ask", json={"question": f"api_key={KEY} will quantum replace LLMs?"}).text]
    assert all(KEY not in t for t in texts) and KEY not in caplog.text


def test_frontend_files_contain_no_secrets_or_key_names():
    for f in (ROOT / "app" / "static").iterdir():
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"AIza[0-9A-Za-z_\-]{20,}", text), f.name
        assert "GEMINI_API_KEY" not in text and "GOOGLE_API_KEY" not in text, f.name
        assert "innerHTML" not in text and "eval(" not in text, f.name  # DOM is built with text nodes only


def test_no_real_secrets_committed_in_repo_files():
    pat = re.compile(r"AIza[0-9A-Za-z_\-]{30,}")
    for f in ROOT.rglob("*"):
        if f.is_file() and f.suffix in {".py", ".md", ".js", ".html", ".css", ".txt", ".example", ".ini"} and ".venv" not in f.parts \
                and "tests" not in f.parts and ".git" not in f.parts:
            assert not pat.search(f.read_text(encoding="utf-8", errors="ignore")), f
    assert "GEMINI_API_KEY=\n" in (ROOT / ".env.example").read_text(encoding="utf-8").replace("\r\n", "\n")
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert re.search(r"^\.env$", ignored, re.M)


# ------------------------------------------------------------------------ headers


def test_security_headers_and_no_store_on_api():
    r = _client().get("/api/health")
    assert "default-src 'self'" in r.headers["content-security-policy"] and "'unsafe-inline'" not in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    page = _client().get("/")
    assert page.status_code == 200 and "Criticality-Aware AI Automation Advisor" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]


def test_no_cors_by_default():
    r = _client().get("/api/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
