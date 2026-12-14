"""Descriptive statistics from actual publication and metric records; missing values are never treated as zero."""

from __future__ import annotations

from collections import defaultdict
from statistics import mean, median
from typing import Any
from datetime import datetime, timezone

_NUMERIC = ("views", "completion_rate", "likes", "comments", "shares", "followers")


def _summary(values: list[float | int]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "mean": None, "median": None, "min": None, "max": None}
    numbers = [float(value) for value in values]
    return {
        "count": len(numbers),
        "mean": mean(numbers),
        "median": median(numbers),
        "min": min(numbers),
        "max": max(numbers),
    }


def _metric_summary(rows: list[dict]) -> dict[str, dict]:
    return {
        field: _summary(
            [
                row[field]
                for row in rows
                if isinstance(row.get(field), (int, float)) and not isinstance(row.get(field), bool)
            ]
        )
        for field in _NUMERIC
    }


def _bucket(minutes: Any) -> str:
    if not isinstance(minutes, (int, float)) or isinstance(minutes, bool):
        return "unknown"
    if minutes < 30:
        return "<30m"
    if minutes < 60:
        return "30-59m"
    if minutes < 120:
        return "60-119m"
    return "120m+"


def _group(rows: list[dict], key: str) -> dict[str, dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        value = row.get(key)
        grouped[str(value) if value not in (None, "") else "unknown"].append(row)
    return {
        name: {
            "publications": len(
                {str(item.get("publication_id")) for item in items if item.get("publication_id") is not None}
            ),
            "metrics": len(items),
            "values": _metric_summary(items),
        }
        for name, items in sorted(grouped.items())
    }


def summarize(publications: list[dict], metrics: list[dict]) -> dict:
    """Aggregate recorded windows, excluding missing metric fields from their respective denominators."""
    publication_map = {str(item.get("id")): item for item in publications if item.get("id") is not None}
    rows: list[dict] = []
    unmatched = 0
    for metric in metrics:
        publication = publication_map.get(str(metric.get("publication_id")))
        if publication is None:
            unmatched += 1
            continue
        rows.append(
            {
                **metric,
                "platform": publication.get("platform"),
                "event_type": publication.get("event_type")
                or (publication.get("score_snapshot") or {}).get("event_type"),
                "production_bucket": _bucket(publication.get("production_minutes")),
                "production_minutes": publication.get("production_minutes"),
            }
        )
    raw_records = len(rows)

    def observation_time(item):
        value = item.get("recorded_at")
        try:
            parsed = (
                value
                if isinstance(value, datetime)
                else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            )
            return (
                parsed.replace(tzinfo=timezone.utc).timestamp()
                if parsed.tzinfo is None
                else parsed.timestamp()
            )
        except (ValueError, TypeError):
            return float("-inf")

    latest = {}
    for item in sorted(rows, key=observation_time):
        item["window"] = item.get("window") or "unknown"
        latest[(str(item.get("publication_id")), item["window"])] = item
    windows = sorted({item["window"] for item in latest.values()})
    window_values = {
        window: _metric_summary([item for item in latest.values() if item["window"] == window])
        for window in windows
    }
    rows = [item for item in latest.values() if item["window"] == "24h"]
    all_production = [
        item["production_minutes"]
        for item in publications
        if isinstance(item.get("production_minutes"), (int, float))
        and not isinstance(item.get("production_minutes"), bool)
    ]
    result = {
        "publications": len(publications),
        "metric_records": raw_records,
        "default_window": "24h",
        "window_values": window_values,
        "observed_publications": len(rows),
        "unmatched_metric_records": unmatched,
        "values": _metric_summary(rows),
        "by_platform": _group(rows, "platform"),
        "by_type": _group(rows, "event_type"),
        "by_production_minutes": _group(rows, "production_bucket"),
        "production_minutes": _summary(all_production),
        "calibration": {
            "status": "suggestion_only",
            "message": "Calibration suggestions require human approval and do not automatically train or modify the scoring model",
        },
    }
    # Provide descriptive suggestions only with sufficient observations; do not present correlation as causation.
    observed_views = [
        row
        for row in rows
        if isinstance(row.get("views"), (int, float))
        and isinstance(row.get("production_minutes"), (int, float))
    ]
    if len(observed_views) >= 2:
        result["recommendations"] = ["Review descriptive differences in views grouped by production hours; these samples do not establish causation."]
    else:
        result["recommendations"] = ["There are too few paired records of production hours and views to offer trend suggestions."]
    return result
