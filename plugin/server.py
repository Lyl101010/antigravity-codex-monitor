import hashlib
import json
import os
import pathlib
import sys
import threading
import time

import routing
import dashboard_server as dashboard_server_loader
from mcp.types import CallToolResult, TextContent

try:
    from mcp.server import MCPServer as _MCPServer
except ImportError:
    try:
        from mcp.server.mcpserver import MCPServer as _MCPServer
    except ImportError:
        from mcp.server.fastmcp import FastMCP as _MCPServer

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent
APP_HTML_PATH = PLUGIN_ROOT / "ui" / "app.html"
APP_URI = "ui://antigravity-codex-monitor/app.html"
HTTP_PORT = 18423
MAX_PAYLOAD_BYTES = 750_000


def _start_embedded_http_server() -> None:
    """Keep http://127.0.0.1:18423 alive for Codex Desktop Web Preview as long as this MCP server runs."""
    try:
        server = dashboard_server_loader.ThreadingHTTPServer(
            ("127.0.0.1", HTTP_PORT), dashboard_server_loader.DashboardHandler
        )
        t = threading.Thread(target=server.serve_forever, daemon=True, name="codex-monitor-http")
        t.start()
    except OSError:
        # Port already served by another instance (e.g. Codex or Antigravity MCP server)
        pass

PANE_META = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "antigravity-codex-monitor"},
            {"type": "global", "title": "antigravity-codex-monitor"},
        ]
    },
}
APP_ONLY_META = {"ui": {"visibility": ["app"]}}

mcp = _MCPServer("antigravity-codex-monitor")


def _fingerprint(limit, session_id, dispatch_id, context=None):
    args = (session_id, dispatch_id) if session_id or dispatch_id else ()
    files = dashboard_server_loader.compute_fingerprint(*args)
    return hashlib.sha256(json.dumps([limit, session_id, dispatch_id, files, context]).encode("ascii")).hexdigest()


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
    for turn in turns:
        for key in ("prompt", "final_message"):
            if key in turn:
                turn[key] = turn[key][:4000]
        turn["events"] = []
        if "files" in turn:
            turn["files"] = []
    if _payload_size(state) <= max_bytes:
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
            if key in record:
                record[key] = ""
    if _payload_size(state) <= max_bytes:
        return state
    raise ValueError("Dashboard session exceeds its byte budget")


def _compact_state(limit: int = 15, max_bytes: int | None = None, *, session_id="", dispatch_id="",
                   fingerprint="", opened_at_ms=None, context=None) -> dict:
    args = {"include_session_id": session_id, "include_dispatch_id": dispatch_id} if session_id or dispatch_id else {}
    state = dashboard_server_loader.build_state(limit=max(0, min(limit, 200)), **args)
    state.update(context or {})
    state["write_sandbox"] = routing.dispatch_sandbox("write")
    state.update(fingerprint=fingerprint or _fingerprint(limit, session_id, dispatch_id, context), changed=True)
    if opened_at_ms is not None:
        state["opened_at_ms"] = opened_at_ms
        if session_id:
            state["focus_session_id"] = session_id
        if dispatch_id:
            state["focus_dispatch_id"] = dispatch_id
    return _fit_state(state, MAX_PAYLOAD_BYTES if max_bytes is None else max_bytes, session_id, dispatch_id)


def _state_error(exc):
    message = f"Could not load Codex state ({type(exc).__name__})."
    if isinstance(exc, ValueError) and "byte budget" in str(exc):
        message = str(exc)
    return CallToolResult(content=[TextContent(type="text", text=message)],
                          structuredContent={"error": message}, isError=True)


@mcp.tool(
    name="open_codex_monitor",
    title="antigravity-codex-monitor",
    description="Open or restore the current conversation monitor. Submit prompt and a fresh dispatch_id for each requested run, even for identical work after switching executor. Reuse an ID only to recover the same submission; check dispatch_receipt for its actual executor and status. Include cwd when available. A new conversation starts with the sole detected executor, or waits for a panel choice if both are detected. Choose effort for each dispatch or resume: low for mechanical work, medium for everyday tasks, high for difficult changes, xhigh for critical algorithms or concurrency. Optional codex_speed (fast, standard or inherit) applies to this Codex task only. Pass the current Antigravity conversation_id on submission and route changes, including inside call_mcp_tool.Arguments. The hook also binds the host conversation when available.",
    meta=PANE_META,
)
def open_codex_monitor(session_id: str = "", dispatch_id: str = "", conversation_id: str = "", prompt: str = "",
                       cwd: str = "", mode: str = "write", effort: str = "medium",
                       resume_session_id: str = "", codex_speed: str | None = None) -> CallToolResult:
    if prompt:
        return _route_result(lambda: routing.prepare(conversation_id, dispatch_id, prompt, cwd, mode,
                                                     effort, resume_session_id, codex_speed), conversation_id)
    try:
        state = _compact_state(session_id=session_id, dispatch_id=dispatch_id, opened_at_ms=int(time.time() * 1000),
                               context=routing.context_state(conversation_id) or None)
    except Exception as exc:
        return _state_error(exc)
    sessions = state.get("sessions", [])
    running = sum(1 for s in sessions if s.get("status") == "running")
    latest_model = sessions[0].get("model", "-") if sessions else "-"
    summary = f"Codex Monitor ready ({len(sessions)} session(s), {running} running, latest model: {latest_model})."
    return CallToolResult(
        content=[TextContent(type="text", text=summary)],
        structuredContent=state,
    )


@mcp.tool(
    name="get_codex_state",
    title="Poll Codex State",
    description="App-only live polling tool returning updated Codex exec sessions when fingerprint changes.",
    meta=APP_ONLY_META,
)
def get_codex_state(last_fingerprint: str = "", limit: int = 15, session_id: str = "", dispatch_id: str = "",
                    conversation_id: str = "") -> CallToolResult:
    try:
        context = routing.context_state(conversation_id or routing.overview_conversation()) or None
        fp = _fingerprint(limit, session_id, dispatch_id, context)
        if fp == last_fingerprint:
            payload = {"changed": False, "fingerprint": fp, "server_time_ms": int(time.time() * 1000)}
            if _payload_size(payload) > MAX_PAYLOAD_BYTES:
                raise ValueError("Dashboard payload exceeds its byte budget")
            return CallToolResult(content=[TextContent(type="text", text="unchanged")], structuredContent=payload)
        state = _compact_state(limit=limit, session_id=session_id, dispatch_id=dispatch_id, fingerprint=fp, context=context)
    except Exception as exc:
        return _state_error(exc)
    return CallToolResult(
        content=[TextContent(type="text", text="updated")],
        structuredContent=state,
    )


def _dispatch_message(receipt, route):
    job_id = receipt["dispatch_id"]
    executor = {"codex": "Codex", "dsh": "DSH"}.get(receipt["executor"])
    status = {"pending": "等待选择执行器", "running": "执行中", "completed": "已完成",
              "failed": "执行失败", "aborted": "已中止"}.get(receipt["status"], receipt["status"])
    actual = f"{executor} · {status}" if executor else status
    if receipt["replayed"]:
        message = f"已找到原派单 {job_id}（{actual}）。本次重复提交没有启动新任务。"
        if route:
            message += f" 本对话下一单派给 {route}。"
        return message + " 用户已要求再执行一轮时，请直接使用新的 dispatch_id 提交；仅查询或重试原请求时沿用原 ID。"
    return f"派单 {job_id}：{actual}。"


def _route_result(action, conversation_id, focus_dispatch_id=""):
    try:
        if not conversation_id:
            raise ValueError("缺少当前反重力对话的 conversation_id。请在工具参数中补上当前对话 ID 后重试；提交任务时沿用原 dispatch_id。")
        receipt = action()
        context = routing.context_state(conversation_id)
        if receipt:
            context["dispatch_receipt"] = receipt
        target = receipt["dispatch_id"] if receipt else focus_dispatch_id
        state = _compact_state(context=context, dispatch_id=target,
                               opened_at_ms=routing.now_ms() if focus_dispatch_id else None)
    except (ValueError, OSError) as exc:
        message = str(exc)
        return CallToolResult(content=[TextContent(type="text", text=message)],
                              structuredContent={"error": message}, isError=True)
    if receipt:
        message = _dispatch_message(receipt, state["route_executor"])
    else:
        message = "等待选择执行器" if state["pending_choice"] else f"后续派给 {state['route_executor']}"
    return CallToolResult(content=[TextContent(type="text", text=message)], structuredContent=state)


@mcp.tool(name="set_codex_dispatch_speed", title="设置单次 Codex 速度", meta=APP_ONLY_META,
          description="Change a pending dispatch or the next Codex dispatch in this conversation.")
def set_codex_dispatch_speed(speed: str, conversation_id: str, dispatch_id: str = "") -> CallToolResult:
    return _route_result(lambda: routing.set_speed(conversation_id, speed, dispatch_id), conversation_id)


@mcp.tool(name="confirm_monitor_dispatch", title="确认首次派单", meta=APP_ONLY_META,
          description="Start the selected pending dispatch once.")
def confirm_monitor_dispatch(dispatch_id: str, executor: str, conversation_id: str) -> CallToolResult:
    return _route_result(lambda: routing.choose(conversation_id, executor, dispatch_id), conversation_id, dispatch_id)


@mcp.tool(name="set_monitor_executor", title="更改后续执行器", meta={"ui": {"visibility": ["model", "app"]}},
          description="Set codex or dsh for future dispatches in this Antigravity conversation.")
def set_monitor_executor(executor: str, conversation_id: str = "") -> CallToolResult:
    return _route_result(lambda: routing.choose(conversation_id, executor), conversation_id)


@mcp.resource(
    APP_URI,
    name="Codex Monitor UI",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def codex_monitor_html() -> str:
    return APP_HTML_PATH.read_text(encoding="utf-8")


if __name__ == "__main__":
    if "--enable-http" in sys.argv or os.environ.get("CODEX_MONITOR_ENABLE_HTTP") == "1":
        _start_embedded_http_server()
    mcp.run()
