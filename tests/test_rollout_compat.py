import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import dashboard_server as dashboard
from run_models import zstd


class RolloutCompatibilityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.db = self.root / "state_5.sqlite"
        patches = ExitStack()
        self.addCleanup(patches.close)
        patches.enter_context(patch.dict(os.environ, CODEX_HOME=str(self.root), DSH_HOME=str(self.root / "dsh"),
                                         ANTIGRAVITY_MONITOR_VERIFY_READ_ONLY="1"))
        patches.enter_context(patch.object(Path, "home", return_value=self.root))
        patches.enter_context(patch.multiple(dashboard, CODEX_HOME=self.root, STATE_DB=self.db,
                                             SESSIONS_DIR=self.root / "sessions", DISPATCH_LOG=self.root / "dispatches.json"))

    def rollout(self, records, *, days=0, history_mode=None, add_turn_context=True):
        stamp = datetime.now().astimezone() - timedelta(days=days)
        folder = self.root / "sessions" / stamp.strftime("%Y/%m/%d")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "rollout-example.jsonl"
        header = {"source": "exec", "id": "example", "cwd": str(self.root)}
        if history_mode:
            header["history_mode"] = history_mode
        rows = [("session_meta", header)]
        if add_turn_context:
            rows.append(("turn_context", {"turn_id": "turn"}))
        rows.extend(records)
        path.write_text("".join(json.dumps(dict(type=kind, payload=payload, timestamp=stamp.isoformat())) + "\n"
                                for kind, payload in rows), encoding="utf-8")
        return path

    def index(self, path=None):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("""CREATE TABLE threads(id, rollout_path, cwd, created_at, updated_at, model,
                       reasoning_effort, tokens_used, source)""")
            if path is not None:
                db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?)",
                           ("example", str(path), str(self.root), 100, 100, "model", "medium", 0, "exec"))
            db.commit()

    @unittest.skipIf(zstd is None, "requires Zstandard")
    def test_compression_index_discovery_fingerprint_and_search(self):
        path = self.rollout([("event_msg", {"type": "task_complete", "turn_id": "turn",
                                            "last_agent_message": "cold result"})], days=12)
        self.index(path)
        fingerprint = dashboard.compute_fingerprint("example")
        packed = path.with_suffix(".jsonl.zst")
        with zstd.open(packed, "wb") as stream:
            stream.write(path.read_bytes())
        self.assertEqual(dashboard.compute_fingerprint("example"), fingerprint)
        path.unlink()
        self.assertNotEqual(dashboard.compute_fingerprint("example"), fingerprint)
        for index_path in (path, packed):
            with self.subTest(index_path=index_path.suffix), closing(sqlite3.connect(self.db)) as db:
                db.execute("UPDATE threads SET rollout_path=?", (str(index_path),))
                db.commit()
                self.assertEqual(dashboard.collect_exec_threads(0, ["example"], False)[0]["rollout_path"], str(packed))
                for kw in ({}, {"query": "cold result"}, {"include_session_id": "example"}):
                    session, = dashboard.build_state(**kw)["sessions"]
                    self.assertEqual(session["turns"][0]["final_message"], "cold result")
        self.db.unlink()
        self.assertEqual(dashboard.collect_exec_threads()[0]["session_id"], "example")
        before = dashboard.compute_fingerprint()
        os.utime(packed, (1, 1))
        self.assertNotEqual(before, dashboard.compute_fingerprint())

    def test_old_unindexed_hit_keeps_log_for_detail_pass(self):
        self.index()
        path = self.rollout([("event_msg", {"type": "user_message", "message": "search unique old prompt"}),
                             ("event_msg", {"type": "exec_command_end", "call_id": "c", "command": ["pwd"],
                                            "exit_code": 0, "aggregated_output": "old output"})], days=15)
        session, = dashboard.build_state(query="unique old")["sessions"]
        turn, = session["turns"]
        self.assertEqual((turn["prompt"], turn["cmd_count"], turn["events"][0]["output"]),
                         ("search unique old prompt", 1, "old output"))
        focused, = dashboard.build_state(1, "example")["sessions"]
        self.assertEqual(focused["turns"][0]["events"], turn["events"])
        stamp = dashboard.compute_fingerprint("example")
        os.utime(path, (10, 10))
        self.assertNotEqual(stamp, dashboard.compute_fingerprint("example"))

    def test_unindexed_rollout_restores_legacy_dispatch_without_a_session_id(self):
        self.index()
        now = (datetime.now().astimezone() - timedelta(seconds=1)).isoformat()
        dispatch_id = "legacy-dispatch"
        entry = dict(dispatch_id=dispatch_id, status="running", target_root=str(self.root),
                     prompt_preview="legacy task", started_at=now)
        launch = dashboard.legacy_dispatch.Launch("chat", dispatch_id, dashboard.to_epoch_ms(now), "", "", "")
        with patch.object(dashboard, "load_dispatches", return_value=[entry]), \
                patch.object(dashboard.legacy_dispatch, "conversation_launches", return_value=[launch]):
            before = dashboard.conversation_fingerprint("chat")
            self.rollout([("event_msg", {"type": "user_message", "message": "legacy task"}),
                          ("event_msg", {"type": "agent_message", "message": "native reply"})])
            self.assertNotEqual(dashboard.conversation_fingerprint("chat"), before)
            session, = dashboard.build_state(conversation="chat")["sessions"]
            self.assertEqual(session["session_id"], "example")
            self.assertEqual(session["turns"][0]["final_message"], "native reply")

    def test_legacy_events_replies_and_command_pairing(self):
        command = {"type": "function_call", "name": "exec_command", "arguments": '{"cmd":"pwd"}', "call_id": "cmd"}
        response = {"type": "function_call_output", "call_id": "cmd", "output": "Process exited with code 2\nOutput:\nerror"}
        path = self.rollout([
            ("response_item", {"type": "message", "role": "user", "content": [{"text": "context"}]}),
            ("event_msg", {"type": "user_message", "message": "actual user"}),
            ("response_item", command), ("response_item", response),
            ("event_msg", {"type": "exec_command_end", "call_id": "cmd", "command": ["pwd"],
                           "exit_code": 2, "aggregated_output": "native error", "duration": {"secs": 3}}),
            ("event_msg", {"type": "patch_apply_end", "success": True,
                           "changes": {"ok": {"type": "add", "content": "text"}}}),
            ("event_msg", {"type": "agent_message", "message": "legacy reply"}),
            ("event_msg", {"type": "task_complete", "turn_id": "turn"}),
        ])
        for kw in ({}, {"summary_only": True}):
            turn, = dashboard.parse_rollout(path, **kw)
            self.assertEqual((turn["prompt"], turn["final_message"]), ("actual user", "legacy reply"))
        turn, = dashboard.parse_rollout(path)
        self.assertEqual(turn["cmd_count"], 1)
        cmd, change = turn["events"]
        self.assertEqual((cmd["cmd"], cmd["phase"], cmd["exit_code"], cmd["output"], cmd["duration_s"]),
                         ("pwd", "error", 2, "native error", 3))
        self.assertEqual(change["changes"], [{"path": "ok", "kind": "add", "diff": "+text"}])
        self.assertEqual(len(dashboard.build_state(query="legacy reply")["sessions"]), 1)

    def test_raw_command_and_messages_and_paginated_deduplication(self):
        rows = [("response_item", {"type": "message", "role": "user", "content": [{"text": "ask"}]}),
                ("response_item", {"type": "function_call", "name": "shell", "call_id": "raw",
                                   "arguments": '{"command":["pwd"]}'}),
                ("response_item", {"type": "function_call_output", "call_id": "raw",
                                   "output": '{"metadata":{"exit_code":0},"output":"directory"}'}),
                ("response_item", {"type": "message", "role": "assistant", "content": [{"text": "answer"}]})]
        path = self.rollout(rows)
        turn, = dashboard.parse_rollout(path)
        self.assertEqual((turn["prompt"], turn["final_message"], turn["cmd_count"]), ("ask", "answer", 1))
        self.assertEqual((turn["events"][0]["output"], turn["events"][0]["exit_code"]), ("directory", 0))
        self.assertEqual(len(dashboard.build_state(query="answer")["sessions"]), 1)
        identified = self.rollout([rows[0], ("event_msg", {"type": "task_started", "turn_id": "named"}), *rows[1:]],
                                  add_turn_context=False)
        turn, = dashboard.parse_rollout(identified)
        self.assertEqual((turn["turn_id"], turn["prompt"]), ("named", "ask"))
        local_shell = ("response_item", {"type": "local_shell_call", "call_id": "raw", "status": "completed",
                                        "action": {"type": "exec", "command": ["pwd"]}})
        turn, = dashboard.parse_rollout(self.rollout([local_shell, rows[2]]))
        self.assertEqual((turn["cmd_count"], turn["events"][0]["output"]), (1, "directory"))
        rows.append(("event_msg", {"type": "item_completed", "item": {"type": "CommandExecution",
                     "id": "new-id", "command": ["pwd"], "exit_code": 0, "aggregated_output": "native"}}))
        turn, = dashboard.parse_rollout(self.rollout(rows, history_mode="paginated"))
        self.assertEqual((turn["cmd_count"], turn["events"][0]["output"]), (1, "native"))

    def test_idless_legacy_resumed_turns_with_and_without_lifecycle_markers(self):
        for markers in (False, True):
            rows = []
            for i in (1, 2):
                if markers:
                    rows.append(("event_msg", {"type": "task_started", "model_context_window": 128000}))
                rows.extend([
                    ("response_item", {"type": "message", "role": "user",
                                       "content": [{"text": "<environment_context>cwd</environment_context>"}]}),
                    ("event_msg", {"type": "user_message", "kind": "environment_context", "message": "cwd"}),
                    ("response_item", {"type": "message", "role": "user", "content": [{"text": f"question {i}"}]}),
                    ("event_msg", {"type": "user_message", "kind": "plain", "message": f"question {i}"}),
                    ("turn_context", {"model": f"model-{i}"}),
                    ("event_msg", {"type": "agent_message", "message": "checking"}),
                    ("turn_context", {"model": f"model-{i}"}),
                    ("event_msg", {"type": "agent_message", "message": f"reply {i}"}),
                ])
                if markers:
                    rows.append(("event_msg", {"type": "task_complete", "last_agent_message": f"reply {i}"}))
            path = self.rollout(rows, add_turn_context=False)
            for summary_only in (False, True):
                with self.subTest(markers=markers, summary_only=summary_only):
                    turns = dashboard.parse_rollout(path, summary_only=summary_only)
                    self.assertEqual([(t["turn_id"], t["prompt"], t["final_message"], t["model"]) for t in turns],
                                     [(f"turn-{i}", f"question {i}", f"reply {i}", f"model-{i}") for i in (1, 2)])
                    self.assertEqual(turns[0]["status"], "completed" if markers else "unverified")

    def test_file_status_and_deletion_markers(self):
        rows = []
        for status in ("failed", "declined", "completed"):
            item = {"type": "FileChange", "status": status, "changes": {status: {"type": "delete", "content": "a\nb"}}}
            rows.append(("event_msg", {"type": "item_completed", "turn_id": "turn", "item": item}))
        rows.append(("event_msg", {"type": "patch_apply_end", "success": False,
                                   "changes": {"legacy": {"type": "add", "content": "unapplied"}}}))
        rows.append(("event_msg", {"type": "patch_apply_end", "success": True,
                                   "changes": {"old.txt": {"type": "update", "move_path": "new.txt",
                                                           "unified_diff": "-before\n+after"}}}))
        turn, = dashboard.parse_rollout(self.rollout(rows))
        renamed = dict(path="old.txt", kind="rename", move_path="new.txt")
        self.assertEqual(turn["files"], [{"path": "completed", "kind": "delete"}, renamed])
        changes = [e for e in turn["events"] if e["kind"] == "file_change"]
        self.assertEqual(len(changes), 2)
        self.assertEqual(changes[0]["changes"][0]["diff"], "-a\n-b")
        self.assertEqual(changes[1]["changes"], [dict(renamed, diff="-before\n+after")])
