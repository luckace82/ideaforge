"""Helpers for finding and starting other programs."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def _usual_places() -> list[Path]:
    places = [Path.home() / ".local/bin", Path.home() / ".claude/local"]
    if sys.platform == "darwin":
        places += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/Applications/Ollama.app/Contents/Resources")]
    return places


def find_program(name: str) -> str | None:
    """Apps started from a menu, or from Finder on a Mac, get a short PATH. Look in the usual places too."""
    return shutil.which(name) or next(
        (str(place / name) for place in _usual_places() if os.access(place / name, os.X_OK)), None)


def child_environment() -> dict[str, str]:
    """Our environment without the packaged app's library path, which would break other programs."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False) and sys.platform.startswith("linux"):
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG", "")
    return env
