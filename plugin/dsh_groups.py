"""Send monitor-owned sessions to the workspace registry in the DSH desktop process."""
import json
import hashlib
import os
from pathlib import Path
import re
import tempfile


def home():
    return Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh")


def atomic_write(path, content):
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def enqueue(session_id, cwd, title):
    if not re.fullmatch(r"session-[A-Za-z0-9_-]{1,128}", session_id or ""):
        return
    pending = home() / "antigravity-monitor" / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    payload = dict(session=session_id, cwd=str(cwd), title=title)
    atomic_write(pending / (session_id + ".json"), json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def request_title(workspace_id, previous, title):
    if not re.fullmatch(r"[a-fA-F0-9-]{36}", workspace_id):
        return
    pending = home() / "antigravity-monitor/pending"
    content = json.dumps(dict(workspace=workspace_id, previous=previous, title=title), ensure_ascii=False).encode("utf-8")
    token = hashlib.sha256(content).hexdigest()[:16]
    path = pending / f"name-{workspace_id}-{token}.json"
    try:
        if path.read_bytes() == content:
            return
    except FileNotFoundError:
        pass
    pending.mkdir(parents=True, exist_ok=True)
    atomic_write(path, content)


def configure_desktop(plugin, enable=True):
    profile = home() / "profiles" / "desktop"
    if not profile.is_dir():
        return False
    patch = profile / "cordis.patch.yml"
    raw = patch.read_bytes() if patch.exists() else b""
    text = raw.decode("utf-8-sig")
    start = "# BEGIN antigravity-codex-monitor workspace groups"
    end = "# END antigravity-codex-monitor workspace groups"
    clean = re.sub(r"(?m)^" + re.escape(start) + r"\r?\n[\s\S]*?^" + re.escape(end) + r"(?:\r?\n|$)", "", text)
    result = clean
    if not enable and clean == text:
        return True
    if enable:
        # The launcher also ships empty patch lists with leading YAML comments.
        if [s.split("#", 1)[0].strip() for s in clean.splitlines() if s.split("#", 1)[0].strip()] == ["[]"]:
            result = re.sub(r"(?m)^([ \t]*)\[\]([ \t]*(?:#[^\r\n]*)?)", r"\1\2", clean)
        path = (plugin / "scripts/dsh-workspaces.mjs").resolve().as_posix()
        name = json.dumps(path, ensure_ascii=False)
        newline = "\r\n" if "\r\n" in clean else "\n"
        if result and not result.endswith("\n"):
            result += newline
        result += newline.join((start, "- insert:", "    - id: antigravity-monitor-workspaces",
                                "      name: " + name, "      inject: [workspaceRegistry, sessionController]", end, ""))
    elif not any(s.strip() and not s.lstrip().startswith("#") for s in result.splitlines()):
        result = result.rstrip() + "\n[]\n"
    if result != text:
        if patch.exists() and patch.read_bytes() != raw:
            raise RuntimeError("DSH desktop profile changed during setup; retry the installation")
        atomic_write(patch, result.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"))
    return True
