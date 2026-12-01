"""Resolve the physical working directory shared by a conversation's executors."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile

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


def legacy_codex_directory(session, *, include_missing=False):
    if session:
        states = routing.database().parent.glob("state_*.sqlite")
        for state in sorted(states, key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                with closing(sqlite3.connect(state.as_uri() + "?mode=ro", uri=True)) as db:
                    row = db.execute("SELECT cwd FROM threads WHERE id=?", (session,)).fetchone()
                if row and row[0] and (include_missing or workspace_path(row[0]).is_dir()):
                    return row[0]
            except sqlite3.Error:
                continue


def previous_directory(job, root, requested=None):
    resume = job["resume"]
    with routing.connection() as db:
        rows = db.execute("""SELECT id, executor, cwd, trace FROM jobs
                             WHERE conversation=? AND id!=? AND started IS NOT NULL
                             ORDER BY CASE WHEN ? != '' AND resume = '' THEN 0 ELSE 1 END,
                                      started DESC, rowid DESC""", (job["conversation"], job["id"], resume)).fetchall() if db else []
    legacy = None
    native = legacy_codex_directory(resume, include_missing=True) if resume and job["executor"] == "codex" else None
    recorded = workspace_path(native).resolve() if native else None
    aliases = set()
    for row in rows:
        trace = json.loads(row["trace"])
        path = trace.get("workdir")
        session = trace.get("session_id") or trace.get("resume_session_id")
        if row["executor"] == "codex" and (not path or resume):
            if legacy is None:
                legacy = {d.get("dispatch_id"): d for d in load_codex_dispatches(routing.database().with_name("codex-worker-dispatches.json"))}
            launch = legacy.get(row["id"], {})
            session = session or launch.get("session_id")
            if not path and (not resume or resume == session):
                path = native or legacy_codex_directory(session) or launch.get("target_root")
        if resume and (session != resume or row["executor"] != job["executor"]):
            continue
        if resume and row["cwd"]:
            aliases.add(workspace_path(row["cwd"]).resolve())
        path = path or row["cwd"]
        if path:
            path = workspace_path(workspace_path(path).resolve())
            if resume:
                recorded = recorded or path
                aliases.add(path)
            elif path.is_dir() and path != root:
                return path
    if resume and job["executor"] == "codex":
        # Pre-router dispatches can have a native thread and launcher record only.
        launches = (legacy.values() if legacy is not None else
                    load_codex_dispatches(routing.database().with_name("codex-worker-dispatches.json")))
        for launch in launches:
            if launch.get("session_id") == resume and launch.get("target_root"):
                original = workspace_path(launch["target_root"]).resolve()
                aliases.add(original)
                recorded = recorded or original
    if recorded is not None:
        if not recorded.is_dir():
            raise ValueError(f"续跑会话的工作目录已不存在：{recorded}")
        if requested and requested != recorded and requested not in aliases:
            raise ValueError(f"所选项目与此续跑会话不符，请使用原项目或记录的目录：{recorded}")
    return recorded


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]


def require_plain_workspace(cwd):
    """A failed Git probe must not turn a repository write into an in-place write."""
    for directory in (cwd, *cwd.parents):
        try:
            (directory / ".git").lstat()  # Also covers worktree gitfiles and broken links.
        except FileNotFoundError:
            if not ((directory / "HEAD").is_file() and (directory / "objects").is_dir()
                    and (directory / "refs").is_dir()):
                continue
        raise ValueError(f"已停止写任务：检测到 Git 仓库 {directory}，但 Git 未能确认工作树。"
                         "请确认 Antigravity 的 PATH 中有 git 且能读取该仓库，然后重试原派单。")
    if os.environ.get("GIT_DIR") or os.environ.get("GIT_WORK_TREE"):
        raise ValueError("已停止写任务：Git 无法确认环境变量指定的工作树。请检查 Git 配置后重试原派单。")


def git_root(cwd, *, writing=False):
    try:
        probe = git(cwd, "rev-parse", "--show-toplevel", check=False)
    except FileNotFoundError:
        pass
    else:
        if probe.returncode == 0 and probe.stdout.strip():
            return Path(os.fsdecode(probe.stdout.rstrip(b"\r\n"))).resolve()
    if writing:
        require_plain_workspace(cwd)
    return None


def git(repo, *args, check=True):
    result = subprocess.run(["git", "-C", str(repo), *map(str, args)], capture_output=True)
    if check and result.returncode:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip() or f"Git 退出码 {result.returncode}")
    return result


def copy_project_files(repo, destination, scope, *, untracked_only=False):
    # Git supplies literal paths, including non-ASCII names. Never traverse a
    # linked directory or copy another repository's metadata.
    entries = git(repo, "--literal-pathspecs", "ls-files", "-z", *([] if untracked_only else ["--cached"]), "--others",
                  "--exclude-standard", "--", scope).stdout
    for entry in set(entries.split(b"\0")) - {b""}:
        relative = Path(entry.decode("utf-8", "surrogateescape"))
        source = repo / relative
        if relative.is_absolute() or ".." in relative.parts or ".git" in relative.parts:
            raise ValueError(f"Git 返回了无效的项目路径：{relative}")
        if source.parent.resolve() != source.parent or not os.path.lexists(source):
            continue
        mode = source.lstat().st_mode
        if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
            continue
        dest = destination / relative.relative_to(scope)
        if dest.parent.resolve() != dest.parent or dest.is_symlink():
            raise ValueError(f"工作副本中的路径已重定向：{relative}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if stat.S_ISLNK(mode):
            if os.path.isabs(os.readlink(source)):
                continue
            try:
                endpoint = source.resolve(strict=True)
            except (OSError, RuntimeError):
                continue
            copied_scope = repo / scope
            if endpoint.is_relative_to(copied_scope):
                within_scope = endpoint.relative_to(copied_scope)
                if ".git" not in (part.lower() for part in within_scope.parts):
                    # Rebase the validated endpoint into the new tree before publishing it.
                    dest.symlink_to(os.path.relpath(destination / within_scope, dest.parent),
                                    target_is_directory=endpoint.is_dir())
        else:
            shutil.copy2(source, dest)


def create_checkout(repo, target, scope=Path(".")):
    head = git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", check=False)
    if head.returncode == 0:
        revision = head.stdout.decode("ascii").strip()
        # Apply the working-tree version (index + unstaged edits) to this exact revision.
        # Stage and publish under the checkout lock so a failed snapshot can be retried.
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".dispatch-") as staging:
            stage = Path(staging) / "checkout"
            git(repo, "worktree", "add", "--detach", stage, revision)
            try:
                changes = git(repo, "--literal-pathspecs", "diff", "--binary", "--no-ext-diff", "--no-textconv",
                              "--no-renames", revision, "--", scope).stdout
                if changes:
                    applied = subprocess.run(["git", "-C", str(stage), "apply", "--whitespace=nowarn", "-"],
                                             input=changes, capture_output=True)
                    if applied.returncode:
                        raise ValueError(applied.stderr.decode("utf-8", "replace").strip())
                selected = stage / scope
                if selected.resolve() != selected:
                    raise ValueError(f"无效的工作副本目录：{scope}")
                selected.mkdir(parents=True, exist_ok=True)
                copy_project_files(repo, selected, scope, untracked_only=True)
                git(repo, "worktree", "move", "--force", stage, target)
            finally:
                if stage.exists():
                    git(repo, "worktree", "remove", "--force", stage)
        return
    ref = git(repo, "symbolic-ref", "--quiet", "HEAD").stdout.decode("utf-8").strip()
    if git(repo, "show-ref", "--verify", "--quiet", ref, check=False).returncode != 1:
        raise ValueError("Git HEAD 无法解析，请检查仓库引用。")
    # Publish only a fully seeded tree. A failed copy leaves the real project,
    # its branch, its index and any previously used worktrees untouched.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".dispatch-") as staging:
        stage = Path(staging) / "checkout"
        branch = "codex/dispatch-" + Path(staging).name.removeprefix(".dispatch-")
        git(repo, "worktree", "add", "--orphan", "-b", branch, stage)
        try:
            copy_project_files(repo, stage, Path("."))
            git(repo, "worktree", "move", stage, target)
        finally:
            if stage.exists():
                git(repo, "worktree", "remove", "--force", stage)


def working_directory(job):
    root = scratch_root()
    conversation = job["conversation"]
    cwd = workspace_path(workspace_path(job["cwd"]).resolve()) if job["cwd"] else None
    if job["resume"]:
        cwd = previous_directory(job, root, cwd) or cwd
        if cwd is None:
            raise ValueError("找不到续跑会话的工作目录，请传入该轮记录的 cwd")
    elif cwd is None or cwd == root:
        cwd = previous_directory(job, root)
        if cwd is None:
            cwd = root / "conversations" / ("chat-" + digest(conversation))
            cwd.mkdir(parents=True, exist_ok=True)
    reuse = job["resume"] or scratch_session(cwd, root)
    writing = job["mode"] == "write"
    if reuse and not writing:
        return cwd
    repo = git_root(cwd, writing=writing)
    if repo is None or reuse:
        return cwd
    parent = root / "worktrees"
    if (repo.parent in (parent, root / "dsh-tasks")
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
            create_checkout(repo, target, cwd.relative_to(repo))
        elif git_root(target) != target or not (target / ".git").is_file():
            raise ValueError(f"会话的 Git 工作树不可用：{target}")
        relative = cwd.relative_to(repo)
        workdir = target / relative
        if not workdir.resolve().is_relative_to(target):
            raise ValueError(f"任务路径超出会话工作树：{relative}")
        # A selected empty or untracked subdirectory may not exist in HEAD.
        if not workdir.exists():
            workdir.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=workdir.parent) as staging:
                seed = Path(staging) / "files"
                seed.mkdir()
                copy_project_files(repo, seed, relative)
                seed.rename(workdir)
    return workdir
