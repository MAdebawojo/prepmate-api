import httpx
import pytest

from app.ai.client import GeminiClient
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
