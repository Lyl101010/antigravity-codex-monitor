"""Durable per-conversation choices and dispatches shared by MCP and the worker."""
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from functools import lru_cache
from executables import ready_executable as executable
from dispatch_log import worker_alive
import legacy_dispatch
import run_models

try:
    import tomllib
except ImportError:  # Python 3.10
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

ROOT = pathlib.Path(__file__).resolve().parent
EXECUTORS = ("codex", "dsh")
CODEX_SPEEDS = ("inherit", "fast", "standard")


def now_ms():
    return time.time_ns() // 1_000_000


def database():
    home = pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex")
    return home / "antigravity-monitor.sqlite"


def availability():
    return {key: ({"available": True} if executable(key) else
                  {"available": False, "reason": f"{key} 未通过启动检测，请检查安装或自定义路径"})
            for key in EXECUTORS}


def dispatch_sandbox(mode):
    if mode == "read-only":
        return "read-only"
    sandbox = os.environ.get("ANTIGRAVITY_MONITOR_WRITE_SANDBOX", "workspace-write")
    if sandbox not in ("workspace-write", "full-access"):
        raise ValueError("ANTIGRAVITY_MONITOR_WRITE_SANDBOX must be workspace-write or full-access")
    return sandbox


@contextmanager
def connection(write=False):
    path = database()
    if not write and not path.is_file():
        yield None
        return
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=12)
    db.row_factory = sqlite3.Row
    try:
        if write:
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower():
                    raise
                raise ValueError("Monitor 正在更新或写入任务记录，请稍后用原派单编号重试。") from exc
            db.execute("CREATE TABLE IF NOT EXISTS routes (conversation TEXT PRIMARY KEY, executor TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY, conversation TEXT NOT NULL, prompt TEXT NOT NULL, cwd TEXT NOT NULL,
                mode TEXT NOT NULL, effort TEXT NOT NULL, resume TEXT NOT NULL, executor TEXT, status TEXT NOT NULL,
                created INTEGER NOT NULL, started INTEGER, updated INTEGER NOT NULL, trace TEXT NOT NULL DEFAULT '{}')""")
            if db.execute("PRAGMA user_version").fetchone()[0] < 1:
                db.execute("ALTER TABLE jobs ADD COLUMN codex_speed TEXT NOT NULL DEFAULT 'inherit'")
                db.execute("ALTER TABLE jobs ADD COLUMN requested_speed TEXT")
                db.execute("CREATE TABLE next_codex_speed (conversation TEXT PRIMARY KEY, speed TEXT NOT NULL)")
                db.execute("PRAGMA user_version=1")
            if db.execute("PRAGMA user_version").fetchone()[0] < 2:
                db.execute("""CREATE TABLE IF NOT EXISTS job_events (
                    job_id TEXT NOT NULL, seq INTEGER NOT NULL, event TEXT NOT NULL, PRIMARY KEY(job_id,seq))""")
                db.execute("PRAGMA user_version=2")
            db.execute("CREATE INDEX IF NOT EXISTS job_scope ON jobs(conversation,status,created)")
        else:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='jobs'").fetchone():
                yield None
                return
        yield db
        db.commit()
    finally:
        db.close()


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", value):
        raise ValueError("缺少有效的对话或派单 ID")
    return value


def check_resume(db, conversation, session, executor):
    if not session:
        return
    # Keep workspace lookup local to avoid the routing/workspace module import cycle.
    import dispatch_workspace
    launches = dispatch_workspace.load_codex_dispatches(database().with_name("codex-worker-dispatches.json"))
    old_ids = {entry.get("dispatch_id") for entry in launches if entry.get("session_id") == session}
    owners = set()
    for row in db.execute("SELECT id,executor,resume,trace FROM jobs WHERE conversation=? AND started IS NOT NULL",
                          (conversation,)):
        trace = json.loads(row["trace"])
        if (session in (trace.get("session_id"), trace.get("resume_session_id"), row["resume"]) or
                (row["executor"] == "codex" and row["id"] in old_ids)):
            owners.add(row["executor"])
    if any(item.session == session or item.dispatch in old_ids for item in legacy_dispatch.conversation_launches(conversation)):
        owners.add("codex")
    if executor not in owners:
        expected = "、".join(sorted(owners))
        raise ValueError(f"续接原会话需要 {expected}，请切回原执行器或新开任务" if expected
                         else "当前对话找不到该原生会话，请核对会话编号或新开任务")


def start_job(db, job_id, executor, *, retry=False):
    import updates
    if updates.monitor.local_state()["reload_required"]:
        raise ValueError("Monitor 已更新，请重新加载 Monitor MCP 后用原派单编号重试。")
    job = db.execute("SELECT conversation,resume FROM jobs WHERE id=?", (job_id,)).fetchone()
    check_resume(db, job["conversation"], job["resume"], executor)
    if executor == "codex" and not retry:
        conversation, requested = db.execute(
            "SELECT conversation,requested_speed FROM jobs WHERE id=?", (job_id,)).fetchone()
        queued = db.execute("SELECT speed FROM next_codex_speed WHERE conversation=?", (conversation,)).fetchone()
        speed = requested or (queued[0] if queued else "inherit")
        db.execute("UPDATE jobs SET codex_speed=? WHERE id=?", (speed, job_id))
        db.execute("DELETE FROM next_codex_speed WHERE conversation=?", (conversation,))
    stamp = now_ms()
    db.execute("UPDATE jobs SET executor=?,status='running',started=?,updated=? WHERE id=?",
               (executor, stamp, stamp, job_id))
    # The worker obtains its row after this write transaction commits.
    worker = subprocess.Popen([sys.executable, str(ROOT / "dispatch_worker.py"), job_id],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=os.name != "nt",
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    db.execute("UPDATE jobs SET trace=? WHERE id=?", (json.dumps({"launch_pid": worker.pid}), job_id))


def _dispatch_receipt(db, conversation, job_id, *, replayed):
    row = db.execute("SELECT id AS dispatch_id, executor, status FROM jobs WHERE conversation=? AND id=?",
                     (conversation, job_id)).fetchone()
    return {**dict(row), "replayed": replayed}


def failed_before_launch(raw_trace):
    trace = json.loads(raw_trace)
    if trace.get("failure_stage") == "workspace":
        return True
    # Older workers recorded only Python's worktree-add exception. Restrict
    # recovery to that exact pre-launch signature; a CLI may already have written files.
    events = trace.get("events", [])
    if "workdir" in trace or len(events) != 1 or events[0].get("kind") != "commentary":
        return False
    message = events[0].get("text", "")
    return message.startswith("Command '['git', '-C', ") and "'worktree', 'add', '--detach'" in message


def prepare(conversation, job_id, prompt, cwd, mode="write", effort="medium", resume="", codex_speed=None):
    identity(conversation)
    identity(job_id)
    if codex_speed is not None and codex_speed not in CODEX_SPEEDS:
        raise ValueError("无效的 Codex 速度")
    if resume:
        identity(resume)
    if not prompt.strip() or len(prompt) > 1_000_000:
        raise ValueError("请提供有效的任务内容")
    if cwd and not pathlib.Path(cwd).is_absolute():
        raise ValueError("工作目录须为绝对路径")
    if cwd and not pathlib.Path(cwd).is_dir():
        raise ValueError("找不到任务工作目录")
    if mode not in ("write", "read-only") or effort not in ("low", "medium", "high", "xhigh"):
        raise ValueError("无效的任务模式或推理档位")
    cwd = str(pathlib.Path(cwd).resolve()) if cwd else ""
    # Version probes can start external programs. They must not hold the job ledger's write lock.
    available = [key for key in EXECUTORS if executable(key)]
    with connection(True) as db:
        spec = (conversation, prompt, cwd, mode, effort, resume)
        old = db.execute("SELECT conversation,prompt,cwd,mode,effort,resume,status,executor,trace FROM jobs WHERE id=?",
                         (job_id,)).fetchone()
        if old:
            if tuple(old[:6]) != spec:
                raise ValueError("该派单 ID 已用于其他任务；提交新一轮时请生成新的 dispatch_id")
            if old["status"] == "failed" and failed_before_launch(old["trace"]):
                if old["executor"] not in available:
                    raise ValueError(f"未找到 {old['executor']} 命令，请重试检测或改选执行器")
                start_job(db, job_id, old["executor"], retry=True)
                return _dispatch_receipt(db, conversation, job_id, replayed=False)
            if old["status"] != "pending":
                return _dispatch_receipt(db, conversation, job_id, replayed=True)
        else:
            stamp = now_ms()
            db.execute("""INSERT INTO jobs (id,conversation,prompt,cwd,mode,effort,resume,status,created,updated,requested_speed)
                          VALUES (?,?,?,?,?,?,?,'pending',?,?,?)""", (job_id, *spec, stamp, stamp, codex_speed))
        route = saved_executor(db, conversation)
        if not available:
            raise ValueError("未检测到 Codex 或 DSH，请安装并配置其中一个执行器后重试派单")
        if old and len(available) > 1:
            return _dispatch_receipt(db, conversation, job_id, replayed=True)
        if route in available:
            start_job(db, job_id, route)
        elif len(available) == 1:
            start_selected(db, conversation, available[0], job_id)
        else:
            return _dispatch_receipt(db, conversation, job_id, replayed=old is not None)
        return _dispatch_receipt(db, conversation, job_id, replayed=False)


def has_dispatched(db, conversation):
    return bool(db is not None and db.execute("SELECT 1 FROM jobs WHERE conversation=? AND started IS NOT NULL LIMIT 1",
                                              (conversation,)).fetchone()) or bool(legacy_dispatch.conversation_launches(conversation))


def saved_executor(db, conversation):
    route = db.execute("SELECT executor FROM routes WHERE conversation=?", (conversation,)).fetchone() if db is not None else None
    if route and has_dispatched(db, conversation):
        return route[0]
    return "codex" if legacy_dispatch.conversation_launches(conversation) else None


def start_selected(db, conversation, executor, job_id):
    start_job(db, job_id, executor)
    db.execute("INSERT OR REPLACE INTO routes VALUES (?,?)", (conversation, executor))


def choose(conversation, executor, job_id=""):
    identity(conversation)
    if executor not in EXECUTORS:
        raise ValueError("请选择 Codex 或 DSH")
    available = executable(executor)
    with connection(True) as db:
        if job_id:
            job = db.execute("SELECT status,executor FROM jobs WHERE conversation=? AND id=?",
                             (conversation, identity(job_id))).fetchone()
            if not job:
                raise ValueError("找不到该对话的待派任务")
            if job["status"] != "pending":
                if job["executor"] != executor:
                    raise ValueError("该任务已经派出")
                return _dispatch_receipt(db, conversation, job_id, replayed=True)
        elif db.execute("SELECT 1 FROM jobs WHERE conversation=? AND status='pending'", (conversation,)).fetchone():
            raise ValueError("请在待派任务上选择执行器")
        elif not has_dispatched(db, conversation):
            raise ValueError("首次派单时，请在弹窗中选择执行器")
        if not available:
            raise ValueError(f"未找到 {executor} 命令，请安装后重试检测")
        if job_id:
            start_selected(db, conversation, executor, job_id)
            return _dispatch_receipt(db, conversation, job_id, replayed=False)
        db.execute("INSERT OR REPLACE INTO routes VALUES (?,?)", (conversation, executor))


def set_speed(conversation, speed, job_id=""):
    identity(conversation)
    if speed not in CODEX_SPEEDS:
        raise ValueError("请选择随配置、标准或 Fast")
    with connection(True) as db:
        if job_id:
            updated = db.execute("UPDATE jobs SET requested_speed=? WHERE conversation=? AND id=? AND status='pending'",
                                 (speed, conversation, identity(job_id)))
            if not updated.rowcount:
                raise ValueError("这笔任务已经派出或不属于当前对话")
        else:
            db.execute("INSERT OR REPLACE INTO next_codex_speed VALUES (?,?)", (conversation, speed))


@lru_cache(maxsize=4)
def _configured_fast(path, stamp):
    if tomllib is None:
        return None
    try:
        with path.open("rb") as stream:
            config = tomllib.load(stream)
        profile = config.get("profiles", {}).get(config.get("profile"), {})
        return profile.get("service_tier", config.get("service_tier")) in ("priority", "fast")
    except (OSError, ValueError, AttributeError):
        return None


def configured_fast():
    path = database().parent / "config.toml"
    try:
        return _configured_fast(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        return False
    except OSError:
        return None


def overview_conversation():
    """A reopened global pane first recovers a pending dispatch, then the last dispatched job."""
    with connection() as db:
        row = db.execute("""SELECT conversation FROM jobs
            ORDER BY (status='pending') DESC, CASE WHEN status='pending' THEN created END ASC,
                     started DESC, rowid DESC LIMIT 1""").fetchone() if db is not None else None
        if row:
            return row[0]
    latest = max(legacy_dispatch.history(), key=lambda item: item.started, default=None)
    return latest.conversation if latest else ""


def context_state(conversation):
    if not conversation:
        return {}
    identity(conversation)
    route = pending = None
    next_speed = "inherit"
    with connection() as db:
        route = saved_executor(db, conversation)
        if db is not None:
            # A read-only open must also work before the first write migrates an older database.
            speed_field = "NULL"
            if db.execute("PRAGMA user_version").fetchone()[0] >= 1:
                queued = db.execute("SELECT speed FROM next_codex_speed WHERE conversation=?", (conversation,)).fetchone()
                next_speed = queued[0] if queued else "inherit"
                speed_field = "requested_speed"
            pending = db.execute(f"""SELECT id AS dispatch_id, substr(prompt,1,480) AS prompt, mode, {speed_field} AS codex_speed FROM jobs
                 WHERE conversation=? AND status='pending' ORDER BY created,rowid LIMIT 1""", (conversation,)).fetchone()
    return {"conversation_id": conversation, "next_codex_speed": next_speed, "configured_fast": configured_fast(),
            "route_executor": route,
            "pending_choice": dict(pending) if pending else None, "executors": availability()}


def reap_interrupted():
    if os.environ.get("ANTIGRAVITY_MONITOR_VERIFY_READ_ONLY") == "1":
        return
    # A closed panel does not affect its worker. Recover terminal state after a host crash.
    with connection() as db:
        if db is None:
            return
        active = db.execute("SELECT id,trace FROM jobs WHERE status='running' AND updated<?",
                            (now_ms()-15000,)).fetchall()
    for row in active:
        trace = json.loads(row["trace"])
        pid = trace.get("worker") or trace.get("launch_pid")
        if pid and not worker_alive(pid):
            for event in trace.get("events", []):
                if event.get("phase") == "waiting":
                    event["phase"] = "interrupted"
            with connection(True) as db:
                updated = db.execute("UPDATE jobs SET status='aborted',updated=?,trace=? WHERE id=? AND status='running' AND trace=?",
                           (now_ms(), json.dumps(trace, ensure_ascii=False), row["id"], row["trace"]))
                if updated.rowcount and trace.get("event_store"):
                    db.execute("""UPDATE job_events SET event=json_set(event,'$.phase','interrupted')
                                  WHERE job_id=? AND json_extract(event,'$.phase')='waiting'""", (row["id"],))


def fingerprint():
    reap_interrupted()
    try:
        st = database().stat()
        # Host transcripts and DSH request headers can arrive between worker events.
        with connection() as db:
            paths = set()
            if db is not None:
                rows = db.execute("SELECT conversation,executor,trace FROM jobs WHERE status='running' OR updated>? ORDER BY updated DESC LIMIT 200",
                                  (now_ms() - 30_000,))
                for row in rows:
                    paths.update(run_models.transcript_paths(row["conversation"]))
                    if row["executor"] == "dsh":
                        paths.update(run_models.dsh_paths(json.loads(row["trace"]).get("session_id")))
        return (st.st_mtime_ns, st.st_size, tuple(run_models.signature(path) for path in sorted(paths)))
    except FileNotFoundError:
        return (0, 0)


def job_trace(db, row):
    trace = json.loads(row["trace"])
    if trace.get("event_store"):
        events = [json.loads(r[0]) for r in db.execute(
            "SELECT event FROM job_events WHERE job_id=? ORDER BY seq", (row["id"],))]
        trace["events"] = events
        trace["files"] = [{k: change[k] for k in ("path", "kind")} for event in events
                          if event["kind"] == "file_change" for change in event["changes"]]
    return trace


def native_launches(conversation, requested, limit):
    with connection() as db:
        if db is None:
            return []
        params = []
        where = "executor='codex' AND started IS NOT NULL"
        if conversation:
            where += " AND conversation=?"
            params.append(conversation)
        if requested:
            where += " AND id=?"
            params.append(requested)
        rows = db.execute(f"""SELECT id,resume,prompt,cwd,started,status,trace FROM jobs WHERE {where}
                              ORDER BY started DESC LIMIT ?""", (*params, limit))
        result = []
        for row in rows:
            trace = json.loads(row["trace"])
            sid = trace.get("session_id") or trace.get("resume_session_id") or row["resume"]
            if sid:
                result.append(dict(from_job=True, dispatch_id=row["id"], session_id=sid, started_at=row["started"]/1000,
                                   status=row["status"], target_root=trace.get("workdir") or row["cwd"],
                                   prompt_preview=row["prompt"][:4000]))
        return result


def merge_sessions(sessions, limit, requested, repo_identity, format_time, conversation="", *, summary_only=False):
    with connection() as db:
        if db is None:
            return
        ids = {did for s in sessions for did in s.get("dispatch_ids", [])}
        lookup = ids | {value for value in requested if value}
        where = "status!='pending'" + (" AND conversation=?" if conversation else "")
        params = (conversation,) if conversation else ()
        columns = "*"
        if summary_only:
            columns = ("id,conversation,prompt,cwd,mode,effort,resume,executor,status,created,started,updated,"
                       "json_remove(trace,'$.events','$.files','$.pending_files') AS trace")
        rows = {r["id"]: r for r in db.execute(f"""SELECT {columns} FROM jobs WHERE {where}
                ORDER BY (status='running') DESC, started DESC LIMIT ?""", (*params, limit))}
        for did in lookup - rows.keys():
            row = db.execute(f"SELECT {columns} FROM jobs WHERE {where} AND id=?", (*params, did)).fetchone()
            if row:
                rows[did] = row
        traces = {did: (json.loads(row["trace"]) if summary_only else job_trace(db, row)) for did, row in rows.items()}
    for s in sessions:
        for t in s["turns"]:
            row = rows.get(t.get("dispatch_id"))
            if row:
                t.update(executor=row["executor"], conversation_id=row["conversation"])
                trace = traces[row["id"]]
                if row["executor"] == "codex" and not t.get("final_message") and trace.get("final_message"):
                    t["final_message"] = trace["final_message"]
                t.update(run_models.labels(row, trace))
                if trace.get("workspace_kind"):
                    t["workspace_kind"] = trace["workspace_kind"]
                if row["status"] in ("failed", "aborted") or (row["status"] == "completed" and t.get("status") == "running"):
                    status = "aborted" if t.get("status") == "aborted" else row["status"]
                    t.update(status=status, ended_fmt=format_time(row["updated"]))
                    if t.get("started_ms"):
                        t["duration_s"] = max(0, row["updated"] - t["started_ms"]) / 1000
                    for event in t.get("events", []):
                        if event.get("phase") == "waiting":
                            event["phase"] = "interrupted"

                if row["executor"] == "codex" and "codex_speed" in row.keys():
                    t.setdefault("codex_speed", row["codex_speed"])
                    # CLI item IDs cover the full command lifecycle. Rollouts also
                    # report the same completed commands, often with different IDs.
                    commands = [e for e in trace.get("events", []) if e["kind"] == "command"]
                    if commands:
                        others = [e for e in t["events"] if e["kind"] != "command"]
                        t["events"] = sorted(others + commands, key=lambda e: e.get("started_ms") or 0)
                        t["cmd_count"] = len(commands)
        if s["turns"] and s["turns"][-1].get("conversation_id"):
            s["conversation_id"] = s["turns"][-1]["conversation_id"]
            if "status" in s["turns"][-1]:
                s["status"] = s["turns"][-1]["status"]
    for did, row in rows.items():
        if did in ids:
            continue
        trace = traces[row["id"]]
        cwd = trace.get("workdir") or row["cwd"]
        project_key, project_root, project, _ = repo_identity(cwd)
        started, updated, status = row["started"], row["updated"], row["status"]
        events = trace.get("events", [])
        turn = dict(turn_id=did, dispatch_id=did, conversation_id=row["conversation"], executor=row["executor"],
                    native_session_id=trace.get("resume_session_id") or trace.get("session_id", ""), model=trace.get("model", ""), effort=row["effort"] if row["executor"] == "codex" else "",
                    cwd=cwd, workspace_kind=trace.get("workspace_kind"), prompt=row["prompt"], final_message=trace.get("final_message", ""), status=status,
                    started_ms=started, started_fmt=format_time(started), ended_fmt=format_time(updated) if status != "running" else "",
                    last_event_ms=trace.get("last_event_ms"), duration_s=(updated-started)/1000 if status != "running" else None,
                    events=events, files=trace.get("files", []), cmd_count=sum(e["kind"] == "command" and e.get("is_shell", True) for e in events), tokens=None)
        if row["executor"] == "codex" and "codex_speed" in row.keys():
            turn["codex_speed"] = row["codex_speed"]
        turn.update(run_models.labels(row, trace))
        sessions.append(dict(session_id=did, dispatch_ids=[did], direction="ag_to_" + row["executor"], conversation_id=row["conversation"], executor=row["executor"],
                             cwd=cwd, project=project, project_root=project_root, project_key=project_key,
                             model=turn["model"], effort=turn["effort"], updated_ms=started if status == "running" else updated,
                             updated_fmt=format_time(updated), status=status, turns=[turn], tokens_used=0))
