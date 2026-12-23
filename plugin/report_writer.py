"""Only new UTF-8 text files, anchored to the directory the user accepted."""
from contextlib import ExitStack, contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat


def identity(directory):
    if not isinstance(directory, str) or not directory or any(ord(c)<32 for c in directory):
        raise ValueError("Invalid directory.")
    path = Path(directory)
    if not path.is_absolute() or '..' in path.parts or str(path).startswith(('\\\\', '//')):
        raise ValueError("Use an existing local absolute directory.")
    if os.name == 'nt':
        import ctypes
        if not re.fullmatch(r'[a-zA-Z]:', path.drive) or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
            raise ValueError("Use a local fixed drive.")
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Links and reparse points are not allowed.")
    if not info.st_ino:
        raise ValueError("Directory identity unavailable.")
    return f"{info.st_dev}:{info.st_ino}"


def describe(report):
    filename = report["filename"]
    if (not isinstance(filename, str) or not re.fullmatch(r"[\w-][\w .-]{0,119}\.(?:md|txt)", filename, re.I)
            or re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)", filename.split('.')[0].strip(), re.I)):
        raise ValueError("Unsafe report filename.")
    text = report["text"]
    if not isinstance(text, str) or not text.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]",text):
        raise ValueError("Invalid text.")
    value = text.encode("utf8")
    digest = hashlib.sha256(value).hexdigest()
    if len(value)>65536 or len(value)!=report["bytes"] or digest!=report["digest"]:
        raise ValueError("Report content changed or too large.")
    directory = report["directory"]
    stamp = identity(directory)
    if os.path.lexists(Path(directory) / filename):
        raise FileExistsError("File already exists.")
    return dict(directory=str(Path(directory)), root_id=stamp, filename=filename, digest=digest, bytes=len(value))


@contextmanager
def anchored(path, stamp):
    with ExitStack() as locks:
        if os.name == "nt":
            # Lock each directory against replacement. Open the link itself so
            # a junction cannot be swapped in during handle acquisition.
            import ctypes
            from ctypes import wintypes as wt
            api = ctypes.WinDLL("kernel32",use_last_error=True)
            create = api.CreateFileW
            create.argtypes = [wt.LPCWSTR,wt.DWORD,wt.DWORD,wt.LPVOID,wt.DWORD,wt.DWORD,wt.HANDLE]
            create.restype = wt.HANDLE
            api.CloseHandle.argtypes = [wt.HANDLE]
            for p in (*reversed(path.parents),path):
                h = create(str(p), 0x80, 3, None, 3, 0x02200000, None)
                if h == wt.HANDLE(-1).value:
                    raise ctypes.WinError(ctypes.get_last_error())
                locks.callback(api.CloseHandle,h)
                if getattr(p.lstat(), "st_file_attributes",0) & 0x400:
                    raise ValueError("Unsafe directory.")
            # CREATE_NEW never opens an existing reparse point. Deny replacement
            # and write-sharing on the newly opened file as well.
            def open_new(name):
                import msvcrt
                h = create(str(path/name), 0xc0000000, 0, None, 1, 0x00200080, None)
                if h == wt.HANDLE(-1).value:
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    return msvcrt.open_osfhandle(h, os.O_BINARY|os.O_RDWR)
                except OSError:
                    api.CloseHandle(h)
                    raise
        else:
            directory = None
            for part in path.parts:
                directory = os.open(part, os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW, dir_fd=directory)
                locks.callback(os.close, directory)
            info = os.fstat(directory)
            if f"{info.st_dev}:{info.st_ino}" != stamp:
                raise ValueError("Directory changed.")
            def open_new(name):
                return os.open(name, os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_RDWR, 0o600, dir_fd=directory)
        if identity(str(path)) != stamp:
            raise ValueError("Directory changed.")
        yield open_new


def create_report(report, expected):
    if describe(report) != expected:
        raise ValueError("The approved report changed.")
    with anchored(Path(expected["directory"]), expected["root_id"]) as open_new:
        with os.fdopen(open_new(expected["filename"]), "w+b") as handle:
            raw = report["text"].encode("utf8")
            if handle.write(raw) != expected["bytes"]:
                raise OSError("Incomplete write.")
            handle.flush()
            os.fsync(handle.fileno())
            handle.seek(0)
            if handle.read() != raw:
                raise OSError("Report verification failed.")
