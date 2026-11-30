"""The frontend catalog is validated, safe metadata rather than runtime state."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from backend.api.auth import current_user
from backend.api.main import app
from backend.pipeline.catalog import load_catalog


def test_catalog_contains_strategies_presets_and_safe_adapter_metadata():
    catalog = load_catalog()
    assert {item["id"] for item in catalog["strategies"]} == {"ai_major", "keywords"}
    assert {item["id"] for item in catalog["topic_presets"]} == {"ai-default", "climate-keywords"}
    assert all(set(adapter) == {"kind", "name", "aliases", "supports_query", "can_create"}
               for adapter in catalog["adapters"])
    assert not any("token" in str(value).lower() or "path" in str(value).lower()
                   for value in catalog.values())


def test_presets_are_complete_topic_configs():
    presets = {item["id"]: item["topic"] for item in load_catalog()["topic_presets"]}
    ai = presets["ai-default"]
    climate = presets["climate-keywords"]
    assert ai["selection_strategy"] == "ai_major"
    assert climate["selection_strategy"] == "keywords"
    assert set(ai) >= {"id", "name", "selection_strategy", "include", "exclude", "categories",
                       "query", "source_ids", "tags", "minimum_importance"}
    assert climate["categories"] == ["topic_match"]


def test_catalog_requires_login_and_is_readable_by_members():
    client = TestClient(app)
    response = client.get("/api/pipeline/catalog")
    assert response.status_code == 401
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="member", role="viewer")
    try:
        response = client.get("/api/pipeline/catalog")
        assert response.status_code == 200
        assert response.json() == load_catalog()
    finally:
        app.dependency_overrides.pop(current_user, None)
