"""Read one routed dispatch without building the dashboard or returning its event log."""
import hashlib
import json
from contextlib import nullcontext

import dashboard_server
import routing
import run_models


def _job(conversation, dispatch_id, db=None):
    with (nullcontext(db) if db is not None else routing.connection()) as db:
        if db is not None:
            # Old installations can still have a pre-model-schema job table.
            version = db.execute("PRAGMA user_version").fetchone()[0]
            launch = "launch_codex_model" if version >= 3 else "NULL"
            attempt = "attempt_id" if version >= 6 else "NULL"
            lineage = routing.lineage_columns(version)
            registered = "native_session_id," if version >= 9 else ""
            interaction = "interaction_revision" if version >= 9 else "0"
            native_fields = "native_turn_id,native_rollout_path" if version >= 9 else "NULL AS native_turn_id,NULL AS native_rollout_path"
            row = db.execute(f"""SELECT executor,status,cwd,started,updated,{native_fields},{lineage},{launch} AS launch_model,
                {attempt} AS attempt_id, json_extract(trace,'$.handoff_from') AS handoff_from,
                json_extract(trace,'$.workdir') AS workdir, json_extract(trace,'$.model') AS trace_model,
                coalesce({registered}json_extract(trace,'$.session_id'),'') AS session_id,
                {interaction} AS interaction_revision,
                coalesce(json_extract(trace,'$.worker'), json_extract(trace,'$.launch_pid')) AS pid,
                substr(json_extract(trace,'$.final_message'),1,4001) AS reply,
                substr(json_extract(trace,'$.events[#-1].text'),1,600) AS last_note,
                json_extract(trace,'$.event_store') AS journal
                FROM jobs WHERE id=? AND conversation=?""", (dispatch_id, conversation)).fetchone()
            if row:
                job = dict(row)
                job.update(routing.interaction_snapshot(db, dispatch_id, job["attempt_id"], version))
                if job["status"] == "failed" and job["journal"]:
                    note = db.execute("""SELECT substr(json_extract(event,'$.text'),1,600) FROM job_events
                        WHERE job_id=? AND json_extract(event,'$.kind')='commentary'
                        ORDER BY seq DESC LIMIT 1""", (dispatch_id,)).fetchone()
                    if note:
                        job["last_note"] = note[0]
                return job
    raise ValueError("当前对话找不到这笔派单，请核对派单编号。")


def _codex_turn(job, dispatch_id, db=None):
    sid = job["session_id"]
    for thread in dashboard_server.collect_exec_threads(0, [sid], scan_sessions=False, owned={sid: job["native_rollout_path"]}):
        if thread["session_id"] != sid or not thread["rollout_path"]:
            continue
        turns = dashboard_server.parse_rollout(thread["rollout_path"], summary_only=True)
        if job["native_turn_id"]:
            return next((t for t in turns if t["turn_id"] == job["native_turn_id"]), None)
        candidates = [t for t in turns if job["started"] <= (t.get("started_ms") or 0) <= job["updated"]
                      and (t["status"] not in ("completed", "aborted", "failed") or t["status"] == job["status"])]
        if not candidates:
            return None
        with (nullcontext(db) if db is not None else routing.connection()) as db:
            row = db.execute("SELECT prompt FROM jobs WHERE id=? AND started=?", (dispatch_id, job["started"])).fetchone() if db else None
            if not row:
                return None
            prompt = dashboard_server.strip_discipline_footer(row[0])
            matches = [t for t in candidates if not t["prompt"] or t["prompt"] == prompt]
            if len(matches) != 1:
                return None
            turn = matches[0]
            # Two workers can resume the same native session at once. A timestamp
            # alone (or an identical prompt) cannot attribute this turn to either one.
            registered = " OR native_session_id=:sid" if db.execute("PRAGMA user_version").fetchone()[0] >= 9 else ""
            peers = db.execute(f"""SELECT prompt FROM jobs WHERE id<>:dispatch AND executor='codex'
                AND started<=:start AND (updated>=:start OR status='running')
                AND (resume=:sid OR json_extract(trace,'$.session_id')=:sid{registered})""",
                {"dispatch": dispatch_id, "start": turn["started_ms"], "sid": sid})
            if any(not turn["prompt"] or dashboard_server.strip_discipline_footer(peer[0]) == prompt for peer in peers):
                return None
            return turn


def summary(conversation, dispatch_id, *, db=None):
    routing.identity(conversation)
    routing.identity(dispatch_id)
    job = _job(conversation, dispatch_id, db)
    if (job["status"] == "running" and job["pid"] and routing.now_ms() - job["updated"] > 15000
            and not routing.worker_alive(job["pid"])):
        # A worker may have committed its final state between the read and PID check.
        latest = _job(conversation, dispatch_id, db)
        if latest == job:
            latest["status"] = "aborted"
        job = latest
    terminal = job["status"] in ("completed", "aborted", "failed")
    model = job["trace_model"] if job["executor"] == "dsh" else None
    source = "recorded" if model else None
    reply = job["reply"] or ""
    if terminal and job["session_id"] and job["started"]:
        if job["executor"] == "codex":
            turn = _codex_turn(job, dispatch_id, db)
            if turn:
                model = turn.get("model") or None
                source = "recorded" if model else None
                reply = reply or turn.get("final_message") or ""
        elif job["executor"] == "dsh" and not model:
            model = run_models.dsh(job, {"session_id": job["session_id"]})[0] or None
            source = "recorded" if model else None
    if not model and job["launch_model"] and job["executor"] == "codex":
        model, source = job["launch_model"], "launch"
    native = job["session_id"] or None
    result = dict(dispatch_id=dispatch_id, conversation_id=conversation, status=job["status"], executor=job["executor"],
                  parent_dispatch_id=job["parent_dispatch_id"], origin=job["origin"],
                  attempt_id=job["attempt_id"], native_session_id=native, resume_session_id=native,
                  can_resume=bool(native), resume_unavailable_reason=None if native else "尚未收到执行器的原生会话 ID",
                  handoff_from=job["handoff_from"] if native and native != job["handoff_from"] else None,
                  model=model, model_source=source, workdir=job["workdir"] or job["cwd"] or None,
                  updated_ms=job["updated"])
    pending = job["pending_questions"]
    result.update(interaction_revision=job["interaction_revision"], interaction_state="awaiting_user" if pending else job["status"],
                  pending_questions=pending, pending_question=pending[0] if pending else None,
                  latest_question_reply=job["latest_question_reply"])
    if terminal:
        result["final_message"] = reply[:4000]
        if len(reply) > 4000:
            result["truncated"] = True
        if job["status"] == "failed" and job["last_note"]:
            result["error_detail"] = job["last_note"]
    result["revision"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result
