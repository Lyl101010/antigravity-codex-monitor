"""Resolve the Monitor's Codex home before handing work to another directory."""
import os
from pathlib import Path


def _data_home(variable, default, env=None, *, cwd=None, resolve=True):
    env = os.environ if env is None else env
    profile = env.get("USERPROFILE" if os.name == "nt" else "HOME")
    if not profile and os.name == "nt" and env.get("HOMEPATH"):
        profile = os.path.join(env.get("HOMEDRIVE", ""), env["HOMEPATH"])
    home = Path(env.get(variable) or default)
    if home.parts and home.parts[0] == "~":
        home = Path(profile or Path.home()).joinpath(*home.parts[1:])
    else:
        home = home.expanduser()
    if cwd is not None:
        home = cwd / home
    return home.resolve() if resolve else Path(os.path.abspath(home))


def codex_home(env=None, *, cwd=None, resolve=True):
    return _data_home("CODEX_HOME", "~/.codex", env, cwd=cwd, resolve=resolve)


def dsh_home(env=None, *, cwd=None, resolve=True):
    return _data_home("DSH_HOME", "~/.dsh", env, cwd=cwd, resolve=resolve)


def monitor_env(entry, target):
    return {**os.environ, **{k: str(v).replace('${PLUGIN_ROOT}', str(target))
                             for k, v in entry.get('env', {}).items()}}


def codex_environment():
    env = {**os.environ, "CODEX_HOME": str(codex_home())}
    if env.get("DSH_HOME"):
        env["DSH_HOME"] = str(dsh_home())
    return env
