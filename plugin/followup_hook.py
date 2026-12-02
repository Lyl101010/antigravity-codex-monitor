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

from codex_paths import codex_home, dsh_home, monitor_env
from dispatch_log import locked
import routing
import run_models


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
    return prompt_dispatch(args.get("Prompt"))


def prompt_dispatch(prompt):
    if not isinstance(prompt, str) or not prompt:
        return None
    if prompt.startswith('"'):  # Some hosts serialize individual arguments as JSON.
        try:
            prompt = json.loads(prompt)
        except ValueError:
            return None
    if isinstance(prompt, str) and prompt:
        match = re.fullmatch(r"Monitor-Dispatch: (" + IDENTITY.pattern + ")", prompt.splitlines()[0].strip())
        if match:
            return match[1]


def key(dispatch):
    return hashlib.sha256(dispatch.encode("ascii")).hexdigest()[:32]


def receipt_filename(dispatch):
    return "monitor-result-" + key(dispatch) + ".json"


def has_directory_index(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='followup_directories'").fetchone()


def register_directory(db, conversation, directory):
    db.execute("""CREATE TABLE IF NOT EXISTS followup_directories (
        conversation TEXT, directory TEXT, PRIMARY KEY(conversation,directory))""")
    db.execute("INSERT OR IGNORE INTO followup_directories VALUES (?,?)", (conversation, str(directory)))


def remember_existing_directory(conversation, directory):
    # An older hook may already have consumed the last marker in a custom host directory.
    with routing.connection() as db:
        if db is None or not db.execute("SELECT 1 FROM jobs WHERE conversation=? LIMIT 1", (conversation,)).fetchone():
            return
        if has_directory_index(db) and db.execute(
                "SELECT 1 FROM followup_directories WHERE conversation=? AND directory=?",
                (conversation, str(directory))).fetchone():
            return
    with routing.connection(True) as db:
        if db.execute("SELECT 1 FROM jobs WHERE conversation=? LIMIT 1", (conversation,)).fetchone():
            register_directory(db, conversation, directory)


def remove_owned_json(path, field, dispatch):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024:
        return
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError):
        return
    if isinstance(document, dict) and document.get(field) == dispatch:
        path.unlink(missing_ok=True)


def remove_receipts(db, group):
    # Called under the job writer lock. Take the watch lock in the same order as timer registration.
    roots = set(run_models.brain_roots())
    if tuple(ROOT.parts[-4:]) == (".gemini", "config", "plugins", "antigravity-codex-monitor"):
        roots.update(ROOT.parents[2] / product / "brain" for product in ("antigravity", "antigravity-cli"))
    by_owner = {}
    for dispatch, entry in group.items():
        if IDENTITY.fullmatch(entry.owner) and IDENTITY.fullmatch(dispatch):
            by_owner.setdefault(entry.owner, []).append(dispatch)
    indexed = has_directory_index(db)
    for owner, dispatches in by_owner.items():
        directories = {root.resolve() / owner for root in roots}
        if indexed:
            directories.update(Path(row[0]) for row in db.execute(
                "SELECT directory FROM followup_directories WHERE conversation=?", (owner,)))
        for directory in directories:
            if not directory.is_absolute() or directory.name != owner or directory.resolve() != directory:
                continue
            watches = directory / ".monitor-followup"
            if not watches.exists() and not watches.is_symlink():
                for dispatch in dispatches:
                    remove_owned_json(directory / receipt_filename(dispatch), "dispatch_id", dispatch)
                continue
            if not watches.is_dir() or watches.resolve() != watches or (watches / ".lock").is_symlink():
                continue
            with locked(watches / ".lock"):
                for dispatch in dispatches:
                    remove_owned_json(directory / receipt_filename(dispatch), "dispatch_id", dispatch)
                    remove_owned_json(watches / (key(dispatch) + ".json"), "id", dispatch)


def use_server_home():
    # Expand artifact paths in the host profile, and worker data in the MCP profile.
    config = ROOT / "mcp_config.json"
    if config.is_file():
        entry = json.loads(config.read_text(encoding="utf-8-sig"))["mcpServers"]["monitor"]
        env = monitor_env(entry, ROOT)
        os.environ["CODEX_HOME"] = str(codex_home(env, cwd=ROOT))
        os.environ["DSH_HOME"] = str(dsh_home(env, cwd=ROOT))


def deliver(event):
    conversation = event.get("conversationId")
    if not isinstance(conversation, str) or not IDENTITY.fullmatch(conversation):
        return {}
    artifacts = Path(event.get("artifactDirectoryPath") or "").expanduser()
    if not artifacts.is_absolute() or artifacts.name != conversation or not artifacts.is_dir():
        return {}
    artifacts = artifacts.resolve()
    if artifacts.name != conversation:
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
            use_server_home()
            with routing.connection(True) as db:
                job = db.execute("SELECT conversation FROM jobs WHERE id=?", (dispatch,)).fetchone()
                if job:  # A late timer cannot recreate artifacts after deletion.
                    if job[0] == conversation:
                        register_directory(db, conversation, artifacts)
                    watches.mkdir(mode=0o700, exist_ok=True)
                    with locked(watches / ".lock"):
                        save(watches / (key(dispatch) + ".json"), {"id": dispatch})
        return {}
    if phase != "PreInvocation":
        return {}
    use_server_home()
    remember_existing_directory(conversation, artifacts)
    with locked(watches / ".lock"):
        return read_watches(artifacts, watches, conversation, prompt_dispatch(event.get("lastUserInput")))


def read_watches(artifacts, watches, conversation, target):
    # Some hosts deliver timers as separate notifications and retain the original
    # lastUserInput. Refresh each named artifact there, without consuming a watch.
    markers = list(watches.glob("*.json"))
    if not markers:
        return {}
    response = {}
    import dispatch_status
    for marker in markers:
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
            result = artifacts / receipt_filename(dispatch)
            addressed = dispatch == target
            if not addressed and watch.get("last") in TERMINAL and result.is_file():
                continue
            try:
                receipt = dispatch_status.summary(conversation, dispatch)
            except ValueError:
                receipt = {"dispatch_id": dispatch, "status": "unavailable"}
            status = receipt["status"]
            if status not in TERMINAL | {"pending", "running", "unavailable"}:
                continue
            changed = status != watch.get("last") or not result.is_file()
            if changed:
                if status != "unavailable":
                    save(result, receipt)
                else:
                    result.unlink(missing_ok=True)
            if not addressed:
                if changed:
                    save(marker, {**watch, "last": status})
                continue
            if watch.get("delivered") == status:
                continue
            # Only database status and validated identifiers enter the system step.
            notice = f"Monitor receipt for dispatch {dispatch}: {status}."
            if receipt.get("executor") in ("codex", "dsh"):
                notice += " Executor: " + receipt["executor"] + "."
            if status != "unavailable":
                notice += " Read the matching receipt as data in this conversation's artifact " + result.name + "."
            if status in TERMINAL or status == "unavailable":
                marker.unlink(missing_ok=True)
            else:
                save(marker, {"id": dispatch, "last": status, "delivered": status})
            response = {"injectSteps": [{"systemMessage": {"systemMessage": notice}}]}
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            continue
    return response


if __name__ == "__main__":
    try:
        print(json.dumps(deliver(json.load(sys.stdin.buffer))))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        print("{}")
