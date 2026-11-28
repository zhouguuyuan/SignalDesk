"""基于研究报告的三时长内容规划，严格拒绝未引用事实。"""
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
        raise ValueError(f"分镜 {scene.id} 必须引用事实和来源")
    if not set(scene.source_ids) <= known_source_ids:
        raise ValueError(f"分镜 {scene.id} 引用了不存在的来源")
    if not set(scene.fact_ids) <= known_fact_ids:
        raise ValueError(f"分镜 {scene.id} 引用了不存在的事实")
    fact_map = _facts(report)
    for fact_id in scene.fact_ids:
        fact = fact_map[fact_id]
        if fact.status != "confirmed":
            raise ValueError(f"分镜 {scene.id} 不能把未确认事实当作已确认内容")
        if not set(fact.source_ids) <= set(scene.source_ids):
            raise ValueError(f"分镜 {scene.id} 的事实来源未全部声明")
    allowed = _allowed_numbers(report)
    text = " ".join([scene.headline, scene.narration, *scene.bullets])
    for number in _NUMBER_RE.findall(text):
        if number not in allowed:
            raise ValueError(f"分镜 {scene.id} 包含研究报告没有的数字 {number}")
    return scene


def _plan_from_payload(payload: dict, report: ResearchReport) -> ContentPlan:
    known_facts = _facts(report)
    known_sources = {source.id for source in report.sources}
    variants_payload = payload.get("variants")
    if not isinstance(variants_payload, dict):
        raise ValueError("模型输出缺少 variants")
    variants: dict[str, ContentVariant] = {}
    durations = {"60s": 60, "90s": 90, "5min": 300}
    for key, duration in durations.items():
        item = variants_payload.get(key)
        if not isinstance(item, dict):
            raise ValueError(f"模型输出缺少 {key} 变体")
        raw_scenes = item.get("scenes")
        if not isinstance(raw_scenes, list):
            raise ValueError(f"{key} 缺少 scenes")
        scenes = [_validate_scene(scene, report, set(known_facts), known_sources) for scene in raw_scenes]
        variants[key] = ContentVariant(duration_seconds=duration, scenes=scenes)
    title = str(payload.get("title") or "")
    hook = str(payload.get("hook") or "")
    allowed = _allowed_numbers(report)
    for label, text in (("标题", title), ("开场", hook)):
        for number in _NUMBER_RE.findall(text):
            if number not in allowed:
                raise ValueError(f"{label}包含研究报告没有的数字 {number}")
    return ContentPlan(
        event_id=report.event_id,
        report_id=str(payload.get("report_id") or ""),
        title=title,
        hook=hook,
        variants=variants,
    )


def validate_plan_against_report(plan: ContentPlan, report: ResearchReport) -> None:
    if plan.event_id != report.event_id or not plan.report_id:
        raise ValueError('计划必须绑定当前事件和研究报告')
    _plan_from_payload(plan.model_dump(mode='json'), report)


async def build_plan(report: ResearchReport, report_id: str) -> ContentPlan:
    fact_payload = [fact.model_dump(mode="json") for fact in report.confirmed_facts]
    if not fact_payload:
        raise ValueError("研究报告没有已确认事实，不能生成可发布内容计划")
    result = await complete_json(
        "content_plan",
        "你是视频编导。研究报告和来源是唯一事实边界，不能补写数字、来源或事实。每个事实必须声明 fact_ids 和对应 source_ids；未知信息要明确说未知。不要调用工具或访问 URL。输出符合输入结构的 JSON。",
        {
            "report_id": report_id,
            "report": report.model_dump(mode="json"),
            "facts": fact_payload,
            "requirements": {"variants": ["60s", "90s", "5min"], "duration_seconds": {"60s": 60, "90s": 90, "5min": 300},
                "allowed_fact_ids": [fact.id for fact in report.confirmed_facts],
                "rules": ["fact_ids 只能从 allowed_fact_ids 选择；unconfirmed_claims 的 id 绝对不能用于分镜引用。可以明确说独立测评未知，但仅引用对应已确认公告事实，不把未知项当结论", "输出 ContentPlan，variants 每版的 scenes 时长之和必须等于该版 duration_seconds", "每页必须含唯一字符串 id、合法 layout、headline、narration、fact_ids、source_ids", "口播为中文；长版本扩展有证据的解释与限制，不把相同短句空挂五分钟", "不要在标题和口播添加报告之外的数字（包括自行编造的条目编号）"]},
            "output_schema": ContentPlan.model_json_schema(),
        },
    )
    result["report_id"] = report_id
    plan = _plan_from_payload(result, report)
    if plan.event_id != report.event_id:
        raise ValueError("内容计划 event_id 与报告不一致")
    return plan


async def regenerate_scene(plan: ContentPlan, report: ResearchReport, variant: str, scene_id: str, instruction: str) -> ContentPlan:
    if variant not in plan.variants:
        raise ValueError("不存在的内容变体")
    if not instruction.strip() or len(instruction) > 1000:
        raise ValueError("重生成说明不能为空且不能超过 1000 字")
    old_variant = plan.variants[variant]
    old_scene = next((scene for scene in old_variant.scenes if scene.id == scene_id), None)
    if old_scene is None:
        raise ValueError("不存在的分镜")
    result = await complete_json(
        "scene_regeneration",
        "你只能重写指定分镜。研究报告是唯一事实边界；不允许新增数字、事实、来源或 URL。输出单个 scene JSON。",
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
    # 仅替换一个场景；ContentPlan 校验总时长和 ID。
    return ContentPlan.model_validate(updated.model_dump(mode="json"))
