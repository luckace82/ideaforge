"""Local AI through Ollama."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

import httpx

from ..core.config import Settings
from ..core.jobs import JobContext
from .base import AIProvider, ProviderError, ProviderStatus, ProviderUnavailable


class OllamaProvider(AIProvider):
    name = "Ollama"

    def __init__(self, settings: Settings, client: httpx.Client | None = None) -> None:
        self._settings = settings
        self._client = client or httpx.Client(timeout=httpx.Timeout(settings.request_timeout, connect=5))
        self._process: subprocess.Popen[bytes] | None = None
        self._start_lock = threading.Lock()

    # ---- readiness ----

    def _models(self) -> tuple[list[str], list[str]]:
        """Installed (chat, embedding) models. Raises httpx.HTTPError."""
        reply = self._client.get(f"{self._settings.ollama_url}/api/tags", timeout=5)
        reply.raise_for_status()
        chat, embed = [], []
        for model in reply.json().get("models", []):
            abilities = model.get("capabilities")  # absent in older Ollama versions
            is_embed = "embedding" in abilities if abilities else "embed" in model["name"]
            (embed if is_embed else chat).append(model["name"])
        return chat, embed

    def _can_start(self) -> bool:
        host = urlsplit(self._settings.ollama_url).hostname
        return host in ("localhost", "127.0.0.1", "::1") and shutil.which("ollama") is not None

    def status(self) -> ProviderStatus:
        try:
            chat, _ = self._models()
        except (httpx.HTTPError, ValueError, KeyError):
            if self._can_start():
                return ProviderStatus(False, "Ollama is installed but not running.", can_start=True)
            return ProviderStatus(
                False, f"Can't reach Ollama at {self._settings.ollama_url}. "
                "Install it from ollama.com, or choose OpenRouter in Settings.")
        wanted = self._settings.ollama_model
        if not chat:
            return ProviderStatus(
                False, "Ollama has no chat model yet. In a terminal, run: ollama pull llama3.1:8b")
        if wanted and wanted not in chat:
            return ProviderStatus(
                False, f"The model “{wanted}” isn't installed. Choose another in Settings.", chat)
        return ProviderStatus(True, f"Ready with {wanted or chat[0]}", chat)

    def ensure_ready(self, ctx: JobContext) -> None:
        status = self.status()
        if not status.ready and status.can_start and self._settings.autostart_ollama:
            ctx.progress("Starting Ollama…")
            self.start(ctx)
            status = self.status()
        if not status.ready:
            raise ProviderUnavailable(status.message)

    def start(self, ctx: JobContext | None = None, wait: float = 20) -> None:
        """Start Ollama as our own child process. close() stops it again."""
        with self._start_lock:
            if self._process and self._process.poll() is None:
                return
            parts = urlsplit(self._settings.ollama_url)
            env = {**os.environ, "OLLAMA_HOST": parts.netloc}
            if getattr(sys, "frozen", False):
                # PyInstaller points this at the app's own libraries, which would break Ollama.
                original = env.pop("LD_LIBRARY_PATH_ORIG", "")
                env["LD_LIBRARY_PATH"] = original
            try:
                self._process = subprocess.Popen(
                    ["ollama", "serve"], env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as exc:
                raise ProviderUnavailable(f"Ollama couldn't be started: {exc.strerror}") from exc
            deadline = time.monotonic() + wait
            while time.monotonic() < deadline:
                if ctx:
                    ctx.check()
                try:
                    self._models()
                    return
                except httpx.HTTPError:
                    if self._process.poll() is not None:
                        break
                    time.sleep(0.3)
            self._stop()
            raise ProviderUnavailable("Ollama was started but didn't respond. Try `ollama serve` in a terminal.")

    def adopt(self, other: OllamaProvider) -> None:
        """Take over responsibility for a server that an earlier provider started."""
        with other._start_lock:
            self._process, other._process = other._process, None

    def _stop(self) -> None:
        if self._process and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None

    def close(self) -> None:
        self._stop()
        self._client.close()

    # ---- work ----

    def _chat_model(self) -> str:
        if self._settings.ollama_model:
            return self._settings.ollama_model
        try:
            chat, _ = self._models()
        except httpx.HTTPError as exc:
            raise ProviderUnavailable("Ollama stopped responding. Start it and try again.") from exc
        if not chat:
            raise ProviderUnavailable("Ollama has no chat model installed.")
        return chat[0]

    def _complete(self, system, prompt, schema, temperature, max_tokens, ctx) -> str:
        # "think" is left alone: some Ollama versions ignore `format` when it is
        # switched off (ollama/ollama#14645).
        body = {
            "model": self._chat_model(), "stream": True, "format": schema,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"temperature": temperature, "num_predict": max_tokens,
                        "num_ctx": self._settings.context_tokens, "repeat_penalty": 1.1},
        }
        parts: list[str] = []
        try:
            with self._client.stream("POST", f"{self._settings.ollama_url}/api/chat", json=body) as reply:
                if reply.status_code >= 400:
                    reply.read()
                    try:
                        detail = reply.json().get("error", "")
                    except ValueError:
                        detail = ""
                    raise ProviderError(f"Ollama reported a problem: {detail or reply.status_code}")
                for line in reply.iter_lines():
                    ctx.check()  # leaving the block closes the connection, which stops Ollama
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if chunk.get("error"):
                        raise ProviderError(f"Ollama reported a problem: {chunk['error']}")
                    parts.append(chunk.get("message", {}).get("content", ""))
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(
                "Ollama took too long to answer. Try a smaller model, or raise the time limit in Settings."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable("The connection to Ollama was lost. Start it and try again.") from exc
        return "".join(parts)

    def embed(self, texts: list[str]) -> tuple[str, list[list[float]]] | None:
        try:
            model = self._settings.embed_model
            if not model:
                _, available = self._models()
                if not available:
                    return None
                model = available[0]
            vectors: list[list[float]] = []
            for start in range(0, len(texts), 32):
                reply = self._client.post(
                    f"{self._settings.ollama_url}/api/embed", timeout=60,
                    json={"model": model, "input": [t[:4000] for t in texts[start : start + 32]]})
                reply.raise_for_status()
                vectors.extend(reply.json()["embeddings"])
            return (model, vectors) if len(vectors) == len(texts) else None
        except (httpx.HTTPError, KeyError, ValueError):
            return None  # callers fall back to comparing words
