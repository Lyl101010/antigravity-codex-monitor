from collections import deque
import json
import os
from pathlib import Path
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import uuid

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN))
import dispatch_log
import routing


class CancellationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.log = self.root / "codex-worker-dispatches.json"
        self.stderr_tails = {}
        self.env = dict(os.environ, CODEX_HOME=str(self.root), ANTIGRAVITY_MONITOR_PYTHON=sys.executable)
        self.stub = self.root / "sleeping.py"
        self.stub.write_text("import json, time, os, pathlib\n"
                             "pathlib.Path(os.environ['CHILD_MARK']).write_text(str(os.getpid()))\n"
                             "print(json.dumps({'type':'thread.started','thread_id':'native-test'}),flush=True)\n"
                             "time.sleep(90)\n", encoding="utf-8")
        if os.name == "nt":
            self.cli = self.root / "codex.cmd"
            self.cli.write_text('@"%TEST_PYTHON%" "%TEST_CLI%"\n', encoding="ascii")
        else:
            self.cli = self.root / "codex"
            self.cli.write_text('#!/bin/sh\nexec "$TEST_PYTHON" "$TEST_CLI"\n', encoding="utf-8")
            self.cli.chmod(0o755)

    def wait_for(self, check, timeout=14, did=None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if value := check():
                return value
            time.sleep(.08)
        self.fail("Timed out waiting for the owned test process or its terminal record. " +
                  (self.diagnostics(did) if did else ""))

    def row(self, did):
        return next((r for r in dispatch_log.read(self.log) if r["dispatch_id"] == did), {})

    def diagnostics(self, did):
        output = bytes(self.stderr_tails[did]).decode("utf-8", errors="replace")
        return f"{did} status={self.row(did).get('status')}, launcher stderr={output}"

    def launch(self, did):
        if os.name == "nt":
            command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PLUGIN/"scripts/run-codex.ps1"),
                       "-CodexPath", str(self.cli), "-TargetPath", str(self.root), "-InPlace",
                       "-Mode", "read-only", "-Prompt", "fixture", "-DispatchId", did]
        else:
            command = ["bash", str(PLUGIN/"scripts/run-codex.sh"), "--codex-path", str(self.cli), "--target-path",
                       str(self.root), "--in-place", "--mode", "read-only", "--prompt", "fixture", "--dispatch-id", did]
        marker = self.root / (did + ".pid")
        proc = subprocess.Popen(command, env=dict(self.env, CHILD_MARK=str(marker), TEST_PYTHON=sys.executable,
                                                 TEST_CLI=str(self.stub)), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        tail = self.stderr_tails[did] = deque(maxlen=2000)

        def capture_stderr():
            with proc.stderr as stream:
                while chunk := stream.read1(4096):
                    tail.extend(chunk)

        reader = threading.Thread(target=capture_stderr, daemon=True)
        reader.start()

        def cleanup():
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=12)
            # A killed launcher can leave its relay holding stderr briefly. EOF covers all writers.
            reader.join(timeout=12)
            self.assertFalse(reader.is_alive(), f"{did}: launcher descendants still hold stderr open")

        self.addCleanup(cleanup)
        self.wait_for(lambda: self.row(did).get("session_id") == "native-test", did=did)
        return proc, int(marker.read_text()), self.row(did)

    def test_explicit_cancel_is_scoped_to_one_live_dispatch(self):
        proc, pid, first = self.launch("first")
        other, _, second = self.launch("other")
        self.assertTrue(dispatch_log.active(self.log, first))
        with self.assertRaises(ValueError):
            dispatch_log.request_stop("first", second["run_token"], self.log)
        dispatch_log.recover(self.log)
        self.assertEqual(self.row("first")["status"], "running")
        dispatch_log.request_stop("first", first["run_token"], self.log)
        self.assertEqual(proc.wait(timeout=12), 130, self.diagnostics("first"))
        self.assertEqual(self.row("first")["status"], "aborted")
        self.assertFalse(routing.worker_alive(pid))
        self.assertIsNone(other.poll())
        self.assertEqual(self.row("other")["status"], "running")
        dispatch_log.request_stop("other", second["run_token"], self.log)
        self.assertEqual(other.wait(timeout=12), 130, self.diagnostics("other"))

    def test_routed_attempt_reaches_supervisor_and_stops_its_cli(self):
        import dashboard_server
        attempt = uuid.uuid4().hex
        self.env["AGCM_ATTEMPT_ID"] = attempt
        with patch.dict(os.environ, CODEX_HOME=str(self.root)), patch.object(dashboard_server, "DISPATCH_LOG", self.log):
            with routing.connection(True) as db:
                db.execute("""INSERT INTO jobs(id,conversation,executor,prompt,cwd,mode,effort,resume,status,
                    created,started,updated,attempt_id) VALUES ('job','room','codex','fixture','','read-only',
                    'low','','running',1,1,1,?)""", (attempt,))
            proc, pid, record = self.launch("job")
            self.assertEqual(record["attempt_id"], attempt)
            self.assertTrue(dashboard_server.stop_dispatch("job", attempt, "room")["requested"])
            self.assertEqual(proc.wait(timeout=12), 130, self.diagnostics("job"))
            self.assertFalse(routing.worker_alive(pid))
            self.assertEqual(self.row("job")["status"], "aborted")

    def test_external_launcher_death_stops_the_actual_cli_and_finishes_history(self):
        signals = (None,) if os.name == "nt" else (signal.SIGTERM, signal.SIGINT, signal.SIGKILL)
        for sig in signals:
            with self.subTest(signal=sig):
                did = "external-" + str(int(sig or 0))
                proc, pid, entry = self.launch(did)
                if sig is None:
                    proc.kill()
                else:
                    proc.send_signal(sig)
                proc.wait(timeout=12)
                self.wait_for(lambda: self.row(did).get("status") == "aborted", did=did)
                self.wait_for(lambda: not routing.worker_alive(pid))
                self.assertFalse(dispatch_log.active(self.log, entry))

    @unittest.skipIf(os.name == "nt", "POSIX signal exit codes")
    def test_external_signal_to_cli_finishes_the_live_launcher(self):
        proc, pid, _ = self.launch("direct")
        os.kill(pid, signal.SIGTERM)
        self.assertEqual(proc.wait(timeout=12), 143)
        row = self.row("direct")
        self.assertEqual((row["status"], row["exit_code"]), ("aborted", 143))
        self.assertTrue(row["ended_at"])

    @unittest.skipIf(os.name == "nt", "POSIX process groups")
    def test_macos_exiting_group_requires_the_child_to_have_stopped(self):
        stop_child = runpy.run_path(str(PLUGIN / "scripts/supervise_codex.py"))["stop_child"]
        for stopped in (True, False):
            with self.subTest(stopped=stopped):
                child = Mock(pid=42)
                child.poll.return_value = None
                if not stopped:
                    child.wait.side_effect = subprocess.TimeoutExpired("owned test CLI", 1.5)
                with patch.object(sys, "platform", "darwin"), patch.object(os, "killpg", side_effect=[None, PermissionError(1, "EPERM")]):
                    if stopped:
                        stop_child(child)
                    else:
                        with self.assertRaises(PermissionError):
                            stop_child(child)
                child.wait.assert_any_call(timeout=1.5)

    def test_backend_persists_disappeared_lease_and_keeps_legacy_uncertainty(self):
        row = dict(dispatch_id="disappeared", run_host=socket.gethostname(), run_token=uuid.uuid4().hex, status="running")
        old = dict(dispatch_id="legacy", status="running")
        dispatch_log.write(self.log, [row, old])
        dispatch_log.recover(self.log)
        self.assertEqual(self.row("disappeared")["status"], "aborted")
        self.assertEqual(self.row("legacy")["status"], "running")
        dispatch_log.recover(self.log, historical={dispatch_log.record_key(old):"completed"})
        self.assertEqual(self.row("legacy")["status"], "completed")
