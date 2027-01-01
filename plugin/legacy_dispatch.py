"""Relate pre-router Codex runs to the Antigravity conversation that launched them."""
import json
import re
import threading
from datetime import datetime
from typing import NamedTuple


class CacheInfo(NamedTuple):
    hits: int
    misses: int
    maxsize: int | None
    currsize: int

from run_models import brain_roots, signature, split_model, transcript_paths


class Launch(NamedTuple):
    conversation: str
    dispatch: str
    started: int
    model: str
    effort: str
    session: str


def _text(value):
    if not isinstance(value, str):
        return ""
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
            if isinstance(decoded, str):
                return decoded
        except ValueError:
            pass
    return value


def _argument(command, flag):
    match = re.search(r"(?:^|\s)(?:" + flag + r""")\s+(?:"([^"]+)"|'([^']+)'|([^\s;|]+))""", command, re.I)
    return next((part for part in match.groups() if part), "") if match else ""


_MARKERS = (b"run-codex.", b"CODEX-WORKER RESULT")
_CHUNK_BYTES = 1024 * 1024
_OVERLAP_BYTES = max(len(m) for m in _MARKERS)


def _has_marker(stream):
    prev = b""
    while True:
        chunk = stream.read(_CHUNK_BYTES)
        if not chunk:
            return False
        buf = prev + chunk
        if b"run-codex." in buf or b"CODEX-WORKER RESULT" in buf:
            return True
        prev = chunk[-_OVERLAP_BYTES:]


def _scan_transcript(path):
    launches, sessions = {}, {}
    conversation = path.parents[2].name
    with path.open("rb") as stream:
        if not _has_marker(stream):
            return ()
        stream.seek(0)
        for line in stream:
            if b"run-codex." not in line and b"CODEX-WORKER RESULT" not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            content = rec.get("content")
            if rec.get("type") in ("SYSTEM_MESSAGE", "GENERIC") and isinstance(content, str) and "=== CODEX-WORKER RESULT ===" in content:
                # Only tie IDs emitted by the same launcher result.
                for block in content.split("=== CODEX-WORKER DISPATCH ===")[1:]:
                    did = re.search(r"(?m)^DISPATCH_ID:[ \t]*([\w.:-]+)[ \t]*\r?$", block)
                    sid = re.search(r"(?m)^SESSION_ID:[ \t]*([\w-]+)[ \t]*\r?$", block.partition("=== CODEX-WORKER RESULT ===")[2])
                    if did and sid:
                        sessions[did[1]] = sid[1]
            if rec.get("source") != "MODEL":
                continue
            for call in rec.get("tool_calls") or ():
                if not isinstance(call, dict) or not isinstance(call.get("args"), dict):
                    continue
                args = call["args"]
                if call.get("name") != "run_command":
                    continue
                cmd = _text(args.get("CommandLine"))
                if not re.search(r"(?:^|[/\\\s'\"])run-codex\.(?:ps1|sh)(?=[\s'\"]|$)", cmd, re.I):
                    continue
                did = _argument(cmd, "-DispatchId|--dispatch-id")
                if not did:
                    continue
                try:
                    ts = int(datetime.fromisoformat(rec["created_at"].replace("Z", "+00:00")).timestamp() * 1000)
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
                    continue
                model, effort = split_model(rec.get("model"), rec.get("reasoning_effort"))
                launches[did] = ts, model, effort
    return tuple(Launch(conversation, did, ts, model, effort, sessions.get(did, ""))
                 for did, (ts, model, effort) in launches.items())


# Keep only the latest (stamp, launches) per transcript path so large histories
# never thrash a fixed-size LRU, and never cache transient OSError read failures.
class _PathCache:
    def __init__(self):
        self._lock = threading.Lock()
        self._entries = {}
        self._hits = 0
        self._misses = 0

    def __call__(self, path, stamp):
        with self._lock:
            cached = self._entries.get(path)
            if cached is not None and cached[0] == stamp:
                self._hits += 1
                return cached[1]
            self._misses += 1
        try:
            items = _scan_transcript(path)
        except OSError:
            return ()
        except UnicodeError:
            items = ()
        with self._lock:
            self._entries[path] = (stamp, items)
        return items

    def prune(self, live_paths):
        with self._lock:
            stale = [p for p in self._entries if p not in live_paths]
            for p in stale:
                del self._entries[p]

    def cache_info(self):
        with self._lock:
            return CacheInfo(self._hits, self._misses, None, len(self._entries))

    def cache_clear(self):
        with self._lock:
            self._entries.clear()
            self._hits = 0
            self._misses = 0


_read = _PathCache()
_read_locks = [threading.Lock() for _ in range(32)]


def conversation_launches(conversation, *, _seen_paths=None):
    launches = {}
    for path in transcript_paths(conversation):
        # Coalesce concurrent misses and keep stamp capture aligned with cache update.
        with _read_locks[hash(path) % len(_read_locks)]:
            stamp = signature(path)
            if not stamp:
                continue
            if _seen_paths is not None:
                _seen_paths.add(path)
            items = _read(path, stamp)
        for item in items:
            if item.dispatch not in launches or (item.session and not launches[item.dispatch].session):
                launches[item.dispatch] = item
    return tuple(launches.values())


def history():
    conversations = set()
    roots_ok = True
    for root in brain_roots():
        try:
            conversations.update(folder.name for folder in root.iterdir() if folder.is_dir())
        except FileNotFoundError:
            continue
        except OSError:
            roots_ok = False
            continue
    seen_paths = set()
    items = tuple(item for cid in conversations for item in conversation_launches(cid, _seen_paths=seen_paths))
    if roots_ok:
        _read.prune(seen_paths)
    return items


def attach(sessions, launches=None):
    needs_legacy = any(
        session.get("executor") in (None, "", "codex") and not turn.get("conversation_id")
        for session in sessions
        for turn in session["turns"]
    )
    if not needs_legacy:
        return
    if launches is None:
        launches = history()
    if not launches:
        return
    by_dispatch = {}
    by_session = {}
    for item in launches:
        by_dispatch.setdefault(item.dispatch, []).append(item)
        if item.session:
            by_session.setdefault(item.session, []).append(item)
    for session in sessions:
        if session.get("executor") not in (None, "", "codex"):
            continue
        sid = session["session_id"]
        for turn in session["turns"]:
            if turn.get("conversation_id"):
                continue
            did = turn.get("dispatch_id")
            started = turn.get("started_ms")
            if did:
                matches = [item for item in by_dispatch.get(did, ())
                           if not item.session or item.session == sid]
            else:
                matches = list(by_session.get(sid, ()))
                if len(matches) > 1 or len(session["turns"]) > 1:
                    # A resumed session can contain launches from different conversations.
                    matches = [item for item in matches if started and -5_000 <= started - item.started <= 120_000]
            if len(matches) != 1:
                continue
            item = matches[0]
            turn["conversation_id"] = item.conversation
            turn["dispatch_id"] = item.dispatch
            if item.dispatch not in session["dispatch_ids"]:
                session["dispatch_ids"].append(item.dispatch)
            if item.model and not turn.get("dispatcher_model"):
                turn["dispatcher_model"] = item.model
            if item.effort and not turn.get("dispatcher_effort"):
                turn["dispatcher_effort"] = item.effort
        if session["turns"] and session["turns"][-1].get("conversation_id"):
            session["conversation_id"] = session["turns"][-1]["conversation_id"]
