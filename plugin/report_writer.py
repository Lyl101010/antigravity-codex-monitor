"""Single-file UTF-8 operations pinned to a user-selected local directory."""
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
            def open_new(name, existing=False, writable=True):
                import msvcrt
                h = create(str(path/name), 0xc0000000 if writable else 0x80000000,
                           0, None, 3 if existing else 1, 0x00200080, None)
                if h == wt.HANDLE(-1).value:
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    return msvcrt.open_osfhandle(h, os.O_BINARY|(os.O_RDWR if writable else os.O_RDONLY))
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
            def open_new(name, existing=False, writable=True):
                flags = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_RDWR if writable else os.O_RDONLY)
                if not existing:
                    flags |= os.O_CREAT | os.O_EXCL
                return os.open(name, flags, 0o600, dir_fd=directory)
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


def file_target(tool, args):
    """Parse only plain local file calls. Never reinterpret a sandbox escalation."""
    fields = {'write':{'file_path','content'}, 'edit':{'file_path','old_string','new_string','replace_all'}}
    if tool not in fields or not isinstance(args,dict) or set(args)-fields[tool]:
        raise ValueError("Not a scoped write or edit.")
    target = Path(args['file_path'])
    if (not target.is_absolute() or '..' in target.parts or str(target).startswith(('\\\\','//'))
            or not re.fullmatch(r'[\w-][\w .-]{0,159}\.[a-zA-Z0-9]{1,16}',target.name)
            or re.fullmatch(r'(?:con|prn|aux|nul|com\d|lpt\d)',target.name.split('.')[0].strip(),re.I)):
        raise ValueError("Expected a local text file.")
    return target


def snapshot(handle, limit):
    info = os.fstat(handle.fileno())
    if (not stat.S_ISREG(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400
            or info.st_nlink!=1 or not info.st_ino or info.st_size>limit):
        raise ValueError("Unsupported or oversized target.")
    handle.seek(0)
    raw = handle.read(limit+1)
    if len(raw)!=info.st_size or b'\0' in raw:
        raise ValueError("File changed or is not text.")
    return raw.decode('utf8'), f'{info.st_dev}:{info.st_ino}:{info.st_mtime_ns}'


def plan_file(tool, args, grant, rules):
    path = file_target(tool,args)
    if (path.parent!=Path(grant['directory']) or path.suffix.lower() not in rules['extensions']
            or identity(str(path.parent))!=grant['root_id']):
        raise ValueError("Target outside the grant.")
    existing = os.path.lexists(path)
    operation = 'edit' if tool=='edit' else ('replace' if existing else 'create')
    if operation not in rules['operations'] or (operation=='edit' and not existing):
        raise ValueError("File operation not granted.")
    before = file_id = None
    limit = grant['max_bytes']
    if existing:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError("Not a regular file.")
        with anchored(path.parent,grant['root_id']) as opener:
            with os.fdopen(opener(path.name,True,False),'rb') as handle:
                before,file_id = snapshot(handle,limit)
    if tool=='edit':
        old,new,all_matches = args['old_string'],args['new_string'],args.get('replace_all',False)
        if not isinstance(old,str) or not old or not isinstance(new,str) or type(all_matches)!=bool:
            raise ValueError("Invalid replacement.")
        count = before.count(old)
        if not count or (count!=1 and not all_matches) or len(before)+count*(len(new)-len(old))>limit:
            raise ValueError("Match or size changed.")
        text = before.replace(old,new)
    else:
        text = args['content']
    if (not isinstance(text,str) or text==before or not text.strip() or len(text)>limit
            or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f]',text) or len(text.encode())>limit):
        raise ValueError("Invalid or oversized text.")
    raw = text.encode()
    return dict(operation=operation, directory=grant['directory'], root_id=grant['root_id'], filename=path.name,
                bytes=len(raw), digest=hashlib.sha256(raw).hexdigest(),file_id=file_id,
                before_digest=hashlib.sha256(before.encode()).hexdigest() if existing else None,
                text=text,before=before)


def describe_file(plan):
    return {k:plan[k] for k in ('operation','directory','root_id','filename','bytes','digest','file_id','before_digest')}


def apply_file(plan, expected):
    """Compare on the same locked handle used to write, without truncating on open."""
    raw = plan['text'].encode()
    if (describe_file(plan)!=expected or len(raw)!=expected['bytes'] or len(raw)>65536
            or hashlib.sha256(raw).hexdigest()!=expected['digest']):
        raise ValueError("File request changed.")
    existing = expected['operation']!='create'
    path = Path(expected['directory'])/expected['filename']
    if file_target('write',{'file_path':str(path)}).parent!=Path(expected['directory']):
        raise ValueError("Invalid target.")
    with anchored(path.parent,expected['root_id']) as opener:
        with os.fdopen(opener(path.name,existing),'r+b',buffering=0) as handle:
            if existing:
                if os.name!='nt':
                    import fcntl
                    fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                original,file_id = snapshot(handle,65536)
                if file_id!=expected['file_id'] or hashlib.sha256(original.encode()).hexdigest()!=expected['before_digest']:
                    raise ValueError("File changed during approval.")
            def write_and_check(data):
                handle.seek(0)
                if handle.write(data)!=len(data):
                    raise OSError("Incomplete write.")
                handle.truncate(len(data))
                os.fsync(handle.fileno())
                handle.seek(0)
                if handle.read(len(data)+1)!=data:
                    raise OSError("File verification failed.")
            try:
                write_and_check(raw)
            except OSError:
                if existing:
                    write_and_check(original.encode())
                raise
