"""API keys live in the desktop keyring, never in the database or a plain file."""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)
SERVICE = "ideaforge"


class SecretStore:
    """Uses the system keyring. Without one, keys are kept in memory until the app closes."""

    def __init__(self) -> None:
        self._memory: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        if name in self._memory:
            return self._memory[name]
        try:
            import keyring

            return keyring.get_password(SERVICE, name)
        except Exception as exc:
            log.warning("Keyring unavailable: %s", type(exc).__name__)
            return None

    def set(self, name: str, value: str) -> bool:
        """Store a key. Returns False if it could only be kept for this session."""
        try:
            import keyring
            from keyring.backends import SecretService

            # Insist on the encrypted backend; some keyring fallbacks write plain text.
            if not isinstance(keyring.get_keyring(), SecretService.Keyring) and not any(
                isinstance(b, SecretService.Keyring)
                for b in getattr(keyring.get_keyring(), "backends", [])
            ):
                raise RuntimeError("no secure keyring backend")
            keyring.set_password(SERVICE, name, value)
            self._memory.pop(name, None)
            return True
        except Exception as exc:
            log.warning("Keyring unavailable, keeping key in memory: %s", type(exc).__name__)
            self._memory[name] = value
            return False

    def delete(self, name: str) -> None:
        self._memory.pop(name, None)
        try:
            import keyring

            keyring.delete_password(SERVICE, name)
        except Exception:  # nothing stored, or no keyring: either way it is gone
            pass


class MemorySecretStore(SecretStore):
    """For tests."""

    def get(self, name: str) -> str | None:
        return self._memory.get(name)

    def set(self, name: str, value: str) -> bool:
        self._memory[name] = value
        return True

    def delete(self, name: str) -> None:
        self._memory.pop(name, None)
