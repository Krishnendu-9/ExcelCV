"""The one place the app talks to Gemini.

Every call goes through generate_json(), which:

- asks for structured output: the response must match a JSON schema, and the reply is
  validated against a Pydantic model before anything reads it;
- makes at most GEMINI_MAX_ATTEMPTS API calls (default 3) across the configured model
  and its fallback, and charges the rate limiter for every one of them, so the
  configured limits describe real API traffic (docs/KNOWN_ISSUES.md §2 used to count
  user actions while one action could make up to 12 calls);
- turns the SDK's own retries off, so the attempt count above is the whole story.

Callers charge the first call with charge_ai_call() before they do any other work, so
that over-long input is rejected before it costs anything and a refused request never
reads the API key.
"""

from __future__ import annotations

import logging
import os
import time
from functools import lru_cache
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from src import rate_limit
from src.client_identity import client_ip
from src.config import env_int, get_api_key

_logger = logging.getLogger(__name__)

# Google's current generally available Flash model, and the stable one before it as a
# fallback (https://ai.google.dev/gemini-api/docs/models). Quotas are per model, so the
# fallback is also where a 429 on the first model goes.
DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_FALLBACK_MODEL = "gemini-3.7-flash"

ModelT = TypeVar("ModelT", bound=BaseModel)


class AIError(RuntimeError):
    """Gemini could not produce a usable answer. The message is safe to show a user."""


class AIRateLimitError(AIError, rate_limit.RateLimitExceeded):
    """The app's own limit refused the call (before any API traffic)."""


class AIQuotaError(AIError):
    """Gemini refused the call for quota (HTTP 429) on every model tried."""


class AIConfigError(AIError):
    """The deployment is not set up for Gemini (no API key, or the key is rejected)."""


def _strip_prefix(name: str) -> str:
    name = (name or "").strip()
    return name[len("models/") :] if name.startswith("models/") else name


def models() -> list[str]:
    """The models to try, in order: GEMINI_MODEL, then GEMINI_FALLBACK_MODEL."""
    primary = _strip_prefix(os.environ.get("GEMINI_MODEL", "")) or DEFAULT_MODEL
    fallback = _strip_prefix(os.environ.get("GEMINI_FALLBACK_MODEL", "")) or DEFAULT_FALLBACK_MODEL
    return [primary] if fallback == primary else [primary, fallback]


def max_attempts() -> int:
    return env_int("GEMINI_MAX_ATTEMPTS", 3, 1, 5)


def _timeout_ms() -> int:
    return env_int("GEMINI_TIMEOUT_SECONDS", 60, 5, 300) * 1000


# ── Rate limiting ──────────────────────────────────────────────────────────────


def _window_seconds() -> int:
    return env_int("GEMINI_RATE_WINDOW_SECONDS", 60, 10)


def _per_user_limit() -> int:
    return env_int("GEMINI_MAX_REQUESTS_PER_WINDOW", 20, 1)


def _per_client_limit() -> int:
    # Per network address across every account: new accounts do not bring new quota.
    return env_int("GEMINI_MAX_REQUESTS_PER_CLIENT_WINDOW", 40, 1)


def _daily_budget() -> int:
    # Every API call the whole app makes in a UTC day. 0 turns the cap off.
    return env_int("GEMINI_DAILY_BUDGET", 2000, 0)


def _actor_key() -> str:
    """The signed-in user, else this browser session, else the client address."""
    try:
        import streamlit as st

        user = st.session_state.get("user")
        user_id = str((user or {}).get("id", "")).strip() if isinstance(user, dict) else ""
        if user_id:
            return f"user:{user_id}"
        guest_id = str(st.session_state.get("guest_session_id", "")).strip()
        if guest_id:
            return f"guest:{guest_id}"
    except Exception:
        pass  # no Streamlit session (a script or test): the client address is the actor
    return f"client:{client_ip()}"


def charge_ai_call() -> None:
    """Count one Gemini API call against every limit, or raise AIRateLimitError.

    Three limits apply: per user (or guest session), per client address, and a daily
    budget for the whole app. All are shared across app processes.
    """
    window = _window_seconds()
    checks = [
        (f"ai:{_actor_key()}", rate_limit.Limit(_per_user_limit(), window)),
        (f"ai:client:{client_ip()}", rate_limit.Limit(_per_client_limit(), window)),
    ]
    budget = _daily_budget()
    if budget:
        checks.append(("ai:global:day", rate_limit.Limit(budget, 86400)))
    for key, limit in checks:
        decision = rate_limit.hit(key, limit)
        if decision.allowed:
            continue
        if key == "ai:global:day":
            raise AIRateLimitError(
                "The AI features have reached today's usage limit. Please try again tomorrow."
            )
        raise AIRateLimitError(
            "AI request rate limit reached for this session. "
            f"Please wait about {decision.retry_after} seconds and try again."
        )


# ── The client ─────────────────────────────────────────────────────────────────


@lru_cache(maxsize=4)
def _client(api_key: str):
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=_timeout_ms(),
            # One HTTP request per call: generate_json() owns retries and charges each.
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )


def _classify(exc: Exception) -> str:
    """Return "quota", "missing_model", "transient" or "fatal" for one failed API call."""
    from google.genai import errors

    if isinstance(exc, errors.APIError):
        code = int(getattr(exc, "code", 0) or 0)
        if code == 429:
            return "quota"
        if code == 404:
            return "missing_model"  # retired or misspelt: the next model may still exist
        if code >= 500 or code == 408:
            return "transient"
        return "fatal"  # 400 bad request, 401/403 key problems
    if isinstance(exc, (ValidationError, ValueError)):
        return "transient"  # A malformed reply: another attempt may well be fine.
    return "transient"  # Timeouts and connection errors from the HTTP layer.


def _sleep_before_retry(attempt: int) -> None:
    time.sleep(min(4.0, 1.0 * (2**attempt)))


def generate_json(
    prompt: str,
    response_model: type[ModelT],
    *,
    json_schema: dict[str, Any],
    temperature: float,
    max_output_tokens: int | None = None,
) -> ModelT:
    """Return Gemini's reply to *prompt* as a validated *response_model* instance.

    The caller has already charged the first call with charge_ai_call(). Raises
    AIRateLimitError, AIQuotaError, AIConfigError or AIError, each with a message that is
    safe to show a user; details go to the log.
    """
    api_key = (get_api_key() or "").strip()
    if not api_key:
        raise AIConfigError("The AI service is not configured on this server (no API key).")

    from google.genai import types

    config = types.GenerateContentConfig(
        temperature=temperature,
        max_output_tokens=max_output_tokens,
        response_mime_type="application/json",
        response_json_schema=json_schema,
        # The SDK would otherwise send follow-up requests on its own when a response
        # ends with finish_reason CONTINUATION, and none of them would be charged.
        automatic_continuation=False,
    )
    chain = models()
    model_index = 0
    attempts = max_attempts()
    last_kind = ""
    for attempt in range(attempts):
        if attempt > 0:
            charge_ai_call()
        model = chain[model_index]
        started = time.monotonic()
        try:
            response = _client(api_key).models.generate_content(
                model=model, contents=prompt, config=config
            )
            result = response_model.model_validate_json(response.text or "")
        except AIRateLimitError:
            raise
        except Exception as exc:
            kind = _classify(exc)
            last_kind = kind
            _logger.warning(
                "Gemini call failed: model=%s attempt=%d/%d kind=%s error=%s",
                model,
                attempt + 1,
                attempts,
                kind,
                type(exc).__name__,
            )
            if kind == "fatal":
                code = int(getattr(exc, "code", 0) or 0)
                if code in (401, 403):
                    raise AIConfigError("The AI service rejected this server's API key.") from exc
                raise AIError("The AI service could not process this request.") from exc
            if kind == "missing_model":
                _logger.error(
                    "Gemini model %s does not exist (404); check GEMINI_MODEL and "
                    "GEMINI_FALLBACK_MODEL.",
                    model,
                )
                if model_index + 1 >= len(chain):
                    raise AIConfigError(
                        "The AI model configured on this server is not available."
                    ) from exc
                model_index += 1  # Not worth a second try: move to the next model now.
                continue
            if kind == "quota":
                if model_index + 1 >= len(chain):
                    raise AIQuotaError(
                        "The AI service's quota is used up right now. Please try again later."
                    ) from exc
                model_index += 1  # Quotas are per model: try the next one at once.
                continue
            if attempt + 1 < attempts:
                _sleep_before_retry(attempt)
                # A model that failed twice in a row is skipped for the rest of this call.
                if attempt % 2 == 1 and model_index + 1 < len(chain):
                    model_index += 1
            continue
        usage = getattr(response, "usage_metadata", None)
        _logger.info(
            "Gemini call ok: model=%s attempt=%d latency_ms=%d input_tokens=%s output_tokens=%s",
            model,
            attempt + 1,
            int((time.monotonic() - started) * 1000),
            getattr(usage, "prompt_token_count", None),
            getattr(usage, "candidates_token_count", None),
        )
        return result
    if last_kind == "quota":
        raise AIQuotaError("The AI service's quota is used up right now. Please try again later.")
    raise AIError("The AI service is not responding right now. Please try again in a minute.")
