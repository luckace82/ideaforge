"""File locations and user settings."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def asset(name: str) -> Path:
    """A file shipped with the app, from source or from a packaged build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return base / "assets" / name


def data_dir() -> Path:
    """Where the database lives. IDEAFORGE_HOME overrides it, mainly for tests."""
    override = os.environ.get("IDEAFORGE_HOME")
    if override:
        path = Path(override).expanduser()
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(base) / "ideaforge"
        if sys.platform == "darwin":
            path = Path.home() / "Library" / "Application Support" / "IdeaForge"
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


class Settings(BaseModel):
    """Everything the user can change, except secrets (see core.secrets)."""

    model_config = ConfigDict(validate_assignment=True, extra="ignore")

    ai_provider: Literal["ollama", "claude", "claude_code", "openrouter"] = "ollama"
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = ""  # empty: first installed chat model
    embed_model: str = ""  # empty: first installed embedding model
    autostart_ollama: bool = True
    openrouter_model: str = ""
    claude_model: str = "claude-opus-5-6"
    claude_code_dir: str = ""  # which Claude Code sign-in; empty: ~/.claude
    claude_code_model: str = ""  # empty: whatever Claude Code uses
    context_tokens: int = Field(8192, ge=2048, le=131072)
    request_timeout: int = Field(300, ge=10, le=3600)

    ideas_per_run: int = Field(4, ge=1, le=12)
    open_links_inside: bool = True
    auto_evaluate: bool = True
    use_signals: bool = True
    similarity_threshold: float = Field(0.84, ge=0.5, le=0.99)

    search_web: bool = True
    search_github: bool = True
    search_hackernews: bool = True
    search_arxiv: bool = True
    search_crossref: bool = True

    @field_validator("ollama_url")
    @classmethod
    def _clean_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise ValueError("The Ollama address must start with http:// or https://")
        return value
