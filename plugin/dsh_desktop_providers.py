"""Opt-in llm-pi-ai provider overlay inherited from the DSH desktop profile."""
from contextlib import contextmanager
import codecs
import os
from pathlib import Path
import tempfile

if __package__:
    from .codex_paths import dsh_home
else:
    from codex_paths import dsh_home

FLAG = "ANTIGRAVITY_MONITOR_DSH_DESKTOP_PROVIDERS"
ENTRY_ID = "llm-pi-ai"
MAX_BYTES = 4 * 1024 * 1024


class _Malformed(Exception):
    pass


def desktop_patch_path(env=None):
    return dsh_home(env) / "profiles" / "desktop" / "cordis.patch.yml"


def _decode(raw):
    if raw.startswith(codecs.BOM_UTF16_LE):
        raw, encoding = raw[2:], "utf-16-le"
    elif raw.startswith(codecs.BOM_UTF16_BE):
        raw, encoding = raw[2:], "utf-16-be"
    elif raw.startswith(codecs.BOM_UTF8):
        raw, encoding = raw[3:], "utf-8"
    else:
        encoding = "utf-8"
    try:
        return raw.decode(encoding)
    except UnicodeError:
        return None


def _ignorable(line):
    stripped = line.lstrip(" \t")
    return not stripped or stripped.startswith("#")


def _indent(line):
    prefix = line[:len(line) - len(line.lstrip(" \t"))]
    if "\t" in prefix:
        raise _Malformed
    return len(prefix)


def _strip_comment(text):
    quote = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote == '"':
            if char == "\\":
                index += 2
                continue
            if char == '"':
                quote = None
        elif quote == "'":
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    index += 2
                    continue
                quote = None
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or text[index - 1] in " \t"):
            return text[:index].rstrip()
        index += 1
    return text.rstrip()


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def _split_mapping(text):
    quote = None
    depth = 0
    index = 0
    while index < len(text):
        char = text[index]
        if quote == '"':
            if char == "\\":
                index += 2
                continue
            if char == '"':
                quote = None
        elif quote == "'":
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    index += 2
                    continue
                quote = None
        elif char in "\"'":
            quote = char
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth = max(0, depth - 1)
        elif char == ":" and depth == 0 and (index + 1 == len(text) or text[index + 1] in " \t"):
            key = text[:index].rstrip()
            if not key:
                return None
            return key, text[index + 1:].lstrip(" \t")
        index += 1
    return None


def _balanced_flow(text):
    stack = []
    quote = None
    index = 0
    while index < len(text):
        char = text[index]
        if quote == '"':
            if char == "\\":
                index += 2
                continue
            if char == '"':
                quote = None
        elif quote == "'":
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    index += 2
                    continue
                quote = None
        elif char in "\"'":
            quote = char
        elif char in "[{":
            stack.append(char)
        elif char in "]}":
            if not stack or (char == "]" and stack[-1] != "[") or (char == "}" and stack[-1] != "{"):
                return False
            stack.pop()
        index += 1
    return quote is None and not stack


def _root_entries(text):
    lines = text.splitlines()
    entries = []
    root_indent = None
    start = None
    for index, line in enumerate(lines):
        if _ignorable(line):
            continue
        indent = _indent(line)
        content = line[indent:]
        if indent == 0 and (content == "---" or content.startswith("--- ")):
            if start is not None:
                entries.append((start, index, root_indent))
                start = None
            continue
        if indent == 0 and (content == "..." or content.startswith("... ")):
            if start is not None:
                entries.append((start, index, root_indent))
                start = None
            break
        if root_indent is None:
            if not content.startswith("-"):
                return lines, []
            root_indent = indent
        if indent < root_indent:
            raise _Malformed
        if indent == root_indent and content.startswith("-") and (len(content) == 1 or content[1] in " \t"):
            if start is not None:
                entries.append((start, index, root_indent))
            start = index
    if start is not None:
        entries.append((start, len(lines), root_indent))
    return lines, entries


def _fields_from_items(items, key_indent):
    fields = []
    current = None
    for indent, content, raw in items:
        if indent is None:
            if current is not None:
                current["lines"].append(raw)
            continue
        if indent == key_indent:
            if not content or content.startswith("-") or content[0] in "[{":
                raise _Malformed
            split = _split_mapping(content)
            if split is None:
                raise _Malformed
            key, inline = split
            current = {"key": _unquote(key), "inline": inline, "lines": [], "indent": indent}
            fields.append(current)
        elif indent > key_indent:
            if current is None:
                raise _Malformed
            current["lines"].append(raw)
        else:
            raise _Malformed
    return fields


def _entry_fields(lines, start, end, root_indent):
    dash = lines[start]
    indent = _indent(dash)
    rest = dash[indent + 1:]
    if rest and rest[0] not in " \t":
        raise _Malformed
    stripped = rest.lstrip(" \t")
    items = []
    key_indent = None
    if stripped and not stripped.startswith("#"):
        key_indent = root_indent + 1 + len(rest) - len(stripped)
        items.append((key_indent, stripped, dash))
    for index in range(start + 1, end):
        line = lines[index]
        if _ignorable(line):
            items.append((None, "", line))
            continue
        current_indent = _indent(line)
        if current_indent <= root_indent:
            raise _Malformed
        if key_indent is None:
            key_indent = current_indent
        items.append((current_indent, line[current_indent:], line))
    if key_indent is None:
        raise _Malformed
    return _fields_from_items(items, key_indent)


def _scalar_value(field):
    inline = _strip_comment(field["inline"]).strip()
    if inline:
        return _unquote(inline)
    meaningful = [raw for raw in field["lines"] if not _ignorable(raw)]
    if not meaningful:
        return None
    if len(meaningful) > 1:
        return None
    raw = meaningful[0]
    indent = _indent(raw)
    if indent <= field["indent"]:
        raise _Malformed
    return _unquote(_strip_comment(raw[indent:]).strip())


def _block_fields(field):
    inline = _strip_comment(field["inline"]).strip()
    if inline:
        if inline in ("{}", "null", "~"):
            return []
        raise _Malformed
    items = []
    child_indent = None
    for raw in field["lines"]:
        if _ignorable(raw):
            items.append((None, "", raw))
            continue
        indent = _indent(raw)
        if indent <= field["indent"]:
            raise _Malformed
        if child_indent is None:
            child_indent = indent
        items.append((indent, raw[indent:], raw))
    if child_indent is None:
        return []
    return _fields_from_items(items, child_indent)


def _providers_lines(field):
    inline = _strip_comment(field["inline"]).strip()
    if inline:
        if inline in ("{}", "null", "~"):
            return None
        if not inline.startswith("{"):
            return None
        if inline == "{}" or not _balanced_flow(inline):
            raise _Malformed
        return ["    providers: " + inline]
    lines = field["lines"]
    base = None
    first = last = None
    for index, raw in enumerate(lines):
        if _ignorable(raw):
            continue
        indent = _indent(raw)
        if indent <= field["indent"]:
            raise _Malformed
        if base is None:
            base = indent
            first = index
        last = index
    if base is None:
        return None
    for index in range(first, last + 1):
        raw = lines[index]
        if _ignorable(raw):
            continue
        indent = _indent(raw)
        if indent < base:
            raise _Malformed
        if indent == base:
            content = raw[indent:]
            if content.startswith("-") or content.startswith("?"):
                raise _Malformed
            split = _split_mapping(content)
            if split is None:
                raise _Malformed
            key, inline_value = split
            if not _unquote(key).strip():
                raise _Malformed
            value = _strip_comment(inline_value).strip()
            if value.startswith(("{", "[")) and not _balanced_flow(value):
                raise _Malformed
    block = []
    for index in range(first, last + 1):
        raw = lines[index]
        if not raw.strip():
            block.append("")
            continue
        if _ignorable(raw):
            stripped = raw.lstrip(" \t")
            indent = len(raw) - len(raw.lstrip(" "))
            block.append(" " * (6 + max(0, indent - base)) + stripped)
            continue
        indent = _indent(raw)
        block.append(" " * (6 + indent - base) + raw[indent:])
    return ["    providers:", *block]


def _providers(text):
    lines, entries = _root_entries(text)
    providers = None
    for start, end, root_indent in entries:
        try:
            fields = _entry_fields(lines, start, end, root_indent)
        except _Malformed:
            if any(ENTRY_ID in line for line in lines[start:end]):
                providers = None
            continue
        id_field = next((field for field in fields if field["key"] == "id"), None)
        if id_field is None:
            continue
        try:
            is_target = _scalar_value(id_field) == ENTRY_ID
        except _Malformed:
            if any(ENTRY_ID in line for line in lines[start:end]):
                providers = None
            continue
        if not is_target:
            continue
        config_field = next((field for field in fields if field["key"] == "config"), None)
        if config_field is None:
            continue
        try:
            config_fields = _block_fields(config_field)
            providers_field = next((field for field in config_fields if field["key"] == "providers"), None)
            providers = None if providers_field is None else _providers_lines(providers_field)
        except _Malformed:
            providers = None
    return providers


def extract_overlay(path):
    """Return a minimal --patch YAML for desktop llm-pi-ai providers, or None."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > MAX_BYTES:
        return None
    text = _decode(raw)
    if text is None:
        return None
    try:
        providers = _providers(text)
    except _Malformed:
        return None
    if not providers:
        return None
    return "\n".join([
        "# Generated by antigravity-codex-monitor: llm-pi-ai.config.providers from the DSH desktop profile.",
        "- id: llm-pi-ai",
        "  config:",
        *providers,
        "",
    ])


@contextmanager
def overlay_patch(env=None):
    """Yield a private temporary --patch path when enabled and available."""
    env = os.environ if env is None else env
    if env.get(FLAG) != "1":
        yield None
        return
    text = extract_overlay(desktop_patch_path(env))
    if not text:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="dsh-desktop-providers-") as private:
        try:
            os.chmod(private, 0o700)
        except OSError:
            pass
        path = os.path.join(private, "desktop-providers.yml")
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        yield path
