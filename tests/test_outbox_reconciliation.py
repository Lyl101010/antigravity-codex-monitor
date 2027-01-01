import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import event_followup
import routing
import terminal_events


class OutboxReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = self.tmp.name
        self.events_dir = Path(self.tmp.name) / "events"
        self.events_dir.mkdir()
        self.artifacts = Path(self.tmp.name) / "artifacts"
        self.artifacts.mkdir()
        self.owner = "conv-reconcile-1"

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("CODEX_HOME", None)
        else:
            os.environ["CODEX_HOME"] = self.old_home
        self.tmp.cleanup()

    def _insert_job(self, db, did, status="completed", attempt="att-1"):
        now = routing.now_ms()
        db.execute(
            """INSERT INTO jobs (id,conversation,prompt,cwd,mode,effort,resume,executor,status,created,started,updated,ended_ms,attempt_id,trace)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (did, self.owner, "task", self.tmp.name, "write", "medium", "", "codex", status,
             now - 20000, now - 19000, now - 15000, now - 15000 if status != "running" else None, attempt, "{}"),
        )

    def test_select_skips_non_terminal_in_retry_window_so_ready_terminal_is_not_blocked(self):
        with routing.connection(True) as db:
            event_followup.install_schema(db)
            self._insert_job(db, "job-a", status="running", attempt="att-a")
            self._insert_job(db, "job-b", status="completed", attempt="att-b")
            now = routing.now_ms()
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,0,?)",
                       ("job-a", self.owner, json.dumps(["att-a", "awaiting_user", {"q1": 1}])))
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,0,?)",
                       ("job-b", self.owner, json.dumps(["att-b", "completed", {}])))
            # job-a has an attempted awaiting_user inside 90s retry window
            db.execute("INSERT INTO event_outbox(id,dispatch,prompt,attempted_ms) VALUES (?,?,?,?)",
                       ("ev-a", "job-a", "Monitor event ev-a. Dispatch job-a is awaiting_user.", now - 5000))
            # job-b has a ready terminal waiting for first send
            db.execute("INSERT INTO event_outbox(id,dispatch,prompt,attempted_ms) VALUES (?,?,?,0)",
                       ("ev-b", "job-b", "Monitor event ev-b. Dispatch job-b is completed.",))
            db.execute("INSERT INTO event_terminals(id,attempt,status,ready,batch) VALUES (?,?,?,?,NULL)",
                       ("ev-b", "att-b", "completed", now - 20000))

            chosen = terminal_events.select(db, self.owner, allow_wait=True)
            self.assertIsNotNone(chosen)
            self.assertEqual(chosen["id"], "ev-b")

    def test_stale_attempted_awaiting_user_is_superseded_when_job_completes(self):
        with routing.connection(True) as db:
            event_followup.install_schema(db)
            self._insert_job(db, "job-done", status="completed", attempt="att-1")
            now = routing.now_ms()
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,1,?)",
                       ("job-done", self.owner, json.dumps(["att-1", "awaiting_user", {"q1": 1}])))
            db.execute("INSERT INTO event_outbox(id,dispatch,prompt,attempted_ms) VALUES (?,?,?,?)",
                       ("ev-old-q", "job-done", "Monitor event ev-old-q. Dispatch job-done is awaiting_user.", now - 5000))

        idle_since = {self.owner: 0.0}
        with mock.patch.object(event_followup, "host_state", return_value=("CASCADE_RUN_STATUS_IDLE", self.artifacts)):
            with mock.patch.object(event_followup, "deliver_one", return_value=False):
                event_followup.process_owner(self.owner, idle_since, ["agentapi"], self.events_dir)

        with routing.connection(False) as db:
            old_row = db.execute("SELECT 1 FROM event_outbox WHERE id='ev-old-q'").fetchone()
            self.assertIsNone(old_row)
            # Must NOT fabricate confirmation for superseded reminder
            fake_conf = db.execute("SELECT 1 FROM event_confirmations WHERE id='ev-old-q'").fetchone()
            self.assertIsNone(fake_conf)
            # Terminal event must now be staged
            term = db.execute("SELECT o.dispatch, t.status FROM event_outbox o JOIN event_terminals t ON t.id=o.id WHERE o.dispatch='job-done'").fetchone()
            self.assertIsNotNone(term)
            self.assertEqual(term["status"], "completed")

    def test_accepted_batch_tolerates_unrelated_corrupt_json_and_unhashable_content(self):
        (self.events_dir / "01-bad.json").write_text("{corrupt", encoding="utf-8")
        (self.events_dir / "02-unhashable.json").write_text(json.dumps({
            "payload": {"sendMessage": {"recipientId": self.owner, "content": ["not", "a", "str"]}},
        }), encoding="utf-8")
        (self.events_dir / "03-good.json").write_text(json.dumps({
            "payload": {"sendMessage": {"recipientId": self.owner, "content": "hello-ok"}},
        }), encoding="utf-8")
        matched, unreadable = event_followup._accepted_batch(self.events_dir, self.owner, ("hello-ok", "missing"))
        self.assertIn("hello-ok", matched)
        self.assertNotIn("missing", matched)
        self.assertIsNotNone(unreadable)

    def test_stale_attempted_awaiting_user_still_retires_when_unrelated_journal_file_is_corrupt(self):
        (self.events_dir / "corrupt.json").write_text("{broken", encoding="utf-8")
        with routing.connection(True) as db:
            event_followup.install_schema(db)
            self._insert_job(db, "job-corrupt-j", status="completed", attempt="att-1")
            now = routing.now_ms()
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,1,?)",
                       ("job-corrupt-j", self.owner, json.dumps(["att-1", "awaiting_user", {"q1": 1}])))
            db.execute("INSERT INTO event_outbox(id,dispatch,prompt,attempted_ms) VALUES (?,?,?,?)",
                       ("ev-old-corrupt", "job-corrupt-j", "Monitor event ev-old-corrupt. Dispatch job-corrupt-j is awaiting_user.", now - 5000))

        idle_since = {self.owner: 0.0}
        with mock.patch.object(event_followup, "host_state", return_value=("CASCADE_RUN_STATUS_IDLE", self.artifacts)):
            with mock.patch.object(event_followup, "deliver_one", return_value=False):
                event_followup.process_owner(self.owner, idle_since, ["agentapi"], self.events_dir)

        with routing.connection(False) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM event_outbox WHERE id='ev-old-corrupt'").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM event_confirmations WHERE id='ev-old-corrupt'").fetchone())
            term = db.execute("SELECT t.status FROM event_outbox o JOIN event_terminals t ON t.id=o.id WHERE o.dispatch='job-corrupt-j'").fetchone()
            self.assertIsNotNone(term)
            self.assertEqual(term["status"], "completed")


if __name__ == "__main__":
    unittest.main()
