"""Run-scoped panel cancellation for a single DSH headless process tree."""
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import socket
import sys
import threading
import uuid

import dispatch_log


@contextmanager
def live_run():
    run = {"run_token": uuid.uuid4().hex, "run_host": socket.gethostname()}
    lease = dispatch_log.lease_path(dispatch_log.log_path(), run)
    lease.parent.mkdir(parents=True, exist_ok=True)
    flag = lease.with_suffix(".dsh-stop")
    try:
        with dispatch_log.locked(lease):
            flag.touch(exist_ok=False)
            yield run, flag
    finally:
        flag.unlink(missing_ok=True)
        lease.unlink(missing_ok=True)


def request_stop(token):
    run = {"run_token": token, "run_host": socket.gethostname()}
    path = dispatch_log.log_path()
    lease = dispatch_log.lease_path(path, run)
    if not lease or dispatch_log.active(path, run) is not True:
        raise ValueError("这笔 DSH 任务已结束，请刷新面板")
    # Open the owner's existing signal file. A late click cannot recreate it.
    with lease.with_suffix(".dsh-stop").open("r+b") as flag:
        flag.write(b"1")


def command(args):
    if os.name == "nt":
        # This wrapper holds a kill-on-close Job containing DSH and its descendants.
        return [sys._base_executable, "-I", str(Path(__file__).with_name("windows_job.py")), *args]
    return args


def stop_tree(child):
    try:
        if os.name == "nt":
            child.kill()
        else:
            os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


@contextmanager
def watch(child, flag):
    finished = threading.Event()
    stopped = threading.Event()
    errors = []

    def monitor():
        try:
            while not finished.is_set():
                if flag.stat().st_size:
                    stop_tree(child)
                    stopped.set()
                    return
                finished.wait(0.2)
        except OSError as exc:
            errors.append(exc)
            child.kill()

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        yield stopped
    except BaseException:
        stop_tree(child)
        raise
    finally:
        finished.set()
        watcher.join()
    if errors:
        raise errors[0]
