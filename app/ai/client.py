import asyncio
import logging
from typing import Protocol

import httpx

from app.ai.errors import AIProviderError
from app.core.config import settings

log = logging.getLogger(__name__)

MAX_PROVIDER_ATTEMPTS = 4
INITIAL_RETRY_DELAY_SECONDS = 2
MAX_RETRY_DELAY_SECONDS = 8
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}


def _retry_delay(attempt: int) -> int:
    return min(
        INITIAL_RETRY_DELAY_SECONDS * 2 ** (attempt - 1),
        MAX_RETRY_DELAY_SECONDS,
    )


class LLMClient(Protocol):
    async def complete(self, system: str, user: str, temperature: float) -> str: ...


class GeminiClient:
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    # def __init__(self, api_key: str, model: str, timeout: float = 60.0):
    #     self._model = model
    #     self._http = httpx.AsyncClient(
    #         timeout=timeout,
    #         headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
    #     )
    def __init__(self, api_key: str, model: str, timeout: float = 90.0):
        self._model = model
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=15.0,
                read=timeout,
                write=30.0,
                pool=10.0,
            ),
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
        )

    async def complete(self, system: str, user: str, temperature: float) -> str:
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
            },
        }
        url = f"{self.BASE_URL}/{self._model}:generateContent"

        for attempt in range(1, MAX_PROVIDER_ATTEMPTS + 1):
            try:
                response = await self._http.post(url, json=payload)
            except httpx.HTTPError as exc:
                log.warning(
                    "model call failed attempt=%s/%s error=%s",
                    attempt,
                    MAX_PROVIDER_ATTEMPTS,
                    type(exc).__name__,
                )
                if attempt == MAX_PROVIDER_ATTEMPTS:
                    raise AIProviderError("The model could not be reached") from exc
                await asyncio.sleep(_retry_delay(attempt))
                continue

            if response.status_code in TRANSIENT_STATUS_CODES:
                if attempt < MAX_PROVIDER_ATTEMPTS:
                    log.warning(
                        "model call returned status=%s attempt=%s/%s, retrying",
                        response.status_code,
                        attempt,
                        MAX_PROVIDER_ATTEMPTS,
                    )
                    await asyncio.sleep(_retry_delay(attempt))
                    continue
                log.error(
                    "model call failed status=%s after %s attempts",
                    response.status_code,
                    MAX_PROVIDER_ATTEMPTS,
                )
                raise AIProviderError(
                    f"The model returned status {response.status_code} "
                    f"after {MAX_PROVIDER_ATTEMPTS} attempts"
                )

            if response.status_code != 200:
                provider_code = self._read_provider_error_code(response)
                log.error(
                    "model call failed status=%s provider_code=%s",
                    response.status_code,
                    provider_code or "unknown",
                )
                raise AIProviderError(
                    f"The model returned status {response.status_code}"
                    + (f" ({provider_code})" if provider_code else "")
                )
            return self._read_text(response.json())

        raise AIProviderError("The model call failed")

    @staticmethod
    def _read_text(data: dict) -> str:
        try:
            parts = data["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("The model returned no answer") from exc
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text.strip():
            raise AIProviderError("The model returned an empty answer")
        return text

    @staticmethod
    def _read_provider_error_code(response: httpx.Response) -> str | None:
        try:
            data = response.json()
        except ValueError:
            return None
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("status") if isinstance(error, dict) else None
        if (
            isinstance(code, str)
            and code.isascii()
            and code.replace("_", "").isalnum()
        ):
            return code
        return None


class StubClient:
    """Returns the replies it was given, one per call. No network. For tests."""

    def __init__(self, replies: list[str] | None = None):
        self._replies = list(replies or [])

    async def complete(self, system: str, user: str, temperature: float) -> str:
        if not self._replies:
            raise AIProviderError("StubClient has no replies left")
        return self._replies.pop(0)


_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _client
    if _client is None:
        if settings.llm_provider == "gemini":
            _client = GeminiClient(settings.llm_api_key, settings.llm_model)
        elif settings.llm_provider == "stub":
            _client = StubClient()
        else:
            raise RuntimeError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
    return _client


def set_llm_client(client: LLMClient | None) -> None:
    """Swap the client. Tests use this to install a StubClient."""
    global _client
    _client = client