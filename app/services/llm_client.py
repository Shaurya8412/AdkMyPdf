import logging
import random
import time

import httpx

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")


class LLMError(Exception):
    """Base class. public_message is safe to show to API clients."""

    http_status = 502
    public_message = "The language model request failed"


class LLMNotConfigured(LLMError):
    http_status = 503
    public_message = "LLM is not configured or its credentials were rejected"


class LLMUnavailable(LLMError):
    http_status = 503
    public_message = "LLM provider is unavailable or rate-limited; try again shortly"


class LLMTimeout(LLMError):
    http_status = 504
    public_message = "LLM provider timed out"


class LLMBadResponse(LLMError):
    http_status = 502
    public_message = "LLM returned an invalid response"

_MAX_RETRIES = 2
_TOTAL_BUDGET_SECONDS = 45.0
_MAX_RETRY_AFTER_SECONDS = 10.0


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(
        base_url=settings.llm_base_url,
        timeout=timeout,
        headers={"Authorization": f"Bearer {settings.llm_api_key}"},
    )


def _provider_error_text(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["message"])[:200]
    except Exception:
        return ""


def _wait(seconds: float) -> None:
    """Wait between tries. Separate function so tests can skip the wait."""
    time.sleep(seconds)


def _retry_delay(attempt: int, response: httpx.Response | None = None) -> float:
    """How long to wait before the next try.

    If the provider says how long to wait (Retry-After) and it is short,
    use that. Otherwise wait 1s, then 2s, plus a little random extra so
    many users do not all retry at the same moment.
    """
    if response is not None:
        retry_after = response.headers.get("Retry-After", "")
        try:
            seconds = float(retry_after)
        except (TypeError, ValueError):
            seconds = -1
        if 0 <= seconds <= _MAX_RETRY_AFTER_SECONDS:
            return seconds
    return (2 ** attempt) + random.uniform(0, 0.5)


def complete(messages: list[dict[str, str]]) -> str:
    """Send chat messages to the provider and return the answer text.

    Raises an LLMError subclass for every failure.
    Phase 6 (F1): short, temporary failures (timeout, cannot connect,
    HTTP 429, HTTP 5xx) are retried up to 2 extra times. Wrong credentials
    (401/403), bad requests (other 4xx) and invalid responses are NOT
    retried, because trying again would not fix them.
    """
    if not settings.llm_api_key:
        raise LLMNotConfigured()

    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "max_completion_tokens": settings.llm_max_output_tokens,
        "temperature": settings.llm_temperature,
    }

    started = time.monotonic()
    last_error: LLMError | None = None

    for attempt in range(_MAX_RETRIES + 1):
        time_left = _TOTAL_BUDGET_SECONDS - (time.monotonic() - started)
        if time_left <= 0:
            break
        timeout = min(settings.llm_timeout_seconds, time_left)

        try:
            with _client(timeout) as client:
                response = client.post("/chat/completions", json=payload)
        except httpx.TimeoutException:
            logger.warning("LLM request timed out (try %d)", attempt + 1)
            last_error = LLMTimeout()
        except httpx.HTTPError:
            logger.warning("LLM request could not reach the provider (try %d)", attempt + 1)
            last_error = LLMUnavailable()
        else:
            status = response.status_code
            if status in (401, 403):
                logger.error("LLM provider rejected the credentials (HTTP %d)", status)
                raise LLMNotConfigured()
            if status == 429 or status >= 500:
                logger.warning(
                    "LLM provider unavailable or rate-limited (HTTP %d, try %d)",
                    status, attempt + 1,
                )
                last_error = LLMUnavailable()
                if attempt < _MAX_RETRIES:
                    _wait(_retry_delay(attempt, response))
                continue
            if status >= 400:
                logger.error(
                    "LLM provider rejected the request (HTTP %d): %s",
                    status,
                    _provider_error_text(response),
                )
                raise LLMBadResponse()

            try:
                content = response.json()["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError):
                logger.error("LLM response had an unexpected shape")
                raise LLMBadResponse() from None
            if not isinstance(content, str) or not content.strip():
                logger.error("LLM returned empty content")
                raise LLMBadResponse()
            return content.strip()

        
        if attempt < _MAX_RETRIES:
            _wait(_retry_delay(attempt))

    assert last_error is not None
    raise last_error
