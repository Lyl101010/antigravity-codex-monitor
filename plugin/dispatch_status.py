"""Read one routed dispatch without building the dashboard or returning its event log."""
import dashboard_server
import routing
import run_models


def _job(conversation, dispatch_id):
    with routing.connection() as db:
        if db is not None:
            # Old installations can still have a pre-model-schema job table.
            launch = "launch_codex_model" if db.execute("PRAGMA user_version").fetchone()[0] >= 3 else "NULL"
            row = db.execute(f"""SELECT executor,status,cwd,started,updated,{launch} AS launch_model,
                json_extract(trace,'$.workdir') AS workdir, json_extract(trace,'$.model') AS trace_model,
                json_extract(trace,'$.session_id') AS session_id,
                coalesce(json_extract(trace,'$.worker'), json_extract(trace,'$.launch_pid')) AS pid,
                substr(json_extract(trace,'$.final_message'),1,4001) AS reply,
                substr(json_extract(trace,'$.events[#-1].text'),1,600) AS last_note,
                json_extract(trace,'$.event_store') AS journal
                FROM jobs WHERE id=? AND conversation=?""", (dispatch_id, conversation)).fetchone()
            if row:
                job = dict(row)
                if job["status"] == "failed" and job["journal"]:
                    note = db.execute("""SELECT substr(json_extract(event,'$.text'),1,600) FROM job_events
                        WHERE job_id=? AND json_extract(event,'$.kind')='commentary'
                        ORDER BY seq DESC LIMIT 1""", (dispatch_id,)).fetchone()
                    if note:
                        job["last_note"] = note[0]
                return job
    raise ValueError("当前对话找不到这笔派单，请核对派单编号。")


def summary(conversation, dispatch_id):
    routing.identity(conversation)
    routing.identity(dispatch_id)
    job = _job(conversation, dispatch_id)
    if (job["status"] == "running" and job["pid"] and routing.now_ms() - job["updated"] > 15000
            and not routing.worker_alive(job["pid"])):
        # A worker may have committed its final state between the read and PID check.
        latest = _job(conversation, dispatch_id)
        if latest == job:
            latest["status"] = "aborted"
        job = latest
    terminal = job["status"] in ("completed", "aborted", "failed")
    model = job["trace_model"] if job["executor"] == "dsh" else None
    source = "recorded" if model else None
    reply = job["reply"] or ""
    if terminal and job["session_id"] and job["started"]:
        if job["executor"] == "codex":
            for thread in dashboard_server.collect_exec_threads(0, [job["session_id"]], scan_sessions=False):
                if thread["session_id"] != job["session_id"] or not thread["rollout_path"]:
                    continue
                turns = dashboard_server.parse_rollout(thread["rollout_path"], summary_only=True)
                matches = [t for t in turns if job["started"] <= (t.get("started_ms") or 0) <= job["updated"]]
                if len(matches) == 1:
                    model = matches[0].get("model") or None
                    source = "recorded" if model else None
                    reply = reply or matches[0].get("final_message") or ""
        elif job["executor"] == "dsh" and not model:
            model = run_models.dsh(job, {"session_id": job["session_id"]})[0] or None
            source = "recorded" if model else None
    if not model and job["launch_model"] and job["executor"] == "codex":
        model, source = job["launch_model"], "launch"
    result = dict(dispatch_id=dispatch_id, status=job["status"], executor=job["executor"],
                  model=model, model_source=source, workdir=job["workdir"] or job["cwd"] or None,
                  updated_ms=job["updated"])
    if terminal:
        result["final_message"] = reply[:4000]
        if len(reply) > 4000:
            result["truncated"] = True
        if job["status"] == "failed" and job["last_note"]:
            result["error_detail"] = job["last_note"]
    return result
