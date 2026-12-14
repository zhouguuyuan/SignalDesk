#!/usr/bin/env python3
"""Example narration command plugin: change wording only, never facts, numbers, or sources."""
from __future__ import annotations

import json
import sys


def main() -> None:
    payload = json.load(sys.stdin)
    plan = payload["plan"]
    # This example substitutes a synonym only; the host still enforces factual boundaries through validate_plan_against_report.
    for variant in plan.get("variants", {}).values():
        for scene in variant.get("scenes", []):
            scene["narration"] = str(scene.get("narration", "")).replace("However,", "Still,")
    json.dump({"plan": plan}, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
