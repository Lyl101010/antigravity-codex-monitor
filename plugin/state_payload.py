"""Size-limited monitor snapshots shared by the MCP resource and local web preview."""
import json

MAX_PAYLOAD_BYTES = 750_000


def _dispatch_matches(session, dispatch_id):
    return bool(dispatch_id and (
        session.get("session_id") == dispatch_id or dispatch_id in session.get("dispatch_ids", [])
        or any(t.get("dispatch_id") == dispatch_id for t in session.get("turns", []))
    ))


def _session_priority(session, session_id, dispatch_id):
    if _dispatch_matches(session, dispatch_id):
        return 3
    if session_id and session.get("session_id") == session_id:
        return 2
    return int(session.get("status") == "running")


def _payload_size(payload):
    return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _fit_state(state, max_bytes, session_id="", dispatch_id=""):
    try:
        size = _payload_size(state)
    except UnicodeEncodeError:
        state = json.loads(json.dumps(state, ensure_ascii=False).encode("utf-8", errors="replace"))
        size = _payload_size(state)
    if size <= max_bytes:
        return state

    sessions = state.get("sessions", [])
    minimum = _payload_size({**state, "sessions": []})
    if minimum > max_bytes:
        raise ValueError("Dashboard payload exceeds its byte budget")
    for sess in sessions:
        for turn in sess.get("turns", []):
            for ev in turn.get("events", []):
                if ev.get("kind") == "command" and len(ev.get("output", "")) > 800:
                    ev["output"] = ev["output"][:800] + "\n... (trimmed)"
                elif ev.get("kind") == "file_change":
                    for ch in ev.get("changes", []):
                        if len(ch.get("diff", "")) > 2000:
                            ch["diff"] = ch["diff"][:2000] + "\n... (trimmed)"
    sizes = [_payload_size(s) + 2 for s in sessions]
    size = minimum + sum(sizes) - 2
    kept = set(range(len(sessions)))
    for index in sorted(kept, key=lambda i: (_session_priority(sessions[i], session_id, dispatch_id), -i)):
        if size <= max_bytes or len(kept) == 1:
            break
        kept.remove(index)
        size -= sizes[index]
    state["sessions"] = [s for i, s in enumerate(sessions) if i in kept]
    if _payload_size(state) <= max_bytes:
        return state

    session = state["sessions"][0]
    turns = session.get("turns", [])
    for record in [session, *turns]:
        for key in ("model", "model_display"):
            value = record.get(key)
            if isinstance(value, str) and len(value) > 160:
                record[key] = value[:159] + "…"
    details = []
    for turn in turns:
        for key in ("prompt", "final_message"):
            if key in turn:
                turn[key] = turn[key][:4000]
        for field, marker in (("events", "omitted_events"), ("files", "omitted_files")):
            records = turn.get(field, [])
            if records:
                details.append((turn, field, marker, records))
                turn[field], turn[marker] = [], len(records)
    base = _payload_size(state)
    if base <= max_bytes:
        # Spend the remaining bytes on the selected turn first, then the newest turns.
        details.sort(key=lambda part: (bool(dispatch_id and part[0].get("dispatch_id") == dispatch_id),
                                       part[0].get("started_ms") or 0, part[1] == "events"), reverse=True)
        room = max_bytes - base
        for turn, field, marker, records in details:
            start = len(records)
            while start:
                cost = _payload_size(records[start-1]) + 2
                if cost > room:
                    break
                room -= cost
                start -= 1
            turn[field] = records[start:]
            if start:
                turn[marker] = start
            else:
                del turn[marker]
        return state

    if turns:
        target_turn = next((t for t in turns if dispatch_id and t.get("dispatch_id") == dispatch_id), turns[-1])
        session["turns"] = [target_turn]
        if _payload_size(state) <= max_bytes:
            return state
        for key in ("prompt", "final_message", "cwd", "started_at", "ended_at", "started_fmt", "ended_fmt"):
            if key in target_turn:
                target_turn[key] = ""
    for key in ("cwd", "project", "project_key", "project_root", "display_title", "updated_fmt"):
        if key in session:
            session[key] = ""
    if _payload_size(state) <= max_bytes:
        return state
    for record in [session, *session.get("turns", [])]:
        for key in ("model", "model_display", "effort", "dispatcher_model", "dispatcher_effort"):
            if record is not session and key in ("model", "model_display"):
                continue  # Keep native per-turn identity alongside its launcher selection.
            if key in record:
                record[key] = ""
    if _payload_size(state) <= max_bytes:
        return state
    raise ValueError("Dashboard session exceeds its byte budget")


def event_page(snapshot, session_id, turn_id, before, max_bytes):
    turn = next((t for s in snapshot["sessions"] if s["session_id"] == session_id
                 for t in s["turns"] if t["turn_id"] == turn_id), None)
    if turn is None:
        raise ValueError("找不到当前范围内的这轮任务")
    events = turn.get("events", [])
    end = min(max(0, before), len(events))
    start = max(0, end - 60)
    page = {"events": events[start:end], "start": start, "end": end}
    while len(page["events"]) > 1 and _payload_size(page) > max_bytes:
        count = max(1, len(page["events"]) // 2)
        page["events"] = page["events"][count:]
        page["start"] += count
    if _payload_size(page) > max_bytes:
        event = dict(page["events"][0])
        for key in ("output", "text", "cmd"):
            if isinstance(event.get(key), str):
                event[key] = event[key][:16000] + "…"
        if event.get("kind") == "file_change":
            event["changes"] = [dict(change, diff=change.get("diff", "")[:2000]) for change in event.get("changes", [])[:20]]
        page["events"] = [event]
        if _payload_size(page) > max_bytes:
            page["events"] = [dict(kind="commentary", ts="", text="这一条记录超过面板单次传输上限，请在本机原始日志中查看。")]
    return page
