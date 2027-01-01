"""Claude through the Claude API (pay per use, needs a Claude Console account)."""
from __future__ import annotations

import logging

import anthropic

from ..core.config import Settings
from ..core.jobs import JobContext
from ..core.secrets import SecretStore
from .base import AIProvider, ProviderError, ProviderStatus, ProviderUnavailable

log = logging.getLogger(__name__)
KEY_NAME = "anthropic_api_key"
# These can hand a declined request to another model within the same call.
FALLBACK_MODELS = ("claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeProvider(AIProvider):
    name = "Claude API"

    def __init__(self, settings: Settings, secrets: SecretStore,
                 client: anthropic.Anthropic | None = None) -> None:
        self._settings, self._secrets = settings, secrets
        self._client = client
        self._effort: dict[str, bool] = {}

    def _get_client(self) -> anthropic.Anthropic:
        if self._client is None:
            # Without a stored key the SDK looks for ANTHROPIC_API_KEY or an `ant auth login` sign-in.
            self._client = anthropic.Anthropic(
                api_key=self._secrets.get(KEY_NAME), timeout=self._settings.request_timeout)
        return self._client

    def status(self) -> ProviderStatus:
        try:
            models = self._load_models()
        except ProviderError as exc:
            return ProviderStatus(False, str(exc))
        model = self._settings.claude_model
        if model not in models:
            return ProviderStatus(
                False, f"Your account doesn't offer “{model}”. Choose another model in Settings.", models)
        return ProviderStatus(True, f"Connected. Using {model}", models)

    def _load_models(self) -> list[str]:
        """Models that support structured answers. This request is free."""
        with _explained():
            found = {m.id: m.capabilities for m in self._get_client().with_options(timeout=15).models.list()}
        self._effort = {name: bool(c and c.effort.supported) for name, c in found.items()}
        return [name for name, c in found.items() if c is None or c.structured_outputs.supported]

    def _complete(self, system, prompt, schema, temperature, max_tokens, ctx: JobContext) -> str:
        # `temperature` is not sent: current Claude models reject it.
        model = self._settings.claude_model
        if not self._effort:
            self._load_models()
        output: dict = {"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}}
        if self._effort.get(model):
            output["effort"] = "medium"
        extra: dict = {}
        if model.startswith(FALLBACK_MODELS):
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        with _explained():
            with self._get_client().beta.messages.stream(
                model=model, system=system, messages=[{"role": "user", "content": prompt}],
                max_tokens=max(16000, max_tokens * 4),  # thinking counts towards this too
                output_config=output, **extra,
            ) as stream:
                for _ in stream:
                    ctx.check()  # leaving the block closes the connection
                reply = stream.get_final_message()
        log.info("Claude usage: %s in, %s out, model %s",
                 reply.usage.input_tokens, reply.usage.output_tokens, reply.model)
        if reply.stop_reason == "refusal":
            raise ProviderError("Claude declined this request. Try another category or another model.")
        if reply.stop_reason == "max_tokens":
            raise ProviderError("Claude's answer was cut off. Try again.")
        if reply.stop_reason == "schema_enforcement_failed":
            return ""  # unusable; generate() asks once more
        texts = [block.text for block in reply.content if block.type == "text"]
        return texts[-1] if texts else ""

    def close(self) -> None:
        if self._client is not None:
            self._client.close()


class _explained:
    """Turns SDK errors into messages that say what to do."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, _kind, exc, _trace) -> bool:
        if exc is None or isinstance(exc, ProviderError):
            return False
        message = self._message(exc)
        if message is None:
            return False
        raise (ProviderError if isinstance(exc, anthropic.BadRequestError) and "credit" not in message
               else ProviderUnavailable)(message) from exc

    @staticmethod
    def _message(exc: BaseException) -> str | None:
        match exc:
            case anthropic.AuthenticationError():
                return "Claude rejected the API key. Check it in Settings."
            case anthropic.PermissionDeniedError():
                return "Your Claude API key isn't allowed to do this. Check its permissions in the Claude Console."
            case anthropic.NotFoundError():
                return "Claude doesn't offer the chosen model. Choose another in Settings."
            case anthropic.RateLimitError():
                return "Claude is limiting requests. Wait a minute and try again."
            case anthropic.APIStatusError() if "credit balance" in str(exc):
                return "Your Claude Console account has no credit left. Add some under Billing in the Console."
            case anthropic.BadRequestError():
                return f"Claude couldn't accept the request: {exc.message}"
            case anthropic.APIStatusError():
                return f"Claude has a temporary problem (error {exc.status_code}). Try again in a few minutes."
            case anthropic.APITimeoutError():
                return "Claude took too long to answer. Try again, or raise the time limit in Settings."
            case anthropic.APIConnectionError():
                return "Can't reach Claude. Check your internet connection."
            case TypeError() if "authentication" in str(exc):
                return "Add your Claude API key in Settings."
        return None
