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


def _assignment(root, item, include_manual):
    sid = item["session"]
    name = sid + ".json"
    if (root / "pending" / name).exists() or (root / "pending" / ("removed-" + name)).exists():
        return False
    try:
        raw = (root / "origins" / name).read_bytes()
        data = json.loads(raw)
    except FileNotFoundError:
        item["previous"] = None
        return True
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or data.get("conversation") not in (None, "", item["conversation"]):
        return False
    # v2.8.5 also wrote target for automatic project grouping. Require a matching
    # ledger owner and dispatch for those old records, never infer from a title.
    proven = data.get("conversation") == item["conversation"] and data.get("dispatch") in item["dispatches"]
    if data.get("target") or data.get("label"):
        if not proven or (not include_manual and (data.get("label") or
                data.get("group") in ("named", "existing") or
                not (data.get("group") in ("project", "original") or item["automatic"]))):
            return False
    item["previous"] = hashlib.sha256(raw).hexdigest()
    return True


def plan(owner="", cwd="", stats=None, *, include_manual=False, destination=None):
    """Read a snapshot, then do filesystem work outside the ledger transaction."""
    import routing

    destination = destination or {"group": "project"}
    group = destination.get("group")
    if group not in ("project", "existing", "original", "named"):
        raise ValueError("Unknown DSH workspace choice")
    if group == "existing" and not any(w["id"] == destination.get("target") for w in dsh_options.groups()):
        raise ValueError(localize("找不到所选 DSH 工作区，请重新选择"))
    if group == "named" and not (0 < len(destination.get("name", "").strip()) <= 80):
        raise ValueError(localize("请填写 1 到 80 个字符的分组名称"))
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
                json_extract(t.config,'$.group') AS placement, json_extract(j.trace,'$.dsh_origin') AS origin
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
        if row["status"] not in ("completed", "failed", "aborted") or (
            not include_manual and row["placement"] in ("existing", "named")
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
        previous = candidates.get(sid, {})
        candidates[sid] = dict(
            session=sid, conversation=chat, dispatch=row["id"], cwd=workdir, source=str(source),
            origin=row["origin"] or previous.get("origin"), destination=destination,
            automatic=row["placement"] == "project" or previous.get("automatic", False),
            dispatches=[*previous.get("dispatches", []), row["id"]]
        )

    result = []
    for sid, item in candidates.items():
        if sid in protected or (owner and Path(item["source"]) not in scope):
            continue
        if _assignment(root, item, include_manual):
            item.pop("dispatches")
            item.pop("automatic")
            result.append(item)

    if stats is not None:
        scoped = {
            row["sid"]
            for row in rows
            if row["executor"] == "dsh"
            and row["sid"]
            and (
                not owner
                or row["conversation"] == owner
                or project(row["conversation"], row["workdir"], row["workspace_source"]) in scope
            )
        }
        stats.update(skipped=len(scoped - {item["session"] for item in result}))
    return result


def manage(owner, cwd, action, batch="", *, include_manual=False, destination=None):
    import hashlib

    root = dsh_groups.home() / "antigravity-monitor"
    prefix = hashlib.sha256(owner.encode()).hexdigest()[:16]
    if action in ("status", "retry"):
        if not re.fullmatch(prefix + r"[a-f0-9]{48}", batch):
            raise ValueError("Unknown history batch")
        file = root / "results" / ("history-" + batch + ".json")
        if not file.exists():
            return dict(state="pending", batch=batch)
        result = json.loads(file.read_bytes())
        if action == "status":
            return {k: v for k, v in result.items() if k != "failed_ids"} | dict(batch=batch)
    stats = dict(skipped=0)
    items = plan(owner, cwd, stats, include_manual=include_manual, destination=destination)
    if action == "retry":
        failed = set(result.get("failed_ids", []))
        items = [item for item in items if item["session"] in failed]
    payload = json.dumps(items, ensure_ascii=False).encode()
    digest = prefix + hashlib.sha256(payload).hexdigest()[:48]
    if action == "preview":
        return dict(state="preview", batch=digest, count=len(items), **stats)
    if action == "submit" and digest != batch:
        raise ValueError(localize("历史派单已变化，请重新预览。"))
    if not items:
        return dict(state="done", success=0, failed=0, **stats)
    # Distinguish separate runs of an identical preview from a retry of one request.
    import secrets

    token = prefix + secrets.token_hex(24)
    dest = root / "pending"
    dest.mkdir(exist_ok=True, parents=True)
    dsh_groups.atomic_write(dest / ("history-" + token + ".json"), payload)
    return dict(state="pending", batch=token, count=len(items), **stats)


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
