"""Contain a Windows process tree before starting its first child."""
import subprocess
import sys


def protect_windows_children():
    # Put this supervisor in its own kill-on-close job before it starts the CLI.
    # Windows then cleans up the whole descendant tree if the supervisor itself dies.
    import ctypes
    from ctypes import wintypes as wt

    class BasicLimits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wt.DWORD),
                    ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
                    ("active_processes", wt.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", wt.DWORD), ("scheduling", wt.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wt.HANDLE
    job = wt.HANDLE(kernel.CreateJobObjectW(None, None))
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel.AssignProcessToJobObject(job, wt.HANDLE(-1))):
        # The handle is intentionally retained until the supervising process exits.
        return
    error = ctypes.get_last_error()
    kernel.CloseHandle(job)
    raise ctypes.WinError(error)


class ParentWatch:
    """Detect parent exit without PID-reuse hazards on Windows."""

    def __init__(self, ppid=None):
        import os
        self.ppid = os.getppid() if ppid is None else int(ppid)
        self._is_parent = (ppid is None) or (self.ppid == os.getppid())
        self._handle = None
        self._dead = False
        self._kernel = None
        if os.name == "nt" and self.ppid > 0:
            import ctypes
            from ctypes import wintypes as wt
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
            kernel.OpenProcess.restype = wt.HANDLE
            kernel.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
            kernel.WaitForSingleObject.restype = wt.DWORD
            kernel.CloseHandle.argtypes = [wt.HANDLE]
            handle = kernel.OpenProcess(0x00100000, False, self.ppid)  # SYNCHRONIZE
            if handle:
                self._handle = handle
                self._kernel = kernel
            elif ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER: PID does not exist
                self._dead = True

    def wait(self, seconds):
        """Return True if the parent has exited; False if still alive or indeterminate."""
        import os
        import time
        if self._dead:
            return True
        if os.name == "nt":
            if self._handle is not None:
                ms = max(0, int(seconds * 1000))
                res = self._kernel.WaitForSingleObject(self._handle, ms)
                if res == 0:  # WAIT_OBJECT_0
                    self._dead = True
                    return True
                if res == 0x102:  # WAIT_TIMEOUT
                    return False
                # WAIT_FAILED or unexpected status: stay conservative, do not false-exit.
                if seconds > 0:
                    time.sleep(seconds)
                return False
            if seconds > 0:
                time.sleep(seconds)
            return False
        # POSIX fallback: re-parented or ESRCH means original parent exited.
        deadline = time.monotonic() + max(0.0, seconds)
        while True:
            if self._is_parent and self.ppid > 1 and os.getppid() != self.ppid:
                self._dead = True
                return True
            try:
                os.kill(self.ppid, 0)
            except ProcessLookupError:
                self._dead = True
                return True
            except PermissionError:
                pass
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(0.25, remaining))

    def alive(self):
        return not self.wait(0)

    def close(self):
        if self._handle is not None and self._kernel is not None:
            try:
                self._kernel.CloseHandle(self._handle)
            except OSError:
                pass
            self._handle = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


if __name__ == "__main__":
    try:
        protect_windows_children()
    except OSError:
        # The parent still owns this process tree and uses taskkill on timeout.
        pass
    sys.exit(subprocess.call(sys.argv[1:], stdin=sys.stdin, stdout=sys.stdout, stderr=sys.stderr))
