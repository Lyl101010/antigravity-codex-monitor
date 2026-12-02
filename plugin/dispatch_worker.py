"""Run one claimed dispatch outside the lifetime of its MCP panel."""
from contextlib import ExitStack, nullcontext
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import dsh_control
import dsh_file_changes
import dispatch_workspace
import workspace_names
import dsh_groups
import routing
import run_models


CODEX_MODEL = os.environ.get("ANTIGRAVITY_MONITOR_CODEX_MODEL", "").strip()


def launch_model(job):
    # Use the dispatch snapshot even if the panel or environment has since changed.
    if "codex_model_source" in job.keys() and job["codex_model_source"]:
        return job["launch_codex_model"] if job["codex_model_source"] != "cli" else None
    # Older running jobs may predate model snapshots.
    return CODEX_MODEL


class EventJournal(list):
    """Keep the live view in order and write only appended or changed entries."""
    def __init__(self):
        super().__init__()
        self.saved_length = 0
        self.changed = set()

    def persist(self, db, job_id):
        if len(self) < self.saved_length:
            db.execute("DELETE FROM job_events WHERE job_id=? AND seq>=?", (job_id, len(self)))
        indices = self.changed | set(range(self.saved_length, len(self)))
        db.executemany("INSERT OR REPLACE INTO job_events VALUES (?,?,?)",
                       ((job_id, i, json.dumps(self[i], ensure_ascii=False)) for i in indices if i < len(self)))


def edit_event(events, index):
    if isinstance(events, EventJournal):
        events.changed.add(index)
    return events[index]


def save(job, trace, status="running"):
    events = trace.get("events")
    data = trace
    with routing.connection(True) as db:
        if isinstance(events, EventJournal):
            events.persist(db, job["id"])
            data = {k: v for k, v in trace.items() if k not in ("events", "pending_files", "files")}
            data["event_store"] = True
        db.execute("UPDATE jobs SET status=?,updated=?,trace=? WHERE id=?",
                   (status, routing.now_ms(), json.dumps(data, ensure_ascii=False), job["id"]))
    if isinstance(events, EventJournal):
        events.saved_length = len(events)
        events.changed.clear()


def project_event(trace, record, stamp):
    kind = record.get("type")
    if kind == "session":
        trace["session_id"] = record.get("sessionId", "")
    elif kind == "tool_call":
        call_id = record.get("callId")
        if not call_id:
            return False
        args = record.get("input") or {}
        tool = str(record.get("tool", "tool"))
        args = args if isinstance(args, dict) else {}
        command = args.get("command")
        file_path = args.get("file_path")
        if tool in ("edit", "write", "apply_patch"):
            trace.setdefault("pending_files", {})[call_id] = {"input": args, "truncated": bool(record.get("truncated"))}
        trace["events"].append(dict(kind="command", call_id=call_id, tool=tool,
                                    cmd=command or (f"{tool} {file_path}" if file_path else tool), is_shell=isinstance(command, str), started_ms=stamp, phase="waiting",
                                    ts="", exit_code=None, duration_s=None, output=""))
    elif kind == "monitor_file_changes":
        pending = trace.get("pending_files", {}).get(record.get("callId"))
        if pending is not None and trace.get("session_id") == record.get("sessionId") and isinstance(record.get("changes"), list):
            pending["committed"] = record["changes"]
        return False  # Publish with the corresponding ordinary headless receipt.
    elif kind == "tool_result":
        events = trace["events"]
        event = next((edit_event(events, i) for i in range(len(events)-1, -1, -1)
                      if events[i].get("call_id") == record.get("callId") and events[i].get("phase") == "waiting"), None)
        if event is None:
            return False
        output = record.get("result") or ""
        if not isinstance(output, str):
            output = json.dumps(output, ensure_ascii=False)
        code = record.get("exit_code")
        if not isinstance(code, int) or isinstance(code, bool):
            marker = re.search(r"(?:^|\n)\[exit code: (-?\d+)\]\s*$", output)
            code = int(marker[1]) if marker else None
        failed = record.get("status") == "error"
        event.update(output=output or str((record.get("error") or {}).get("code", "")), exit_code=code,
                     phase="error" if failed else "returned", duration_s=round((stamp-event["started_ms"])/1000, 1))
        pending = trace.get("pending_files", {}).pop(event["call_id"], None)
        if pending and not failed and code in (None, 0):
            changes = dsh_file_changes.confirmed(pending, event["tool"], output, trace.get("workdir"), record.get("truncated"))
            if changes:
                trace["events"].append({"kind": "file_change", "ts": "", "changes": changes})
                trace.setdefault("files", []).extend({"path": row["path"], "kind": row["kind"]} for row in changes)
    elif kind == "text" and record.get("text"):
        trace["events"].append(dict(kind="commentary", ts="", text=str(record["text"])))
    elif kind == "final":
        trace["final_message"] = record.get("text") or ""
        trace["reason"] = (record.get("reason") or {}).get("kind")
        if trace["events"] and trace["events"][-1].get("text") == trace["final_message"]:
            trace["events"].pop()
    elif kind == "error":
        trace["events"].append(dict(kind="commentary", ts="", text=record.get("message") or "DSH 执行失败"))
    elif kind != "status":
        return False
    # Opening a Session alone is not an execution step.
    if kind != "session":
        trace["last_event_ms"] = stamp
    return True


def dsh_command(cwd, env):
    cli = routing.executable("dsh")
    if not cli:
        raise ValueError("找不到 DSH 启动程序")
    shim = Path(cli)
    if os.name == "nt" and shim.suffix.lower() in (".cmd", ".bat"):
        # Invoke the entry point of the bundled Windows shim without passing cwd through cmd.exe.
        if shim.as_posix().lower().endswith("/resources/runtime/cli/bin/dsh.cmd"):
            resources = shim.parents[3]
            electron = resources.parent / "DeepSeek Harness.exe"
            archive = resources / "app.asar"
            if electron.is_file() and archive.is_file():
                env["ELECTRON_RUN_AS_NODE"] = "1"
                entry = archive / "dsh/node_modules/@deepseek-ai/dsh-desktop-host/lib/cli.js"
                return [str(electron), "--expose-internals", str(entry)]
        if str(cwd).startswith("\\\\"):
            raise ValueError("当前 DSH 批处理启动器无法在 UNC 工作目录运行，请使用原生可执行文件")
    return [cli]


def run_dsh(job, trace, diagnostics, control=None):
    cwd = dispatch_workspace.workspace_path(job["cwd"])
    env = {**routing.codex_environment(), "ANTIGRAVITY_MONITOR_DSH_EFFORT": job["effort"]}
    sandbox = routing.dispatch_sandbox(job["mode"])
    args = [*dsh_command(cwd, env), "headless"]
    if os.environ.get("ANTIGRAVITY_MONITOR_DSH_STORED_AUTH") == "1":
        args += ["--patch", str(routing.ROOT / "dsh-stored-auth.yml")]
    args += ["--patch", str(routing.ROOT / "dsh-effort.yml")]
    args += ["--json", "--permission-mode",
             "danger-full-access" if sandbox == "full-access" else sandbox, "--approval-policy", "never"]
    if job["resume"]:
        args += ["--session-id", job["resume"]]
    with tempfile.TemporaryFile() as task, (nullcontext(control) if control else dsh_control.live_run()) as (_, flag):
        task.write(job["prompt"].encode("utf-8"))
        task.seek(0)
        if flag.stat().st_size:
            return "aborted"
        with subprocess.Popen(dsh_control.command([*args, "-"], flag), stdin=task, stdout=subprocess.PIPE, stderr=diagnostics, cwd=cwd,
                              env=env, start_new_session=os.name != "nt",
                              encoding="utf-8", errors="replace",
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child, dsh_control.watch(child, flag) as stopped:
            for line in child.stdout:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and record.get("type") == "session":
                    actual = record.get("cwd")
                    try:
                        correct = isinstance(actual, str) and cwd.samefile(actual)
                    except OSError:
                        correct = False
                    if not correct:
                        raise ValueError(f"DSH 启动目录与派单不符：期望 {cwd}，实际 {actual}")
                if isinstance(record, dict) and project_event(trace, record, routing.now_ms()):
                    save(job, trace)
                    if record.get("type") == "session" and job.get("conversation"):
                        try:
                            names = workspace_names.WorkspaceNames([job["conversation"]])
                            title = names.for_dispatch(job["conversation"], cwd, job["prompt"])
                            dsh_groups.enqueue(trace["session_id"], cwd, title)
                            names.sync_title(cwd, title)
                        except OSError as error:
                            trace["events"].append(dict(kind="commentary", ts="", text=f"DSH 工作区登记失败：{error}"))
            code = child.wait()
    if stopped.is_set() or trace.get("reason") in ("aborted", "cancelled"):
        return "aborted"
    return "completed" if code == 0 and trace.get("reason") == "completed" else "failed"


def project_codex_command(trace, record, stamp):
    kind = record.get("type")
    item = record.get("item") or {}
    if kind not in ("item.started", "item.updated", "item.completed") or not isinstance(item, dict) or item.get("type") != "command_execution":
        return False
    call_id = item.get("id")
    if not call_id:
        return False
    events = trace["events"]
    command = next((edit_event(events, i) for i in range(len(events)-1, -1, -1) if events[i].get("call_id") == call_id), None)
    saw_start = command is not None
    if command is None:
        command = dict(kind="command", call_id=call_id, is_shell=True, cmd=item.get("command") or "",
                       ts="", started_ms=stamp, phase="waiting", exit_code=None, duration_s=None, output="")
        events.append(command)
    elif command["phase"] != "waiting":
        return False
    output = str(item.get("aggregated_output") or "")
    if output:
        command["output"] = output[:4000] + ("\n... (truncated)" if len(output) > 4000 else "")
    if kind == "item.completed":
        code = item.get("exit_code")
        state = item.get("status")
        phase = ("interrupted" if state in ("cancelled", "interrupted", "aborted") else
                 "error" if state in ("failed", "declined") or code not in (0, None) else "returned")
        command.update(phase=phase, exit_code=code, duration_s=(stamp-command["started_ms"])/1000 if saw_start else None)
    return True


def run_codex(job, trace, diagnostics):
    cli = routing.executable("codex")
    if not cli:
        raise ValueError("找不到 Codex 启动程序")
    windows = os.name == "nt"
    script = routing.ROOT / "scripts" / ("run-codex.ps1" if windows else "run-codex.sh")
    args = (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
            if windows else ["bash", str(script)])
    with tempfile.TemporaryDirectory() as folder:
        prompt = Path(folder)/"prompt.txt"
        prompt.write_text(job["prompt"], encoding="utf-8")
        for win, unix, value in [("-CodexPath", "--codex-path", cli),
                                 ("-DispatchId", "--dispatch-id", job["id"]), ("-TargetPath", "--target-path", job["cwd"]),
                                 ("-Model", "--model", launch_model(job)), ("-Speed", "--speed", job["codex_speed"]),
                                 ("-Sandbox", "--sandbox", routing.dispatch_sandbox(job["mode"])),
                                 ("-Mode", "--mode", job["mode"]), ("-Effort", "--effort", job["effort"]),
                                 ("-PromptFile", "--prompt-file", str(prompt)), ("-ResumeSessionId", "--resume", job["resume"])]:
            if value:
                args += [win if windows else unix, value]
        args.append("-InPlace" if windows else "--in-place")
        with subprocess.Popen(args, cwd=job["cwd"], stdout=subprocess.PIPE, stderr=diagnostics,
                              env={**routing.codex_environment(), "ANTIGRAVITY_MONITOR_PYTHON": sys.executable, "AGCM_WORKER_PID": str(os.getpid())},
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
            error_message = ""
            for line in child.stdout:
                if not line.startswith(b"{"):
                    continue
                try:
                    record = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                if isinstance(record, dict) and record.get("type") in ("turn.failed", "error"):
                    error = record.get("error") or record
                    message = error.get("message") if isinstance(error, dict) else error
                    if isinstance(message, str) and message.strip():
                        error_message = message.strip()[-1600:]
                if isinstance(record, dict) and record.get("type") == "thread.started" and record.get("thread_id"):
                    trace["session_id"] = record["thread_id"]
                    save(job, trace)
                if isinstance(record, dict) and record.get("type") == "item.completed":
                    item = record.get("item")
                    if (isinstance(item, dict) and item.get("type") == "agent_message"
                            and item.get("phase") != "commentary" and isinstance(item.get("text"), str) and item["text"]):
                        trace["final_message"] = item["text"]
                        save(job, trace)
                stamp = routing.now_ms()
                if isinstance(record, dict) and project_codex_command(trace, record, stamp):
                    trace["last_event_ms"] = stamp
                    save(job, trace)
            code = child.wait()
            if code:
                trace["events"].append(dict(kind="commentary", ts="",
                    text=error_message or f"Codex CLI 退出，状态码 {code}。"))
    if code in (130, 137, 143, -1073741510, 3221225786) or code < 0:
        return "aborted"
    return "completed" if code == 0 else "failed"


def dsh_handoff(job, trace):
    # DSH binds a native session to its original cwd. Start its writable successor in the
    # checkout with the conversation's prior prompts and answers, without editing DSH history.
    recent = []
    remaining = 64_000
    with routing.connection() as db:
        turns = db.execute("""SELECT prompt, json_extract(trace,'$.final_message') AS reply FROM jobs
            WHERE conversation=? AND executor='dsh' AND json_extract(trace,'$.session_id')=?
            ORDER BY started DESC, rowid DESC""", (job["conversation"], job["resume"]))
        for turn in turns:
            entry = f"任务\n{turn['prompt']}\n回复\n{turn['reply'] or ''}"
            if len(entry) > remaining:
                recent.append("（较早内容已省略）" + entry[len(entry) - remaining:])
                break
            recent.append(entry)
            remaining -= len(entry) + 2
            if remaining <= 0:
                break
    history = "\n\n".join(reversed(recent))
    trace["handoff_from"] = job["resume"]
    trace["events"].append(dict(kind="commentary", ts="", text="已在 Git 工作副本新开 DSH 会话，接续原会话的任务和回复。"))
    prompt = f"以下是原会话记录。本轮在当前 Git 工作副本内工作，历史项目路径对应副本中的同一位置。\n{history}\n\n本轮任务\n{job['prompt']}"
    return dict(job, resume="", prompt=prompt)


def main(job_id):
    with routing.connection(True) as db:
        job = db.execute("SELECT * FROM jobs WHERE id=? AND status='running'", (job_id,)).fetchone()
        launch_pids = {os.getpid()}
        if os.name == "nt" and sys.prefix != sys.base_prefix:
            # The Windows venv redirector can be the process returned by Popen.
            launch_pids.add(os.getppid())
        if not job or json.loads(job["trace"]).get("launch_pid") not in launch_pids:
            return
        db.execute("UPDATE jobs SET trace=? WHERE id=?", (json.dumps({"worker": os.getpid()}), job_id))
    trace = {"events": EventJournal(), "worker": os.getpid()}
    with tempfile.TemporaryFile() as diagnostics, ExitStack() as resources:
        try:
            if job["executor"] == "dsh":
                control = resources.enter_context(dsh_control.live_run())
                trace["dsh_control"] = control[0]
                save(job, trace)
            native_dir = None
            if job["resume"] and job["mode"] == "write":
                requested = dispatch_workspace.workspace_path(job["cwd"]).resolve() if job["cwd"] else None
                native_dir = dispatch_workspace.previous_directory(job, dispatch_workspace.scratch_root(), requested) or requested
            workdir = str(dispatch_workspace.working_directory(job, resume_directory=native_dir))
            trace["workdir"] = workdir
            if Path(workdir).is_relative_to(dispatch_workspace.scratch_root() / "worktrees"):
                trace["workspace_kind"] = "worktree"
            if native_dir and native_dir != Path(workdir):
                trace["source_workdir"] = str(native_dir)
                if job["executor"] == "dsh":
                    job = dsh_handoff(job, trace)
            save(job, trace)
            job = dict(job, cwd=workdir)
            if job["executor"] == "dsh":
                status = run_dsh(job, trace, diagnostics, control)
            else:
                status = run_codex(job, trace, diagnostics)
            if status == "failed":
                diagnostics.seek(max(0, diagnostics.seek(0, 2)-1600))
                message = diagnostics.read().decode("utf-8", errors="replace").strip()
                if message:
                    trace["events"].append(dict(kind="commentary", ts="", text=message))
        except Exception as exc:
            if "workdir" not in trace:
                trace["failure_stage"] = "workspace"
            trace["events"].append(dict(kind="commentary", ts="", text=str(exc)))
            status = "failed"
        for i, event in enumerate(trace["events"]):
            if event.get("phase") == "waiting":
                edit_event(trace["events"], i)["phase"] = "interrupted"
        trace.pop("dsh_control", None)
        try:
            trace.update(run_models.labels(job, trace))
        finally:
            save(job, trace, status)


if __name__ == "__main__":
    main(sys.argv[1])
