"""Public source adapter capabilities are explicit and alias-safe."""
import pytest

from backend.collectors.registry import get_adapter, list_adapters


def test_registry_resolves_aliases_to_canonical_specs():
    assert get_adapter("atom") is get_adapter("RSS")
    assert get_adapter("hf").kind == "huggingface"
    assert get_adapter("hn").kind == "hackernews"


def test_registry_exposes_creation_and_query_capabilities():
    specs = {spec.kind: spec for spec in list_adapters()}
    assert {kind for kind, spec in specs.items() if spec.can_create} == {"rss", "sitemap", "page"}
    assert specs["rss"].supports_query
    assert not specs["page"].supports_query
    assert specs["rss"].handler


def test_unknown_adapter_is_rejected():
    with pytest.raises(ValueError):
        get_adapter("arbitrary-code")
