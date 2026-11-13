import asyncio
import logging
from typing import Protocol

import httpx

from app.ai.errors import AIProviderError
from app.core.config import settings

log = logging.getLogger(__name__)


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

        for attempt in (1, 2):
            try:
                response = await self._http.post(url, json=payload)
            except httpx.HTTPError as exc:
                log.warning("model call failed attempt=%s error=%s", attempt, type(exc).__name__)
                if attempt == 2:
                    raise AIProviderError("The model could not be reached") from exc
                await asyncio.sleep(2)
                continue

            if response.status_code in (429, 500, 502, 503, 504) and attempt == 1:
                log.warning("model call returned status=%s, retrying", response.status_code)
                await asyncio.sleep(2)
                continue
            if response.status_code != 200:
                log.error("model call failed status=%s", response.status_code)
                raise AIProviderError(f"The model returned status {response.status_code}")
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