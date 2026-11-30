"""Resolve the physical working directory shared by a conversation's executors."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess

import routing


def workspace_path(value):
    # Codex can persist Win32 namespace paths. cmd.exe interprets even \\?\C:\ as UNC.
    path = os.fspath(value)
    if os.name == "nt":
        # A single folder can appear under either its DOS short or long name in history.
        if "~" in path and os.path.isabs(path):
            path = os.path.realpath(path)
        if path[:8].upper() == "\\\\?\\UNC\\":
            path = "\\\\" + path[8:]
        elif re.match(r"^\\\\\?\\[A-Za-z]:\\", path):
            path = path[4:]
    return Path(path)


def scratch_root():
    return Path(os.environ.get("ANTIGRAVITY_SCRATCH_DIR") or Path.home() / ".gemini/antigravity/scratch").resolve()


def scratch_session(path, root):
    if not path:
        return False
    path = workspace_path(path)
    if path == root:
        return True
    return ((path.parent in (root / "codex-tasks", root / "dsh-tasks") and path.name.startswith("task-"))
            or (path.parent == root / "conversations" and path.name.startswith("chat-")))


def load_codex_dispatches(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict) and row.get("direction", "ag_to_codex") == "ag_to_codex"]


def legacy_codex_directory(session):
    if session:
        states = routing.database().parent.glob("state_*.sqlite")
        for state in sorted(states, key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                with closing(sqlite3.connect(state.as_uri() + "?mode=ro", uri=True)) as db:
                    row = db.execute("SELECT cwd FROM threads WHERE id=?", (session,)).fetchone()
                if row and row[0] and Path(row[0]).is_dir():
                    return row[0]
            except sqlite3.Error:
                continue


def previous_directory(job, root):
    with routing.connection() as db:
        if db is None:
            return None
        rows = db.execute("""SELECT id, executor, cwd, trace FROM jobs
                             WHERE conversation=? AND id!=? AND started IS NOT NULL
                             ORDER BY started DESC, rowid DESC""", (job["conversation"], job["id"])).fetchall()
    legacy = None
    for row in rows:
        trace = json.loads(row["trace"])
        path = trace.get("workdir")
        session = trace.get("resume_session_id") or trace.get("session_id")
        if row["executor"] == "codex" and (not path or job["resume"]):
            if legacy is None:
                legacy = {d.get("dispatch_id"): d for d in load_codex_dispatches(routing.database().with_name("codex-worker-dispatches.json"))}
            launch = legacy.get(row["id"], {})
            session = session or launch.get("session_id")
            if not path and (not job["resume"] or job["resume"] == session):
                path = legacy_codex_directory(session) or launch.get("target_root")
        if job["resume"] and (session != job["resume"] or row["executor"] != job["executor"]):
            continue
        path = path or row["cwd"]
        if path:
            path = workspace_path(path)
            if path.is_dir() and (job["resume"] or path != root):
                return workspace_path(path.resolve())
    return None


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def git_root(cwd):
    probe = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    return Path(probe.stdout.strip()).resolve() if probe.returncode == 0 else None


def working_directory(job):
    root = scratch_root()
    conversation = job["conversation"]
    cwd = workspace_path(workspace_path(job["cwd"]).resolve()) if job["cwd"] else None
    if cwd is None or (cwd == root and not job["resume"]):
        cwd = previous_directory(job, root)
        if cwd is None:
            if job["resume"]:
                raise ValueError("找不到续跑会话的工作目录，请传入该轮记录的 cwd")
            cwd = root / "conversations" / ("chat-" + digest(conversation))
            cwd.mkdir(parents=True, exist_ok=True)
    if job["resume"] or scratch_session(cwd, root) or not shutil.which("git"):
        return cwd
    repo = git_root(cwd)
    parent = root / "worktrees"
    if (repo is None or repo.parent in (parent, root / "dsh-tasks")
            or repo.is_relative_to(routing.database().parent / "worktrees")):
        return cwd
    target = parent / digest(conversation + "\0" + os.path.normcase(str(repo)))
    if job["mode"] == "read-only" and not target.exists():
        return cwd
    parent.mkdir(parents=True, exist_ok=True)
    # Serialize checkout creation across worker processes, without locking the dispatch database.
    with closing(sqlite3.connect(parent / "worktrees.sqlite", timeout=120)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        if not target.exists():
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "--detach", str(target), "HEAD"], check=True)
        elif git_root(target) != target or not (target / ".git").is_file():
            raise ValueError(f"会话的 Git 工作树不可用：{target}")
    return target / cwd.relative_to(repo)
