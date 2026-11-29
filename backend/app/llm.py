"""Provider-agnostic LLM access. Every provider except Anthropic speaks the
OpenAI chat-completions dialect, so two clients cover them all."""

from typing import Protocol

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


class AnthropicClient:
    def __init__(self, api_key: str, model: str, base_url: str = "https://api.anthropic.com"):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    async def complete(self, system: str, messages: list[dict[str, str]]) -> str:
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        if messages and messages[0]["role"] != "user":
            # Calls open with the agent speaking; keep the conversation user-first for the Messages API.
            messages = [{"role": "user", "content": "(Conversation start)"}, *messages]
        body = {"model": self.model, "max_tokens": 1024, "system": system, "messages": messages}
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
