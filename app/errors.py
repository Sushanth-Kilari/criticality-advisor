"""Application errors. Each carries a safe, user-facing message and an HTTP status.

Nothing here ever contains stack traces, keys or paths: handlers return only `code` and
`user_message`; the original exception is logged server-side (with secrets scrubbed).
"""

from __future__ import annotations


class AdvisorError(Exception):
    code = "internal_error"
    status_code = 500
    user_message = "Something went wrong on our side. Please try again."

    def __init__(self, user_message: str | None = None) -> None:
        super().__init__(user_message or self.user_message)
        if user_message:
            self.user_message = user_message


class InvalidInputError(AdvisorError):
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
    code = "gemini_not_configured"
    status_code = 503
    user_message = (
        "Gemini is not configured. Set GEMINI_API_KEY (and optionally GEMINI_MODEL) in the "
        "server's .env file and restart. The deterministic risk engine still works without it."
    )


class AuthenticationFailedError(AdvisorError):
    code = "gemini_auth_failed"
    status_code = 502
    user_message = (
        "Gemini rejected the server's credentials or the project lacks access to the model. "
        "Check GEMINI_API_KEY and GEMINI_MODEL on the server."
    )


class ModelUnavailableError(AdvisorError):
    code = "gemini_model_unavailable"
    status_code = 502
    user_message = (
        "The configured Gemini model was not found or is retired. Pick a current model id in GEMINI_MODEL (see Google's model list)."
    )


class RateLimitedError(AdvisorError):
    code = "rate_limited"
    status_code = 429
    user_message = "Too many requests right now. Please wait a moment and try again."


class UpstreamUnavailableError(AdvisorError):
    code = "gemini_unavailable"
    status_code = 503
    user_message = "Gemini is temporarily unavailable or timed out. Please try again shortly."


class OutputValidationError(AdvisorError):
    code = "invalid_model_output"
    status_code = 502
    detail = ""  # scrubbed validation summary: used for one repair attempt, never shown to users
    user_message = (
        "The model returned an answer that failed our safety and structure checks, so it was discarded rather than shown. Please try again."
    )
