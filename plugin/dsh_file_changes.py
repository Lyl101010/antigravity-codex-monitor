"""Project confirmed DSH mutations from native outcomes and older headless receipts."""
import difflib
import os
import re


def diff_text(before, after):
    if not isinstance(before, str) or not isinstance(after, str):
        return ""
    patch = difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), lineterm="")
    lines = []
    for line in patch:
        if not lines and line in ("--- ", "+++ "):
            continue
        lines.append(line.removesuffix("\n"))
        if line[:1] in ("+", "-", " ") and not line.endswith("\n"):
            lines.append(r"\ No newline at end of file")
    return "\n".join(lines)


def display_path(path, cwd):
    if not cwd or not os.path.isabs(path):
        return path
    try:
        relative = os.path.relpath(path, cwd)
    except ValueError:  # The desktop and project can live on different Windows drives.
        return path
    return path if relative == ".." or relative.startswith(".." + os.sep) else relative


def patch_receipt(output, cwd, truncated):
    lines = output.splitlines()
    if lines[:1] == ["Success. Updated the following files:"]:
        start = 1
    elif len(lines) > 1 and lines[0].startswith("Patch stopped after ") and lines[1] == "Completed:":
        start = 2
    else:
        return []
    changes = []
    for index, line in enumerate(lines[start:], start):
        match = re.fullmatch(r"([AMD]) (.+)", line)
        if not match or (truncated and index == len(lines) - 1):
            break
        # A means an Add File patch operation; DSH also accepts it as an overwrite.
        kind = {"A": "write", "M": "update", "D": "delete"}[match[1]]
        changes.append({"path": display_path(match[2], cwd), "kind": kind, "diff": ""})
    return changes


def confirmed(pending, tool, output, cwd, result_truncated=False):
    if "committed" in pending:
        return [{"path": display_path(row["path"], cwd), "kind": row["kind"],
                 "diff": diff_text(row.get("before"), row.get("after"))}
                for row in pending["committed"] if isinstance(row, dict)
                and isinstance(row.get("path"), str) and row["path"] and row.get("kind") in ("add", "update", "delete", "write")]

    # Older harnesses may expose only the public headless result text.
    if tool == "apply_patch":
        return patch_receipt(output, cwd, result_truncated)
    args = pending["input"]
    path = args.get("file_path")
    if not isinstance(path, str) or not path:
        return []
    created = tool == "write" and output.rstrip().endswith("\nCreated file\n</content>")
    diff = ""
    if not pending["truncated"]:
        if created:
            diff = diff_text("", args.get("content"))
        elif tool == "edit":
            diff = diff_text(args.get("old_string"), args.get("new_string"))
    kind = "update"
    if created:
        kind = "add"
    elif tool == "write" and not output.rstrip().endswith("\nUpdated file\n</content>"):
        kind = "write"
    return [{"path": display_path(path, cwd), "kind": kind, "diff": diff}]
