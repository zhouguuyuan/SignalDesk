from backend.analytics.metrics import summarize


def test_missing_metrics_are_not_counted_as_zero():
    result = summarize(
        [{"id": "p1", "platform": "video", "event_type": "news", "production_minutes": 20}],
        [{"publication_id": "p1", "window": "24h", "views": 100}],
    )
    assert result["values"]["views"]["mean"] == 100
    assert result["values"]["likes"]["count"] == 0
    assert result["values"]["likes"]["mean"] is None
    assert result["by_production_minutes"]["<30m"]["values"]["views"]["count"] == 1


def test_windows_and_repeated_observations_are_not_mixed():
    pubs = [{"id": "p1", "platform": "video", "production_minutes": 20}]
    rows = [
        {"publication_id": "p1", "window": "1h", "views": 10, "recorded_at": "2026-01-01T01:00:00Z"},
        {"publication_id": "p1", "window": "24h", "views": 50, "recorded_at": "2026-01-02T00:00:00Z"},
        {"publication_id": "p1", "window": "24h", "views": 100, "recorded_at": "2026-01-02T00:05:00Z"},
    ]
    result = summarize(pubs, rows)
    assert result["values"]["views"]["mean"] == 100
    assert result["values"]["views"]["count"] == 1
    assert result["window_values"]["1h"]["views"]["mean"] == 10
    assert result["metric_records"] == 3 and result["observed_publications"] == 1
    unknown = summarize(pubs, [{"publication_id": "p1", "views": 999}])
    assert unknown["values"]["views"]["count"] == 0
    assert unknown["window_values"]["unknown"]["views"]["mean"] == 999


def test_unobserved_publications_do_not_become_zero_labels():
    result = summarize([{"id": "p1"}, {"id": "p2"}], [])
    assert result["publications"] == 2
    assert result["values"]["views"]["count"] == 0 and result["values"]["views"]["mean"] is None
