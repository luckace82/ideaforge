"""Claude through your own Claude Code installation and plan, without an API key.

For personal use. Anthropic doesn't allow apps to route other people's requests
through their Claude plan, so use the Claude API provider in anything you share.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from ..core.config import Settings
from ..core.jobs import JobContext
from .base import AIProvider, ProviderError, ProviderStatus, ProviderUnavailable
from .process import child_environment

log = logging.getLogger(__name__)
MODELS = ["opus", "sonnet", "haiku", "fable"]
PLACES = (".local/bin/claude", ".claude/local/claude")


def find_claude() -> str | None:
    """Apps started from the menu often miss ~/.local/bin in PATH, so look there too."""
    found = shutil.which("claude")
    if found:
        return found
    return next((str(p) for p in (Path.home() / place for place in PLACES) if p.is_file()), None)


def accounts() -> list[str]:
    """Claude Code folders in the home folder that have a sign-in."""
    return sorted(str(p) for p in Path.home().glob(".claude*")
                  if p.is_dir() and (p / ".credentials.json").is_file())


class ClaudeCodeProvider(AIProvider):
    name = "Claude Code"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _environment(self) -> dict[str, str]:
        # Drop API keys and anything from a surrounding Claude Code session: an API
        # key would silently be billed instead of the plan.
        env = {k: v for k, v in child_environment().items()
               if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
        if self._settings.claude_code_dir:
            env["CLAUDE_CONFIG_DIR"] = self._settings.claude_code_dir
        return env

    def status(self) -> ProviderStatus:
        program = find_claude()
        if not program:
            return ProviderStatus(False, "Claude Code isn't installed on this computer.")
        try:
            done = subprocess.run([program, "auth", "status"], env=self._environment(), capture_output=True,
                                  text=True, timeout=20, stdin=subprocess.DEVNULL)
            signed_in = bool(json.loads(done.stdout).get("loggedIn"))
        except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
            return ProviderStatus(False, "Claude Code didn't answer. Run `claude` in a terminal to check it.")
        if not signed_in:
            return ProviderStatus(False, "Claude Code isn't signed in. Run `claude` in a terminal and use /login.")
        model = self._settings.claude_code_model or "its default model"
        return ProviderStatus(True, f"Signed in. Using {model}", MODELS)

    def _complete(self, system, prompt, schema, temperature, max_tokens, ctx: JobContext) -> str:
        program = find_claude()
        if not program:
            raise ProviderUnavailable("Claude Code isn't installed on this computer.")
        command = [
            program, "-p", "--output-format", "json", "--json-schema", json.dumps(schema),
            "--system-prompt", system,
            # Text in, text out: no tools, and none of your own instructions, hooks or servers.
            "--tools", "", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"]
        if self._settings.claude_code_model:
            command += ["--model", self._settings.claude_code_model]
        # An empty folder, so no project files are picked up.
        with tempfile.TemporaryDirectory(prefix="ideaforge-") as folder:
            output = self._run(command, prompt, folder, ctx)
        try:
            reply = json.loads(output)
            failed = reply["is_error"]
        except (ValueError, KeyError, TypeError):
            raise ProviderError("Claude Code's answer couldn't be read. Update it with `claude update`.") from None
        if failed:
            detail = str(reply.get("result") or "unknown problem")[:300]
            raise ProviderUnavailable(f"Claude Code reported: {detail}")
        usage = reply.get("usage") or {}
        log.info("Claude Code usage: %s in, %s out, worth $%s at API prices",
                 sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")),
                 usage.get("output_tokens"), reply.get("total_cost_usd"))
        answer = reply.get("structured_output")
        return json.dumps(answer) if answer is not None else str(reply.get("result") or "")

    def _run(self, command: list[str], prompt: str, folder: str, ctx: JobContext) -> str:
        try:
            process = subprocess.Popen(
                command, env=self._environment(), cwd=folder, text=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as exc:
            raise ProviderUnavailable(f"Claude Code couldn't be started: {exc.strerror}") from exc
        deadline = time.monotonic() + self._settings.request_timeout
        waiting: str | None = prompt
        try:
            while True:
                try:
                    output, errors = process.communicate(waiting, timeout=0.3)
                    break
                except subprocess.TimeoutExpired:
                    waiting = None  # already sent
                    ctx.check()
                    if time.monotonic() > deadline:
                        raise ProviderUnavailable(
                            "Claude Code took too long to answer. Try again, or raise the time limit in Settings."
                        ) from None
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        if not output.strip():
            raise ProviderUnavailable(f"Claude Code stopped: {errors.strip()[-300:] or 'no reason given'}")
        return output
