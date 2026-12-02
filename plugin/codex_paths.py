"""Resolve the Monitor's Codex home before handing work to another directory."""
import os
from pathlib import Path


def codex_home():
    value = os.environ.get("CODEX_HOME")
    home = Path(value).expanduser() if value else Path.home() / ".codex"
    return home.resolve()


def codex_environment():
    return {**os.environ, "CODEX_HOME": str(codex_home())}
