from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import conversation_delete as deletion
import dispatch_log
import routing


class ConversationDeletionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, CODEX_HOME=str(self.root / "codex"), DSH_HOME=str(self.root / "dsh"),
                         ANTIGRAVITY_MONITOR_VERIFY_READ_ONLY="0")
        env.start()
        self.addCleanup(env.stop)
        # Older launch receipts are optional. Never consult a developer's live chat history.
        history = patch.object(deletion.legacy_dispatch, "history", return_value=())
        history.start()
        self.addCleanup(history.stop)

    def job(self, did, native, status="completed", *, executor="dsh", resume="", handoff=""):
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,conversation,prompt,cwd,mode,effort,resume,executor,status,
                          created,started,updated,trace) VALUES(?,'owner','same title','','read-only','low',?,?,?,
                          1,1,1,?)""", (did, resume, executor, status, json.dumps({"session_id":native, "handoff_from":handoff})))
            db.execute("INSERT INTO job_events VALUES(?,1,'{}')", (did,))

    def call(self, did, token="", scope="owner"):
        return deletion.result(dispatch_id=did, session_id=did, conversation_id=scope, confirmation=token)

    def test_reopen_after_deleting_last_job_can_choose_new_chat_defaults(self):
        routing.save_new_chat_models("codex", policy="allow_override", model="local/before")
        self.job("only", "session-only")
        with patch.object(deletion, "delete_dsh"):
            self.assertTrue(self.call("only", self.call("only")["confirmation"])["deleted"])
        self.assertEqual(routing.overview_conversation(), "")
        self.assertEqual(routing.context_state("")["default_codex_model"], "local/before")
        routing.save_new_chat_models("codex", model="local/after")
        self.assertEqual(routing.context_state("next")["default_codex_model"], "local/after")

    def test_codex_deletion_uses_expanded_profile(self):
        from io import StringIO
        home = self.root / ".codex"
        home.mkdir()
        sid = "00000000-0000-4000-8000-000000000001"
        self.job("profile-test", sid, executor="codex")
        with patch.dict(os.environ, USERPROFILE=str(self.root), HOME=str(self.root), CODEX_HOME="~/.codex"), \
                patch.object(routing, "executable", return_value=sys.executable), \
                patch.object(deletion.dsh_control, "kill_posix_group"), patch.object(deletion.subprocess, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            proc.stdout = StringIO(json.dumps({"id":1, "result":{"codexHome":str(home)}}) + "\n"
                                   + json.dumps({"id":2, "result":{}}) + "\n")
            deletion.delete_codex(sid)
            self.assertEqual(spawn.call_args.kwargs["env"]["CODEX_HOME"], str(home.resolve()))

    def test_native_deletion_leaves_unrelated_writes_and_launcher_lock_available(self):
        self.job("first", "session-1")
        token = self.call("first")["confirmation"]
        def while_deleting(native):
            self.assertEqual(native, "session-1")
            self.job("other", "session-2")
            with dispatch_log.locked(dispatch_log.log_path().with_suffix(".json.os-lock"), wait=False):
                with routing.connection() as db:
                    self.assertTrue(db.execute("SELECT 1 FROM deleting_sessions WHERE native=?", (native,)).fetchone())
        with patch.object(deletion, "delete_dsh", side_effect=while_deleting):
            self.assertTrue(self.call("first", token)["deleted"])
        with routing.connection() as db:
            self.assertTrue(db.execute("SELECT 1 FROM jobs WHERE id='other'").fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM deleting_sessions").fetchone())

    def test_confirm_rechecks_all_rounds_and_preserves_handoff_and_neighbor(self):
        sid = "session-one"
        self.job("first", sid)
        self.job("neighbor", "session-other")
        self.job("handoff", "session-successor", resume=sid, handoff=sid)
        folder = self.root / "dsh/sessions/project" / sid
        folder.mkdir(parents=True)
        (folder / "session.v4.jsonl.zstd").write_bytes(b"test")
        cache = self.root / "dsh/storages/session_projcache/sessions" / (sid + ".json")
        cache.parent.mkdir(parents=True)
        cache.write_text("test")
        old = self.call("first")["confirmation"]
        self.job("resumed", sid, status="running")
        self.assertIn("error", self.call("first", old))
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET status='completed' WHERE id='resumed'")
        self.assertIn("error", self.call("first", old))
        self.assertTrue(folder.is_dir())
        self.assertIn("error", self.call("first", scope="elsewhere"))
        with deletion.dsh_lease(folder):
            self.assertIn("error", self.call("first", self.call("first")["confirmation"]))
        token = self.call("first")["confirmation"]
        # Interrupted native cleanup leaves the ledger available for another confirmation.
        with patch.object(deletion.dsh_groups, "atomic_write", side_effect=OSError("busy")):
            self.assertIn("error", self.call("first", token))
        self.assertTrue(self.call("first", token)["deleted"])
        self.assertFalse(folder.exists())
        self.assertFalse(cache.exists())
        with routing.connection() as db:
            for table, column in (("jobs", "id"), ("job_events", "job_id")):
                self.assertEqual({r[0] for r in db.execute(f"SELECT {column} FROM {table}")}, {"neighbor", "handoff"})

    def test_reject_unowned_id_and_paths(self):
        self.job("bad-path", "session-../../private")
        self.assertIn("error", self.call("bad-path", self.call("bad-path")["confirmation"]))
        self.assertIn("error", self.call("not-a-dispatch"))
        self.job("never-started", "")
        with patch.object(deletion, "delete_dsh", side_effect=AssertionError("no native file")):
            self.assertTrue(self.call("never-started", self.call("never-started")["confirmation"])["deleted"])

    def test_launcher_cleanup_recovers_without_removing_a_reused_id(self):
        self.job("retired", "", executor="codex")
        path = dispatch_log.log_path()
        record = {"dispatch_id":"retired","status":"completed","started_at":"original"}
        dispatch_log.write(path, [record])
        token = self.call("retired")["confirmation"]
        with patch.object(dispatch_log, "write", side_effect=OSError("sharing violation")):
            self.assertIn("error", self.call("retired", token))
        later = {**record, "started_at":"later"}
        dispatch_log.write(path, [record, later])
        deletion.recover_launcher_cleanup(path)
        self.assertEqual(dispatch_log.read(path), [later])
        with routing.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 0)

    def test_launcher_only_and_spawned_dispatch(self):
        import dashboard_server
        routing.database().parent.mkdir(parents=True)
        native_db = routing.database().with_name("state_5.sqlite")
        with closing(sqlite3.connect(native_db)) as db, db:
            db.execute("CREATE TABLE thread_spawn_edges(parent_thread_id,child_thread_id)")
            db.execute("INSERT INTO thread_spawn_edges VALUES('parent','child')")
        self.job("subtask", "child", executor="codex")
        path = dispatch_log.log_path()
        keep = dict(dispatch_id="other", session_id="unrelated", status="completed")
        dispatch_log.write(path, [dict(dispatch_id="older",session_id="parent",status="completed"), keep])
        args = dict(dispatch_id="older", session_id="parent", all_history=True)
        with patch.object(dashboard_server, "state_database", return_value=native_db), patch.object(deletion,"delete_codex") as delete:
            plan = deletion.result(**args)
            self.assertEqual(plan["count"], 2)
            self.assertTrue(deletion.result(**args, confirmation=plan["confirmation"])["deleted"])
            delete.assert_called_once_with("parent")
        self.assertEqual(dispatch_log.read(path), [keep])
