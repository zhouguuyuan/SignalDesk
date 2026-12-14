"""Deterministic event scoring with seven factors, nullable observations, and a credibility threshold."""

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
    """Read configuration on each call so runtime behavior uses repository configuration rather than static constants."""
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


# Expose default weights for compatibility; score_event reads actual scoring.yaml configuration on every call.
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
    """Return a score and coverage; credibility is a notification gate, not one of the seven factors."""
    config = load_scoring_config()
    weights = config["weights"]
    supplied = dict(factors or {})
    values: dict[str, float | None] = {}
    for name in _FACTOR_NAMES:
        value = supplied.get(name)
        # Compute momentum only with three actual valid samples; otherwise retain null explicitly.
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
        reason = "No scoring factors available"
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
        reason = f"Coverage {coverage:.0%}; calculated using configured weights"
    # Retain parameters for legacy callers, but official/release keywords no longer bypass eligibility.
    from backend.scoring.selection import notification_allowed

    notify = notification_allowed(
        selection or {}, {"score": score, "coverage": coverage, "factors": values},
        str(credibility or "unknown").lower(), config=config,
    )
    if selection:
        reason += "; " + str(selection.get("reason", ""))
    if official_breaking:
        reason += "; release keywords do not bypass checks"
    # The ranker produces only observing/candidate/archived lifecycle states; the service advances notifications after successful enqueueing.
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
