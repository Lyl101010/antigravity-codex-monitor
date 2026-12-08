from monitor_language import localize, preferred_language, save_language
import asyncio
import hashlib
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

import dispatch_status
import event_followup
from followup_hook import receipt_filename
import model_catalog
import conversation_delete
import routing
import updates
from state_payload import _fit_state, _payload_size, event_page, turn_text_page, MAX_PAYLOAD_BYTES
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


def _panel_context(conversation, cwd=""):
    context = routing.context_state(conversation)
    if conversation and context:
        if cwd:
            context["catalog_cwd"] = cwd
        if context["executors"]["codex"]["available"] and (context["pending_choice"] or context["route_executor"] != "dsh"):
            pending = context["pending_choice"]
            context["configured_fast"] = model_catalog.configured_fast(conversation, pending["cwd"] if pending else cwd, pending)
    return context


def _fingerprint(limit, session_id, dispatch_id, context=None, conversation=""):
    args = (session_id, dispatch_id) if session_id or dispatch_id else ()
    files = (dashboard_server_loader.conversation_fingerprint(conversation, *args) if conversation
             else dashboard_server_loader.compute_fingerprint(*args))
    return hashlib.sha256(json.dumps([limit, session_id, dispatch_id, files, context]).encode("ascii")).hexdigest()


def _state_limit(limit, conversation):
    return (50 if conversation else 15) if limit is None else limit


def _compact_state(limit: int | None = None, max_bytes: int | None = None, *, session_id="", dispatch_id="",
                   fingerprint="", opened_at_ms=None, context=None, conversation="", query="", empty=False, deck_conversation="") -> dict:
    limit = _state_limit(limit, conversation)
    args = {"include_session_id": session_id, "include_dispatch_id": dispatch_id} if session_id or dispatch_id else {}
    if conversation:
        args["conversation"] = conversation
    if query:
        args["query"] = query
    state = ({"history_version": 3, "sessions": [], "pending_questions": [], "server_time_ms": routing.now_ms()} if empty
             else dashboard_server_loader.build_state(limit=max(0, min(limit, 200)), **args))
    if deck_conversation:
        dashboard_server_loader.add_conversation_tasks(state, deck_conversation, max(0, min(limit, 200)), session_id, dispatch_id)
    state.update(context or {})
    state["write_sandbox"] = routing.dispatch_sandbox("write")
    state.update(fingerprint=fingerprint or _fingerprint(limit, session_id, dispatch_id, context, conversation), changed=True)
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
    description="Open or restore the current conversation monitor. Submit prompt and a fresh dispatch_id for each requested run, even for identical work after switching executor. Reuse an ID only to recover the same submission; check dispatch_receipt for its actual executor and status. Include cwd when available. A new conversation starts with the sole detected executor, or waits for a panel choice if both are detected. Choose effort for each dispatch or resume: low for mechanical work, medium for everyday tasks, high for difficult changes, xhigh for critical algorithms or concurrency. You may request max or ultra when the selected Codex model supports it. Optional codex_speed (fast, standard or inherit) applies to this Codex task only. Omit codex_model unless the user or their explicit routing rule supplies the exact Codex model ID and overrides are enabled. For DSH dispatches, optional dsh_model (supports provider/model from list_dsh_models) sets a per-dispatch model when DSH custom policy is enabled, and optional dsh_allow_subagents dynamically enables or disables DSH subagent tools for this dispatch. Never guess an ID from speed or cost. Pass the current Antigravity conversation_id on submission and route changes, including inside call_mcp_tool.Arguments. The hook also binds the host conversation when available. Omit followup_mode for automatic follow-up: use event delivery when available and a timer otherwise, unless the installation explicitly selects timer. Follow the receipt's followup_mode and the codex-worker skill. To switch an existing dispatch, supply its ID and followup_mode without a prompt. Event mode delivers via the enabled Monitor sidecar without scheduling or rearming. Timer mode uses a host one-shot schedule.",
    meta=PANE_META,
)
def open_codex_monitor(session_id: str = "", dispatch_id: str = "", conversation_id: str = "", prompt: str = "",
                       cwd: str = "", mode: str = "write", effort: str = "medium",
                       resume_session_id: str = "", codex_speed: str | None = None,
                       codex_model: str | None = None, followup_mode: str = "",
                       dsh_model: str | None = None, dsh_allow_subagents: bool | None = None) -> CallToolResult:
    if followup_mode not in ("", "auto", "timer", "event"):
        return _state_error(ValueError("followup_mode must be auto, timer or event"))
    if prompt:
        return _route_result(lambda: routing.prepare(conversation_id, dispatch_id, prompt, cwd, mode,
                                                     effort, resume_session_id, codex_speed, codex_model,
                                                     followup_mode=followup_mode, dsh_model=dsh_model,
                                                     dsh_allow_subagents=dsh_allow_subagents),
                             conversation_id, cwd=cwd, followup_mode=event_followup.requested_mode(followup_mode))
    if followup_mode:
        try:
            state = event_followup.switch(conversation_id, dispatch_id, followup_mode)
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(state))], structuredContent=state)
        except (ValueError, OSError, sqlite3.Error) as exc:
            return _state_error(exc)
    try:
        context = _panel_context(conversation_id, cwd)
        state = _compact_state(session_id=session_id, dispatch_id=dispatch_id, opened_at_ms=int(time.time() * 1000),
                               context=context or None, conversation=conversation_id, empty=not conversation_id)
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


@mcp.tool(name="continue_monitor_dispatch", title="回复并继续 / Reply and continue", meta={"ui": {"visibility": ["model", "app"]}},
          description="Continue a finished dispatch in its native session and original executor. Multiple replies on the same dispatch or session are supported, including switching dsh_model or dsh_allow_subagents on retry. Reuse the child dispatch_id when retrying the same reply.")
def continue_monitor_dispatch(parent_dispatch_id: str, reply: str, dispatch_id: str = "", conversation_id: str = "",
                              expected_parent_revision: str = "", origin: str = "agent", effort: str | None = None,
                              codex_speed: str | None = None, codex_model: str | None = None,
                              dsh_model: str | None = None, dsh_allow_subagents: bool | None = None) -> CallToolResult:
    child = dispatch_id or uuid.uuid4().hex
    return _route_result(lambda: routing.continue_dispatch(conversation_id, parent_dispatch_id, child, reply,
        expected_parent_revision=expected_parent_revision, origin=origin, effort=effort, codex_speed=codex_speed,
        codex_model=codex_model, dsh_model=dsh_model, dsh_allow_subagents=dsh_allow_subagents),
        conversation_id, focus_dispatch_id=child)


STEER_DISPATCH_TOOL = "steer_monitor_dispatch"
if len("mcp_antigravity-codex-monitor_monitor_" + STEER_DISPATCH_TOOL) > 64:
    raise ValueError("Monitor steer dispatch tool exceeds the host name limit")


@mcp.tool(name=STEER_DISPATCH_TOOL, title="插队发送回复 / Steer running task", meta={"ui": {"visibility": ["model", "app"]}},
          description="Send a mid-turn steer (or followup) message to a running Codex or DSH dispatch. When fallback='continue' and the round has already ended, automatically continues in a child dispatch.")
def steer_monitor_dispatch(dispatch_id: str, message: str, steer_id: str = "", conversation_id: str = "",
                           delivery_mode: str = "steer", fallback: str = "continue", origin: str = "agent") -> CallToolResult:
    try:
        sid = steer_id or uuid.uuid4().hex
        receipt = routing.submit_steer(conversation_id, dispatch_id, sid, message,
                                       delivery_mode=delivery_mode, fallback=fallback, origin=origin)
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(receipt, ensure_ascii=False))],
                              structuredContent={"steer_receipt": receipt})
    except (ValueError, OSError, sqlite3.Error) as exc:
        return CallToolResult(content=[TextContent(type="text", text=str(exc))],
                              structuredContent={"error": str(exc), "code": getattr(exc, "code", "steer_failed")},
                              isError=True)


QUESTION_REPLY_TOOL = "reply_to_monitor_question"
if len("mcp_antigravity-codex-monitor_monitor_" + QUESTION_REPLY_TOOL) > 64:
    raise ValueError("Monitor question reply tool exceeds the host name limit")


@mcp.tool(name=QUESTION_REPLY_TOOL, title="提交本单回答 / Submit task answer", meta={"ui": {"visibility": ["model", "app"]}},
          description="Submit the user's own answers to an open Monitor question. Reuse reply_id for retries. Never select options or approve on the user's behalf.")
def reply_to_monitor_question(dispatch_id: str, question_id: str, reply_id: str, answers: dict | list,
                              conversation_id: str = "", attempt_id: str = "",
                              expected_question_revision: int | None = None, origin: str = "agent") -> CallToolResult:
    try:
        receipt = routing.submit_question_reply(conversation_id, dispatch_id, question_id, reply_id, answers,
            attempt_id=attempt_id, expected_question_revision=expected_question_revision, origin=origin)
        return CallToolResult(content=[TextContent(type="text", text=receipt["delivery_state"])],
                              structuredContent={"reply_receipt": receipt})
    except (ValueError, OSError, sqlite3.Error) as exc:
        return CallToolResult(content=[TextContent(type="text", text=str(exc))],
                              structuredContent={"error": str(exc), "code": getattr(exc, "code", "question_reply_failed")},
                              isError=True)


@mcp.tool(name="get_dispatch_status", title="读取本单进度 / Read task progress", meta={"ui": {"visibility": ["model", "app"]}},
          annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
          description="Read one dispatch in the current Antigravity conversation. Terminal replies default to a 4000-character summary; use final_message_offset and final_message_limit to read the full reply in segments. Use for a requested manual lookup. Scheduled follow-ups receive native plugin receipts.")
def get_dispatch_status(dispatch_id: str, conversation_id: str = "", final_message_offset: int | None = None,
                        final_message_limit: int | None = None) -> CallToolResult:
    try:
        result = dispatch_status.summary(conversation_id, dispatch_id, final_message_offset=final_message_offset,
                                         final_message_limit=final_message_limit)
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(result, ensure_ascii=False))],
                              structuredContent=result)
    except (ValueError, OSError, sqlite3.Error) as exc:
        return CallToolResult(content=[TextContent(type="text", text=str(exc))], structuredContent={"error": str(exc)}, isError=True)


@mcp.tool(
    name="get_codex_state",
    title="Poll Codex State",
    description="App-only live polling tool returning updated Codex exec sessions when fingerprint changes.",
    meta=APP_ONLY_META,
)
def get_codex_state(last_fingerprint: str = "", limit: int | None = None, session_id: str = "", dispatch_id: str = "",
                    conversation_id: str = "", all_history: bool = False, query: str = "",
                    refresh_executors: bool = False, cwd: str = "", include_conversation_tasks: bool = False) -> CallToolResult:
    try:
        if refresh_executors:
            import executables
            executables.refresh()
        cid = conversation_id or (routing.overview_conversation() if all_history else "")
        context = _panel_context(cid, cwd) or {}
        scope = "" if all_history else cid
        limit = _state_limit(limit, scope)
        query = query.strip()[:240]
        context["language"] = preferred_language()
        context["history_scope"] = "all" if all_history else "current"
        if query:
            context["history_query"] = query
        deck = cid if include_conversation_tasks and (all_history or query) else ""
        fp = _fingerprint(limit, session_id, dispatch_id, [context, deck] if deck else context, scope)
        if fp == last_fingerprint:
            payload = {"language": preferred_language(), "changed": False, "fingerprint": fp, "server_time_ms": int(time.time() * 1000)}
            if _payload_size(payload) > MAX_PAYLOAD_BYTES:
                raise ValueError("Dashboard payload exceeds its byte budget")
            return CallToolResult(content=[TextContent(type="text", text="unchanged")], structuredContent=payload)
        state = _compact_state(limit=limit, session_id=session_id, dispatch_id=dispatch_id, fingerprint=fp, context=context,
                               conversation=scope, query=query, empty=not cid and not all_history, deck_conversation=deck)
    except Exception as exc:
        return _state_error(exc)
    return CallToolResult(
        content=[TextContent(type="text", text="updated")],
        structuredContent=state,
    )


@mcp.tool(name="set_monitor_language", title="Language / 语言", meta=APP_ONLY_META,
          description="Save the local panel language selected by the user (zh-CN or en).")
def set_monitor_language(language: str) -> CallToolResult:
    try:
        result = save_language(language)
    except (OSError, ValueError) as exc:
        return CallToolResult(content=[TextContent(type="text", text=str(exc))], isError=True)
    return CallToolResult(content=[TextContent(type="text", text=language)], structuredContent=result)


async def _update_call(action, *args):
    result = await asyncio.to_thread(updates.update_result, action, *args)
    return CallToolResult(content=[TextContent(type="text", text=result.get("error") or "Monitor update status")],
                          structuredContent=result, isError=bool(result.get("error")))


@mcp.tool(name="check_monitor_update", title="检查 Monitor 正式版 / Check for Monitor releases", meta=APP_ONLY_META,
          description="Read update and migration notices without downloading or installing a package.")
async def check_monitor_update(manual: bool = False) -> CallToolResult:
    return await _update_call(updates.monitor.check, manual)


@mcp.tool(name="install_monitor_update", title="安装所选 Monitor 正式版 / Install selected Monitor release", meta=APP_ONLY_META,
          description="Install the exact release version selected by the user in the panel.")
async def install_monitor_update(version: str) -> CallToolResult:
    return await _update_call(updates.monitor.install, version)


@mcp.tool(name="dismiss_monitor_upgrade", title="关闭大版本升级提醒 / Dismiss major upgrade notice", meta=APP_ONLY_META,
          description="Acknowledge the installed major-version migration notice.")
async def dismiss_monitor_upgrade(from_version: str, to_version: str) -> CallToolResult:
    return await _update_call(updates.monitor.acknowledge, from_version, to_version)


@mcp.tool(name="cancel_monitor_dispatch", title="中止本单任务 / Stop task", meta={"ui": {"visibility": ["model", "app"]}},
          description="Cancel a running or pending Codex or DSH dispatch in the current conversation. Provide dispatch_id and conversation_id (and optional reason). Panel calls also supply run_token.")
def cancel_monitor_dispatch(dispatch_id: str, run_token: str = "", conversation_id: str = "",
                            all_history: bool = False, reason: str = "") -> CallToolResult:
    try:
        if not run_token and (all_history or not conversation_id):
            raise ValueError(localize("模型中止任务时必须提供当前 conversation_id，且不能跨对话中止"))
        scope = "" if all_history else routing.identity(conversation_id)
        result = dashboard_server_loader.stop_dispatch(dispatch_id, run_token, scope, reason=reason)
        return CallToolResult(content=[TextContent(type="text", text=localize("已请求中止该任务"))], structuredContent=result)
    except (OSError, ValueError) as exc:
        return CallToolResult(content=[TextContent(type="text", text=str(exc))], structuredContent={"error": str(exc)}, isError=True)


@mcp.tool(name="delete_monitor_chat", title="永久删除此对话 / Delete conversation permanently", meta=APP_ONLY_META,
          description="Prepare or confirm deletion of one monitor-dispatched conversation.")
async def delete_monitor_chat(dispatch_id: str, session_id: str, conversation_id: str = "",
                                      all_history: bool = False, confirmation: str = "") -> CallToolResult:
    result = await asyncio.to_thread(conversation_delete.result, dispatch_id=dispatch_id, session_id=session_id,
                                     conversation_id=conversation_id, all_history=all_history, confirmation=confirmation)
    return CallToolResult(content=[TextContent(type="text", text=result.get("error") or localize("已处理删除请求"))],
                          structuredContent=result, isError="error" in result)


@mcp.tool(name="get_monitor_events", title="读取更早执行记录 / Read earlier events", meta=APP_ONLY_META,
          description="Read a bounded page of earlier events for the selected turn.")
def get_monitor_events(session_id: str, turn_id: str, before: int, conversation_id: str = "",
                       all_history: bool = False, dispatch_id: str = "") -> CallToolResult:
    try:
        scope = "" if all_history else routing.identity(conversation_id)
        snapshot = dashboard_server_loader.build_state(1, session_id, dispatch_id, conversation=scope)
        page = event_page(snapshot, session_id, turn_id, before, MAX_PAYLOAD_BYTES)
        return CallToolResult(content=[TextContent(type="text", text="history")], structuredContent=page)
    except Exception as exc:
        return _state_error(exc)


@mcp.tool(name="get_monitor_text", title="读取完整派单或答复 / Read the full request or reply", meta=APP_ONLY_META,
          description="Read a bounded text page for the selected turn and revision.")
def get_monitor_text(session_id: str, turn_id: str, field: str, revision: str, start: int,
                     conversation_id: str = "", all_history: bool = False, dispatch_id: str = "") -> CallToolResult:
    try:
        scope = "" if all_history else routing.identity(conversation_id)
        snapshot = dashboard_server_loader.build_state(1, session_id, dispatch_id, conversation=scope)
        page = turn_text_page(snapshot, session_id, turn_id, dispatch_id, field, revision, start, MAX_PAYLOAD_BYTES)
        return CallToolResult(content=[TextContent(type="text", text="text page")], structuredContent=page)
    except Exception as exc:
        return _state_error(exc)


def _dispatch_message(receipt, route):
    job_id = receipt["dispatch_id"]
    executor = {"codex": "Codex", "dsh": "DSH"}.get(receipt["executor"])
    status = {"pending": localize("等待选择执行器"), "running": localize("执行中"), "completed": localize("已完成"),
              "failed": localize("执行失败"), "aborted": localize("已中止")}.get(receipt["status"], receipt["status"])
    actual = f"{executor} · {status}" if executor else status
    if receipt["replayed"]:
        message = localize("已找到原派单 {0}（{1}）。本次重复提交没有启动新任务。", job_id, actual)
        if route:
            message += localize(" 本对话下一单派给 {0}。", route)
        return message + localize(" 用户已要求再执行一轮时，请直接使用新的 dispatch_id 提交；仅查询或重试原请求时沿用原 ID。")
    return localize("派单 {0}：{1}。", job_id, actual)


def _route_result(action, conversation_id, focus_dispatch_id="", *, cwd="", followup_mode=""):
    try:
        if not conversation_id:
            raise ValueError(localize("缺少当前反重力对话的 conversation_id。请在工具参数中补上当前对话 ID 后重试；提交任务时沿用原 dispatch_id。"))
        routing.identity(conversation_id)
        receipt = action()
        context = _panel_context(conversation_id, cwd)
        if receipt:
            context["dispatch_receipt"] = receipt
            with routing.connection() as db:
                watched = event_followup.watched(db, receipt["dispatch_id"])
            if receipt["status"] in ("pending", "running") or receipt.get("parent_dispatch_id") or followup_mode or watched:
                context["followup_artifact"] = receipt_filename(receipt["dispatch_id"])
                context["followup_mode"] = "event" if watched else "timer"
                if not watched and followup_mode in ("auto", "event") and not receipt.get("replayed"):
                    context["followup_fallback"] = "Monitor event sidecar or App conversation status unavailable."
        target = receipt["dispatch_id"] if receipt else focus_dispatch_id
        state = _compact_state(context=context, dispatch_id=target, conversation=conversation_id,
                               opened_at_ms=routing.now_ms() if focus_dispatch_id else None)
    except (ValueError, OSError, sqlite3.Error) as exc:
        message = str(exc)
        error = {"error": message}
        if isinstance(exc, (routing.ModelPolicyError, routing.ResourceConflictError, routing.ParentRevisionError)):
            error["code"] = exc.code
            message = f"{exc.code}: {message}"
        if isinstance(exc, routing.ResourceConflictError):
            error["conflicts"] = exc.conflicts
        return CallToolResult(content=[TextContent(type="text", text=message)], structuredContent=error, isError=True)
    if receipt:
        message = _dispatch_message(receipt, state["route_executor"])
        if state.get("followup_mode") == "event":
            message += " Monitor sidecar will notify this conversation. No timer or listener command is needed."
        elif "followup_artifact" in state:
            if state.get("followup_fallback"):
                message += " " + state["followup_fallback"]
            message += localize(" 定时跟进时读取本对话的回执文件 ") + state["followup_artifact"] + "。"
    elif state["pending_choice"]:
        message = localize("等待选择执行器")
    elif state["route_executor"]:
        message = localize("后续派给 {0}", state['route_executor'])
    else:
        message = localize("设置已保存，首次派单时可选择执行器。")
    return CallToolResult(content=[TextContent(type="text", text=message)], structuredContent=state)


@mcp.tool(name="set_codex_model_policy", title="设置 Codex 模型策略 / Set Codex model policy", meta=APP_ONLY_META,
          description="Set the persistent Codex model override policy for this conversation.")
def set_codex_model_policy(policy: str, conversation_id: str, cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.save_model_settings(conversation_id, policy=policy), conversation_id, cwd=cwd)


@mcp.tool(name="set_default_codex_model", title="设置对话默认 Codex 模型 / Set the default Codex model for this chat", meta=APP_ONLY_META,
          description="Set or clear the persistent default Codex model for this conversation.")
def set_default_codex_model(model: str, conversation_id: str, cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.save_model_settings(conversation_id, model=model), conversation_id, cwd=cwd)


@mcp.tool(name="save_codex_model_settings", title="确认 Codex 模型设置 / Confirm Codex model settings", meta=APP_ONLY_META,
          description="Save the confirmed policy, default model and reasoning effort together for this conversation.")
def save_codex_model_settings(conversation_id: str, policy: str | None = None, model: str | None = None,
                              effort: str | None = None, cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.save_model_settings(conversation_id, policy=policy, model=model, effort=effort),
                         conversation_id, cwd=cwd)


@mcp.tool(name="save_dsh_model_settings", title="确认 DSH 模型设置 / Confirm DSH model settings", meta=APP_ONLY_META,
          description="Save this conversation's DSH model policy, default model, reasoning effort, and subagent permission.")
def save_dsh_model_settings(conversation_id: str, policy: str | None = None, model: str | None = None,
                            effort: str | None = None, allow_subagents: bool | None = None, cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.save_dsh_model_settings(conversation_id, policy=policy, model=model,
                                                                 effort=effort, allow_subagents=allow_subagents),
                         conversation_id, cwd=cwd)


@mcp.tool(name="save_new_chat_models", title="新对话默认模型 / New chat model defaults", meta=APP_ONLY_META,
          description="Save this executor's model settings for future conversations from the unbound panel.")
def save_new_chat_models(executor: str, policy: str | None = None, model: str | None = None,
                         effort: str | None = None, allow_subagents: bool | None = None) -> CallToolResult:
    try:
        routing.save_new_chat_models(executor, policy=policy, model=model, effort=effort, allow_subagents=allow_subagents)
        state = _panel_context("")
    except (ValueError, OSError, sqlite3.Error) as exc:
        return CallToolResult(content=[TextContent(type="text", text=str(exc))],
                              structuredContent={"error": str(exc)}, isError=True)
    return CallToolResult(content=[], structuredContent=state)


@mcp.tool(name="list_dsh_models", title="读取 DSH 模型目录 / Read DSH model catalog", meta={"ui": {"visibility": ["model", "app"]}},
          annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
          description="Read models and reasoning efforts across all registered providers from the local DSH headless provider.")
async def list_dsh_models(conversation_id: str = "", cwd: str = "") -> CallToolResult:
    try:
        models = await asyncio.to_thread(model_catalog.dsh_models, conversation_id, cwd)
        return CallToolResult(content=[TextContent(type="text", text=json.dumps({"models": models}, ensure_ascii=False))],
                              structuredContent={"models": models})
    except (ValueError, OSError, subprocess.TimeoutExpired):
        message = localize("模型目录暂不可用")
        return CallToolResult(content=[TextContent(type="text", text=message)],
                              structuredContent={"models": [], "error": message}, isError=True)


@mcp.tool(name="list_codex_models", title="读取 Codex 模型目录 / Read Codex model catalog", meta={"ui": {"visibility": ["model", "app"]}},
          annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
          description="List models and reasoning efforts for the local Codex configuration.")
async def list_codex_models(conversation_id: str = "", cwd: str = "") -> CallToolResult:
    try:
        models = await model_catalog.available_models(conversation_id, cwd)
        return CallToolResult(content=[TextContent(type="text", text=json.dumps({"models": models}, ensure_ascii=False))],
                              structuredContent={"models": models})
    except (ValueError, OSError, asyncio.TimeoutError):
        message = localize("模型目录暂不可用，可跟随配置或手动输入模型 ID。")
        return CallToolResult(content=[TextContent(type="text", text=message)],
                              structuredContent={"models": [], "error": message}, isError=True)


@mcp.tool(name="set_next_codex_effort", title="设置对话 Codex 思考强度 / Set Codex reasoning effort", meta=APP_ONLY_META,
          description="Set the reasoning effort for Codex dispatches in this conversation until changed. An empty string restores automatic selection.")
def set_next_codex_effort(effort: str, conversation_id: str, cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.save_model_settings(conversation_id, effort=effort), conversation_id, cwd=cwd)


@mcp.tool(name="set_codex_dispatch_speed", title="设置对话 Codex 速度 / Set Codex speed", meta=APP_ONLY_META,
          description="Save this conversation's Codex speed. With a pending dispatch ID, also apply it to that dispatch.")
def set_codex_dispatch_speed(speed: str, conversation_id: str, dispatch_id: str = "", cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.set_speed(conversation_id, speed, dispatch_id), conversation_id, cwd=cwd)


@mcp.tool(name="cancel_pending_dispatch", title="撤销这笔待派单 / Cancel pending task", meta=APP_ONLY_META,
          description="Withdraw this conversation's dispatch while it is still pending.")
def cancel_pending_dispatch(dispatch_id: str, conversation_id: str, cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.cancel_pending(conversation_id, dispatch_id), conversation_id, cwd=cwd)


@mcp.tool(name="confirm_monitor_dispatch", title="确认首次派单 / Confirm first dispatch", meta=APP_ONLY_META,
          description="Start the selected pending dispatch once.")
def confirm_monitor_dispatch(dispatch_id: str, executor: str, conversation_id: str, cwd: str = "",
                             codex_speed: str | None = None, conversation_speed: str | None = None) -> CallToolResult:
    return _route_result(lambda: routing.choose(conversation_id, executor, dispatch_id, codex_speed=codex_speed,
                                               conversation_speed=conversation_speed),
                         conversation_id, dispatch_id, cwd=cwd)


@mcp.tool(name="set_monitor_executor", title="更改后续执行器 / Change the next executor", meta={"ui": {"visibility": ["model", "app"]}},
          description="After the first dispatch has launched, set codex or dsh for future dispatches in this conversation. For a pending first dispatch, use the panel choice.")
def set_monitor_executor(executor: str, conversation_id: str = "", cwd: str = "") -> CallToolResult:
    return _route_result(lambda: routing.choose(conversation_id, executor), conversation_id, cwd=cwd)


@mcp.resource(
    APP_URI,
    name="Codex Monitor UI",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def codex_monitor_html() -> str:
    return APP_HTML_PATH.read_text(encoding="utf-8")


if __name__ == "__main__":
    routing.migrate_existing_database()
    if "--enable-http" in sys.argv or os.environ.get("CODEX_MONITOR_ENABLE_HTTP") == "1":
        _start_embedded_http_server()
    mcp.run()
