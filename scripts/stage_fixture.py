"""Generate clearly labeled stage-replay input without fetching, model calls, or database access."""
import argparse
import json
from pathlib import Path

from backend.contracts import ContentPlan, ContentVariant, ResearchReport, Scene
from backend.content.planner import validate_plan_against_report
from backend.settings import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = ResearchReport.model_validate_json((ROOT / "tests/fixtures/research.json").read_text())
    plan = ContentPlan(event_id=report.event_id, report_id="fixture-report", title="Synthetic test plan", hook="Test fixture, not actual news",
        variants={key: ContentVariant(duration_seconds=duration, scenes=[Scene(id="fixture-scene", duration_seconds=duration,
            layout="overview", headline="Synthetic test material", narration="The test number is 42", bullets=["Test material only"],
            fact_ids=[report.confirmed_facts[0].id], source_ids=[report.sources[0].id])])
            for key, duration in (("60s", 60), ("90s", 90), ("5min", 300))})
    validate_plan_against_report(plan, report)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump({"fixture": "Synthetic test material, not actual news", "plan": plan.model_dump(mode="json"),
                   "report": report.model_dump(mode="json")}, handle, ensure_ascii=False, indent=2)
    print(f"Stage-replay input generated: {args.out}")


if __name__ == "__main__":
    main()
