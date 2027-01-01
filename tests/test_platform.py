import json
import sys
from pathlib import Path

import keyring
import pytest

from ideaforge.core import config
from ideaforge.core.secrets import SecretStore
from ideaforge.providers import claude_code, process


@pytest.mark.parametrize("platform, expected", [
    ("darwin", "Library/Application Support/IdeaForge"), ("linux", ".local/share/ideaforge")])
def test_data_folder(monkeypatch, tmp_path, platform, expected):
    monkeypatch.delenv("IDEAFORGE_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "platform", platform)
    assert config.data_dir() == tmp_path / expected


def test_programs_are_found_outside_path(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", "/nowhere")
    monkeypatch.setattr(process, "_usual_places", lambda: [tmp_path])
    assert process.find_program("claude") is None
    (tmp_path / "claude").write_text("")
    assert process.find_program("claude") is None  # not executable
    (tmp_path / "claude").chmod(0o755)
    assert process.find_program("claude") == str(tmp_path / "claude")


def test_claude_accounts(monkeypatch, tmp_path):
    for folder, file in ((".claude-a", ".credentials.json"), (".claude-b", ".claude.json"), (".claude-c", "other")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / file).write_text(json.dumps({}))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(sys, "platform", "linux")
    assert [Path(p).name for p in claude_code.accounts()] == [".claude-a"]
    monkeypatch.setattr(sys, "platform", "darwin")
    assert [Path(p).name for p in claude_code.accounts()] == [".claude-a", ".claude-b"]


@pytest.mark.parametrize("module, stored", [
    ("keyring.backends.macOS", True), ("keyring.backends.SecretService", True), ("keyrings.alt.file", False)])
def test_keys_go_only_to_encrypted_stores(monkeypatch, module, stored):
    saved = {}
    backend = type("Keyring", (), {"__module__": module})()
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend)
    monkeypatch.setattr(keyring, "set_password", lambda service, name, value: saved.update({name: value}))
    store = SecretStore()
    assert store.set("k", "v") is stored
    assert saved == ({"k": "v"} if stored else {})
    assert store.get("k") == "v" or stored
