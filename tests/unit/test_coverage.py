"""Coverage monitoring and trend calibration never equate unobserved values with zero."""
from backend.events.service import _sample_heat


def test_missing_or_thin_monitoring_stays_unknown():
    counts = {str(i): i + 1 for i in range(20)}
    assert _sample_heat(counts, "absent", fresh_sources=0, coverage=0) is None
    assert _sample_heat(counts, "absent", fresh_sources=1, coverage=1) is None
    assert _sample_heat(counts, "absent", fresh_sources=2, coverage=.5) is None
    assert _sample_heat({"one": 1}, "absent", fresh_sources=2, coverage=1) is None


def test_observed_zero_only_after_explicit_coverage_and_corpus():
    counts = {str(i): i + 1 for i in range(20)}
    assert _sample_heat(counts, "absent", fresh_sources=2, coverage=1) == 0
    assert _sample_heat(counts, "19", fresh_sources=2, coverage=1) == 100
