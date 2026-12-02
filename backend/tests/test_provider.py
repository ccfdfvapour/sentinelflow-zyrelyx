import httpx
import pytest

from backend.engine.llm import OpenAIAdapter, ProviderError, validate_endpoint
from backend.models import ProviderConfig


async def test_provider_retries_then_validates_structured_output_and_tokens():
    calls, events = [], []

    def respond(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"code":"x = 2\\n","rationale":"Fix constant","risk_score":0.1}'
                        }
                    }
                ],
                "usage": {"total_tokens": 42},
            },
        )

    async def emit(kind, data):
        events.append((kind, data))

    async def no_sleep(delay):
        pass

    adapter = OpenAIAdapter(
        ProviderConfig(base_url="http://localhost:1234/v1", api_key="test-key"),
        emit,
        allow_private=True,
        transport=httpx.MockTransport(respond),
        sleep=no_sleep,
    )
    proposal = await adapter.propose("x = 1", "python", {}, "AssertionError")
    assert proposal.code == "x = 2\n"
    assert adapter.tokens == 42
    assert len(calls) == 3
    assert calls[-1].headers["authorization"] == "Bearer test-key"
    assert calls[-1].url.path == "/v1/chat/completions"
    assert len([e for e in events if e[0] == "provider_retry"]) == 2
    assert events[-1][1]["state"] == "closed"


async def test_rate_limits_open_circuit_without_exposing_key():
    events = []

    async def emit(*event):
        events.append(event)

    async def no_sleep(delay):
        pass

    adapter = OpenAIAdapter(
        ProviderConfig(base_url="http://localhost/v1", api_key="never-log-key"),
        emit,
        allow_private=True,
        transport=httpx.MockTransport(lambda _: httpx.Response(503)),
        sleep=no_sleep,
    )
    with pytest.raises(ProviderError, match="circuit opened"):
        await adapter.propose("x=1", "python", {}, "")
    with pytest.raises(ProviderError, match="circuit breaker is open"):
        await adapter.propose("x=1", "python", {}, "")
    assert "never-log-key" not in str(events)


async def test_echoed_credential_is_rejected_before_journaling():
    async def emit(*args):
        pass

    response = httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "content": '{"code":"x=1","rationale":"sensitive-key-123","risk_score":0.1}'
                    }
                }
            ]
        },
    )
    adapter = OpenAIAdapter(
        ProviderConfig(base_url="http://localhost/v1", api_key="sensitive-key-123"),
        emit,
        allow_private=True,
        transport=httpx.MockTransport(lambda _: response),
    )
    with pytest.raises(ProviderError, match="credential"):
        await adapter.propose("x=1", "python", {}, "")


async def test_timeouts_use_bounded_retries():
    calls = []

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("provider is slow")

    async def emit(*args):
        pass

    async def no_sleep(delay):
        pass

    adapter = OpenAIAdapter(
        ProviderConfig(base_url="http://localhost/v1", api_key="key"),
        emit,
        allow_private=True,
        transport=httpx.MockTransport(timeout),
        sleep=no_sleep,
    )
    with pytest.raises(ProviderError, match="circuit opened"):
        await adapter.propose("x=1", "python", {}, "")
    assert len(calls) == 3


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"code":"x=1","rationale":"fix","risk_score":9}'
                        }
                    }
                ]
            },
        ),
    ],
)
async def test_invalid_provider_responses_fail_closed(response):
    async def emit(*args):
        pass

    adapter = OpenAIAdapter(
        ProviderConfig(base_url="http://localhost/v1", api_key="key"),
        emit,
        allow_private=True,
        transport=httpx.MockTransport(lambda _: response),
    )
    with pytest.raises(ProviderError):
        await adapter.propose("x=1", "python", {}, "")


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "https://user:secret@example.com/v1",
        "http://127.0.0.1/v1",
        "https://127.0.0.1/v1",
        "https://example.com/v1?secret=oops",
    ],
)
async def test_provider_url_guard(url):
    with pytest.raises(ProviderError):
        await validate_endpoint(url)
