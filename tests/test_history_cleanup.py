import concurrent.futures
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import conversation_delete
import dispatch_workspace
import followup_hook as hook
import routing


class HistoryCleanupTests(unittest.TestCase):
    def test_overflow_cleanup_requires_owned_receipt_or_watch(self):
        from types import SimpleNamespace
        self.job("owned")
        directories = [self.root / name / "chat" for name in ("receipt", "watch", "foreign", "link")]
        for directory in directories:
            directory.mkdir(parents=True)
        filename = hook.full_message_filename("owned")
        for directory in directories[:3]:
            (directory / filename).write_text("full")
        (directories[0] / hook.receipt_filename("owned")).write_text(json.dumps({"dispatch_id": "owned"}))
        watches = directories[1] / ".monitor-followup"
        watches.mkdir()
        (watches / (hook.key("owned") + ".json")).write_text(json.dumps({"id": "owned"}))
        (directories[2] / hook.receipt_filename("owned")).write_text(json.dumps({"dispatch_id": "foreign"}))
        unrelated = directories[0] / hook.full_message_filename("other")
        unrelated.write_text("other")
        target = directories[3] / "target"
        target.write_text("safe")
        try:
            (directories[3] / filename).symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink unavailable")
        (directories[3] / hook.receipt_filename("owned")).write_text(json.dumps({"dispatch_id": "owned"}))
        with routing.connection(True) as db:
            for directory in directories:
                hook.register_directory(db, "chat", directory)
            hook.remove_receipts(db, {"owned": SimpleNamespace(owner="chat")})
        self.assertFalse((directories[0] / filename).exists())
        self.assertFalse((directories[1] / filename).exists())
        self.assertEqual((directories[2] / filename).read_text(), "full")
        self.assertEqual(unrelated.read_text(), "other")
        self.assertTrue((directories[3] / filename).is_symlink())
        self.assertEqual(target.read_text(), "safe")

    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        env = patch.dict(os.environ, CODEX_HOME=str(self.root / "codex"), DSH_HOME=str(self.root / "dsh"),
                         HOME=str(self.root), USERPROFILE=str(self.root), ANTIGRAVITY_MONITOR_VERIFY_READ_ONLY="0",
                         ANTIGRAVITY_SCRATCH_DIR=str(self.root / "scratch"))
        env.start()
        self.addCleanup(env.stop)

    def job(self, dispatch):
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,conversation,prompt,cwd,mode,effort,resume,executor,status,
                created,started,updated,trace) VALUES(?,'chat','test','','read-only','low','','dsh','completed',1,1,2,?)""",
                       (dispatch, json.dumps({"final_message": dispatch, "model": "demo"})))

    def arm(self, directory, dispatch):
        hook.deliver(dict(conversationId="chat", artifactDirectoryPath=str(directory), hookEventName="PostToolUse",
                          toolCall=dict(name="schedule", args=dict(DurationSeconds=30, Prompt="Monitor-Dispatch: " + dispatch))))

    def wake(self, directory, prompt):
        hook.deliver(dict(conversationId="chat", artifactDirectoryPath=str(directory), hookEventName="PreInvocation",
                          lastUserInput=prompt))

    def delete(self, dispatch, confirmation=""):
        return conversation_delete.deletion(dispatch, dispatch, conversation_id="chat", confirmation=confirmation)

    def test_terminal_receipts_and_pending_watches_across_host_directories(self):
        self.job("first")
        self.job("second")
        config = {"mcpServers": {"monitor": {"env": {"CODEX_HOME": str(routing.database().parent)}}}}
        (self.root / "mcp_config.json").write_text(json.dumps(config))
        directories = [self.root / "host" / "a" / "chat", self.root / "host" / "b" / "chat"]
        with patch.object(hook, "ROOT", self.root), patch.dict(os.environ, CODEX_HOME=str(self.root / "host-profile")):
            for directory in directories:
                directory.mkdir(parents=True)
                self.arm(directory, "first")
                self.arm(directory, "second")
                self.wake(directory, "ordinary prompt")
            self.wake(directories[0], "Monitor-Dispatch: first")
        unrelated = directories[0] / "notes.json"
        unrelated.write_text("notes")
        token = self.delete("first")["confirmation"]
        for directory in directories:
            self.assertTrue((directory / hook.receipt_filename("first")).is_file())
        self.assertTrue(self.delete("first", token)["deleted"])
        self.arm(directories[0], "first")  # A timer scheduled before deletion can complete afterwards.
        for directory in directories:
            watches = directory / ".monitor-followup"
            self.assertFalse((directory / hook.receipt_filename("first")).exists())
            self.assertFalse((watches / (hook.key("first") + ".json")).exists())
            self.assertTrue((directory / hook.receipt_filename("second")).is_file())
            self.assertFalse((watches / (hook.key("second") + ".json")).exists())
            remaining = json.loads((directory / hook.receipt_filename("second")).read_bytes())
            self.assertTrue(remaining["timer_pending"])
            wake = dict(conversationId="chat", artifactDirectoryPath=str(directory),
                        hookEventName="PreInvocation", lastUserInput="Monitor-Dispatch: second")
            self.assertIn("second: completed", str(hook.deliver(wake)))
            self.assertEqual(hook.deliver(wake), {})
        self.assertEqual(unrelated.read_text(), "notes")

    def test_legacy_receipt_discovery_and_confirmed_route_survive_last_job(self):
        self.job("old")
        with routing.connection(True) as db:
            db.execute("INSERT INTO routes VALUES ('chat','dsh')")
        installed = self.root / "host/.gemini/config/plugins/antigravity-codex-monitor"
        dirs = [self.root / ".gemini/antigravity/brain/chat", self.root / "host/.gemini/antigravity-cli/brain/chat"]
        for directory in dirs:
            directory.mkdir(parents=True)
            (directory / hook.receipt_filename("old")).write_text(json.dumps({"dispatch_id": "old"}))
        watch = dirs[1] / ".monitor-followup"
        watch.mkdir()
        foreign = watch / (hook.key("old") + ".json")
        foreign.write_text(json.dumps({"id": "different"}))
        with patch.object(hook, "ROOT", installed):
            self.delete("old", self.delete("old")["confirmation"])
        for directory in dirs:
            self.assertFalse((directory / hook.receipt_filename("old")).exists())
        self.assertTrue(foreign.is_file())
        with routing.connection() as db:
            self.assertEqual(routing.saved_executor(db, "chat"), "dsh")

    def test_codex_missing_thread_preserves_record_while_compressed_rollout_exists(self):
        self.job("cold")
        sid = "00000000-0000-4000-8000-000000000123"
        home = routing.database().parent
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET executor='codex',trace=? WHERE id='cold'", (json.dumps({"session_id": sid}),))
        archive = home / "archived_sessions" / ("rollout-" + sid + ".jsonl.zst")
        archive.parent.mkdir()
        archive.touch()
        token = self.delete("cold")["confirmation"]
        messages = [dict(id=1, result=dict(codexHome=str(home))), dict(id=2, error=dict(message=sid + " not found"))]
        with patch.object(routing, "executable", return_value=sys.executable), \
                patch.object(conversation_delete.dsh_control, "kill_posix_group"), patch.object(conversation_delete.subprocess, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            for retained in (True, False):
                proc.stdout = io.StringIO("\n".join(json.dumps(message) for message in messages) + "\n")
                if retained:
                    with self.assertRaisesRegex(ValueError, "Codex 删除失败"):
                        self.delete("cold", token)
                    archive.unlink()
                else:
                    self.assertTrue(self.delete("cold", token)["deleted"])

    def test_in_flight_wake_cannot_restore_a_deleted_receipt(self):
        import dispatch_status
        self.job("race")
        directory = self.root / "custom/chat"
        directory.mkdir(parents=True)
        self.arm(directory, "race")
        token = self.delete("race")["confirmation"]
        read, deleting = threading.Event(), threading.Event()
        summary, locked = dispatch_status.summary, hook.locked

        def paused_summary(*args, **kwargs):
            result = summary(*args, **kwargs)
            read.set()
            self.assertTrue(deleting.wait(5))
            return result

        @contextmanager
        def traced_lock(path):
            if read.is_set():
                deleting.set()
            with locked(path):
                yield

        with patch.object(dispatch_status, "summary", paused_summary), patch.object(hook, "locked", traced_lock):
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                wake = pool.submit(self.wake, directory, "Monitor-Dispatch: race")
                self.assertTrue(read.wait(5))
                self.assertTrue(self.delete("race", token)["deleted"])
                wake.result(timeout=5)
        self.assertFalse((directory / hook.receipt_filename("race")).exists())

    @unittest.skipUnless(shutil.which("git"), "Git is required")
    def test_snapshot_ignores_display_configuration_when_creating_and_extending(self):
        project = self.root / "project"
        project.mkdir()

        def git(*args):
            subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)

        git("init", "-q")
        git("config", "user.name", "test")
        git("config", "user.email", "test@example.com")
        files = [project / scope / "file.txt" for scope in ("a", "b")]
        for path in files:
            path.parent.mkdir()
            path.write_text("first\nsecond\nthird\nfourth\n")
        git("add", ".")
        git("commit", "-qm", "initial")
        for path in files:
            path.write_text("first\nmodified\nthird\nfourth\n")
        for label, color, context in (("color", "always", "3"), ("context", "auto", "0")):
            git("config", "color.ui", color)
            git("config", "diff.context", context)
            for path in files:
                with self.subTest(configuration=label, scope=path.parent.name):
                    checkout = dispatch_workspace.working_directory(dict(
                        id="job", conversation=label, cwd=str(path.parent), mode="write", resume="", executor="codex"))
                    self.assertEqual((checkout / path.name).read_text(), path.read_text())
