"""Discover the same executor binaries for the installer and the monitor."""
import os
import pathlib
import shutil


def executable(name):
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        programs = pathlib.Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"
        path = (programs / "DeepSeek Harness/resources/runtime/cli/bin/dsh.cmd" if name == "dsh"
                else programs / "OpenAI/Codex/bin/codex.exe")
        if path.is_file():
            return str(path)
    return None
