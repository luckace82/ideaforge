import json

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from ideaforge.core.config import Settings
from ideaforge.core.jobs import Cancelled, JobContext
from ideaforge.core.secrets import MemorySecretStore
from ideaforge.providers.base import ProviderError, ProviderUnavailable
from ideaforge.providers.claude import ClaudeProvider


class Answer(BaseModel):
    word: str


def model(name, structured=True, effort=True):
    off, on = {"supported": False}, {"supported": True}
    return {"type": "model", "id": name, "display_name": name, "created_at": "2026-01-01T00:00:00Z",
            "capabilities": {"structured_outputs": on if structured else off, "effort": on if effort else off}}


def stream_text(text, stop="end_turn"):
    events = [
        {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "x", "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"}]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})


def error(code, text="nope"):
    return httpx2.Response(code, json={"type": "error", "error": {"type": "e", "message": text}})


def claude(replies=(), log=None, chosen="claude-opus-5-6", models=None):
    replies = list(replies)

    def handler(request):
        if request.url.path == "/v1/models":
            if isinstance(models, httpx2.Response):
                return models
            return httpx2.Response(200, json={"data": models or [
                model("claude-opus-5-6"), model("claude-old", effort=False), model("claude-ancient", structured=False)],
                "has_more": False, "first_id": None, "last_id": None})
        if log is not None:
            log.append(json.loads(request.content) | {"beta": request.headers.get("anthropic-beta")})
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    client = anthropic.Anthropic(api_key="k", max_retries=0, http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(handler)))
    return ClaudeProvider(Settings(ai_provider="claude", claude_model=chosen), MemorySecretStore(), client)


def test_answer_and_request(ctx):
    log = []
    provider = claude([stream_text('{"word": "hi"}')], log)
    assert provider.generate("sys", "p", Answer, ctx, temperature=0.9).word == "hi"
    sent = log[0]
    assert sent["model"] == "claude-opus-5-6" and sent["system"] == "sys" and sent["stream"]
    assert sent["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert sent["output_config"]["effort"] == "medium"
    assert "temperature" not in sent  # current models answer 400 to it
    assert sent["fallbacks"] == "default" and "server-side-fallback" in sent["beta"]


def test_older_models_get_a_plain_request(ctx):
    log = []
    claude([stream_text('{"word": "hi"}')], log, chosen="claude-old").generate("s", "p", Answer, ctx)
    assert "effort" not in log[0]["output_config"] and "fallbacks" not in log[0]


def test_status_lists_only_usable_models():
    status = claude().status()
    assert status.ready and status.models == ["claude-opus-5-6", "claude-old"]
    missing = claude(chosen="claude-nope").status()
    assert not missing.ready and "claude-nope" in missing.message
    assert "rejected the API key" in claude(models=error(401)).status().message


@pytest.mark.parametrize("reply, kind, text", [
    (error(401), ProviderUnavailable, "API key"), (error(403), ProviderUnavailable, "permissions"),
    (error(404), ProviderUnavailable, "another"), (error(429), ProviderUnavailable, "Wait"),
    (error(529), ProviderUnavailable, "temporary"), (error(400, "bad schema"), ProviderError, "bad schema"),
    (error(400, "Your credit balance is too low"), ProviderUnavailable, "Billing"),
    (httpx2.ConnectError("x"), ProviderUnavailable, "internet"), (httpx2.ReadTimeout("x"), ProviderUnavailable, "too long"),
    (stream_text("", "refusal"), ProviderError, "declined"), (stream_text('{"wo', "max_tokens"), ProviderError, "cut off"),
])
def test_problems_are_explained(ctx, reply, kind, text):
    with pytest.raises(ProviderError, match=text) as caught:
        claude([reply]).generate("s", "p", Answer, ctx)
    assert type(caught.value) is kind


def test_failed_schema_is_asked_again(ctx):
    provider = claude([stream_text("{", "schema_enforcement_failed"), stream_text('{"word": "ok"}')])
    assert provider.generate("s", "p", Answer, ctx).word == "ok"


def test_missing_key_and_cancel(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert "Add your Claude API key" in ClaudeProvider(Settings(), MemorySecretStore()).status().message
    ctx = JobContext()
    ctx.cancel()
    with pytest.raises(Cancelled):
        claude([stream_text('{"word": "x"}')])._complete("s", "p", Answer.model_json_schema(), 0, 100, ctx)


# ---- Claude Code ----

@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    """A stand-in `claude` program that records how it was called."""
    from ideaforge.providers import claude_code

    program = tmp_path / "claude"

    def install(reply, login=True, before=""):
        program.write_text(f"""#!/usr/bin/env python3
import json, os, sys, time
if sys.argv[1] == "auth":
    print(json.dumps({{"loggedIn": {login}}})); sys.exit()
{before}
json.dump({{"args": sys.argv[1:], "prompt": sys.stdin.read(), "env": dict(os.environ), "files": os.listdir(".")}},
          open({str(tmp_path / "call.json")!r}, "w"))
print({reply!r})
""")
        program.chmod(0o755)
        monkeypatch.setattr(claude_code, "find_claude", lambda: str(program))
        return lambda: json.loads((tmp_path / "call.json").read_text())
    return install


def code(**settings):
    from ideaforge.providers.claude_code import ClaudeCodeProvider
    return ClaudeCodeProvider(Settings(ai_provider="claude_code", **settings))


def test_claude_code_answer_is_isolated(ctx, fake_claude, monkeypatch):
    call = fake_claude(json.dumps({"is_error": False, "result": "x", "structured_output": {"word": "hi"}}))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would-be-billed")
    monkeypatch.setenv("CLAUDECODE", "1")
    provider = code(claude_code_dir="/accounts/two", claude_code_model="sonnet")
    assert provider.status().ready
    assert provider.generate("sys", "the prompt", Answer, ctx).word == "hi"
    seen = call()
    assert seen["prompt"] == "the prompt" and seen["files"] == []
    assert "ANTHROPIC_API_KEY" not in seen["env"] and "CLAUDECODE" not in seen["env"]
    assert seen["env"]["CLAUDE_CONFIG_DIR"] == "/accounts/two"
    args = seen["args"]
    assert args[args.index("--tools") + 1] == "" and args[args.index("--model") + 1] == "sonnet"
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(args)


def test_claude_code_problems(ctx, fake_claude, monkeypatch):
    fake_claude(json.dumps({"is_error": True, "result": "You've hit your limit"}), login=False)
    assert "/login" in code().status().message
    with pytest.raises(ProviderUnavailable, match="hit your limit"):
        code().generate("s", "p", Answer, ctx)
    fake_claude("not json")
    with pytest.raises(ProviderError, match="claude update"):
        code().generate("s", "p", Answer, ctx)
    fake_claude("")
    with pytest.raises(ProviderUnavailable, match="stopped"):
        code().generate("s", "p", Answer, ctx)
    monkeypatch.setattr("ideaforge.providers.claude_code.find_claude", lambda: None)
    assert "isn't installed" in code().status().message


def test_claude_code_can_be_stopped(fake_claude):
    import threading
    import time
    fake_claude("{}", before="time.sleep(30)")
    ctx = JobContext()
    threading.Timer(0.5, ctx.cancel).start()
    start = time.monotonic()
    with pytest.raises(Cancelled):
        code().generate("s", "p", Answer, ctx)
    assert time.monotonic() - start < 5
