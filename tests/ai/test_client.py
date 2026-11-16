import httpx
import pytest

from app.ai import client as ai_client
from app.ai.client import (
    FallbackLLMClient,
    GeminiClient,
    GroqClient,
)
from app.ai.errors import AIProviderError


def successful_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {"content": {"parts": [{"text": '{"ok": true}'}]}}
            ]
        },
    )


@pytest.mark.parametrize("failure_status", [429, 500, 502, 503, 504])
async def test_transient_status_retries_then_succeeds(
    failure_status: int, monkeypatch: pytest.MonkeyPatch
):
    statuses = [failure_status, failure_status, failure_status, 200]
    delays = []

    async def handler(_: httpx.Request) -> httpx.Response:
        status = statuses.pop(0)
        return successful_response() if status == 200 else httpx.Response(status)

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)

    monkeypatch.setattr("app.ai.client.asyncio.sleep", fake_sleep)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient("test-key", "test-model")
    await client._http.aclose()
    client._http = http

    try:
        assert await client.complete("system", "user", 0.0) == '{"ok": true}'
    finally:
        await http.aclose()

    assert statuses == []
    assert delays == [2, 4, 8]


async def test_transient_status_fails_after_four_attempts(
    monkeypatch: pytest.MonkeyPatch,
):
    attempts = 0

    async def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    async def fake_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.ai.client.asyncio.sleep", fake_sleep)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient("test-key", "test-model")
    await client._http.aclose()
    client._http = http

    try:
        with pytest.raises(AIProviderError, match="after 4 attempts"):
            await client.complete("system", "user", 0.0)
    finally:
        await http.aclose()

    assert attempts == 4


async def test_rate_limit_error_keeps_status_code_for_fallback(
    monkeypatch: pytest.MonkeyPatch,
):
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    async def fake_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("app.ai.client.asyncio.sleep", fake_sleep)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient("test-key", "test-model")
    await client._http.aclose()
    client._http = http

    try:
        with pytest.raises(AIProviderError) as error:
            await client.complete("system", "user", 0.0)
    finally:
        await http.aclose()

    assert error.value.status_code == 429


async def test_non_transient_status_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
):
    attempts = 0

    async def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(400)

    async def unexpected_sleep(_: float) -> None:
        pytest.fail("non-transient status must not trigger a retry")

    monkeypatch.setattr("app.ai.client.asyncio.sleep", unexpected_sleep)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient("test-key", "test-model")
    await client._http.aclose()
    client._http = http

    try:
        with pytest.raises(AIProviderError, match="status 400"):
            await client.complete("system", "user", 0.0)
    finally:
        await http.aclose()

    assert attempts == 1


async def test_provider_error_code_is_reported_without_response_message():
    async def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "status": "PERMISSION_DENIED",
                    "message": "Do not include this response message in logs",
                }
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient("test-key", "test-model")
    await client._http.aclose()
    client._http = http

    try:
        with pytest.raises(
            AIProviderError,
            match="403 \\(PERMISSION_DENIED\\)",
        ) as error:
            await client.complete("system", "user", 0.0)
    finally:
        await http.aclose()

    assert "Do not include this response message" not in str(error.value)


async def test_groq_client_uses_chat_completions_api():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        assert request.read()
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"ok": true}'}}
                ]
            },
        )

    client = GroqClient("test-key", "test-model")
    headers = client._http.headers
    assert headers["Authorization"] == "Bearer test-key"
    await client._http.aclose()
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        headers=headers,
    )
    client._http = http

    try:
        assert await client.complete("system", "user", 0.0) == '{"ok": true}'
    finally:
        await http.aclose()


async def test_fallback_client_uses_secondary_on_rate_limit_only():
    class FixedClient:
        def __init__(self, result: str | AIProviderError):
            self.result = result
            self.calls = 0

        async def complete(self, _system: str, _user: str, _temperature: float) -> str:
            self.calls += 1
            if isinstance(self.result, AIProviderError):
                raise self.result
            return self.result

    primary = FixedClient(AIProviderError("rate limited", status_code=429))
    fallback = FixedClient('{"ok": true}')
    client = FallbackLLMClient(primary, fallback, "gemini", "groq")

    assert await client.complete("system", "user", 0.0) == '{"ok": true}'
    assert primary.calls == 1
    assert fallback.calls == 1


async def test_fallback_client_does_not_mask_other_provider_errors():
    class FixedClient:
        def __init__(self, error: AIProviderError | None = None):
            self.error = error
            self.calls = 0

        async def complete(self, _system: str, _user: str, _temperature: float) -> str:
            self.calls += 1
            if self.error:
                raise self.error
            return '{"ok": true}'

    primary = FixedClient(AIProviderError("unauthorized", status_code=401))
    fallback = FixedClient()
    client = FallbackLLMClient(primary, fallback, "gemini", "groq")

    with pytest.raises(AIProviderError, match="unauthorized"):
        await client.complete("system", "user", 0.0)

    assert fallback.calls == 0


async def test_provider_factory_uses_separate_fallback_credentials(monkeypatch):
    monkeypatch.setattr(ai_client, "_client", None)
    monkeypatch.setattr(ai_client.settings, "llm_provider", "gemini")
    monkeypatch.setattr(ai_client.settings, "llm_api_key", "primary-key")
    monkeypatch.setattr(ai_client.settings, "llm_model", "primary-model")
    monkeypatch.setattr(ai_client.settings, "llm_fallback_provider", "groq")
    monkeypatch.setattr(ai_client.settings, "llm_fallback_api_key", "fallback-key")
    monkeypatch.setattr(ai_client.settings, "llm_fallback_model", "fallback-model")

    client = ai_client.get_llm_client()
    try:
        assert isinstance(client, FallbackLLMClient)
        assert isinstance(client._primary, GeminiClient)
        assert isinstance(client._fallback, GroqClient)
        assert client._primary._model == "primary-model"
        assert client._fallback._model == "fallback-model"
        assert client._fallback._http.headers["Authorization"] == "Bearer fallback-key"
    finally:
        await client._primary._http.aclose()
        await client._fallback._http.aclose()
