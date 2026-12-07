from contextlib import closing, redirect_stdout
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import event_followup as events
import followup_hook
import routing


class EventFollowupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, HOME=temp.name, USERPROFILE=temp.name, CODEX_HOME=temp.name, DSH_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.owner = "case-a"
        self.brain = self.root / ".gemini/antigravity/brain"
        (self.brain / self.owner).mkdir(parents=True)
        self.host = self.brain.parent / "conversation_summaries.db"
        with closing(sqlite3.connect(self.host)) as db, db:
            db.execute("CREATE TABLE conversation_summaries(conversation_id TEXT PRIMARY KEY,status TEXT)")
            db.execute("INSERT INTO conversation_summaries VALUES (?,?)", (self.owner, "CASCADE_RUN_STATUS_IDLE"))
        self.add_job("first")
        events.register(self.owner, "first")

    def add_job(self, did, owner=None, parent=""):
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,conversation,parent_dispatch_id,prompt,cwd,mode,effort,executor,resume,
                attempt_id,status,created,updated) VALUES (?,?,?,'test',?,'read-only','low','codex','','try','pending',1,1)""",
                       (did, owner or self.owner, parent, str(self.root)))

    def set_host(self, status):
        with closing(sqlite3.connect(self.host)) as db, db:
            db.execute("UPDATE conversation_summaries SET status=?", (status,))

    def launch(self):
        p = subprocess.Popen([sys.executable, events.__file__, self.owner, "--home", str(self.root)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def close():
            if p.poll() is None:
                p.kill()
            p.communicate()
        self.addCleanup(close)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            with routing.connection() as db:
                if db.execute("SELECT 1 FROM event_listeners WHERE pid=?", (p.pid,)).fetchone():
                    return p
            if p.poll() is not None:
                self.fail(p.communicate())
            time.sleep(.025)
        self.fail("receiver did not register")

    def delivered(self, p, did, state):
        out, err = p.communicate(timeout=8)
        self.assertEqual(p.returncode, 0, err)
        event, = json.loads(out)["events"]
        self.assertEqual((event["dispatch_id"], event["state"]), (did, state))
        return json.loads((self.brain / self.owner / event["receipt"]).read_text(encoding="utf8"))

    def test_cross_process_busy_stop_failure_and_panel_child(self):
        self.set_host("CASCADE_RUN_STATUS_RUNNING")
        listener = self.launch()
        self.add_job("unrelated", "case-b")
        routing.cancel_pending("case-b", "unrelated")
        routing.cancel_pending(self.owner, "first")
        time.sleep(1.0)
        self.assertIsNone(listener.poll())
        self.assertFalse((self.brain / self.owner / followup_hook.receipt_filename("first")).exists())
        self.set_host("CASCADE_RUN_STATUS_IDLE")
        self.delivered(listener, "first", "aborted")
        listener = self.launch()
        self.add_job("child", parent="first")
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET status='failed' WHERE id='child'")
        self.delivered(listener, "child", "failed")

    def test_question_reply_and_completion_after_more_than_twenty_changes(self):
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET status='running' WHERE id='first'")
        for i in range(25):
            qid = "q" + str(i)
            routing.record_question(self.owner, "first", qid, attempt_id="try", kind="user_input",
                                    source="codex_rpc", source_event_key=qid, reply_route="live_rpc",
                                    payload={"questions":[{"id":"k","question":"Continue?","allow_free_text":True}]})
            with routing.connection(True) as db:
                notices = events.candidates(db, self.owner, consume=True, artifacts=self.brain / self.owner)
            self.assertEqual([n["state"] for n in notices], ["awaiting_user"])
            routing.submit_question_reply(self.owner, "first", qid, "r"+qid, {"k":"yes"}, attempt_id="try")
            routing.claim_pending_reply("first", "try")
            routing.mark_reply_delivered("r"+qid)
        with routing.connection(True) as db:
            db.execute("UPDATE jobs SET status='completed' WHERE id='first'")
        self.delivered(self.launch(), "first", "completed")

    def test_replay_registers_existing_child_and_fallback_names_outstanding_dispatches(self):
        self.add_job("parent")
        self.add_job("early-child", parent="parent")
        events.register(self.owner, "parent")
        events.register(self.owner, "parent")
        self.host.unlink()
        result = events.wait(self.owner)
        self.assertEqual(result["followup"], "timer_fallback")
        self.assertEqual({r["dispatch_id"] for r in result["dispatches"]}, {"first", "parent", "early-child"})

    def test_closed_panel_recovers_worker_lost_before_terminal_write(self):
        with routing.connection(True) as db:
            db.execute("""UPDATE jobs SET status='running',trace='{"launch_pid":12345}',updated=1 WHERE id='first'""")
        sock = Mock()
        sock.recv.side_effect = socket.timeout()
        output = io.StringIO()
        with patch.object(routing, "worker_alive", return_value=False), redirect_stdout(output):
            events.receive(self.owner, sock)
        self.assertEqual(json.loads(output.getvalue())["events"][0]["state"], "aborted")
        sock.recv.assert_called_once()

    def test_timer_fallback_and_foreign_host(self):
        self.assertEqual(events.host_state("case-b"), (None, None))
        self.assertEqual(events.wait("case-b")["followup"], "timer_fallback")
        with patch.object(followup_hook, "use_server_home"):
            followup_hook.deliver(dict(conversationId=self.owner, artifactDirectoryPath=str(self.brain/self.owner),
                hookEventName="PostToolUse", toolCall={"name":"schedule","args":{
                    "DurationSeconds":30,"Prompt":"Monitor-Dispatch: first"}}))
        with routing.connection() as db:
            self.assertFalse(events.watched(db, "first"))

