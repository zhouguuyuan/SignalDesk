"""Plan content in three durations from the research report, strictly rejecting uncited facts."""
from __future__ import annotations

import copy
import re
from typing import Any

from backend.contracts import ContentPlan, ContentVariant, Fact, ResearchReport, Scene
from backend.llm.client import complete_json

_NUMBER_RE = re.compile(r"(?<![A-Za-z])(?:\d+(?:\.\d+)?%?|\d+分钟|\d+秒)(?![A-Za-z])")


def _facts(report: ResearchReport) -> dict[str, Fact]:
    return {fact.id: fact for fact in [*report.confirmed_facts, *report.unconfirmed_claims]}


def _allowed_numbers(report: ResearchReport) -> set[str]:
    values: set[str] = set()
    for fact in report.confirmed_facts:
        values.update(_NUMBER_RE.findall(fact.text))
    for benchmark in report.benchmark_comparisons:
        values.add(str(benchmark.value))
    return values


def _validate_scene(raw: dict[str, Any], report: ResearchReport, known_fact_ids: set[str], known_source_ids: set[str]) -> Scene:
    scene = Scene.model_validate(raw)
    if not scene.source_ids or not scene.fact_ids:
        raise ValueError(f"Scene {scene.id} must cite facts and sources")
    if not set(scene.source_ids) <= known_source_ids:
        raise ValueError(f"Scene {scene.id} references a nonexistent source")
    if not set(scene.fact_ids) <= known_fact_ids:
        raise ValueError(f"Scene {scene.id} references a nonexistent fact")
    fact_map = _facts(report)
    for fact_id in scene.fact_ids:
        fact = fact_map[fact_id]
        if fact.status != "confirmed":
            raise ValueError(f"Scene {scene.id} must not present unconfirmed claims as confirmed facts")
        if not set(fact.source_ids) <= set(scene.source_ids):
            raise ValueError(f"Scene {scene.id} does not declare all sources supporting its facts")
    allowed = _allowed_numbers(report)
    text = " ".join([scene.headline, scene.narration, *scene.bullets])
    for number in _NUMBER_RE.findall(text):
        if number not in allowed:
            raise ValueError(f"Scene {scene.id} contains a number absent from the research report: {number}")
    return scene


def _plan_from_payload(payload: dict, report: ResearchReport) -> ContentPlan:
    known_facts = _facts(report)
    known_sources = {source.id for source in report.sources}
    variants_payload = payload.get("variants")
    if not isinstance(variants_payload, dict):
        raise ValueError("Model output is missing variants")
    variants: dict[str, ContentVariant] = {}
    durations = {"60s": 60, "90s": 90, "5min": 300}
    for key, duration in durations.items():
        item = variants_payload.get(key)
        if not isinstance(item, dict):
            raise ValueError(f"Model output is missing the {key} variant")
        raw_scenes = item.get("scenes")
        if not isinstance(raw_scenes, list):
            raise ValueError(f"{key} is missing scenes")
        scenes = [_validate_scene(scene, report, set(known_facts), known_sources) for scene in raw_scenes]
        variants[key] = ContentVariant(duration_seconds=duration, scenes=scenes)
    title = str(payload.get("title") or "")
    hook = str(payload.get("hook") or "")
    allowed = _allowed_numbers(report)
    for label, text in (("Title", title), ("Hook", hook)):
        for number in _NUMBER_RE.findall(text):
            if number not in allowed:
                raise ValueError(f"{label} contains a number absent from the research report: {number}")
    return ContentPlan(
        event_id=report.event_id,
        report_id=str(payload.get("report_id") or ""),
        title=title,
        hook=hook,
        variants=variants,
    )


def validate_plan_against_report(plan: ContentPlan, report: ResearchReport) -> None:
    if plan.event_id != report.event_id or not plan.report_id:
        raise ValueError('The plan must be linked to the current event and research report')
    _plan_from_payload(plan.model_dump(mode='json'), report)


async def build_plan(report: ResearchReport, report_id: str) -> ContentPlan:
    fact_payload = [fact.model_dump(mode="json") for fact in report.confirmed_facts]
    if not fact_payload:
        raise ValueError("The research report has no confirmed facts; a publishable content plan cannot be generated")
    result = await complete_json(
        "content_plan",
        "You are a video editor. The research report and sources are the sole factual boundary. Never invent numbers, sources, or facts. Declare fact_ids and corresponding source_ids for every fact; explicitly identify unknown information. Do not call tools or visit URLs. Output JSON matching the input structure, with prose in English.",
        {
            "report_id": report_id,
            "report": report.model_dump(mode="json"),
            "facts": fact_payload,
            "requirements": {"variants": ["60s", "90s", "5min"], "duration_seconds": {"60s": 60, "90s": 90, "5min": 300},
                "allowed_fact_ids": [fact.id for fact in report.confirmed_facts],
                "rules": ["Choose fact_ids only from allowed_fact_ids; never cite unconfirmed_claims IDs in scenes. You may state that independent evaluation is unknown, citing only the corresponding confirmed announcement facts without treating unknowns as conclusions", "Output a ContentPlan; scene durations in each variant must sum to that variant duration_seconds", "Every page must include a unique string id, valid layout, headline, narration, fact_ids, and source_ids", "Write narration in English. Longer versions must expand evidence-backed explanations and limitations rather than stretch repeated short sentences across five minutes", "Do not add numbers absent from the report to titles or narration, including invented list numbering"]},
            "output_schema": ContentPlan.model_json_schema(),
        },
    )
    result["report_id"] = report_id
    plan = _plan_from_payload(result, report)
    if plan.event_id != report.event_id:
        raise ValueError("Content plan event_id does not match the report")
    return plan


async def regenerate_scene(plan: ContentPlan, report: ResearchReport, variant: str, scene_id: str, instruction: str) -> ContentPlan:
    if variant not in plan.variants:
        raise ValueError("Content variant not found")
    if not instruction.strip() or len(instruction) > 1000:
        raise ValueError("Regeneration instructions must be nonempty and no longer than 1000 characters")
    old_variant = plan.variants[variant]
    old_scene = next((scene for scene in old_variant.scenes if scene.id == scene_id), None)
    if old_scene is None:
        raise ValueError("Scene not found")
    result = await complete_json(
        "scene_regeneration",
        "Rewrite only the specified scene. The research report is the sole factual boundary; do not add numbers, facts, sources, or URLs. Output one scene JSON object with prose in English.",
        {
            "instruction": instruction,
            "variant": variant,
            "scene": old_scene.model_dump(mode="json"),
            "report": report.model_dump(mode="json"),
        },
    )
    result["id"] = old_scene.id
    result["duration_seconds"] = old_scene.duration_seconds
    new_scene = _validate_scene(result, report, set(_facts(report)), {source.id for source in report.sources})
    updated = copy.deepcopy(plan)
    updated.variants[variant].scenes = [new_scene if scene.id == scene_id else scene for scene in old_variant.scenes]
    # Replace only one scene; ContentPlan validates total duration and IDs.
    return ContentPlan.model_validate(updated.model_dump(mode="json"))
