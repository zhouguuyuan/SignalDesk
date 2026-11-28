"""从显式环境或标准输入读取访问密钥，不读取私有会话。"""
from __future__ import annotations

import getpass
import os
import sys


ENV_NAME = "SIGNALDESK_ACCESS_KEY"


def read_access_key(*, environ: dict[str, str] | None = None, stdin=None) -> str:
    """优先读取环境变量；交互输入隐藏回显，非交互输入只读取一行。"""
    values = os.environ if environ is None else environ
    key = values.get(ENV_NAME)
    if key is None:
        stream = sys.stdin if stdin is None else stdin
        if getattr(stream, "isatty", lambda: False)():
            key = getpass.getpass(f"{ENV_NAME}: ")
        else:
            key = stream.readline().strip()
    if not key or any(character.isspace() for character in key):
        raise RuntimeError(
            f"请通过 {ENV_NAME} 或标准输入提供一个非空且不含空白的密钥；"
            "本工具不读取私有会话。"
        )
    return key
