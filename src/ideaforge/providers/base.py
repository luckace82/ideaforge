"""The contract every AI provider fulfils. Services depend on this, never on a vendor."""
from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..core.jobs import JobContext, UserFacingError

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class ProviderError(UserFacingError):
    """The provider could not do the work."""


class ProviderUnavailable(ProviderError):
    """The provider can't be reached or isn't set up. Trying again later may work."""


@dataclass(frozen=True)
class ProviderStatus:
    ready: bool
    message: str
    models: list[str] = field(default_factory=list)
    can_start: bool = False  # the app could start this provider itself


class AIProvider(ABC):
    name: str

    @abstractmethod
    def status(self) -> ProviderStatus:
        """Check readiness. Must not raise."""

    @abstractmethod
    def _complete(
        self, system: str, prompt: str, schema: dict, temperature: float, max_tokens: int,
        ctx: JobContext,
    ) -> str:
        """Return the raw reply text, calling ctx.check() while waiting."""

    def ensure_ready(self, ctx: JobContext) -> None:
        """Raise ProviderUnavailable if work can't start."""
        status = self.status()
        if not status.ready:
            raise ProviderUnavailable(status.message)

    def embed(self, texts: list[str]) -> tuple[str, list[list[float]]] | None:
        """Return (model name, vectors), or None if this provider has no embeddings."""
        return None

    def close(self) -> None:
        """Release anything the provider started."""

    def generate(
        self, system: str, prompt: str, schema: type[T], ctx: JobContext, *,
        temperature: float = 0.7, max_tokens: int = 1500,
    ) -> T:
        """Ask for an answer in the shape of `schema`. Retries once if the shape is wrong."""
        attempt_prompt = prompt
        for attempt in range(2):
            ctx.check()
            text = self._complete(
                system, attempt_prompt, schema.model_json_schema(), temperature, max_tokens, ctx)
            try:
                return schema.model_validate(extract_json(text))
            except (ValueError, ValidationError) as exc:
                log.warning("Reply %d did not match %s: %s", attempt + 1, schema.__name__, exc)
                attempt_prompt = (
                    f"{prompt}\n\nReply with one complete JSON object with exactly these keys: "
                    f"{', '.join(schema.model_fields)}. Keep every text short.")
        raise ProviderError(
            "The AI model's answer wasn't usable, even after a second try. "
            "Try again, or choose a different model in Settings.")


def extract_json(text: str) -> object:
    """Parse JSON, tolerating thinking blocks, code fences and chatter around it."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object in the reply") from None
        return json.loads(text[start : end + 1])
