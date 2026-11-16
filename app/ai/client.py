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
                    f"after {MAX_PROVIDER_ATTEMPTS} attempts",
                    status_code=response.status_code,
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
                    + (f" ({provider_code})" if provider_code else ""),
                    status_code=response.status_code,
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

class GroqClient:
    BASE_URL = "https://api.groq.com/openai/v1/chat/completions"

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
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )

    async def complete(self, system: str, user: str, temperature: float) -> str:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        }

        for attempt in range(1, MAX_PROVIDER_ATTEMPTS + 1):
            try:
                response = await self._http.post(self.BASE_URL, json=payload)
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
                    f"after {MAX_PROVIDER_ATTEMPTS} attempts",
                    status_code=response.status_code,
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
                    + (f" ({provider_code})" if provider_code else ""),
                    status_code=response.status_code,
                )
            return self._read_text(response.json())

        raise AIProviderError("The model call failed")

    @staticmethod
    def _read_text(data: dict) -> str:
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("The model returned no answer") from exc
        if not isinstance(text, str) or not text.strip():
            raise AIProviderError("The model returned an empty answer")
        return text


    @staticmethod
    def _read_provider_error_code(response: httpx.Response) -> str | None:
        try:
            data = response.json()
        except ValueError:
            return None
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("code") or error.get("type") if isinstance(error, dict) else None
        if (
            isinstance(code, str)
            and code.isascii()
            and code.replace("_", "").isalnum()
        ):
            return code
        return None


class FallbackLLMClient:
    def __init__(
        self,
        primary: LLMClient,
        fallback: LLMClient,
        primary_provider: str,
        fallback_provider: str,
    ):
        self._primary = primary
        self._fallback = fallback
        self._primary_provider = primary_provider
        self._fallback_provider = fallback_provider

    async def complete(self, system: str, user: str, temperature: float) -> str:
        try:
            return await self._primary.complete(system, user, temperature)
        except AIProviderError as exc:
            if exc.status_code != 429:
                raise
            log.warning(
                "primary model provider rate limited provider=%s; using fallback provider=%s",
                self._primary_provider,
                self._fallback_provider,
            )
            return await self._fallback.complete(system, user, temperature)


def _validate_provider(provider: str) -> None:
    if provider not in {"gemini", "groq", "stub"}:
        raise RuntimeError(f"Unknown LLM_PROVIDER: {provider}")


def _create_provider(provider: str, api_key: str, model: str) -> LLMClient:
    if provider == "gemini":
        return GeminiClient(api_key, model)
    if provider == "groq":
        return GroqClient(api_key, model)
    if provider == "stub":
        return StubClient()
    raise RuntimeError(f"Unknown LLM_PROVIDER: {provider}")


_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _client
    if _client is None:
        fallback_settings = (
            settings.llm_fallback_provider,
            settings.llm_fallback_api_key,
            settings.llm_fallback_model,
        )
        configured_fallback = tuple(value for value in fallback_settings if value)
        if configured_fallback and len(configured_fallback) != len(fallback_settings):
            raise RuntimeError(
                "LLM_FALLBACK_PROVIDER, LLM_FALLBACK_API_KEY, and "
                "LLM_FALLBACK_MODEL must all be configured together"
            )

        _validate_provider(settings.llm_provider)
        if configured_fallback:
            fallback_provider, fallback_api_key, fallback_model = fallback_settings
            if not fallback_provider or not fallback_api_key or not fallback_model:
                raise RuntimeError(
                    "LLM_FALLBACK_PROVIDER, LLM_FALLBACK_API_KEY, and "
                    "LLM_FALLBACK_MODEL must all be configured together"
                )
            if fallback_provider == settings.llm_provider:
                raise RuntimeError(
                    "LLM_FALLBACK_PROVIDER must differ from LLM_PROVIDER"
                )
            _validate_provider(fallback_provider)

            primary = _create_provider(
                settings.llm_provider,
                settings.llm_api_key,
                settings.llm_model,
            )
            fallback = _create_provider(
                fallback_provider,
                fallback_api_key,
                fallback_model,
            )
            _client = FallbackLLMClient(
                primary,
                fallback,
                settings.llm_provider,
                fallback_provider,
            )
        else:
            _client = _create_provider(
                settings.llm_provider,
                settings.llm_api_key,
                settings.llm_model,
            )
    return _client


def set_llm_client(client: LLMClient | None) -> None:
    """Swap the client. Tests use this to install a StubClient."""
    global _client
    _client = client