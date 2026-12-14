"""Trusted deployment plugin protocol and built-in adapters.

Plugin configuration comes only from administrator-provided deployment manifests; the regular UI selects registered IDs only.
"""
from .registry import (
    PluginSpec,
    list_plugins,
    load_plugin_manifest,
    render_presentation,
    rewrite_narration,
    synthesize_audio,
)

__all__ = [
    "PluginSpec",
    "list_plugins",
    "load_plugin_manifest",
    "render_presentation",
    "rewrite_narration",
    "synthesize_audio",
]
