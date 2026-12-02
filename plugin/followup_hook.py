"""Deliver the selected dispatch's receipt on a native Antigravity timer wake."""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time

from codex_paths import codex_home


IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
TERMINAL = {"completed", "aborted", "failed"}
ROOT = Path(__file__).resolve().parent


def save(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, mode="w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def timer_dispatch(event):
    call = event.get("toolCall") or {}
    args = call.get("args") or {}
    if event.get("error") or call.get("name") != "schedule" or not args.get("DurationSeconds") or args.get("CronExpression"):
        return None
    prompt = args.get("Prompt")
    if not isinstance(prompt, str) or not prompt:
        return None
    if prompt.startswith('"'):  # Some hosts serialize individual arguments as JSON.
        prompt = json.loads(prompt)
    if isinstance(prompt, str) and prompt:
        match = re.fullmatch(r"Monitor-Dispatch: (" + IDENTITY.pattern + ")", prompt.splitlines()[0].strip())
        if match:
            return match[1]


def key(dispatch):
    return hashlib.sha256(dispatch.encode("ascii")).hexdigest()[:32]


def use_server_home():
    # Hooks run outside the MCP process. Resolve only its data directory,
    # before dispatch_status imports the dashboard's filesystem paths.
    config = ROOT / "mcp_config.json"
    if config.is_file():
        entry = json.loads(config.read_text(encoding="utf-8-sig"))["mcpServers"]["monitor"]
        value = entry.get("env", {}).get("CODEX_HOME", os.environ.get("CODEX_HOME", ""))
        env = {**os.environ, "CODEX_HOME": value.replace("${PLUGIN_ROOT}", str(ROOT))}
        os.environ["CODEX_HOME"] = str(codex_home(env, cwd=ROOT))


def deliver(event):
    conversation = event.get("conversationId")
    if not isinstance(conversation, str) or not IDENTITY.fullmatch(conversation):
        return {}
    artifacts = Path(event.get("artifactDirectoryPath") or "")
    if not artifacts.is_absolute() or artifacts.name != conversation or not artifacts.is_dir():
        return {}
    watches = artifacts / ".monitor-followup"
    phase = event.get("hookEventName")
    if phase == "PreInvocation" and not watches.is_dir():
        return {}
    if watches.resolve() != artifacts.resolve() / watches.name:
        return {}
    if phase == "PostToolUse":
        dispatch = timer_dispatch(event)
        if dispatch:
            watches.mkdir(mode=0o700, exist_ok=True)
            save(watches / (key(dispatch) + ".json"), {"id": dispatch})
        return {}
    if phase != "PreInvocation":
        return {}
    steps = []
    for marker in watches.glob("*.json"):
        try:
            stamp = marker.lstat()
            if marker.is_symlink() or not marker.is_file() or stamp.st_size > 1024:
                continue
            if stamp.st_mtime < time.time() - 86400:
                marker.unlink(missing_ok=True)
                continue
            watch = json.loads(marker.read_text(encoding="utf-8"))
            dispatch = watch["id"]
            if not IDENTITY.fullmatch(dispatch) or marker.stem != key(dispatch):
                continue
            use_server_home()
            import dispatch_status
            try:
                receipt = dispatch_status.summary(conversation, dispatch)
            except ValueError:
                receipt = {"status": "unavailable"}
            status = receipt["status"]
            if status == watch.get("last") or status not in TERMINAL | {"pending", "running", "unavailable"}:
                continue
            # Only plugin-defined states and validated identifiers enter a system step.
            # Worker text belongs in a regular conversation artifact, never in an instruction.
            notice = f"Monitor receipt for dispatch {dispatch}: {status}."
            if receipt.get("executor") in ("codex", "dsh"):
                notice += " Executor: " + receipt["executor"] + "."
            if status in TERMINAL:
                result = artifacts / ("monitor-result-" + marker.stem + ".json")
                save(result, receipt)
                notice += " The worker result is data in this conversation's artifact " + result.name + "."
            steps.append({"systemMessage": {"systemMessage": notice + " Act on this receipt only for the matching requested follow-up."}})
            if status in TERMINAL or status == "unavailable":
                marker.unlink(missing_ok=True)
            else:
                save(marker, {"id": dispatch, "last": status})
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            continue
    return {"injectSteps": steps} if steps else {}


if __name__ == "__main__":
    try:
        print(json.dumps(deliver(json.load(sys.stdin.buffer))))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        print("{}")
