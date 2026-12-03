"""Organize newly started Monitor threads through Codex's native sidebar APIs."""
import time

import dispatch_log
from dispatch_workspace import physical_path, scratch_root, scratch_session, workspace_path


SECTION_NAME = "Monitor 派单"


def _pages(call, method):
    params = {"limit": 100}
    seen = set()
    while True:
        page = call(method, params)
        yield from page["data"]
        cursor = page.get("nextCursor")
        if not cursor:
            return
        if cursor in seen:
            raise ValueError("Repeated sidebar pagination cursor")
        seen.add(cursor)
        params = {"limit": 100, "cursor": cursor}


def _project_for_directory(projects, directory):
    matches = []
    for project in projects:
        for index, root in enumerate(project.get("roots", [])):
            path = workspace_path(root["path"])
            if path.is_absolute():
                path = physical_path(path)
                if directory.is_relative_to(path):
                    # A desktop project can also include another project's main folder.
                    # Prefer its first root only when the matching paths are equally deep.
                    matches.append(((len(path.parts), index == 0), project["id"]))
    if not matches:
        return None
    best = max(rank for rank, _ in matches)
    nearest = {pid for rank, pid in matches if rank == best}
    return nearest.pop() if len(nearest) == 1 else None


def _bounded(rpc, deadline):
    def call(method, params):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Codex sidebar request timed out")
        return rpc(method, params, timeout=remaining)
    return call


def project_for_start(project_cwd, rpc):
    """Resolve the project before thread/start writes the new thread's first metadata."""
    try:
        directory = physical_path(project_cwd) if project_cwd else None
        if directory and not scratch_session(directory, scratch_root()):
            call = _bounded(rpc, time.monotonic() + 1.5)
            return _project_for_directory(_pages(call, "project/list"), directory)
    except (OSError, KeyError, ValueError, TypeError):
        # Project support is optional on older clients.
        pass
    return None


def group_unassigned(thread, rpc, lock_path):
    if thread.get("section") or thread.get("projectId"):
        return
    deadline = time.monotonic() + 1.5
    call = _bounded(rpc, deadline)
    try:
        # Codex permits same-name sections. Serialize first creation across Monitor workers.
        with dispatch_log.locked(lock_path, timeout=max(0, deadline - time.monotonic())):
            section = next((s for s in _pages(call, "threadSection/list") if s["name"] == SECTION_NAME), None)
            if not section:
                section = call("threadSection/create", {"name": SECTION_NAME})["section"]
        call("thread/section/move", {"threadId": thread["id"], "sectionId": section["id"]})
    except (OSError, KeyError, ValueError, TypeError):
        # Sidebar support and availability are independent of the already running turn.
        return
