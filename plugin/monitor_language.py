"""The user's panel language lives alongside Monitor history, outside the plugin install."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import json
import os
from pathlib import Path
import tempfile

if __package__:
    from .codex_paths import codex_home
else:
    from codex_paths import codex_home

DEFAULT = "zh-CN"
LANGUAGES = (DEFAULT, "en")
_override = ContextVar("monitor_message_language", default=None)


def preferred_language():
    try:
        value = (codex_home() / "antigravity-monitor-language").read_text("ascii").strip()
    except (OSError, UnicodeError):
        return DEFAULT
    return value if value in LANGUAGES else DEFAULT


def save_language(value):
    if value not in LANGUAGES:
        raise ValueError(localize("不支持的界面语言"))
    target = codex_home() / "antigravity-monitor-language"
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".monitor-language-")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(value + "\n")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return {"language": value}


@contextmanager
def use_language(language):
    token = _override.set(language)
    try:
        yield
    finally:
        _override.reset(token)


@lru_cache(maxsize=1)
def english_messages():
    return json.loads(Path(__file__).with_name("messages.en.json").read_text("utf-8"))


def active_language():
    return _override.get() or preferred_language()


def localize(source, *values):
    language = active_language()
    template = english_messages().get(source, source) if language == "en" else source
    return template.format(*values) if values else template

