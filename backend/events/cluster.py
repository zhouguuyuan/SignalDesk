"""跨来源事件归并；没有模型配置时不会宣称完成语义聚合。"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from backend.contracts import ArticleInput, BudgetExceeded, NotConfigured


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9._-]{1,}|[一-鿿]{2,}", text.lower())
    return {word for word in words if word not in {"the", "and", "with", "from", "官方", "发布"}}


def _versions(text: str) -> set[str]:
    """Extract product-qualified versions, including major-only releases."""
    matches = re.findall(
        r"\b([a-z][a-z0-9_-]{1,24})[- ]v?(\d+(?:\.\d+){0,3}(?:[-+][a-z0-9.-]+)?)\b",
        text.lower(),
    )
    return {f"{prefix}-{version}" for prefix, version in matches}


def _date(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return None


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


def _candidate_score(article: ArticleInput, candidate: dict[str, Any]) -> float:
    left = _tokens(article.title)
    right = _tokens(str(candidate.get("title", "")))
    jaccard = len(left & right) / len(left | right) if left | right else 0.0
    entities = {x.lower() for x in article.entities} & {str(x).lower() for x in candidate.get("entities", [])}
    return min(1.0, jaccard * 0.65 + (0.35 if entities else 0.0))


async def choose_event(
    article: ArticleInput,
    candidates: list[dict],
    *,
    embedding: list[float] | None = None,
    embedding_model: str | None = None,
    allow_semantic: bool = True,
) -> str | None:
    """返回已有事件 ID 或 None；候选由调用方在无锁查询得到。"""
    article_versions = _versions(article.title + " " + article.content[:1000])
    article_time = article.published_at
    ranked: list[tuple[float, dict[str, Any]]] = []
    for candidate in candidates:
        candidate_versions = _versions(str(candidate.get("title", "")))
        if article_versions and candidate_versions and article_versions != candidate_versions:
            continue
        candidate_time = _date(candidate.get("published_at"))
        if article_time and candidate_time and abs((article_time - candidate_time).total_seconds()) > 14 * 86400:
            continue
        score = _candidate_score(article, candidate)
        if score >= 0.35:
            # 跨语种标题可能只有实体相同；它只够进入复核，绝不能直接判同事件。
            ranked.append((score, candidate))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if ranked and ranked[0][0] >= 0.62:
        return str(ranked[0][1]["id"])

    # 只有候选带有同一模型向量时才比较向量，避免跨模型空间误判。
    try:
        from backend.llm.client import embed_text
    except (ImportError, ModuleNotFoundError):
        embed_text = None
    if candidates and allow_semantic:
        vector = embedding or []
        model = embedding_model or ""
        if not vector and embed_text:
            try:
                vector, model = await embed_text(article.title + "\n" + article.content[:4000])
            except (NotConfigured, BudgetExceeded):
                # 语义匹配未知不应阻断免费采集；调用方保留未归并状态。
                vector = []
                model = ""
            except Exception:
                # 真实 API/响应失败不触发付费 fallback，也不阻断采集。
                vector = []
                model = ""
        if vector:
            for candidate in candidates:
                candidate_vector = candidate.get("embedding") or []
                if candidate_vector and candidate.get("model") == model and _cosine(vector, candidate_vector) >= 0.86:
                    return str(candidate["id"])

    # 对边界案例允许已配置的 LLM 判别；未配置时保持未归并，不制造确定性。
    try:
        from backend.llm.client import complete_json
    except (ImportError, ModuleNotFoundError):
        complete_json = None
    if allow_semantic and complete_json and ranked and 0.35 <= ranked[0][0] < 0.62:
        try:
            decision = await complete_json(
                "event_clustering",
                "仅根据给定材料判断是否是同一事件；不得因主题相似而合并不同版本。返回 {same_event:boolean,event_id:string|null}。",
                {"article": article.model_dump(mode="json"), "candidates": [item[1] for item in ranked[:5]]},
                {"type": "object", "properties": {"same_event": {"type": "boolean"}, "event_id": {"type": ["string", "null"]}}, "required": ["same_event", "event_id"]},
            )
            event_id = decision.get("event_id") if decision.get("same_event") else None
            if event_id and any(str(item[1].get("id")) == str(event_id) for item in ranked):
                return str(event_id)
        except (NotConfigured, BudgetExceeded):
            # 可选 LLM 未配置/预算耗尽时保持未归并，不能假装语义判断完成。
            pass
        except Exception:
            # 真实 API 失败同样保持未知，不使用未授权的付费 fallback。
            pass
    return None
