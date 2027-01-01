"""Free public search services. None of them needs an account.

Each one may fail on its own: `SearchHub.search` returns what it got together
with a plain message for every service that failed.
"""
from __future__ import annotations

import html
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import httpx
from defusedxml import ElementTree

from ..core.config import Settings
from ..core.schemas import SearchPlan, SearchResult

USER_AGENT = "IdeaForge/1.0"
ATOM = "{http://www.w3.org/2005/Atom}"


class SearchError(Exception):
    pass


@dataclass
class SearchOutcome:
    results: list[SearchResult] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def clean(text: str | None, limit: int = 500) -> str:
    """Strip markup and collapse whitespace."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def keywords(query: str, limit: int = 6) -> list[str]:
    return re.findall(r"[\w+#.-]*\w[+#]*", query)[:limit]


def parse_date(text: str | None) -> date | None:
    try:
        return date.fromisoformat((text or "")[:10])
    except ValueError:
        return None


def is_web_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in ("http", "https") and bool(parts.hostname)


class SearchHub:
    def __init__(self, client: httpx.Client | None = None) -> None:
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(20, connect=8), follow_redirects=True,
            headers={"User-Agent": USER_AGENT})

    def close(self) -> None:
        self._client.close()

    def search(self, plan: SearchPlan, settings: Settings) -> SearchOutcome:
        jobs: list[tuple[str, Callable[[str], list[SearchResult]], str]] = []
        if settings.search_web:
            jobs.append(("DuckDuckGo", self.web, plan.product_query))
        if settings.search_github:
            jobs.append(("GitHub", self.github, plan.code_query))
        if settings.search_hackernews:
            jobs.append(("Hacker News", self.hackernews, plan.product_query))
        if settings.search_arxiv:
            jobs.append(("arXiv", self.arxiv, plan.paper_query))
        if settings.search_crossref:
            jobs.append(("Crossref", self.crossref, plan.paper_query))
        outcome = SearchOutcome()
        if not jobs:
            outcome.problems.append("Every search service is switched off in Settings.")
            return outcome
        with ThreadPoolExecutor(len(jobs)) as pool:
            futures = [(name, pool.submit(run, query)) for name, run, query in jobs]
        seen: set[str] = set()
        for name, future in futures:
            try:
                for result in future.result():
                    key = result.url.rstrip("/").lower()
                    if key not in seen and is_web_url(result.url) and result.title:
                        seen.add(key)
                        outcome.results.append(result)
            except SearchError as exc:
                outcome.problems.append(f"{name}: {exc}")
            except (httpx.HTTPError, ElementTree.ParseError, ValueError, KeyError, TypeError):
                outcome.problems.append(f"{name}: no answer")
        return outcome

    # ---- services ----

    def _get(self, url: str, params: dict[str, str | int]) -> httpx.Response:
        reply = self._client.get(url, params=params)
        if reply.status_code in (403, 429):
            raise SearchError("too many requests, try again in a minute")
        if reply.status_code >= 400:
            raise SearchError(f"returned error {reply.status_code}")
        return reply

    @staticmethod
    def _relaxing(query: str, run: Callable[[list[str]], list[SearchResult]]) -> list[SearchResult]:
        """These services need every word to match, so retry with fewer words if none do."""
        words = keywords(query)
        results = run(words) if words else []
        if not results and len(words) > 3:
            results = run(words[:3])
        if not results and len(words) > 2:
            results = run(words[:2])
        return results

    def web(self, query: str) -> list[SearchResult]:
        reply = self._client.post("https://html.duckduckgo.com/html/", data={"q": query})
        if reply.status_code != 200 or "anomaly-modal" in reply.text:
            raise SearchError("is refusing automated searches right now")
        parser = _DuckDuckGoParser()
        parser.feed(reply.text)
        return [
            SearchResult(provider="DuckDuckGo", kind="product", title=clean(title, 200), url=url,
                         snippet=clean(snippet))
            for title, url, snippet in parser.results[:8]]

    def github(self, query: str) -> list[SearchResult]:
        def run(words: list[str]) -> list[SearchResult]:
            data = self._get("https://api.github.com/search/repositories",
                             {"q": " ".join(words), "per_page": 6}).json()
            return [
                SearchResult(
                    provider="GitHub", kind="repository", title=r["full_name"], url=r["html_url"],
                    snippet=clean(r.get("description")), published=parse_date(r.get("created_at")),
                    metric=f"{r.get('stargazers_count', 0):,} stars, last push {(r.get('pushed_at') or '?')[:10]}")
                for r in data["items"]]
        return self._relaxing(query, run)

    def hackernews(self, query: str, newest: bool = False) -> list[SearchResult]:
        def run(words: list[str]) -> list[SearchResult]:
            params: dict[str, str | int] = {"query": " ".join(words), "tags": "story", "hitsPerPage": 5}
            if newest:  # from the last year, and noticed by a few people
                since = int(time.time()) - 365 * 86400
                params["numericFilters"] = f"created_at_i>{since},points>4"
            data = self._get("https://hn.algolia.com/api/v1/search", params).json()
            return [
                SearchResult(
                    provider="Hacker News", kind="discussion", title=clean(h.get("title"), 200),
                    url=f"https://news.ycombinator.com/item?id={h['objectID']}",
                    snippet=clean(h.get("story_text")), published=parse_date(h.get("created_at")),
                    metric=f"{h.get('points') or 0} points, {h.get('num_comments') or 0} comments")
                for h in data["hits"]]
        return self._relaxing(query, run)

    def arxiv(self, query: str, newest: bool = False) -> list[SearchResult]:
        def run(words: list[str]) -> list[SearchResult]:
            params: dict[str, str | int] = {
                "search_query": " AND ".join(f'all:"{w}"' for w in words), "max_results": 5}
            if newest:
                params |= {"sortBy": "submittedDate", "sortOrder": "descending", "max_results": 8}
            root = ElementTree.fromstring(
                self._get("https://export.arxiv.org/api/query", params).content)
            return [
                SearchResult(
                    provider="arXiv", kind="paper", title=clean(e.findtext(f"{ATOM}title"), 200),
                    url=(e.findtext(f"{ATOM}id") or "").replace("http://", "https://"),
                    snippet=clean(e.findtext(f"{ATOM}summary"), 700),
                    published=parse_date(e.findtext(f"{ATOM}published")))
                for e in root.findall(f"{ATOM}entry")]
        return self._relaxing(query, run)

    def crossref(self, query: str) -> list[SearchResult]:
        items = self._get("https://api.crossref.org/works", {
            "query": query, "rows": 5, "filter": "type:journal-article",
            "select": "title,URL,issued,container-title,abstract"}).json()["message"]["items"]
        results = []
        for item in items:
            parts = [p for p in (item.get("issued", {}).get("date-parts") or [[]])[0] if p]
            results.append(SearchResult(
                provider="Crossref", kind="paper", title=clean((item.get("title") or [""])[0], 200),
                url=item["URL"], snippet=clean(item.get("abstract")),
                published=date(*(parts + [1, 1])[:3]) if parts else None,
                metric=clean((item.get("container-title") or [""])[0], 70)))
        return results

    def signals(self, topic: str, settings: Settings) -> list[SearchResult]:
        """Recent papers and discussions to inspire new ideas. Empty when offline."""
        runs: list[Callable[[], list[SearchResult]]] = []
        if settings.search_arxiv:
            runs.append(lambda: self.arxiv(topic, newest=True))
        if settings.search_hackernews:
            runs.append(lambda: self.hackernews(topic, newest=True))
        results: list[SearchResult] = []
        for run in runs:
            try:
                results += [r for r in run() if r.title and is_web_url(r.url)]
            except (SearchError, httpx.HTTPError, ElementTree.ParseError, ValueError, KeyError, TypeError):
                continue
        return results


class _DuckDuckGoParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[list[str]] = []
        self._field: int | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if "result__a" in classes:
            url = attributes.get("href") or ""
            target = parse_qs(urlsplit(url).query).get("uddg")
            url = target[0] if target else url
            if "duckduckgo.com/y.js" in url:  # an advert
                self._field = None
                return
            self.results.append(["", url, ""])
            self._field = 0
        elif "result__snippet" in classes and self.results and not self.results[-1][2]:
            self._field = 2

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._field = None

    def handle_data(self, data: str) -> None:
        if self._field is not None:
            self.results[-1][self._field] += data
