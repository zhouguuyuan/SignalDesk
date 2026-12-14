"""OpenAI-compatible model interface."""

from .client import complete_json, embed_text

__all__ = ["complete_json", "embed_text"]
