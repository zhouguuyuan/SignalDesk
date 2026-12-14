"""Public-source adapters for RSS, sitemaps, official APIs, and change detection."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

import feedparser

from backend.contracts import ArticleInput, CollectionResult, NotConfigured

from .http import HttpFetchError, PublicHttpClient


def _date(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            try:
                parsed = parsedate_to_datetime(value)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                return None
    return None


def _entry_url(entry: Any, base_url: str) -> str:
    link = entry.get("link") or entry.get("url") or entry.get("html_url") or ""
    return urljoin(base_url, str(link))


def _with_query(url: str, query: str | None, *, key: str = "query") -> str:
    if not query:
        return url
    parts = urlsplit(url)
    values = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
              if name not in {"q", "query"}]
    values.insert(0, (key, query))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(values), parts.fragment))


def _article(url: str, title: Any, content: Any = "", **kwargs: Any) -> ArticleInput | None:
    title_text = re.sub(r"\s+", " ", str(title or "")).strip()
    content_text = str(content or "").strip()
    if not url or not title_text:
        return None
    return ArticleInput(url=url, title=title_text[:2000], content=content_text[:500_000], **kwargs)


def parse_feed(body: bytes, base_url: str, *, limit: int = 50) -> list[ArticleInput]:
    parsed = feedparser.parse(body)
    articles: list[ArticleInput] = []
    for entry in parsed.entries[:limit]:
        content = entry.get("summary", "")
        if entry.get("content"):
            content = entry.content[0].get("value", content)
        item = _article(
            _entry_url(entry, base_url),
            entry.get("title"),
            content,
            author=entry.get("author"),
            published_at=_date(entry.get("published") or entry.get("updated")),
            language=entry.get("language", "unknown") or "unknown",
            external_id=entry.get("id"),
        )
        if item:
            articles.append(item)
    return articles


def parse_sitemap(body: bytes, base_url: str, *, limit: int = 100) -> list[ArticleInput]:
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise HttpFetchError("Cannot parse sitemap XML") from exc
    articles: list[ArticleInput] = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] != "url":
            continue
        fields = {child.tag.rsplit("}", 1)[-1]: (child.text or "").strip() for child in node}
        loc = urljoin(base_url, fields.get("loc", ""))
        item = _article(loc, fields.get("title") or loc, "", published_at=_date(fields.get("lastmod")))
        if item:
            articles.append(item)
        if len(articles) >= limit:
            break
    return articles


async def collect_rss(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    internal_host = options.get("internal_rsshub_host")
    allowed_hosts = [internal_host] if internal_host else None
    allow_private = bool(internal_host)
    feed_url = _with_query(str(url), str(options["query"]), key="q") if options.get("query") else url
    response = await client.get(
        feed_url,
        allow_http=bool(options.get("allow_http", False)),
        allowed_hosts=allowed_hosts,
        allow_private_host=allow_private,
    )
    articles = parse_feed(response.content, response.url, limit=int(options.get("limit", 50)))
    return CollectionResult(articles=articles, cursor={"etag": response.headers.get("etag"), "last_modified": response.headers.get("last-modified")})


async def collect_sitemap(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    response = await client.get(url, allow_http=bool(options.get("allow_http", False)))
    return CollectionResult(articles=parse_sitemap(response.content, response.url, limit=int(options.get("limit", 100))), cursor={})


async def collect_page(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    response = await client.get(url, allow_http=bool(options.get("allow_http", False)))
    text = response.text
    title_match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.I | re.S)
    title = re.sub(r"\s+", " ", title_match.group(1) if title_match else response.url).strip()
    content = re.sub(r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S)
    content = re.sub(r"<[^>]+>", " ", content)
    content = re.sub(r"\s+", " ", content).strip()
    item = _article(response.url, title, content)
    return CollectionResult(articles=[item] if item else [], cursor={})


async def _json(client: PublicHttpClient, url: str, options: dict, *, headers: dict[str, str] | None = None) -> Any:
    response = await client.get(url, headers=headers, allow_http=bool(options.get("allow_http", False)))
    try:
        return json.loads(response.text)
    except json.JSONDecodeError as exc:
        raise HttpFetchError("Cannot parse JSON returned by the official API") from exc


async def collect_hackernews(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    endpoint = url or "https://hacker-news.firebaseio.com/v0/newstories.json"
    ids = await _json(client, endpoint, options)
    if not isinstance(ids, list):
        raise HttpFetchError("Invalid Hacker News stories response format")
    start = int(cursor.get("offset", 0))
    limit = min(int(options.get("limit", 20)), 50)
    articles: list[ArticleInput] = []
    for item_id in ids[start:start + limit]:
        item = await _json(client, f"https://hacker-news.firebaseio.com/v0/item/{int(item_id)}.json", options)
        if isinstance(item, dict) and item.get("type") == "story":
            article = _article(item.get("url") or f"https://news.ycombinator.com/item?id={item_id}", item.get("title"), item.get("text", ""), author=item.get("by"), external_id=str(item_id), metrics={"points": float(item.get("score", 0)), "comments": float(item.get("descendants", 0))}, published_at=datetime.fromtimestamp(int(item.get("time", 0)), tz=timezone.utc) if item.get("time") else None)
            if article:
                articles.append(article)
    return CollectionResult(articles=articles, cursor={"offset": start + limit, "total": len(ids)})


async def collect_github(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    token = options.get("token")
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    endpoint = url or "https://api.github.com/repos/github/roadmap/releases"
    payload = await _json(client, endpoint, options, headers=headers)
    if not isinstance(payload, list):
        raise HttpFetchError("Invalid GitHub API response format")
    articles = []
    for item in payload[: min(int(options.get("limit", 30)), 100)]:
        if not isinstance(item, dict):
            continue
        article = _article(item.get("html_url", ""), item.get("name") or item.get("tag_name"), item.get("body", ""), author=(item.get("author") or {}).get("login"), external_id=str(item.get("id", "")), published_at=_date(item.get("published_at") or item.get("created_at")))
        if article:
            articles.append(article)
    return CollectionResult(articles=articles, cursor={"page": int(cursor.get("page", 1)) + 1})


async def collect_huggingface(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    endpoint = url or "https://huggingface.co/api/daily_papers"
    payload = await _json(client, endpoint, options)
    if not isinstance(payload, list):
        raise HttpFetchError("Invalid Hugging Face API response format")
    articles = []
    for item in payload[: min(int(options.get("limit", 30)), 100)]:
        paper = item.get("paper", item) if isinstance(item, dict) else {}
        if not isinstance(paper, dict):
            continue
        paper_id = str(paper.get("id", ""))
        article = _article(f"https://huggingface.co/papers/{paper_id}", paper.get("title"), paper.get("summary", ""), external_id=paper_id, published_at=_date(item.get("publishedAt") if isinstance(item, dict) else None), metrics={"upvotes": float(item.get("likes", 0))} if isinstance(item, dict) else {})
        if article:
            articles.append(article)
    return CollectionResult(articles=articles, cursor={})


async def collect_newsnow(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    payload = await _json(client, url, options)
    rows = payload.get("items", payload.get("data", [])) if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        raise HttpFetchError("Invalid NewsNow response format")
    articles = []
    for row in rows[: int(options.get("limit", 50))]:
        if not isinstance(row, dict):
            continue
        article = _article(row.get("url") or row.get("href", ""), row.get("title") or row.get("name"), row.get("description", ""), external_id=str(row.get("id", "")) or None)
        if article:
            articles.append(article)
    return CollectionResult(articles=articles, cursor={"fetched_at": datetime.now(timezone.utc).isoformat()})


async def collect_reddit(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    token = options.get("token")
    if not token:
        raise NotConfigured("The official Reddit API requires SIGNALDESK_REDDIT_ACCESS_TOKEN")
    payload = await _json(client, url or "https://oauth.reddit.com/r/artificial/new?raw_json=1", options, headers={"Authorization": f"Bearer {token}", "User-Agent": "PublicSourceCollector/1.0"})
    children = ((payload.get("data") or {}).get("children") or []) if isinstance(payload, dict) else []
    articles = []
    for child in children[: int(options.get("limit", 50))]:
        data = child.get("data", {}) if isinstance(child, dict) else {}
        article = _article("https://www.reddit.com" + str(data.get("permalink", "")), data.get("title"), data.get("selftext", ""), author=data.get("author"), external_id=str(data.get("id", "")), metrics={"score": float(data.get("score", 0)), "comments": float(data.get("num_comments", 0))})
        if article:
            articles.append(article)
    return CollectionResult(articles=articles, cursor={"after": (payload.get("data") or {}).get("after") if isinstance(payload, dict) else None})


async def collect_x(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    token = options.get("token")
    if not token:
        raise NotConfigured("The official X API requires SIGNALDESK_X_BEARER_TOKEN")
    params = "tweet.fields=created_at,public_metrics,author_id&max_results=" + str(min(int(options.get("limit", 20)), 100))
    query = options.get("query")
    if query:
        endpoint = _with_query(url or "https://api.x.com/2/tweets/search/recent", str(query))
    elif url:
        endpoint = url
    else:
        endpoint = _with_query("https://api.x.com/2/tweets/search/recent", "AI")
    if "tweet.fields=" not in endpoint:
        endpoint += ("&" if "?" in endpoint else "?") + params
    payload = await _json(client, endpoint, options, headers={"Authorization": f"Bearer {token}"})
    rows = payload.get("data", []) if isinstance(payload, dict) else []
    articles = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        metrics = row.get("public_metrics", {})
        article = _article(f"https://x.com/i/web/status/{row.get('id', '')}", row.get("text"), row.get("text"), external_id=str(row.get("id", "")), published_at=_date(row.get("created_at")), metrics={k: float(v) for k, v in metrics.items() if isinstance(v, (int, float))})
        if article:
            articles.append(article)
    return CollectionResult(articles=articles, cursor={"next_token": payload.get("meta", {}).get("next_token") if isinstance(payload, dict) else None})


async def collect_changedetection(client: PublicHttpClient, url: str, options: dict, cursor: dict) -> CollectionResult:
    token = options.get("token")
    if not token:
        raise NotConfigured("The changedetection API requires a configured source token")
    payload = await _json(client, url, options, headers={"x-api-key": token})
    rows = payload if isinstance(payload, list) else payload.get("items", payload.get("data", [])) if isinstance(payload, dict) else []
    articles = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        article = _article(row.get("url") or row.get("watch_url", ""), row.get("title") or "Page changed", row.get("body") or row.get("diff") or "", external_id=str(row.get("id", "")), published_at=_date(row.get("date")))
        if article:
            articles.append(article)
    return CollectionResult(articles=articles, cursor={"last_checked": datetime.now(timezone.utc).isoformat()})
