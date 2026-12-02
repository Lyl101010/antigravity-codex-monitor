"""Resolve the Monitor's Codex home before handing work to another directory."""
import os
from pathlib import Path


def codex_home(env=None, *, cwd=None):
    env = os.environ if env is None else env
    profile = env.get("USERPROFILE" if os.name == "nt" else "HOME")
    if not profile and os.name == "nt" and env.get("HOMEPATH"):
        profile = os.path.join(env.get("HOMEDRIVE", ""), env["HOMEPATH"])
    home = Path(env.get("CODEX_HOME") or "~/.codex")
    if home.parts and home.parts[0] == "~":
        home = Path(profile or Path.home()).joinpath(*home.parts[1:])
    else:
        home = home.expanduser()
    if cwd is not None:
        home = cwd / home
    return home.resolve()


def codex_environment():
    return {**os.environ, "CODEX_HOME": str(codex_home())}
