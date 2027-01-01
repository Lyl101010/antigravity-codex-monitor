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


    def test_unmatched_legacy_progress_with_corrupt_journal_does_not_starve_ready_terminal(self):
        (self.events_dir / "corrupt.json").write_text("{broken", encoding="utf-8")
        with routing.connection(True) as db:
            event_followup.install_schema(db)
            self._insert_job(db, "job-legacy", status="running", attempt="att-l")
            self._insert_job(db, "job-ready", status="completed", attempt="att-r")
            now = routing.now_ms()
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,0,'')",
                       ("job-legacy", self.owner))
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,1,'')",
                       ("job-ready", self.owner))
            db.execute("INSERT INTO event_outbox(id,dispatch,prompt,attempted_ms) VALUES (?,?,?,?)",
                       ("ev-legacy", "job-legacy", "Monitor event ev-legacy. DSH goal progress for dispatch job-legacy", now - 100000))

        sent = []
        def fake_send(agentapi, owner, message, *, timeout):
            sent.append(message)
            return mock.Mock(returncode=0, stdout=json.dumps({"response": {"sendMessage": {"recipientId": owner, "content": message}}}).encode(), stderr=b"")

        idle_since = {self.owner: 0.0}
        with mock.patch.object(event_followup, "host_state", return_value=("CASCADE_RUN_STATUS_IDLE", self.artifacts)), \
             mock.patch.object(event_followup, "send_agentapi", side_effect=fake_send), \
             mock.patch.object(terminal_events, "QUIET_MS", 0), \
             mock.patch.object(terminal_events, "MAX_DELAY_MS", 0):
            event_followup.process_owner(self.owner, idle_since, ["agentapi"], self.events_dir)

        self.assertEqual(len(sent), 1)
        self.assertIn("job-ready", sent[0])
        self.assertNotIn("job-legacy", sent[0])
        with routing.connection(False) as db:
            # Legacy row kept unresolved (never resent, no fabricated confirmation)
            self.assertIsNotNone(db.execute("SELECT 1 FROM event_outbox WHERE id='ev-legacy'").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM event_confirmations WHERE id='ev-legacy'").fetchone())
            # Ready terminal confirmed
            self.assertIsNotNone(db.execute("SELECT 1 FROM event_confirmations WHERE dispatch='job-ready'").fetchone())

    def test_expired_current_reminder_with_corrupt_journal_does_not_starve_ready_terminal(self):
        (self.events_dir / "corrupt.json").write_text("{broken", encoding="utf-8")
        with routing.connection(True) as db:
            event_followup.install_schema(db)
            self._insert_job(db, "job-live-q", status="running", attempt="att-q")
            self._insert_job(db, "job-term", status="completed", attempt="att-t")
            now = routing.now_ms()
            # Keep job-live-q genuinely awaiting_user with an open blocking question
            q = routing._record_question(
                db, self.owner, "job-live-q", "q1", attempt_id="att-q", kind="user_input",
                source="codex_rpc", source_event_key="ev-q1", reply_route="live_rpc",
                payload={"questions": [{"id": "q1", "header": "Confirm", "question": "Proceed?"}]},
                is_blocking=True,
            )
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,0,?)",
                       ("job-live-q", self.owner, json.dumps(["att-q", "awaiting_user", {q["question_id"]: q["revision"]}])))
            db.execute("INSERT INTO event_outbox(id,dispatch,prompt,attempted_ms) VALUES (?,?,?,?)",
                       ("ev-live-q", "job-live-q", "Monitor event ev-live-q. Dispatch job-live-q is awaiting_user.", now - 91000))
            db.execute("INSERT INTO event_watches(dispatch,owner,dirty,delivered) VALUES (?,?,1,'')",
                       ("job-term", self.owner))

        sent = []
        def fake_send(agentapi, owner, message, *, timeout):
            sent.append(message)
            return mock.Mock(returncode=0, stdout=json.dumps({"response": {"sendMessage": {"recipientId": owner, "content": message}}}).encode(), stderr=b"")

        idle_since = {self.owner: 0.0}
        with mock.patch.object(event_followup, "host_state", return_value=("CASCADE_RUN_STATUS_IDLE", self.artifacts)), \
             mock.patch.object(event_followup, "send_agentapi", side_effect=fake_send), \
             mock.patch.object(terminal_events, "QUIET_MS", 0), \
             mock.patch.object(terminal_events, "MAX_DELAY_MS", 0):
            event_followup.process_owner(self.owner, idle_since, ["agentapi"], self.events_dir)

        self.assertEqual(len(sent), 1)
        self.assertIn("job-term", sent[0])
        self.assertNotIn("job-live-q", sent[0])
        with routing.connection(False) as db:
            # Uncertain current reminder retained without resend
            self.assertIsNotNone(db.execute("SELECT 1 FROM event_outbox WHERE id='ev-live-q'").fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM event_confirmations WHERE id='ev-live-q'").fetchone())
            # Independent terminal delivered and confirmed
            self.assertIsNotNone(db.execute("SELECT 1 FROM event_confirmations WHERE dispatch='job-term'").fetchone())


if __name__ == "__main__":
    unittest.main()
