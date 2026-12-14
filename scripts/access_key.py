"""Read an access key from explicit environment variables or stdin, never private sessions."""
from __future__ import annotations

import getpass
import os
import sys


ENV_NAME = "SIGNALDESK_ACCESS_KEY"


def read_access_key(*, environ: dict[str, str] | None = None, stdin=None) -> str:
    """Prefer the environment; hide interactive input and read only one line from noninteractive stdin."""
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
            f"Provide a nonempty key without whitespace through {ENV_NAME} or stdin;"
            "This tool does not read private sessions."
        )
    return key
