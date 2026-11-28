import pytest

from backend.contracts import EvidenceSource, ResearchReport
from backend.research.evidence import grounded_fact


def test_confirmed_fact_requires_locatable_quote():
    source = EvidenceSource(id="s1", url="https://example.com", title="来源", excerpt="原文中的数字是 42")
    fact = grounded_fact({"id": "f1", "text": "数字是42", "status": "confirmed", "source_ids": ["s1"], "quotes": {"s1": "不存在"}}, [source])
    assert fact is not None
    assert fact.status == "unknown"


def test_report_rejects_unreferenced_confirmed_fact():
    with pytest.raises(ValueError):
        ResearchReport(event_id="e", summary="x", sources=[], confirmed_facts=[{"id": "f", "text": "x", "status": "confirmed", "source_ids": ["missing"], "quotes": {"missing": "x"}}])
