"""受信任部署插件协议与内置适配器。

插件配置只来自部署管理员提供的 manifest；普通 UI 只能选择已登记的 id。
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
