import json

import httpx
import pytest
import respx

from app.llm import (
    AnthropicClient,
    LLMError,
    OpenAICompatClient,
    client_from_settings,
)
from app.models import Settings

MSGS = [{"role": "user", "content": "hi"}]


@respx.mock
async def test_openai_compat_request_shape():
    route = respx.post("https://api.example.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "hello!"}}]})
    )
    c = OpenAICompatClient("https://api.example.com/v1/", "k", "m1")
    assert await c.complete("be nice", MSGS) == "hello!"
    req = route.calls.last.request
    assert req.headers["authorization"] == "Bearer k"
    body = json.loads(req.content)
    assert body["model"] == "m1"
    assert body["messages"][0] == {"role": "system", "content": "be nice"}
    assert body["messages"][1] == MSGS[0]


@respx.mock
async def test_anthropic_request_shape():
    route = respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(
            200, json={"content": [{"type": "text", "text": "hey "}, {"type": "text", "text": "there"}]}
        )
    )
    c = AnthropicClient("ak", "claude-x")
    assert await c.complete("sys", MSGS) == "hey there"
    req = route.calls.last.request
    assert req.headers["x-api-key"] == "ak"
    assert req.headers["anthropic-version"] == "2023-06-01"
    body = json.loads(req.content)
    assert body["system"] == "sys"
    assert body["messages"] == MSGS
    assert body["max_tokens"] == 1024


@respx.mock
async def test_http_error_raises_llmerror():
    respx.post("https://api.example.com/v1/chat/completions").mock(
        return_value=httpx.Response(401, json={"error": {"message": "bad key"}})
    )
    with pytest.raises(LLMError, match="401"):
        await OpenAICompatClient("https://api.example.com/v1", "k", "m").complete("s", MSGS)


@respx.mock
async def test_connection_error_raises_llmerror():
    respx.post("http://localhost:11434/v1/chat/completions").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(LLMError):
        await OpenAICompatClient("http://localhost:11434/v1", "", "llama3").complete("s", MSGS)


def test_client_from_settings_picks_preset():
    c = client_from_settings(Settings(provider="groq", model="m"))
    assert isinstance(c, OpenAICompatClient)
    assert c.base_url == "https://api.groq.com/openai/v1"
    assert isinstance(client_from_settings(Settings(provider="anthropic", model="m")), AnthropicClient)
    c = client_from_settings(Settings(provider="custom", base_url="http://x/v1", model="m"))
    assert c.base_url == "http://x/v1"
    with pytest.raises(LLMError):
        client_from_settings(Settings(provider="openai", model=""))
