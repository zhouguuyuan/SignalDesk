#!/usr/bin/env python3
"""示例 narration command 插件：只调整措辞，不增加事实、数字或来源。"""
from __future__ import annotations

import json
import sys


def main() -> None:
    payload = json.load(sys.stdin)
    plan = payload["plan"]
    # 示例只做同义词替换；实际事实边界仍由宿主 validate_plan_against_report 强制校验。
    for variant in plan.get("variants", {}).values():
        for scene in variant.get("scenes", []):
            scene["narration"] = str(scene.get("narration", "")).replace("但是", "不过")
    json.dump({"plan": plan}, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
