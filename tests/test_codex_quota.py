from collections import OrderedDict
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import dashboard_server as dashboard
import server as mcp_server
from state_payload import MAX_PAYLOAD_BYTES, _fit_state


class CodexQuotaTests(unittest.TestCase):
    earlier = "2026-12-09T03:00:00Z"
    later = "2026-12-09T04:00:00Z"

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "tests")))
        self.sessions = self.home / "sessions"
        self.enterContext(patch.dict(os.environ, {"CODEX_HOME": str(self.home)}))
        self.enterContext(patch.multiple(
            dashboard, CODEX_HOME=self.home, SESSIONS_DIR=self.sessions,
            STATE_DB=self.home / "state_missing.sqlite", DISPATCH_LOG=self.home / "unused.json"))
        self.enterContext(patch.object(dashboard, "_QUOTA_FILE_CACHE", OrderedDict()))
        self.enterContext(patch.object(dashboard, "_QUOTA_STATE", {
            "root": None, "scanned_at": 0.0, "quota": None, "source_path": None}))
        self.enterContext(patch.object(dashboard.workspace_names, "apply_titles"))

    def write_rollout(self, sid, ts, *, used=8.0, weekly=65.0, reset=1796826787, limit_id="codex", info=None, turn=True, day=("2026", "12", "09")):
        events = [("session_meta", {"id": sid, "source": "exec", "cwd": str(self.home)})]
        if turn:
            events.append(("turn_context", {"turn_id": f"turn-{sid}"}))
        events.append(("event_msg", {
            "type": "token_count",
            "info": info,
            "rate_limits": {
                "limit_id": limit_id,
                "plan_type": "plus",
                "primary": {"used_percent": used, "window_minutes": 300, "resets_at": reset},
                "secondary": {"used_percent": weekly, "window_minutes": 10080, "resets_at": 1796897968},
                "credits": {"has_credits": False, "unlimited": False, "balance": "0"},
            },
        }))
        folder = self.sessions / day[0] / day[1] / day[2]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"rollout-{sid}.jsonl"
        path.write_text("".join(json.dumps(dict(timestamp=ts, type=kind, payload=payload)) + "\n"
                                for kind, payload in events), encoding="utf-8")
        return path

    def test_parses_top_level_rate_limits_alongside_usage(self):
        path = self.write_rollout("sample", self.earlier, info={
            "last_token_usage": {"input_tokens": 100, "output_tokens": 20},
            "rate_limits": {"limit_id": "ignored"},
        })
        turns = dashboard.parse_rollout(path)
        self.assertEqual(turns[0]["tokens"]["total"], 120)
        self.assertEqual(turns.quota, {
            "limit_id": "codex",
            "plan_type": "plus",
            "primary": dict(used_percent=8.0, remaining_percent=92.0, window_minutes=300, resets_at_ms=1796826787000),
            "secondary": dict(used_percent=65.0, remaining_percent=35.0, window_minutes=10080, resets_at_ms=1796897968000),
            "credits": dict(has_credits=False, unlimited=False, balance="0"),
            "updated_ms": dashboard.to_epoch_ms(self.earlier),
        })

    def test_null_info_and_out_of_range_percentages_survive_summary_and_cache(self):
        path = self.write_rollout("sample", self.earlier, used=-3.0, weekly=120.0, reset=0)
        for _ in range(2):
            turns = dashboard.parse_rollout(path, summary_only=True)
            self.assertIsNone(turns[0]["tokens"])
            self.assertEqual(turns.quota["primary"]["remaining_percent"], 100.0)
            self.assertEqual(turns.quota["primary"]["resets_at_ms"], 0)
            self.assertEqual(turns.quota["secondary"]["remaining_percent"], 0.0)

    def test_picks_latest_codex_snapshot_across_sessions_by_event_timestamp(self):
        newer = self.write_rollout("new", self.later, used=25.0)
        older = self.write_rollout("old", self.earlier, used=15.0)
        self.write_rollout("other", "2026-12-09T05:00:00Z", used=70.0, limit_id="other")
        os.utime(newer, ns=(1_000_000_000, 1_000_000_000))
        os.utime(older, ns=(2_000_000_000, 2_000_000_000))
        state = dashboard.build_state()
        self.assertEqual(len(state["sessions"]), 3)
        self.assertEqual(state["codex_quota"]["updated_ms"], dashboard.to_epoch_ms(self.later))
        self.assertEqual(state["codex_quota"]["primary"]["remaining_percent"], 75.0)

    def test_empty_conversation_populates_quota_upstream_and_fit_state_stays_pure(self):
        self.write_rollout("quota-only", self.earlier, turn=False)
        self.write_rollout("unrelated", self.later).write_text('{"incomplete":', encoding="utf-8")
        state = dashboard.build_state(conversation="new-conversation")
        self.assertEqual(state["sessions"], [])
        self.assertEqual(state["codex_quota"]["secondary"]["remaining_percent"], 35.0)

        with patch.object(mcp_server, "dashboard_server_loader", dashboard), \
             patch.object(mcp_server.routing, "dispatch_sandbox", return_value="workspace-write"):
            compact = mcp_server._compact_state(empty=True, context={})
        self.assertEqual(compact["codex_quota"], state["codex_quota"])

        empty_without_quota = dict(history_version=3, sessions=[], server_time_ms=0)
        self.assertNotIn("codex_quota", _fit_state(empty_without_quota, MAX_PAYLOAD_BYTES))

    def test_scoped_fingerprint_tracks_updates_and_percentages_from_local_logs(self):
        self.write_rollout("quota-only", self.earlier, turn=False)
        first = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.write_rollout("quota-only", self.later, used=8.0, turn=False)
        second = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.assertGreater(second["updated_ms"], first["updated_ms"])
        self.write_rollout("quota-only", self.later, used=12.0, turn=False)
        third = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.assertEqual(third["updated_ms"], second["updated_ms"])
        self.assertNotEqual(third["primary"]["remaining_percent"], second["primary"]["remaining_percent"])

    def test_quota_file_cache_overwrites_by_path_and_evicts_oldest(self):
        p1 = self.write_rollout("s1", self.earlier, used=10.0)
        dashboard.latest_codex_quota([p1], force_scan=True)
        self.assertEqual(len(dashboard._QUOTA_FILE_CACHE), 1)
        self.write_rollout("s1", self.later, used=22.0)
        q = dashboard.latest_codex_quota([p1])
        self.assertEqual(len(dashboard._QUOTA_FILE_CACHE), 1)
        self.assertEqual(q["primary"]["remaining_percent"], 78.0)

    def test_scan_is_throttled_while_remembered_snapshot_updates_fingerprint(self):
        self.write_rollout("s1", self.earlier, used=10.0, turn=False)
        with patch.object(dashboard.time, "monotonic", return_value=100.0):
            first = dashboard.latest_codex_quota()
        self.assertEqual(first["primary"]["remaining_percent"], 90.0)

        self.write_rollout("s2", self.later, used=45.0, turn=False)
        with patch.object(dashboard.time, "monotonic", return_value=105.0):
            throttled = dashboard.latest_codex_quota()
            self.assertEqual(throttled["primary"]["remaining_percent"], 90.0)

        fresh = dashboard.parse_rollout(self.sessions / "2026" / "12" / "09" / "rollout-s2.jsonl").quota
        with patch.object(dashboard.time, "monotonic", return_value=106.0):
            dashboard.remember_codex_quota(fresh, self.sessions / "2026" / "12" / "09" / "rollout-s2.jsonl")
            fp_quota = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.assertEqual(fp_quota["primary"]["remaining_percent"], 55.0)

        self.write_rollout("s3", "2026-12-09T06:00:00Z", used=60.0, turn=False)
        with patch.object(dashboard.time, "monotonic", return_value=125.0):
            rescanned = dashboard.latest_codex_quota()
        self.assertEqual(rescanned["primary"]["remaining_percent"], 40.0)

    def test_candidate_discovery_prefers_sqlite_recent_and_reverse_dates(self):
        old_p = self.write_rollout("old", self.earlier, used=50.0, day=("2026", "01", "01"))
        mid_p = self.write_rollout("mid", self.earlier, used=30.0, day=("2026", "06", "01"))
        new_p = self.write_rollout("new", self.later, used=20.0, day=("2026", "12", "09"))
        db_path = self.home / "state_5.sqlite"
        with closing(sqlite3.connect(db_path)) as con:
            con.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, rollout_path TEXT, updated_at INTEGER)")
            con.executemany(
                "INSERT INTO threads VALUES (?, ?, ?)",
                [("old", str(old_p), 100), ("mid", str(mid_p), 200), ("new", str(new_p), 300)],
            )
            con.commit()
        with patch.object(dashboard, "STATE_DB", db_path):
            candidates = dashboard._recent_quota_candidates(limit=2)
        self.assertEqual(candidates[0], new_p)
        self.assertIn(mid_p, candidates)
        self.assertNotIn(old_p, candidates)
