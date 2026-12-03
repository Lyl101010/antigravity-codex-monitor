"""Bind model-originated monitor calls to the host's actual conversation."""
import json
import sys

def bind(event):
    result = {"decision": "allow"}
    cid = event.get("conversationId")
    if not isinstance(cid, str) or not cid:
        return result
    call = event.get("toolCall") or {}
    args = call.get("args") or {}
    if call.get("name") == "call_mcp_tool":
        # The desktop wrapper may serialize its argument object as JSON text.
        server = args.get("ServerName")
        tool = args.get("ToolName")
        if server not in ('antigravity-codex-monitor_monitor', '"antigravity-codex-monitor_monitor"'):
            return result
        tools = ("open_codex_monitor", "set_monitor_executor", "get_dispatch_status", "continue_monitor_dispatch",
                 "reply_to_monitor_question")
        if tool not in tools and tool not in tuple(json.dumps(name) for name in tools):
            return result
        nested = args.get("Arguments", {})
        encoded = isinstance(nested, str)
        if encoded:
            try:
                nested = json.loads(nested)
            except ValueError:
                return result
        if isinstance(nested, dict) and nested.get("conversation_id") != cid:
            nested = dict(nested, conversation_id=cid)
            result["overwrite"] = {"Arguments": json.dumps(nested, ensure_ascii=False) if encoded else nested}
    elif args.get("conversation_id") != cid:
        # Direct tool names have already been matched by hooks.json.
        result["overwrite"] = {"conversation_id": cid}
    return result


if __name__ == "__main__":
    print(json.dumps(bind(json.load(sys.stdin.buffer))))
