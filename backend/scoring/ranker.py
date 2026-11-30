"""确定性事件评分：七个业务因子、可空数据与可信度门槛。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import math
import yaml

ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_CONFIG = {
    "version": "scoring-v1",
    "weights": {
        "relevance": 0.15,
        "importance": 0.20,
        "momentum": 0.15,
        "information_gap": 0.25,
        "timeliness": 0.10,
        "virality": 0.10,
        "producibility": 0.05,
    },
    "thresholds": {"high": 90, "medium": 70, "low": 50},
    "coverage": 0.5,
    "preferences": {"enabled": True, "threshold": 0.85, "exploration_rate": 0.1},
    "selection": {
        "version": "ai-major-v1", "min_importance": 80.0,
        "notify_score": 90.0, "notify_coverage": 0.5,
        "official_major_importance": 90.0, "official_major_coverage": 0.45,
    },
}
_FACTOR_NAMES = tuple(_DEFAULT_CONFIG["weights"])
_CREDIBILITY = {"official": 100.0, "verified": 85.0, "confirmed": 80.0, "unconfirmed": 40.0, "unknown": None}


def load_scoring_config() -> dict[str, Any]:
    """每次调用读取配置，确保运行时使用仓库配置而不是只读常量。"""
    path = ROOT / "config" / "scoring.yaml"
    try:
        with path.open(encoding="utf-8") as handle:
            payload = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    config = {
        "version": str(payload.get("version", _DEFAULT_CONFIG["version"])),
        "weights": dict(_DEFAULT_CONFIG["weights"]),
        "thresholds": dict(_DEFAULT_CONFIG["thresholds"]),
        "coverage": float(_DEFAULT_CONFIG["coverage"]),
        "selection": dict(_DEFAULT_CONFIG["selection"]),
        "preferences": dict(_DEFAULT_CONFIG["preferences"]),
    }
    if isinstance(payload, dict):
        weights = payload.get("weights")
        if isinstance(weights, dict) and set(weights) >= set(_FACTOR_NAMES):
            try:
                values = {name: float(weights[name]) for name in _FACTOR_NAMES}
                if (
                    all(math.isfinite(value) and value >= 0 for value in values.values())
                    and sum(values.values()) > 0
                ):
                    config["weights"] = values
            except (TypeError, ValueError, OverflowError):
                pass
        try:
            coverage = float(payload.get("coverage", payload.get("minimum_coverage", config["coverage"])))
            if math.isfinite(coverage) and 0.0 <= coverage <= 1.0:
                config["coverage"] = coverage
        except (TypeError, ValueError, OverflowError):
            pass
        thresholds = payload.get("thresholds")
        if isinstance(thresholds, dict):
            for name in ("high", "medium", "low"):
                try:
                    threshold = float(thresholds[name])
                    if math.isfinite(threshold):
                        config["thresholds"][name] = threshold
                except (KeyError, TypeError, ValueError, OverflowError):
                    pass
    selection = payload.get("selection")
    if isinstance(selection, dict):
        version = selection.get("version")
        if isinstance(version, str) and version.strip():
            config["selection"]["version"] = version
        for name in config["selection"]:
            if name == "version":
                continue
            try:
                value = float(selection[name])
                maximum = 1.0 if "coverage" in name else 100.0
                if math.isfinite(value) and 0 <= value <= maximum:
                    config["selection"][name] = value
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
    preferences = payload.get("preferences")
    if isinstance(preferences, dict):
        if isinstance(preferences.get("enabled"), bool):
            config["preferences"]["enabled"] = preferences["enabled"]
        for name, maximum in (("threshold", 4.0), ("exploration_rate", 1.0)):
            try:
                value = float(preferences[name])
                if math.isfinite(value) and 0 <= value <= maximum:
                    config["preferences"][name] = value
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
    return config


# 对外保留默认权重；score_event 每次读取 scoring.yaml 的实际配置。
WEIGHTS = dict(_DEFAULT_CONFIG["weights"])


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
        return max(0.0, min(100.0, numeric)) if math.isfinite(numeric) else None
    except (TypeError, ValueError, OverflowError):
        return None


def score_event(
    factors: dict[str, Any] | None, credibility: str | None, official_breaking: bool = False,
    *, selection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """返回分数与覆盖率；可信度是通知门槛，不是七因子之一。"""
    config = load_scoring_config()
    weights = config["weights"]
    supplied = dict(factors or {})
    values: dict[str, float | None] = {}
    for name in _FACTOR_NAMES:
        value = supplied.get(name)
        # 动量只有三个真实有效采样点才可计算；不足时明确保持 null。
        if name == "momentum":
            samples = supplied.get("momentum_samples", supplied.get("samples"))
            if not isinstance(samples, (int, float)) or samples < 3:
                value = None
        values[name] = _number(value)
    present_weight = sum(weights[name] for name, value in values.items() if value is not None)
    coverage = round(present_weight / sum(weights.values()), 4) if sum(weights.values()) else 0.0
    if present_weight <= 0:
        score = None
        score_status = "unknown"
        reason = "没有可用评分因子"
    else:
        score = round(
            sum(weights[name] * value for name, value in values.items() if value is not None)
            / present_weight,
            2,
        )
        thresholds = config["thresholds"]
        if score >= thresholds["high"]:
            score_status = "high"
        elif score >= thresholds["medium"]:
            score_status = "medium"
        elif score >= thresholds["low"]:
            score_status = "low"
        else:
            score_status = "ignore"
        reason = f"覆盖率 {coverage:.0%}；按配置权重计算"
    # 保留参数兼容旧调用方，但官方/发布关键词不再提供准入绕过。
    from backend.scoring.selection import notification_allowed

    notify = notification_allowed(
        selection or {}, {"score": score, "coverage": coverage, "factors": values},
        str(credibility or "unknown").lower(), config=config,
    )
    if selection:
        reason += "；" + str(selection.get("reason", ""))
    if official_breaking:
        reason += "；发布类关键词不提供免检通路"
    # ranker 只产生统一生命周期的观察/候选/归档状态；通知由 service 在成功入队后推进。
    lifecycle_status = (
        "observing"
        if score is None or score_status == "low"
        else ("archived" if score_status == "ignore" else "candidate")
    )
    return {
        "score": score,
        "coverage": coverage,
        "factors": values,
        "score_status": score_status,
        "status": lifecycle_status,
        "notify": notify,
        "reason": reason,
        "config_version": config["version"],
        "high_threshold": config["thresholds"]["high"],
        "coverage_threshold": config["coverage"],
    }
