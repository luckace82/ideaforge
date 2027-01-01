"""Helpers for starting other programs."""
from __future__ import annotations

import os
import sys


def child_environment() -> dict[str, str]:
    """Our environment without the packaged app's library path, which would break other programs."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG", "")
    return env
