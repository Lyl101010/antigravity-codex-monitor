import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import dispatch_log
import event_followup
import routing
import windows_job


class FakeParentWatch:
    def __init__(self, *, die_after_waits=None, dead=False):
        self.dead = dead
        self.die_after_waits = die_after_waits
        self.wait_calls = 0

    def alive(self):
        return not self.dead

    def wait(self, seconds):
        self.wait_calls += 1
        if self.die_after_waits is not None and self.wait_calls >= self.die_after_waits:
            self.dead = True
        return self.dead


class FakeChild:
    def __init__(self, *, exit_immediately=False):
        self.pid = 99999
        self.returncode = 0 if exit_immediately else None
        self.stdin = mock.Mock()
        self.killed = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


class SidecarSupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = self.tmp.name

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("CODEX_HOME", None)
        else:
            os.environ["CODEX_HOME"] = self.old_home
        self.tmp.cleanup()

    def test_supervise_exits_cleanly_when_parent_dies_during_monitoring(self):
        watch = FakeParentWatch(die_after_waits=1)
        child = FakeChild()
        with mock.patch.object(event_followup.subprocess, "Popen", return_value=child) as popen:
            rc = event_followup.supervise(poll_seconds=0.01, parent_watch=watch)
        self.assertEqual(rc, 0)
        self.assertEqual(popen.call_count, 1)
        child.stdin.close.assert_called_once()

    def test_supervise_exits_when_parent_dies_while_waiting_for_lock(self):
        watch = FakeParentWatch(die_after_waits=1)
        lock_path = Path(self.tmp.name) / ".monitor-supervisor.lock"
        with dispatch_log.locked(lock_path, wait=False):
            with mock.patch.object(event_followup.subprocess, "Popen") as popen:
                rc = event_followup.supervise(poll_seconds=0.01, parent_watch=watch)
        self.assertEqual(rc, 0)
        self.assertEqual(watch.wait_calls, 1)
        popen.assert_not_called()

    def test_supervise_exits_during_backoff_without_restarting_child(self):
        watch = FakeParentWatch(die_after_waits=1)
        child = FakeChild(exit_immediately=True)
        with mock.patch.object(event_followup.subprocess, "Popen", return_value=child) as popen:
            rc = event_followup.supervise(poll_seconds=0.01, parent_watch=watch)
        self.assertEqual(rc, 0)
        self.assertEqual(popen.call_count, 1)

    def test_supervise_entrypoint_does_not_fall_through_to_serve(self):
        src = (ROOT / "plugin" / "event_followup.py").read_text(encoding="utf-8")
        self.assertIn('if "--supervise" in sys.argv:\n        sys.exit(supervise())', src)

    def test_parent_watch_detects_real_process_exit(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
        try:
            with windows_job.ParentWatch(proc.pid) as watch:
                self.assertTrue(watch.alive())
                self.assertFalse(watch.wait(0.05))
                proc.terminate()
                proc.wait(timeout=5)
                self.assertTrue(watch.wait(2.0))
                self.assertFalse(watch.alive())
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    def test_failure_summary_excludes_stderr_and_secrets(self):
        secret = "PRIVATE_CHAT_SENTINEL_998877"
        exc = RuntimeError(f"agentapi exited 1: {secret} (event deadbeef)")
        summary = event_followup._failure_summary(exc)
        self.assertEqual(summary, "RuntimeError(exit=1)")
        self.assertNotIn(secret, summary)
        self.assertNotIn("deadbeef", summary)

        # Verify DeliveryPool.collect() never leaks stderr sentinel into stderr logs or last_failure.
        import io
        from concurrent.futures import Future
        pool = event_followup.DeliveryPool(workers=1)
        try:
            fut = Future()
            fut.set_result(subprocess.CompletedProcess(["agentapi"], 1, b"", secret.encode()))
            pool.active["owner-1"] = (
                fut,
                lambda resp: event_followup._confirm_send("ev-1", "owner-1", "msg", resp),
                "0123456789abcdef",
                time.monotonic(),
            )
            buf = io.StringIO()
            with mock.patch.object(event_followup.sys, "stderr", buf):
                pool.collect()
            self.assertEqual(pool.last_failure, "RuntimeError(exit=1)")
            self.assertNotIn(secret, pool.last_failure)
            self.assertNotIn(secret, buf.getvalue())
        finally:
            pool.close()


if __name__ == "__main__":
    unittest.main()
