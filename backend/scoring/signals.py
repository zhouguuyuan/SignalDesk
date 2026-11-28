"""无模型依赖的评分信号；无法由证据计算时返回 None。"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any


def timeliness(
    first_seen: datetime | None, observed_at: datetime | None = None, half_life_hours: float = 24.0
) -> float | None:
    if first_seen is None:
        return None
    observed_at = observed_at or datetime.now(timezone.utc)
    if first_seen.tzinfo is None:
        first_seen = first_seen.replace(tzinfo=timezone.utc)
    age_hours = max(0.0, (observed_at - first_seen).total_seconds() / 3600)
    return round(100.0 * math.exp(-math.log(2) * age_hours / max(0.1, half_life_hours)), 2)


def relevance(
    title: str, content: str, entities: list[Any] | None = None, keywords: list[str] | None = None
) -> float | None:
    """实体/关键词确定性初筛；没有配置或命中证据时保持 null。"""
    text = f"{title} {content}".casefold()
    terms = [str(item).casefold() for item in (entities or []) + (keywords or []) if str(item).strip()]
    if not terms:
        return None
    hits = sum(1 for term in set(terms) if term in text)
    return round(min(100.0, hits / len(set(terms)) * 100.0), 2)


def _sample(value: Any) -> tuple[float, datetime | None] | None:
    """标准化真实互动样本，不补造缺失时间戳。"""
    timestamp = None
    raw_value = value
    if isinstance(value, dict):
        raw_value = value.get("value", value.get("interactions", value.get("count")))
        timestamp = value.get("at", value.get("observed_at", value.get("timestamp")))
    elif isinstance(value, (tuple, list)) and len(value) == 2:
        raw_value, timestamp = value
    if not isinstance(raw_value, (int, float)) or isinstance(raw_value, bool):
        return None
    numeric = float(raw_value)
    if not math.isfinite(numeric):
        return None
    if timestamp is not None:
        if isinstance(timestamp, datetime):
            parsed = timestamp
        elif isinstance(timestamp, str):
            try:
                parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            except ValueError:
                return None
        else:
            return None
        timestamp = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return numeric, timestamp


def momentum(samples: list[Any] | None) -> tuple[float | None, int]:
    """至少三次观测，按真实时间间隔计算变化率的变化。

    时间戳序列使用每小时变化率的非等距二阶差商，不能直接套等距二阶差分。
    纯数字列表仅兼容明确等间隔的历史输入；生产采集总是传入带时间戳样本。
    输出为相对当前观测量级的编辑评分，不是已校准的播放预测。
    """
    normalized = [parsed for sample in (samples or []) if (parsed := _sample(sample)) is not None]
    if len(normalized) < 3:
        return None, len(normalized)
    timestamps = [timestamp for _, timestamp in normalized]
    if any(timestamp is not None for timestamp in timestamps):
        if any(timestamp is None for timestamp in timestamps):
            return None, len(normalized)
        ordered = sorted(zip(timestamps, (value for value, _ in normalized)), key=lambda item: item[0])
        times = [item[0] for item in ordered]
        values = [item[1] for item in ordered]
        intervals = [(times[index] - times[index - 1]).total_seconds() for index in range(1, len(times))]
        if any(interval <= 0 for interval in intervals):
            return None, len(normalized)
        hours = [interval / 3600.0 for interval in intervals]
        rates = [(values[index + 1] - values[index]) / hours[index] for index in range(len(hours))]
        accelerations = [
            2 * (rates[index] - rates[index - 1]) / (hours[index] + hours[index - 1])
            for index in range(1, len(rates))
        ]
    else:
        values = [value for value, _ in normalized]
        accelerations = [
            values[index] - 2 * values[index - 1] + values[index - 2] for index in range(2, len(values))
        ]
    if not all(math.isfinite(value) for value in accelerations):
        return None, len(normalized)
    scale = max(max(abs(value) for value in values), 1.0)
    acceleration = sum(value / len(accelerations) for value in accelerations)
    return round(max(0.0, min(100.0, 50.0 + acceleration / scale * 50.0)), 2), len(values)


def information_gap(overseas_heat: float | None, domestic_heat: float | None) -> float | None:
    """两地热度缺一不可；缺失国内观测不能制造高信息差。"""
    if overseas_heat is None or domestic_heat is None:
        return None
    try:
        overseas, domestic = float(overseas_heat), float(domestic_heat)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(overseas) or not math.isfinite(domestic):
        return None
    return round(max(0.0, min(100.0, overseas - domestic)), 2)


def calibrated_virality(value: float | None, calibration: dict[str, Any] | None) -> float | None:
    """点赞等互动没有历史校准参数时不伪造归一化热度。"""
    if value is None or not calibration:
        return None
    try:
        low, high, raw = float(calibration["low"]), float(calibration["high"]), float(value)
        if not all(math.isfinite(item) for item in (low, high, raw)) or high <= low:
            return None
        return round(max(0.0, min(100.0, (raw - low) / (high - low) * 100.0)), 2)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
