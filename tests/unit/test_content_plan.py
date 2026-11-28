import pytest

from backend.contracts import EvidenceSource, Fact, ResearchReport
from backend.content.planner import build_plan


def _scene(scene_id, duration):
    return {"id": scene_id, "duration_seconds": duration, "layout": "overview", "headline": "测试", "narration": "测试数字为 42", "bullets": [], "visual": {}, "source_ids": ["s1"], "fact_ids": ["f1"]}

@pytest.mark.asyncio
async def test_build_plan_rejects_model_number_not_in_report(monkeypatch):
    report = ResearchReport(event_id="e", summary="测试", sources=[EvidenceSource(id="s1", url="https://example.com", title="s", excerpt="测试数字为 42")], confirmed_facts=[Fact(id="f1", text="测试数字为 42", source_ids=["s1"], quotes={"s1": "测试数字为 42"}, status="confirmed")])
    payload = {"title": "测试", "hook": "测试", "variants": {key: {"scenes": [_scene(f"{key}-1", seconds)]} for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300))}}
    async def fake(*args, **kwargs):
        payload["variants"]["60s"]["scenes"][0]["narration"] = "不存在数字 999"
        return payload
    monkeypatch.setattr("backend.content.planner.complete_json", fake)
    with pytest.raises(ValueError, match="没有的数字"):
        await build_plan(report, "report-1")


@pytest.mark.asyncio
async def test_build_plan_rejects_unconfirmed_facts(monkeypatch):
    report = ResearchReport(
        event_id="e",
        summary="测试",
        sources=[EvidenceSource(id="s1", url="https://example.com", title="s", excerpt="据称有变化 42")],
        confirmed_facts=[Fact(id="f2", text="来源编号为 42", source_ids=["s1"], quotes={"s1": "据称有变化 42"}, status="confirmed")],
        unconfirmed_claims=[Fact(id="f1", text="据称有变化 42", source_ids=["s1"], status="claim")],
    )
    payload = {
        "title": "测试",
        "hook": "测试",
        "variants": {
            key: {"scenes": [_scene(f"{key}-1", seconds)]}
            for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300))
        },
    }
    monkeypatch.setattr("backend.content.planner.complete_json", lambda *args, **kwargs: _async_value(payload))
    with pytest.raises(ValueError, match="未确认"):
        await build_plan(report, "report-1")


@pytest.mark.asyncio
async def test_no_confirmed_fact_stops_before_model(monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("没有已确认事实时不应消费模型额度")
    monkeypatch.setattr("backend.content.planner.complete_json", forbidden)
    report = ResearchReport(event_id="e", summary="仅有未经确认的说法")
    with pytest.raises(ValueError, match="没有已确认事实"):
        await build_plan(report, "report-1")


async def _async_value(value):
    return value
