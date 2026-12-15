"""Send monitor-owned sessions to the workspace registry in the DSH desktop process."""
import codecs
import json
import hashlib
import os
from pathlib import Path
import re
import tempfile

if __package__:
    from .monitor_language import localize
    from .codex_paths import dsh_home
    from .dispatch_log import retry_sharing
else:
    from monitor_language import localize
    from codex_paths import dsh_home
    from dispatch_log import retry_sharing


def home():
    return dsh_home(resolve=False)


def atomic_write(path, content):
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        retry_sharing(os.replace, tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def enqueue(session_id, cwd, title, **options):
    if not re.fullmatch(r"session-[A-Za-z0-9_-]{1,128}", session_id or ""):
        return
    pending = home() / "antigravity-monitor" / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    payload = dict(session=session_id, cwd=str(cwd), title=title, **options)
    atomic_write(pending / (session_id + ".json"), json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def request_title(workspace_id, previous, title):
    if not re.fullmatch(r"[a-fA-F0-9-]{36}", workspace_id):
        return
    pending = home() / "antigravity-monitor/pending"
    content = json.dumps(dict(workspace=workspace_id, previous=previous, title=title), ensure_ascii=False).encode("utf-8")
    token = hashlib.sha256(content).hexdigest()[:16]
    path = pending / f"name-{workspace_id}-{token}.json"
    try:
        if path.read_bytes() == content:
            return
    except FileNotFoundError:
        pass
    pending.mkdir(parents=True, exist_ok=True)
    atomic_write(path, content)


GROUP_START = "# BEGIN antigravity-codex-monitor workspace groups"
GROUP_END = "# END antigravity-codex-monitor workspace groups"
PLUGIN_ENTRY_ID = "antigravity-monitor-workspaces"
_MONITOR_ID_LINE = re.compile(r"^(?:id|'id'|\"id\")[ \t]*:[ \t]*['\"]?" + re.escape(PLUGIN_ENTRY_ID) + r"['\"]?[ \t]*(?:#.*)?$")


def _is_monitor_plugin_item(item_lines, child_indent):
    first = re.match(r"^" + re.escape(child_indent) + r"-([ \t]+)(.*)$", item_lines[0].rstrip("\r\n"))
    if not first:
        return False
    if _MONITOR_ID_LINE.match(first.group(2)):
        return True
    key_prefix = " " * (len(child_indent) + 1 + len(first.group(1)))
    return any(line.startswith(key_prefix) and not line[len(key_prefix):len(key_prefix) + 1].isspace()
               and _MONITOR_ID_LINE.match(line[len(key_prefix):].rstrip("\r\n")) for line in item_lines[1:])


def _strip_monitor_insert_children(lines):
    indents = [m.group(1) for line in lines if (m := re.match(r"^([ \t]+)-(?:[ \t]|$)", line))]
    if not indents:
        return lines
    child_indent = min(indents, key=len)
    item_start = re.compile(r"^" + re.escape(child_indent) + r"-(?:[ \t]|$)")
    leading = []
    children = []
    current = None
    for line in lines:
        if item_start.match(line):
            current = [line]
            children.append(current)
        elif current is None:
            leading.append(line)
        else:
            current.append(line)
    kept = [item for item in children if not _is_monitor_plugin_item(item, child_indent)]
    if not kept:
        return None
    if len(kept) == len(children):
        return lines
    return [*leading, *(line for item in kept for line in item)]


def _strip_monitor_flow_list(body):
    out = []
    for line in body.splitlines(keepends=True):
        eol = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
        stripped = line[:-len(eol)] if eol else line
        core = stripped.rstrip()
        has_comma = core.endswith(",")
        candidate = core[:-1].rstrip() if has_comma else core
        try:
            parsed = json.loads(candidate)
        except ValueError:
            out.append(line)
            continue
        if (isinstance(parsed, dict) and list(parsed.keys()) == ["insert"]
                and isinstance(parsed["insert"], list)):
            remaining = [entry for entry in parsed["insert"]
                         if not (isinstance(entry, dict) and entry.get("id") == PLUGIN_ENTRY_ID)]
            if len(remaining) == len(parsed["insert"]):
                out.append(line)
            elif remaining:
                out.append(json.dumps({"insert": remaining}, ensure_ascii=False) + ("," if has_comma else "") + eol)
            continue
        out.append(line)
    return "".join(out)


def _strip_monitor_block_body(body):
    lines = body.splitlines(keepends=True)
    indents = [m.group(1) for line in lines if (m := re.match(r"^([ \t]*)-(?:[ \t]|$)", line))]
    if not indents:
        return body
    base_indent = min(indents, key=len)
    item_start = re.compile(r"^" + re.escape(base_indent) + r"-(?:[ \t]|$)")
    insert_block = re.compile(r"^" + re.escape(base_indent) + r"-[ \t]+insert[ \t]*:[ \t]*(?:#.*)?$")
    insert_flow = re.compile(r"^(" + re.escape(base_indent) + r"-[ \t]+insert[ \t]*:[ \t]*)(\[.*\])([ \t]*(?:#.*)?)$")
    leading = []
    items = []
    current = None
    for line in lines:
        if item_start.match(line):
            current = [line]
            items.append(current)
        elif current is None:
            leading.append(line)
        else:
            current.append(line)
    kept = []
    for item in items:
        head = item[0].rstrip("\r\n")
        eol = item[0][len(head):]
        if insert_block.match(head):
            remaining = _strip_monitor_insert_children(item[1:])
            if remaining is None:
                continue
            kept.append([item[0], *remaining])
        elif flow := insert_flow.match(head):
            try:
                parsed = json.loads(flow.group(2))
            except ValueError:
                kept.append(item)
                continue
            if isinstance(parsed, list):
                remaining = [entry for entry in parsed
                             if not (isinstance(entry, dict) and entry.get("id") == PLUGIN_ENTRY_ID)]
                if len(remaining) == len(parsed):
                    kept.append(item)
                elif remaining:
                    kept.append([flow.group(1) + json.dumps(remaining, ensure_ascii=False) + flow.group(3) + eol, *item[1:]])
                continue
            kept.append(item)
        else:
            kept.append(item)
    return "".join([*leading, *(line for item in kept for line in item)])


def insert_desktop_group(text, plugin, newline):
    # Locate only the root collection. Keep the user's YAML entries, comments,
    # quoting and encoding intact, even when upgrading an older installation
    # whose Python environment has no YAML parser.
    path = (plugin / "scripts/monitor-view/host.mjs").resolve().as_posix()
    offset = 0
    for line in text.splitlines(keepends=True):
        content = line.lstrip(" \t")
        if re.match(r"---(?=\s|$)", content):
            content = content[3:].lstrip(" \t")
        # A sequence may have an explicit tag and/or an anchor before it.
        content = re.sub(r"^(?:(?:&[^\s,\[\]{}]+|!<[^>]+>|![^\s]*)[ \t]+)*", "", content)
        value = content.strip()
        if not value or value.startswith(("#", "%")) or re.fullmatch(r"(?:&\S+|!\S*)", value):
            offset += len(line)
            continue
        if value.startswith("["):
            # A trailing comma is valid even when the original flow list is empty.
            pos = offset + len(line) - len(content) + 1
            entry = {"insert": [{"id": PLUGIN_ENTRY_ID, "name": path,
                                 "inject": ["workspaceRegistry", "sessionController"]}]}
            addition = newline.join((" " + GROUP_START + " (flow)", json.dumps(entry, ensure_ascii=False) + ",",
                                     GROUP_END + " (flow)", ""))
            return text[:pos] + addition + text[pos:]
        if re.match(r"-(?:\s|$)", value):
            indent = " " * (len(line) - len(content))
            # Insert ahead of existing entries so edits appended at EOF stay outside
            # the markers and unterminated trailing block scalars stay untouched.
            item = (GROUP_START, indent + "- insert:", indent + f"    - id: {PLUGIN_ENTRY_ID}",
                    indent + "      name: " + json.dumps(path, ensure_ascii=False),
                    indent + "      inject: [workspaceRegistry, sessionController]", GROUP_END, "")
            return text[:offset] + newline.join(item) + text[offset:]
        if re.match(r"\.\.\.(?:\s|$)", value):
            break
        raise ValueError(localize("DSH 桌面配置的根节点须为补丁列表，请检查 cordis.patch.yml。"))
    # An empty document (possibly comments or a document header) is an empty
    # patch list. Leave that list in place when the bridge is later removed.
    prefix = text[:offset]
    if prefix and not prefix.endswith("\n"):
        prefix += newline
    return insert_desktop_group(prefix + "[]" + newline + text[offset:], plugin, newline)


def desktop_change(plugin, enable=True, *, data_home=None):
    profile = (data_home if data_home is not None else home()) / "profiles" / "desktop"
    if not profile.is_dir():
        return False
    patch = profile / "cordis.patch.yml"
    original = patch.read_bytes() if patch.exists() else None
    raw = original or b""
    bom, encoding = next(((b, e) for b, e in ((codecs.BOM_UTF16_LE, "utf-16-le"),
                         (codecs.BOM_UTF16_BE, "utf-16-be"), (codecs.BOM_UTF8, "utf-8"))
                         if raw.startswith(b)), (b"", "utf-8"))
    try:
        text = raw[len(bom):].decode(encoding)
    except UnicodeError as exc:
        raise ValueError(localize("请将 DSH 配置保存为 UTF-8 或带 BOM 的 UTF-16：{0}", patch)) from exc
    newline = "\r\n" if "\r\n" in text else "\n"
    start, end = re.escape(GROUP_START), re.escape(GROUP_END)
    clean = re.sub(r"(?m) ?" + start + r" \(flow\)\r?\n([\s\S]*?)^" + end + r" \(flow\)(?:\r?\n|$)",
                   lambda match: _strip_monitor_flow_list(match.group(1)), text)
    clean = re.sub(r"(?m)^" + start + r"\r?\n([\s\S]*?)^" + end + r"(?:\r?\n|$)",
                   lambda match: _strip_monitor_block_body(match.group(1)), clean)
    if not enable and clean == text:
        return patch, original, raw
    result = insert_desktop_group(clean, plugin, newline) if enable else clean
    if not enable and not any(s.strip() and not s.lstrip().startswith("#") for s in result.splitlines()):
        result = result.rstrip() + newline + "[]" + newline
    return patch, original, bom + result.encode(encoding)


def publish_desktop(change):
    if not change:
        return False
    patch, original, result = change
    if (patch.read_bytes() if patch.exists() else None) != original:
        raise RuntimeError(localize("DSH 配置在安装期间发生了变化，请重试：{0}", patch))
    if result != (original or b""):
        atomic_write(patch, result)
    return True


def configure_desktop(plugin, enable=True, *, data_home=None):
    return publish_desktop(desktop_change(plugin, enable, data_home=data_home))
