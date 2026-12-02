"""Translate Codex legacy rollout records into the monitor's native item format."""
import json
import re


def message_text(item):
    content = item.get("content") or []
    parts = [chunk.get("text") or chunk.get("Text") for chunk in content if isinstance(chunk, dict)]
    return "\n".join(text for text in parts if isinstance(text, str) and text).strip()


def is_user_context(text):
    text = text.strip().casefold()
    return any(text.startswith(f"<{tag}>") and text.endswith(f"</{tag}>")
               for tag in ("environment_context", "user_instructions"))


def shell_result(value):
    """Older shell tools emitted JSON metadata; unified exec emits a text header."""
    if isinstance(value, str) and value.lstrip().startswith("{"):
        try:
            decoded = json.loads(value)
        except ValueError:
            pass
        else:
            if isinstance(decoded, dict) and "output" in decoded:
                value = decoded
    if isinstance(value, dict):
        metadata = value.get("metadata")
        code = metadata.get("exit_code") if isinstance(metadata, dict) else None
        return str(value.get("output") or ""), code
    if isinstance(value, list):
        value = message_text({"content": value})
    if not isinstance(value, str):
        return "", None
    header, separator, output = value.partition("\nOutput:\n")
    if not separator:
        header, separator, output = value.partition("\nFinal output:\n")
    if separator:
        match = re.search(r"^Process exited with code (-?\d+)\s*$", header, re.M)
        if match:
            return output, int(match[1])
    return value, None


def legacy_item(record_type, payload, shell_calls, summary_only):
    kind = payload.get("type")
    phase = "item_completed"
    if record_type == "event_msg":
        if kind in ("user_message", "agent_message"):
            item = {"type": "UserMessage" if kind == "user_message" else "AgentMessage",
                    "content": [{"text": payload.get("message")}], "phase": payload.get("phase")}
        elif not summary_only and kind == "patch_apply_end":
            item = {**payload, "type": "FileChange"}
        elif not summary_only and kind in ("exec_command_begin", "exec_command_end"):
            item = {**payload, "type": "CommandExecution", "id": payload.get("call_id")}
            if kind == "exec_command_begin":
                phase = "item_started"
        else:
            return None
    elif not summary_only and kind in ("function_call", "local_shell_call"):
        call_id = payload.get("call_id") or payload.get("id")
        if not isinstance(call_id, str):
            return None
        if kind == "local_shell_call":
            args = payload.get("action")
        else:
            name = payload.get("name")
            if not isinstance(name, str) or name.rsplit(".", 1)[-1] not in ("exec_command", "shell", "shell_command"):
                return None
            args = payload.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    return None
        if not isinstance(args, dict):
            return None
        command = args.get("cmd") or args.get("command")
        if not isinstance(command, (str, list)) or not command:
            return None
        shell_calls[call_id] = command
        item = {"type": "CommandExecution", "command": command, "id": call_id}
        phase = "item_started"
    elif not summary_only and kind == "function_call_output":
        call_id = payload.get("call_id")
        command = shell_calls.pop(call_id, None) if isinstance(call_id, str) else None
        if command is None:
            return None
        output, code = shell_result(payload.get("output"))
        item = {"type": "CommandExecution", "command": command, "id": call_id,
                "aggregated_output": output, "exit_code": code}
    else:
        return None
    return {"type": phase, "turn_id": payload.get("turn_id"), "item": item}
