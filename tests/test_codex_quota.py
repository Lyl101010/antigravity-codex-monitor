import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import dashboard_server as dashboard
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
        self.enterContext(patch.object(dashboard.workspace_names, "apply_titles"))

    def write_rollout(self, sid, ts, *, used=8.0, weekly=65.0, reset=1796826787, limit_id="codex", info=None, turn=True):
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
        folder = self.sessions / "2026" / "12" / "09"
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

    def test_empty_conversation_uses_local_rollout_and_keeps_quota_in_payload(self):
        self.write_rollout("quota-only", self.earlier, turn=False)
        self.write_rollout("unrelated", self.later).write_text('{"incomplete":', encoding="utf-8")
        state = dashboard.build_state(conversation="new-conversation")
        self.assertEqual(state["sessions"], [])
        self.assertEqual(state["codex_quota"]["secondary"]["remaining_percent"], 35.0)
        empty_mcp = dict(history_version=3, sessions=[], server_time_ms=0)
        self.assertEqual(_fit_state(empty_mcp, MAX_PAYLOAD_BYTES)["codex_quota"], state["codex_quota"])

    def test_scoped_fingerprint_tracks_updates_and_percentages_from_local_logs(self):
        self.write_rollout("quota-only", self.earlier, turn=False)
        first = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.write_rollout("quota-only", self.later, turn=False)
        second = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.assertGreater(second["updated_ms"], first["updated_ms"])
        self.write_rollout("quota-only", self.later, used=12.0, turn=False)
        third = dashboard.conversation_fingerprint("new-conversation")[-1]
        self.assertEqual(third["updated_ms"], second["updated_ms"])
        self.assertNotEqual(third["primary"]["remaining_percent"], second["primary"]["remaining_percent"])
