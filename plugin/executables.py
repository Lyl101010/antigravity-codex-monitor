"""Locate executor CLIs without changing PATH or executing candidate programs."""
import configparser
from functools import lru_cache
import os
import re
import json
from pathlib import Path
import platform
import shlex
import subprocess
import sys
import time
from threading import Lock
if __package__:
    from .monitor_language import active_language, localize, use_language
    from .codex_paths import codex_home
else:
    from monitor_language import active_language, localize, use_language
    from codex_paths import codex_home


def absolute(value):
    """Ignore missing/relative entries instead of searching the active project."""
    if value:
        path = Path(os.path.expanduser(os.path.expandvars(str(value).strip().strip('"'))))
        if path.is_absolute():
            return path
    return None


def npm_prefix():
    for key in ("npm_config_prefix", "NPM_CONFIG_PREFIX"):
        prefix = absolute(os.environ.get(key))
        if prefix:
            return prefix
    config = absolute(os.environ.get("NPM_CONFIG_USERCONFIG") or os.environ.get("npm_config_userconfig")) or Path.home() / ".npmrc"
    try:
        with config.open(encoding="utf-8-sig", errors="replace") as stream:
            prefix = None
            for line in stream:
                key, sep, value = line.partition("=")
                if sep and key.strip().lower() == "prefix":
                    prefix = absolute(value.strip().strip("'\""))
            return prefix
    except OSError:
        return None


def windows_install_dirs(name):
    import winreg

    relative = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    products = {"DeepSeek Harness"} if name == "dsh" else {"Codex", "OpenAI Codex", "Codex CLI"}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, relative, 0, winreg.KEY_READ | view) as parent:
                    for index in range(winreg.QueryInfoKey(parent)[0]):
                        try:
                            with winreg.OpenKey(parent, winreg.EnumKey(parent, index)) as entry:
                                if winreg.QueryValueEx(entry, "DisplayName")[0] in products:
                                    root = absolute(winreg.QueryValueEx(entry, "InstallLocation")[0])
                                    if root:
                                        yield root
                        except OSError:
                            continue
            except OSError:
                continue


def windows_path_dirs():
    import winreg

    for hive, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                      (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(hive, key) as entry:
                yield from winreg.QueryValueEx(entry, "Path")[0].split(";")
        except OSError:
            continue


def mac_app(bundle):
    script = ('ObjC.import("AppKit"); ObjC.unwrap($.NSWorkspace.sharedWorkspace'
              f'.URLForApplicationWithBundleIdentifier("{bundle}").path) || ""')
    try:
        result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", script],
                                capture_output=True, text=True, encoding="utf-8", timeout=2)
        if result.returncode == 0:
            return absolute(result.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def linux_app_dirs(name):
    ids = (("com.deepseek.dsh", "deepseek-harness", "DeepSeek Harness") if name == "dsh"
           else ("com.openai.codex", "codex", "Codex"))
    data_dirs = [os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share",
                 *os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")]
    for data in data_dirs:
        base = absolute(data)
        if not base:
            continue
        for app_id in ids:
            config = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                config.read(base / "applications" / (app_id + ".desktop"), encoding="utf-8")
                parts = shlex.split(config.get("Desktop Entry", "Exec"))
                launcher = absolute(parts[0]) if parts else None
                if launcher:
                    yield launcher.parent
            except (OSError, UnicodeError, ValueError, configparser.Error):
                continue


@lru_cache(maxsize=6)
def registered_dirs(name, platform, refresh):
    # The visible panel polls frequently. Cache directory metadata, not file existence.
    if platform == "win32":
        dirs = list(windows_path_dirs())
        for root in windows_install_dirs(name):
            dirs.extend([root / "resources/runtime/cli/bin", root / "bin"] if name == "dsh" else
                        [root / "bin", root / "resources", root / "app/resources"])
    elif platform == "darwin":
        bundle_id = "com.deepseek.dsh" if name == "dsh" else "com.openai.codex"
        bundle_name = "DeepSeek Harness.app" if name == "dsh" else "Codex.app"
        relative = "Contents/Resources/runtime/cli/bin" if name == "dsh" else "Contents/Resources"
        dirs = [root / relative for root in (mac_app(bundle_id), Path.home() / "Applications" / bundle_name,
                                              Path("/Applications") / bundle_name) if root]
    else:
        dirs = []
        for root in linux_app_dirs(name):
            dirs.extend([root / "resources/runtime/cli/bin", root / "bin"] if name == "dsh" else
                        [root / "resources", root / "bin"])
    return dirs


def search_dirs(name, platform):
    windows = platform == "win32"
    yield from os.environ.get("PATH", os.defpath).split(os.pathsep)
    if name == "codex":
        yield os.environ.get("CODEX_INSTALL_DIR")
        current = codex_home() / "packages/standalone/current"
        yield current / "bin"
        yield current
    prefix = npm_prefix()
    if prefix:
        yield prefix if windows else prefix / "bin"
    yield os.environ.get("PNPM_HOME")
    yield Path.home() / ".local/bin"
    if windows:
        appdata = absolute(os.environ.get("APPDATA"))
        local = absolute(os.environ.get("LOCALAPPDATA"))
        if appdata:
            yield appdata / "npm"
        if local:
            yield local / "Programs" / ("DeepSeek Harness/resources/runtime/cli/bin" if name == "dsh" else "OpenAI/Codex/bin")
            yield local / "pnpm"
    else:
        yield os.environ.get("NVM_BIN")
        yield os.environ.get("XDG_BIN_HOME")
        yield Path.home() / ("Library/pnpm" if platform == "darwin" else ".local/share/pnpm")
        brew = absolute(os.environ.get("HOMEBREW_PREFIX"))
        if brew:
            yield brew / "bin"
        yield Path.home() / ".npm-global/bin"
        yield "/usr/local/bin"
        yield "/opt/homebrew/bin" if platform == "darwin" else "/home/linuxbrew/.linuxbrew/bin"
    yield from registered_dirs(name, platform, int(time.monotonic() // 10))


def executable(name):
    if name not in ("codex", "dsh"):
        raise ValueError(f"Unknown executor: {name}")
    windows = sys.platform == "win32"
    extensions = (".exe", ".cmd", ".bat", ".com") if windows else ("",)
    override = os.environ.get(f"ANTIGRAVITY_MONITOR_{name.upper()}_PATH")
    if override:
        path = absolute(override)
        if path and (not windows or path.suffix.lower() in extensions) and path.is_file() and os.access(path, os.X_OK):
            return str(path)
        return None
    seen = set()
    for value in search_dirs(name, sys.platform):
        folder = absolute(value)
        if not folder or folder in seen:
            continue
        seen.add(folder)
        for extension in extensions:
            path = folder / (name + extension)
            if path.is_file() and os.access(path, os.X_OK):
                return str(path)
    return None

def codex_command(path, *, allow_custom=False):
    """Bypass npm's batch interpreter and its implicit current-directory Node lookup."""
    shim = Path(path)
    if sys.platform != "win32" or shim.suffix.lower() not in (".cmd", ".bat"):
        return [str(shim)]
    if not shim.is_absolute():
        raise ValueError(localize("Codex 启动程序须为绝对路径"))
    with shim.open("rb") as stream:
        source = stream.read(16385)
    body = source.lower().replace(b"/", b"\\")
    # Global npm prefixes keep node_modules beside the shim. Local npm .bin
    # shims point one level up to the package inside that same node_modules.
    local = shim.parent.name.lower() == ".bin" and shim.parent.parent.name.lower() == "node_modules"
    prefix = rb"\.\." if local else b"node_modules"
    entry_ref = rb"(?:%~dp0|%dp0%)\\?" + prefix + rb"\\@openai\\codex\\bin\\codex\.(?:js|exe)(?=[\s\x22]|$)"
    modules = shim.parent.parent if local else shim.parent / "node_modules"
    package = modules / "@openai/codex"
    if shim.stem.lower() != "codex" or len(body) > 16384 or not re.search(entry_ref, body):
        # pnpm global shims may point through a versioned global directory or its .pnpm tree.
        refs = re.findall(r'"([^"\r\n]*[\\/]@openai[\\/]codex[\\/]bin[\\/]codex\.(?:js|exe))"', os.fsdecode(source), re.I)
        entry = None
        for ref in refs:
            ref = re.sub(r"^%(?:~dp0|dp0%)[\\/]?", lambda _: str(shim.parent) + os.sep, ref, flags=re.I)
            candidate = Path(ref)
            if candidate.is_absolute() and candidate.is_file():
                entry = candidate
                break
        if entry is None:
            explicit = absolute(os.environ.get("ANTIGRAVITY_MONITOR_CODEX_PATH"))
            standalone = codex_home() / "packages/standalone/current"
            if allow_custom or (explicit and explicit == shim) or shim.parent in (standalone, standalone / "bin"):
                return [str(shim)]
            raise ValueError(localize("自定义批处理入口请通过 ANTIGRAVITY_MONITOR_CODEX_PATH 指定"))
        package = entry.parent.parent
        if entry.suffix.lower() == ".exe":
            return [str(entry)]
    for binary in (shim.with_suffix(".exe"), package / "bin/codex.exe"):
        if binary.is_file():
            return [str(binary)]
    machine = platform.machine().lower()
    arch = {"amd64": ("x64", "x86_64"), "x86_64": ("x64", "x86_64"),
            "arm64": ("arm64", "aarch64"), "aarch64": ("arm64", "aarch64")}.get(machine)
    if arch:
        variant = "codex-win32-" + arch[0]
        binary = Path("vendor") / (arch[1] + "-pc-windows-msvc") / "codex/codex.exe"
        for root in (package / "node_modules/@openai" / variant, package.parent / variant, package):
            if (root / binary).is_file():
                return [str(root / binary)]
    entry = package / "bin/codex.js"
    # npm either colocates Node with its shim or uses a separately installed runtime.
    # Never pass a bare program name or a relative PATH entry to CreateProcess.
    if entry.is_file():
        folders = [shim.parent]
        if nvm := absolute(os.environ.get("NVM_SYMLINK")):
            folders.append(nvm)
        for key in ("ProgramW6432", "ProgramFiles"):
            if folder := absolute(os.environ.get(key)):
                folders.append(folder / "nodejs")
        folders.extend(path for part in os.environ.get('PATH', '').split(os.pathsep) if (path := absolute(part)))
        for folder in folders:
            node = folder / "node.exe"
            if node.is_file():
                return [str(node), str(entry)]
    raise ValueError(localize("找不到与 npm Codex 配套的安全启动程序"))


_version_cache = {}
_version_locks = {name: Lock() for name in ("codex", "dsh")}


def _probe(name, path):
    try:
        command = codex_command(path) if name == "codex" else [path]
        result = subprocess.run([*command, "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {"available": False, "path": path, "reason": localize("版本检测失败（{0}）", type(exc).__name__)}
    output = (result.stdout + b"\n" + result.stderr).decode("utf-8", "replace")
    version = next((line.strip()[:160] for line in output.splitlines() if re.search(r"\b\d+\.\d+(?:\.\d+)?\b", line)), "")
    if result.returncode or not version:
        return {"available": False, "path": path, "reason": localize("版本检测失败（退出码 {0}）", result.returncode)}
    return {"available": True, "path": path, "version": version}


def probe(name):
    path = executable(name)
    try:
        if path:
            signature = (path, os.stat(path).st_mtime_ns, active_language())
            with _version_locks[name]:
                cached = _version_cache.get(name)
                if cached and cached[0] == signature and time.monotonic() < cached[1]:
                    return cached[2]
                result = _probe(name, path)
                ttl = 60 if result["available"] else 3
                _version_cache[name] = (signature, time.monotonic() + ttl, result)
                return result
    except OSError:
        pass
    return {"available": False, "path": path, "reason": localize("未找到 {0} 命令，请检查安装或自定义路径", name)}


def refresh():
    for name, lock in _version_locks.items():
        with lock:
            _version_cache.pop(name, None)
    registered_dirs.cache_clear()


def ready_executable(name):
    result = probe(name)
    return result["path"] if result["available"] else None


if __name__ == "__main__":
    with use_language(os.environ.get("ANTIGRAVITY_MONITOR_PROBE_LANG") or active_language()):
        print(json.dumps({name: probe(name) for name in ("codex", "dsh")}, ensure_ascii=True))
