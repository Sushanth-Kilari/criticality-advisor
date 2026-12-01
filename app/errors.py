"""Application errors. Each carries a safe, user-facing message and an HTTP status.

Nothing here ever contains stack traces, keys or paths: handlers return only `code` and
`user_message`; the original exception is logged server-side (with secrets scrubbed).
"""

from __future__ import annotations

from typing import ClassVar


class AdvisorError(Exception):
    """Base class for every failure the application reports on purpose. `code` is the stable machine-readable name, `status_code` the
    HTTP status, `user_message` the only text a user ever sees, and `headers` any extra response headers. No subclass carries a stack
    trace, key or path.
    """

    code = "internal_error"
    status_code = 500
    user_message = "Something went wrong on our side. Please try again."
    headers: ClassVar[dict[str, str] | None] = None  # extra response headers (for example WWW-Authenticate)

    def __init__(self, user_message: str | None = None) -> None:
        super().__init__(user_message or self.user_message)
        if user_message:
            self.user_message = user_message


class InvalidInputError(AdvisorError):
    """The request is well formed but its content cannot be accepted (422): an unknown scenario, an empty or over-long task and similar.
    Raised before any model call.
    """

    code = "invalid_input"
    status_code = 422
    user_message = "The input could not be accepted."


class PatientDataRejectedError(InvalidInputError):
    """Medical text that looks patient-identifying. Raised before any model call; the text is never echoed."""

    code = "patient_data_rejected"

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = reasons
        super().__init__(
            "This module accepts only built-in synthetic scenarios and generic descriptions of medical automation tasks. "
            "Your text looks like it contains patient-identifying or patient-specific information ("
            + "; ".join(reasons)
            + "), so it was rejected and nothing was sent to Gemini. Pattern-based checks cannot guarantee that text is "
            "de-identified, so never enter real patient records or personal medical information."
        )


class ConfigurationError(AdvisorError):
    """No Gemini API key is configured (503). The deterministic features, which need no model, still work."""

    code = "gemini_not_configured"
    status_code = 503
    user_message = (
        "Gemini is not configured. Set GEMINI_API_KEY (and optionally GEMINI_MODEL) in the "
        "server's .env file and restart. The deterministic risk engine still works without it."
    )


class AuthenticationFailedError(AdvisorError):
    """Gemini rejected the server's key, or the project has no access to the model (reported as 502). Never retried."""

    code = "gemini_auth_failed"
    status_code = 502
    user_message = (
        "Gemini rejected the server's credentials or the project lacks access to the model. "
        "Check GEMINI_API_KEY and GEMINI_MODEL on the server."
    )


class ModelUnavailableError(AdvisorError):
    """Gemini reports that the configured model does not exist or is retired (reported as 502). Never retried."""

    code = "gemini_model_unavailable"
    status_code = 502
    user_message = (
        "The configured Gemini model was not found or is retired. Pick a current model id in GEMINI_MODEL (see Google's model list)."
    )


class RateLimitedError(AdvisorError):
    """Too many requests: this application's own limiter, or a 429 from Gemini (a quota or per-minute limit).

    `retry_after` (seconds) becomes a `Retry-After` header. For this application's own limiter it is exact; for a Gemini 429 it is
    only a hint, because the provider's retry delay is not parsed.
    """

    code = "rate_limited"
    status_code = 429
    user_message = "Too many requests right now. Please wait a moment and try again."

    def __init__(self, user_message: str | None = None, retry_after: int | None = None) -> None:
        super().__init__(user_message)
        self.retry_after = retry_after


class CallBudgetExhaustedError(RateLimitedError):
    """This process has used its allowance of Gemini calls for the current window (see app/budget.py). Nothing was sent to Gemini."""

    code = "call_budget_exhausted"
    user_message = "This service has used its allowance of Gemini calls for now. Please try again later."


class AuthenticationRequiredError(AdvisorError):
    """An access token is configured (API_ACCESS_TOKEN) and the request did not present the right one."""

    code = "unauthorized"
    status_code = 401
    user_message = (
        "An access token is required for this operation. Enter it in the access token field at the top of the page, "
        "or send it as 'Authorization: Bearer <token>'."
    )
    headers: ClassVar[dict[str, str] | None] = {"WWW-Authenticate": "Bearer"}


class UpstreamUnavailableError(AdvisorError):
    """Gemini is down, overloaded or unreachable (HTTP 5xx or a connection failure) after the bounded retries (503). Trying again later
    may work.
    """

    code = "gemini_unavailable"
    status_code = 503
    user_message = "Gemini is temporarily unavailable. Please try again shortly."


class UpstreamTimeoutError(UpstreamUnavailableError):
    """A Gemini call (or the whole bounded retry budget for one analysis) ran out of time. Distinct from an outage: 504."""

    code = "gemini_timeout"
    status_code = 504
    user_message = "Gemini did not answer in time. Please try again; a retry may be faster."


class UpstreamRejectedError(AdvisorError):
    """Gemini answered HTTP 400. The request is built by this server, so this is a server-side defect (for example a schema
    Gemini cannot serve), not something the user typed. Never retried; always logged at ERROR for the operator."""

    code = "upstream_rejected_request"
    status_code = 502
    user_message = (
        "Gemini rejected the request this server sent. This is a server-side problem, not your input; it has been logged for the operator."
    )


class OutputValidationError(AdvisorError):
    """The model's reply failed the schema or safety validation (502) and was discarded rather than shown. `detail` holds a value-free
    summary of what failed, used only for the single repair attempt and never shown to users.
    """

    code = "invalid_model_output"
    status_code = 502
    detail = ""  # scrubbed validation summary: used for one repair attempt, never shown to users
    user_message = (
        "The model returned an answer that failed our safety and structure checks, so it was discarded rather than shown. Please try again."
    )
