import pytest

from backend.contracts import NotConfigured
from backend.research.workflows import RESEARCH_TEMPLATES, build_report


def test_eight_research_templates_are_present():
    assert len(RESEARCH_TEMPLATES) == 8
    assert "benchmark_comparison" in RESEARCH_TEMPLATES

@pytest.mark.asyncio
async def test_report_requires_configured_llm(monkeypatch):
    async def missing(*args, **kwargs):
        raise NotConfigured("test")
    monkeypatch.setattr("backend.research.workflows.complete_json", missing)
    with pytest.raises(NotConfigured):
        await build_report("e", "Headline", [{"id": "a", "url": "https://example.com", "title": "Headline", "content": "Body text"}])
