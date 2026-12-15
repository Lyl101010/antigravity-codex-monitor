"""One-off grouping of completed Monitor sessions in the DSH sidebar."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

import dispatch_workspace as ws
import dsh_groups
import dsh_options
from monitor_language import localize


def _assignable(root, sid, owner):
    # A pre-upgrade origin with a target may be an explicitly chosen workspace.
    # Never replace it, even if the original per-dispatch settings have expired.
    for folder in ("origins", "pending"):
        try:
            data = json.loads((root / folder / (sid + ".json")).read_bytes())
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return False
        if not isinstance(data, dict) or data.get("conversation") not in (None, "", owner):
            return False
        if data.get("target") or data.get("label") or data.get("group") in ("named", "existing"):
            return False
    return not (root / "pending" / ("removed-" + sid + ".json")).exists()


def plan(owner="", cwd=""):
    """Read a snapshot, then do filesystem work outside the ledger transaction."""
    import routing

    root = dsh_groups.home() / "antigravity-monitor"
    with routing.connection() as db:
        if db is None:
            return []
        rows = db.execute(
            """
            SELECT j.id, j.conversation, j.status, j.executor, j.workspace_source,
                coalesce(nullif(j.native_session_id,''), json_extract(j.trace,'$.session_id'),
                    CASE WHEN j.status IN ('pending','running') THEN nullif(j.resume,'') END) AS sid,
                coalesce(nullif(json_extract(j.trace,'$.workdir'),''),j.workspace_checkout,j.cwd) AS workdir,
                json_extract(t.config,'$.group') AS placement
            FROM jobs j LEFT JOIN dsh_tasks t ON j.id=t.id
            WHERE j.executor='dsh' OR (j.conversation=? AND j.executor='codex')
            ORDER BY j.started,j.rowid""",
            (owner,),
        ).fetchall()

    scratch = ws.scratch_root()

    @lru_cache(maxsize=None)
    def project(chat, directory, source):
        try:
            if not directory or not Path(directory).is_absolute():
                return None
            path = dsh_options.source_project(chat, directory, source)
            if not path or not path.is_absolute() or not path.is_dir():
                return None
            path = ws.physical_path(path)
            if ws.scratch_session(path, scratch) or path.is_relative_to(scratch / "worktrees"):
                return None
            return path
        except (OSError, RuntimeError, ValueError):
            return None

    # The chat setting covers its source projects across chats. A new chat may
    # have only a host workspace hint and no previous dispatches of its own.
    scope = set()
    if owner:
        scope.add(project(owner, cwd or str(scratch), None))
        for row in rows:
            if row["conversation"] == owner:
                scope.add(project(owner, row["workdir"], row["workspace_source"]))
        scope.discard(None)
        if not scope:
            return []

    candidates = {}
    protected = set()
    for row in rows:
        sid, chat = row["sid"], row["conversation"]
        if (
            row["executor"] != "dsh"
            or not isinstance(sid, str)
            or not re.fullmatch(r"session-[a-zA-Z0-9_-]{1,128}", sid)
        ):
            continue
        if row["status"] not in ("completed", "failed", "aborted") or row["placement"] in (
            "existing",
            "named",
        ):
            protected.add(sid)
            continue
        workdir = row["workdir"]
        source = project(chat, workdir, row["workspace_source"])
        if not source:
            continue
        # Multiple continuations of one session must agree on ownership and project.
        if sid in candidates:
            first = candidates[sid]
            if first["conversation"] != chat or Path(first["source"]) != source:
                protected.add(sid)
        candidates[sid] = dict(
            session=sid, conversation=chat, dispatch=row["id"], cwd=workdir, source=str(source)
        )

    return [
        item
        for sid, item in candidates.items()
        if sid not in protected
        and (not owner or Path(item["source"]) in scope)
        and _assignable(root, sid, item["conversation"])
    ]


def enqueue(owner="", cwd=""):
    # A separate content-addressed batch cannot overwrite a pending live dispatch.
    # DSH checks current ownership again when it consumes it, including after a restart.
    try:
        items = plan(owner, cwd)
        if items:
            payload = json.dumps(items, ensure_ascii=False).encode("utf8")
            pending = dsh_groups.home() / "antigravity-monitor/pending"
            pending.mkdir(parents=True, exist_ok=True)
            name = "history-" + hashlib.sha256(payload).hexdigest() + ".json"
            dsh_groups.atomic_write(pending / name, payload)
        return len(items)
    except (OSError, ValueError) as exc:
        raise ValueError(localize("设置已保存，历史派单整理请求未写入，请重试。")) from exc
