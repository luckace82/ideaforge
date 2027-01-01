"""Optional cloud AI through OpenRouter."""
from __future__ import annotations

import json

import httpx

from ..core.config import Settings
from ..core.jobs import JobContext
from ..core.secrets import SecretStore
from .base import AIProvider, ProviderError, ProviderStatus, ProviderUnavailable

BASE = "https://openrouter.ai/api/v1"
KEY_NAME = "openrouter_api_key"


class OpenRouterProvider(AIProvider):
    name = "OpenRouter"

    def __init__(self, settings: Settings, secrets: SecretStore, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._secrets = secrets
        self._client = client or httpx.Client(timeout=httpx.Timeout(settings.request_timeout, connect=10))
        self._structured: dict[str, bool] = {}

    def _key(self) -> str | None:
        return self._secrets.get(KEY_NAME)

    def status(self) -> ProviderStatus:
        if not self._key():
            return ProviderStatus(False, "Add your OpenRouter API key in Settings.")
        try:
            models = self._load_models()
        except (httpx.HTTPError, ValueError, KeyError):
            return ProviderStatus(False, "Can't reach OpenRouter. Check your internet connection.")
        model = self._settings.openrouter_model
        if not model:
            return ProviderStatus(False, "Choose an OpenRouter model in Settings.", models)
        if model not in models:
            return ProviderStatus(False, f"OpenRouter doesn't offer “{model}”. Choose another in Settings.", models)
        return ProviderStatus(True, f"Ready with {model}", models)

    def _load_models(self) -> list[str]:
        reply = self._client.get(f"{BASE}/models", timeout=15)
        reply.raise_for_status()
        self._structured = {
            m["id"]: "structured_outputs" in (m.get("supported_parameters") or [])
            for m in reply.json()["data"]}
        return sorted(self._structured)

    def _complete(self, system, prompt, schema, temperature, max_tokens, ctx: JobContext) -> str:
        model, key = self._settings.openrouter_model, self._key()
        if not key:
            raise ProviderUnavailable("Add your OpenRouter API key in Settings.")
        body = {
            "model": model, "stream": True, "temperature": temperature,
            # Reasoning models spend part of this before they write the answer.
            "max_tokens": max_tokens * 3,
            "messages": [
                {"role": "system", "content": f"{system}\nReply with JSON only, matching this JSON Schema:\n"
                                              f"{json.dumps(schema)}"},
                {"role": "user", "content": prompt}],
        }
        if self._structured.get(model):
            body["response_format"] = {
                "type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        parts: list[str] = []
        try:
            with self._client.stream("POST", f"{BASE}/chat/completions", json=body,
                                     headers={"Authorization": f"Bearer {key}"}) as reply:
                if reply.status_code >= 400:
                    reply.read()
                    raise _http_error(reply)
                for line in reply.iter_lines():
                    ctx.check()
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    chunk = json.loads(line[6:])
                    if chunk.get("error"):
                        raise ProviderError(f"OpenRouter reported a problem: {chunk['error'].get('message', '')}")
                    for choice in chunk.get("choices", []):
                        parts.append((choice.get("delta") or {}).get("content") or "")
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable("OpenRouter took too long to answer. Try again.") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable("The connection to OpenRouter was lost. Try again.") from exc
        return "".join(parts)

    def close(self) -> None:
        self._client.close()


def _http_error(reply: httpx.Response) -> ProviderError:
    if reply.status_code == 401:
        return ProviderUnavailable("OpenRouter rejected the API key. Check it in Settings.")
    if reply.status_code == 402:
        return ProviderUnavailable("Your OpenRouter account is out of credit.")
    if reply.status_code == 429:
        return ProviderUnavailable("OpenRouter is limiting requests. Wait a minute and try again.")
    try:
        detail = reply.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = f"HTTP {reply.status_code}"
    return ProviderError(f"OpenRouter reported a problem: {detail}")
