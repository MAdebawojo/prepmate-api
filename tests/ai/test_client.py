import httpx
import pytest

from app.ai.client import GeminiClient
from app.ai.errors import AIProviderError
from app.core.config import Settings


def successful_response() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {"content": {"parts": [{"text": '{"ok": true}'}]}}
            ]
        },
    )


def test_llm_api_key_list_parses_comma_separated_keys_in_order():
    settings = Settings.model_construct(
        llm_api_keys=" first-key, second-key, first-key ,, ",
        llm_api_key="legacy-key",
    )

    assert settings.llm_api_key_list == ("first-key", "second-key")


def test_llm_api_key_list_falls_back_to_legacy_single_key():
    settings = Settings.model_construct(
        llm_api_keys=None,
        llm_api_key=" legacy-key ",
    )

    assert settings.llm_api_key_list == ("legacy-key",)


def test_llm_api_key_list_can_be_empty_when_no_key_is_configured():
    settings = Settings.model_construct(llm_api_keys=None, llm_api_key=None)

    assert settings.llm_api_key_list == ()


@pytest.mark.parametrize("failure_status", [500, 502, 503, 504])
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


async def test_rate_limit_fails_over_to_next_key_without_logging_keys(
    caplog: pytest.LogCaptureFixture,
):
    headers = []
    statuses = [429, 200]

    async def handler(request: httpx.Request) -> httpx.Response:
        headers.append(request.headers["x-goog-api-key"])
        status = statuses.pop(0)
        return successful_response() if status == 200 else httpx.Response(status)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient(["first-secret", "second-secret"], "test-model")
    await client._http.aclose()
    client._http = http

    try:
        assert await client.complete("system", "user", 0.0) == '{"ok": true}'
    finally:
        await http.aclose()

    assert headers == ["first-secret", "second-secret"]
    assert "first-secret" not in caplog.text
    assert "second-secret" not in caplog.text


async def test_rate_limit_on_all_keys_raises_a_generic_provider_error():
    headers = []

    async def handler(request: httpx.Request) -> httpx.Response:
        headers.append(request.headers["x-goog-api-key"])
        return httpx.Response(429)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = GeminiClient(["first-secret", "second-secret"], "test-model")
    await client._http.aclose()
    client._http = http

    try:
        with pytest.raises(AIProviderError, match="all configured API keys"):
            await client.complete("system", "user", 0.0)
    finally:
        await http.aclose()

    assert headers == ["first-secret", "second-secret"]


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
