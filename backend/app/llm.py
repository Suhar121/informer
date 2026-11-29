"""Provider-agnostic LLM access. Every provider except Anthropic speaks the
OpenAI chat-completions dialect, so two clients cover them all."""

import json
from typing import AsyncIterator, Protocol

import httpx

from .models import Settings

TIMEOUT = httpx.Timeout(60.0)

PROVIDER_PRESETS: dict[str, dict] = {
    "openai": {"label": "OpenAI", "base_url": "https://api.openai.com/v1",
               "suggested_models": ["gpt-4o-mini", "gpt-4o"]},
    "anthropic": {"label": "Anthropic (Claude)", "base_url": "https://api.anthropic.com",
                  "suggested_models": ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"]},
    "gemini": {"label": "Google Gemini", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "suggested_models": ["gemini-2.5-flash", "gemini-2.5-pro"]},
    "nvidia": {"label": "NVIDIA NIM", "base_url": "https://integrate.api.nvidia.com/v1",
               "suggested_models": ["meta/llama-3.3-70b-instruct", "nvidia/llama-3.1-nemotron-70b-instruct",
                                    "deepseek-ai/deepseek-r1"]},
    "groq": {"label": "Groq", "base_url": "https://api.groq.com/openai/v1",
             "suggested_models": ["llama-3.3-70b-versatile"]},
    "openrouter": {"label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1",
                   "suggested_models": ["openai/gpt-4o-mini", "anthropic/claude-sonnet-4"]},
    "ollama": {"label": "Ollama (local)", "base_url": "http://localhost:11434/v1",
               "suggested_models": ["llama3.2", "qwen2.5"]},
    "custom": {"label": "Custom (OpenAI-compatible)", "base_url": "", "suggested_models": []},
}


class LLMError(Exception):
    pass


class LLMClient(Protocol):
    async def complete(self, system: str, messages: list[dict[str, str]]) -> str: ...

    def stream(self, system: str, messages: list[dict[str, str]]) -> AsyncIterator[str]: ...


def _error_detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        err = data.get("error", data)
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except Exception:
        msg = resp.text[:200]
    return f"Model provider returned {resp.status_code}: {msg}"


async def _post(url: str, headers: dict, body: dict) -> dict:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as http:
            resp = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        raise LLMError("The model took too long to answer.")
    except httpx.HTTPError as e:
        raise LLMError(f"Couldn't reach the model provider ({e.__class__.__name__}).")
    if resp.status_code >= 400:
        raise LLMError(_error_detail(resp))
    try:
        return resp.json()
    except ValueError:
        raise LLMError("Model provider sent an unreadable response.")


async def _sse_data(url: str, headers: dict, body: dict) -> AsyncIterator[str]:
    """POST and yield each server-sent-event `data:` payload."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as http:
            async with http.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    raise LLMError(_error_detail(resp))
                async for line in resp.aiter_lines():
                    if line.startswith("data:"):
                        yield line[5:].strip()
    except httpx.TimeoutException:
        raise LLMError("The model took too long to answer.")
    except httpx.HTTPError as e:
        raise LLMError(f"Couldn't reach the model provider ({e.__class__.__name__}).")


def _non_empty(text: str) -> str:
    if not text:
        raise LLMError("The model returned an empty reply.")
    return text


class OpenAICompatClient:
    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    async def complete(self, system: str, messages: list[dict[str, str]]) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "messages": [{"role": "system", "content": system}, *messages]}
        data = await _post(f"{self.base_url}/chat/completions", headers, body)
        try:
            text = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError):
            raise LLMError("Model provider sent an unexpected response.")
        return _non_empty(text)

    async def stream(self, system: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "stream": True,
                "messages": [{"role": "system", "content": system}, *messages]}
        got = False
        async for data in _sse_data(f"{self.base_url}/chat/completions", headers, body):
            if data == "[DONE]":
                break
            try:
                piece = json.loads(data)["choices"][0]["delta"].get("content") or ""
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                continue
            if piece:
                got = True
                yield piece
        if not got:
            raise LLMError("The model returned an empty reply.")


class AnthropicClient:
    def __init__(self, api_key: str, model: str, base_url: str = "https://api.anthropic.com"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def _body(self, system: str, messages: list[dict[str, str]]) -> dict:
        if messages and messages[0]["role"] != "user":
            # Calls open with the agent speaking; keep the conversation user-first for the Messages API.
            messages = [{"role": "user", "content": "(Conversation start)"}, *messages]
        return {"model": self.model, "max_tokens": 1024, "system": system, "messages": messages}

    def _headers(self) -> dict:
        return {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}

    async def stream(self, system: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        got = False
        async for data in _sse_data(f"{self.base_url}/v1/messages", self._headers(), {**self._body(system, messages), "stream": True}):
            try:
                ev = json.loads(data)
            except ValueError:
                continue
            if ev.get("type") == "error":
                raise LLMError(f"Model provider error: {ev.get('error', {}).get('message', 'unknown')}")
            if ev.get("type") == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                piece = ev["delta"].get("text", "")
                if piece:
                    got = True
                    yield piece
        if not got:
            raise LLMError("The model returned an empty reply.")

    async def complete(self, system: str, messages: list[dict[str, str]]) -> str:
        headers = self._headers()
        body = self._body(system, messages)
        data = await _post(f"{self.base_url}/v1/messages", headers, body)
        try:
            text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text").strip()
        except (KeyError, TypeError):
            raise LLMError("Model provider sent an unexpected response.")
        return _non_empty(text)


def client_from_settings(s: Settings) -> LLMClient:
    if not s.model.strip():
        raise LLMError("No model configured. Open Settings and pick a provider and model.")
    preset = PROVIDER_PRESETS.get(s.provider, PROVIDER_PRESETS["custom"])
    base = s.base_url.strip() or preset["base_url"]
    if not base:
        raise LLMError("No base URL configured for the custom provider.")
    if s.provider == "anthropic":
        return AnthropicClient(s.api_key, s.model.strip(), base)
    return OpenAICompatClient(base, s.api_key, s.model.strip())
