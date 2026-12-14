import pytest

from backend.contracts import EvidenceSource, Fact, ResearchReport
from backend.content.planner import build_plan


def _scene(scene_id, duration):
    return {"id": scene_id, "duration_seconds": duration, "layout": "overview", "headline": "Test fixture", "narration": "The test number is 42", "bullets": [], "visual": {}, "source_ids": ["s1"], "fact_ids": ["f1"]}

@pytest.mark.asyncio
async def test_build_plan_rejects_model_number_not_in_report(monkeypatch):
    report = ResearchReport(event_id="e", summary="Test fixture", sources=[EvidenceSource(id="s1", url="https://example.com", title="s", excerpt="The test number is 42")], confirmed_facts=[Fact(id="f1", text="The test number is 42", source_ids=["s1"], quotes={"s1": "The test number is 42"}, status="confirmed")])
    payload = {"title": "Test fixture", "hook": "Test fixture", "variants": {key: {"scenes": [_scene(f"{key}-1", seconds)]} for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300))}}
    async def fake(*args, **kwargs):
        assert "prose in English" in args[1]
        assert any("Write narration in English" in rule for rule in args[2]["requirements"]["rules"])
        payload["variants"]["60s"]["scenes"][0]["narration"] = "Unsupported number 999"
        return payload
    monkeypatch.setattr("backend.content.planner.complete_json", fake)
    with pytest.raises(ValueError, match="absent from the research report"):
        await build_plan(report, "report-1")


@pytest.mark.asyncio
async def test_build_plan_rejects_unconfirmed_facts(monkeypatch):
    report = ResearchReport(
        event_id="e",
        summary="Test fixture",
        sources=[EvidenceSource(id="s1", url="https://example.com", title="s", excerpt="A change of 42 is claimed")],
        confirmed_facts=[Fact(id="f2", text="The source number is 42", source_ids=["s1"], quotes={"s1": "A change of 42 is claimed"}, status="confirmed")],
        unconfirmed_claims=[Fact(id="f1", text="A change of 42 is claimed", source_ids=["s1"], status="claim")],
    )
    payload = {
        "title": "Test fixture",
        "hook": "Test fixture",
        "variants": {
            key: {"scenes": [_scene(f"{key}-1", seconds)]}
            for key, seconds in (("60s", 60), ("90s", 90), ("5min", 300))
        },
    }
    monkeypatch.setattr("backend.content.planner.complete_json", lambda *args, **kwargs: _async_value(payload))
    with pytest.raises(ValueError, match="unconfirmed claims"):
        await build_plan(report, "report-1")


@pytest.mark.asyncio
async def test_no_confirmed_fact_stops_before_model(monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("Do not consume model quota when no confirmed facts exist")
    monkeypatch.setattr("backend.content.planner.complete_json", forbidden)
    report = ResearchReport(event_id="e", summary="Only unconfirmed claims")
    with pytest.raises(ValueError, match="has no confirmed facts"):
        await build_plan(report, "report-1")


async def _async_value(value):
    return value
