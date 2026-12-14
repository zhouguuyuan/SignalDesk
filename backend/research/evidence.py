"""Validate evidence citations without treating model claims as facts."""

from __future__ import annotations

from typing import Iterable

from backend.contracts import EvidenceSource, Fact


def source_from_article(article: dict, *, excerpt_limit: int = 6000) -> EvidenceSource:
    article_id = str(article.get("id") or "")
    url = str(article.get("url") or "")
    title = str(article.get("title") or "")
    if not article_id or not url:
        raise ValueError("Articles must include id and url")
    content = str(article.get("content") or "").strip()
    excerpt = (content or title)[:excerpt_limit]
    timestamp = article.get("retrieved_at") or article.get("discovered_at")
    fields = {"retrieved_at": timestamp} if timestamp else {}
    return EvidenceSource(
        id=article_id,
        url=url,
        title=title,
        excerpt=excerpt,
        kind="official" if article.get("source_official") else "web",
        **fields,
    )


def grounded_fact(raw: dict, sources: Iterable[EvidenceSource]) -> Fact | None:
    source_map = {source.id: source for source in sources}
    source_ids = [str(item) for item in (raw.get("source_ids") or []) if str(item) in source_map]
    quotes_raw = raw.get("quotes") or {}
    quotes = {sid: str(quotes_raw.get(sid) or "") for sid in source_ids}
    status = str(raw.get("status") or "claim")
    if status not in {"confirmed", "claim", "conflict", "unknown"}:
        status = "unknown"
    if status == "confirmed" and (
        not source_ids
        or any(not quotes[sid] or quotes[sid] not in source_map[sid].excerpt for sid in source_ids)
    ):
        status = "unknown"
    if not str(raw.get("text") or "").strip():
        return None
    return Fact(
        id=str(raw.get("id") or f"fact-{len(source_ids)}"),
        text=str(raw["text"]).strip(),
        source_ids=source_ids,
        quotes=quotes,
        status=status,
    )
