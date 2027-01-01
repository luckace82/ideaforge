import json

import httpx
import pytest
from pydantic import BaseModel

from ideaforge.core.config import Settings
from ideaforge.core.jobs import Cancelled, JobContext
from ideaforge.core.schemas import SearchPlan
from ideaforge.core.secrets import MemorySecretStore
from ideaforge.providers.base import ProviderError, ProviderUnavailable, extract_json
from ideaforge.providers.ollama import OllamaProvider
from ideaforge.providers.openrouter import KEY_NAME, OpenRouterProvider
from ideaforge.providers.search import SearchHub, clean


class Answer(BaseModel):
    word: str


TAGS = {"models": [{"name": "nomic-embed-text:latest"}, {"name": "llama3.1:8b", "capabilities": ["completion"]}]}


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def ollama(replies, settings=None, log=None):
    replies = list(replies)

    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json=TAGS)
        if log is not None:
            log.append(json.loads(request.content))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        lines = [json.dumps({"message": {"content": part}}) for part in (reply[:5], reply[5:])]
        return httpx.Response(200, text="\n".join([*lines, json.dumps({"done": True})]))
    return OllamaProvider(settings or Settings(), client(handler))


def test_extract_json_tolerates_chatter():
    assert extract_json('<think>{"no": 1}</think>\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        extract_json("sorry, no")


def test_ollama_structured_answer(ctx):
    log = []
    provider = ollama(['{"word": "hi"}'], log=log)
    assert provider.generate("s", "p", Answer, ctx).word == "hi"
    assert log[0]["model"] == "llama3.1:8b" and log[0]["format"]["required"] == ["word"]
    assert "think" not in log[0]
    assert provider.status().ready


def test_schemas_use_only_standard_keywords():
    from ideaforge.core import schemas
    allowed = {"type", "title", "properties", "required", "items", "enum", "$ref", "$defs", "minimum", "maximum", "default"}

    def check(node):
        assert set(node) <= allowed, set(node) - allowed
        for child in [*node.get("properties", {}).values(), *node.get("$defs", {}).values(), *([node["items"]] if "items" in node else [])]:
            check(child)
    for model in (schemas.IdeaBatch, schemas.EvaluationDraft, schemas.SearchPlan, schemas.ResearchDraft):
        check(model.model_json_schema())
    score = schemas.EvaluationDraft.model_json_schema()["properties"]["impact_score"]
    assert (score["minimum"], score["maximum"]) == (1, 5)


def test_bad_answer_is_retried_once(ctx):
    assert ollama(["nonsense", '{"word": "ok"}']).generate("s", "p", Answer, ctx).word == "ok"
    with pytest.raises(ProviderError, match="wasn't usable"):
        ollama(["nonsense", '{"wrong": 1}']).generate("s", "p", Answer, ctx)


@pytest.mark.parametrize("failure, kind, text", [
    (httpx.ReadTimeout("x"), ProviderUnavailable, "too long"),
    (httpx.ConnectError("x"), ProviderUnavailable, "lost"),
    (httpx.Response(500, json={"error": "out of memory"}), ProviderError, "out of memory"),
    (httpx.Response(200, text='{"error": "model crashed"}'), ProviderError, "model crashed"),
])
def test_ollama_failures_are_explained(ctx, failure, kind, text):
    with pytest.raises(kind, match=text):
        ollama([failure]).generate("s", "p", Answer, ctx)


def test_ollama_status_messages(monkeypatch):
    missing = ollama([], Settings(ollama_model="nope:1b")).status()
    assert not missing.ready and "nope:1b" in missing.message and missing.models == ["llama3.1:8b"]

    def refuse(request):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/ollama")
    assert OllamaProvider(Settings(), client(refuse)).status().can_start
    assert not OllamaProvider(Settings(ollama_url="http://10.0.0.9:11434"), client(refuse)).status().can_start
    monkeypatch.setattr("shutil.which", lambda name: None)
    assert "ollama.com" in OllamaProvider(Settings(), client(refuse)).status().message


def test_autostart_can_be_switched_off(monkeypatch, ctx):
    def refuse(request):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/ollama")
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: pytest.fail("must not start"))
    with pytest.raises(ProviderUnavailable, match="not running"):
        OllamaProvider(Settings(autostart_ollama=False), client(refuse)).ensure_ready(ctx)


def test_cancel_during_answer():
    ctx = JobContext()
    provider = ollama(['{"word": "hi"}'])
    ctx.cancel()
    with pytest.raises(Cancelled):
        provider.generate("s", "p", Answer, ctx)


def openrouter(reply, key="k", model="a/b", log=None):
    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "a/b", "supported_parameters": ["structured_outputs"]}]})
        if log is not None:
            log.append(request)
        return reply
    secrets = MemorySecretStore()
    if key:
        secrets.set(KEY_NAME, key)
    return OpenRouterProvider(Settings(ai_provider="openrouter", openrouter_model=model), secrets, client(handler))


def test_openrouter_answer(ctx):
    log = []
    stream = ': OPENROUTER PROCESSING\n\ndata: {"choices":[{"delta":{"content":"{\\"word\\":"}}]}\n\ndata: {"choices":[{"delta":{"content":"\\"yo\\"}"}}]}\n\ndata: [DONE]\n'
    provider = openrouter(httpx.Response(200, text=stream), log=log)
    assert provider.status().ready
    assert provider.generate("s", "p", Answer, ctx).word == "yo"
    assert log[0].headers["authorization"] == "Bearer k"
    assert json.loads(log[0].content)["response_format"]["type"] == "json_schema"


@pytest.mark.parametrize("code, text", [(401, "API key"), (402, "credit"), (429, "Wait"), (500, "HTTP 500")])
def test_openrouter_errors(ctx, code, text):
    with pytest.raises(ProviderError, match=text):
        openrouter(httpx.Response(code)).generate("s", "p", Answer, ctx)


def test_openrouter_setup_messages():
    assert "API key" in openrouter(None, key="").status().message
    assert "Choose" in openrouter(None, model="").status().message
    assert "x/y" in openrouter(None, model="x/y").status().message


# ---- search ----

DDG = '''<div><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a><a class="result__snippet">ad text</a>
<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fpump.example%2Fa%3Fb%3D1&amp;rut=x">Pump <b>Log</b></a>
<a class="result__snippet" href="#">Logs &amp; <b>pumps</b></a></div>'''
ARXIV = '''<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1v1</id>
<title>Pump\n  study</title><summary>About pumps.</summary><published>2025-01-02T00:00:00Z</published></entry></feed>'''


def hub(overrides=None, log=None):
    pages = {
        "html.duckduckgo.com": httpx.Response(200, text=DDG),
        "api.github.com": httpx.Response(200, json={"items": [{"full_name": "a/pump", "html_url": "https://github.com/a/pump",
            "description": None, "created_at": "2020-02-03T00:00:00Z", "pushed_at": "2026-01-01T00:00:00Z", "stargazers_count": 1234}]}),
        "hn.algolia.com": httpx.Response(200, json={"hits": [{"objectID": "5", "title": "Show HN: Pump", "created_at": "2024-05-06T00:00:00Z",
            "points": 3, "num_comments": None, "story_text": "<p>Hi"}]}),
        "export.arxiv.org": httpx.Response(200, text=ARXIV),
        "api.crossref.org": httpx.Response(200, json={"message": {"items": [
            {"title": ["Pumps"], "URL": "https://doi.org/1", "issued": {"date-parts": [[2021, 7]]}, "container-title": ["Water"]},
            {"URL": "https://doi.org/2", "issued": {"date-parts": [[None]]}}]}}),
    } | (overrides or {})

    def handler(request):
        if log is not None:
            log.append(request)
        reply = pages[request.url.host]
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply
    return SearchHub(client(handler))


PLAN = SearchPlan(product_query="pump log", code_query="pump", paper_query="pump")


def test_every_search_service_is_parsed():
    outcome = hub().search(PLAN, Settings())
    found = {r.provider: r for r in outcome.results}
    assert outcome.problems == []
    assert found["DuckDuckGo"].url == "https://pump.example/a?b=1"
    assert (found["DuckDuckGo"].title, found["DuckDuckGo"].snippet) == ("Pump Log", "Logs & pumps")
    assert found["GitHub"].metric == "1,234 stars, last push 2026-01-01"
    assert found["Hacker News"].url.endswith("item?id=5")
    assert (found["arXiv"].title, str(found["arXiv"].published)) == ("Pump study", "2025-01-02")
    assert str(found["Crossref"].published) == "2021-07-01"
    assert len(outcome.results) == 5  # advert and untitled record dropped


def test_one_service_failing_does_not_stop_the_rest():
    outcome = hub({
        "api.github.com": httpx.Response(403), "export.arxiv.org": httpx.Response(200, text="<broken"),
        "hn.algolia.com": httpx.ConnectError("x"), "html.duckduckgo.com": httpx.Response(202, text=""),
    }).search(PLAN, Settings())
    assert [r.provider for r in outcome.results] == ["Crossref"]
    assert len(outcome.problems) == 4 and any("too many requests" in p for p in outcome.problems)


def test_queries_are_relaxed_when_nothing_matches():
    seen = []

    def github(request):
        seen.append(request.url.params["q"])
        return httpx.Response(200, json={"items": []})
    hub({"api.github.com": github}).github("village pump sharing log")
    assert seen == ["village pump sharing log", "village pump sharing", "village pump"]


def test_switched_off_services_are_not_contacted():
    log = []
    off = Settings(search_web=False, search_github=False, search_hackernews=False, search_arxiv=False)
    outcome = hub(log=log).search(PLAN, off)
    assert {r.url.host for r in log} == {"api.crossref.org"} and outcome.results
    off.search_crossref = False
    assert "switched off" in hub().search(PLAN, off).problems[0]


def test_signals_are_empty_when_offline():
    down = httpx.ConnectError("x")
    assert hub({"export.arxiv.org": down, "hn.algolia.com": down}).signals("pump", Settings()) == []


def test_signals_ask_for_recent_discussions():
    log = []
    assert len(hub(log=log).signals("pump", Settings())) == 2
    hn = next(r for r in log if r.url.host == "hn.algolia.com")
    assert "created_at_i>" in hn.url.params["numericFilters"]
    assert next(r for r in log if "arxiv" in r.url.host).url.params["sortBy"] == "submittedDate"


def test_clean():
    assert clean("<b>A</b>&amp;\n B") == "A & B"
    assert len(clean("word " * 300)) <= 500
