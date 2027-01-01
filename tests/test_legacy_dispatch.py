import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugin"))

import legacy_dispatch
import run_models


def _transcript_record(did, created_at="2026-11-26T10:00:00Z", sid=None):
    lines = [
        json.dumps({
            "source": "MODEL",
            "created_at": created_at,
            "model": "gemini-pro",
            "reasoning_effort": "medium",
            "tool_calls": [{
                "name": "run_command",
                "args": {"CommandLine": f"pwsh run-codex.ps1 -DispatchId {did}"},
            }],
        })
    ]
    if sid:
        lines.append(json.dumps({
            "type": "SYSTEM_MESSAGE",
            "content": (
                "=== CODEX-WORKER DISPATCH ===\n"
                f"DISPATCH_ID: {did}\n"
                "=== CODEX-WORKER RESULT ===\n"
                f"SESSION_ID: {sid}\n"
            ),
        }))
    return "\n".join(lines) + "\n"


class LegacyDispatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        self.brain.mkdir()
        legacy_dispatch._read.cache_clear()

    def tearDown(self):
        legacy_dispatch._read.cache_clear()
        self.tmp.cleanup()

    def _write_transcript(self, cid, filename, content, root=None):
        base = root or self.brain
        logs = base / cid / ".system_generated" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        path = logs / filename
        path.write_text(content, encoding="utf-8")
        return path

    def test_transient_oserror_is_not_cached_as_empty(self):
        path = self._write_transcript("chat-err", "transcript.jsonl", _transcript_record("d-err", sid="sid-err"))
        stamp = run_models.signature(path)
        with mock.patch.object(legacy_dispatch, "_scan_transcript", side_effect=OSError("sharing violation")):
            first = legacy_dispatch._read(path, stamp)
        self.assertEqual(first, ())
        # Next call with the exact same stamp must retry and succeed.
        second = legacy_dispatch._read(path, stamp)
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0].dispatch, "d-err")
        self.assertEqual(second[0].session, "sid-err")

    def test_per_path_cache_replaces_stale_stamp_and_exposes_cache_info(self):
        path = self._write_transcript("chat-upd", "transcript.jsonl", _transcript_record("d-1", sid="sid-1"))
        with mock.patch.object(legacy_dispatch, "brain_roots", return_value=(self.brain,)), \
             mock.patch.object(legacy_dispatch, "transcript_paths",
                               side_effect=lambda c: [self.brain / c / ".system_generated" / "logs" / "transcript.jsonl"]):
            items1 = legacy_dispatch.history()
            info1 = legacy_dispatch._read.cache_info()
            items2 = legacy_dispatch.history()
            info2 = legacy_dispatch._read.cache_info()
            self.assertEqual(len(items1), 1)
            self.assertEqual(items1, items2)
            self.assertEqual(info2.misses, info1.misses)
            self.assertEqual(info2.hits, info1.hits + 1)
            self.assertEqual(info2.currsize, 1)

            # Append a second launch; cache must keep currsize == 1 (latest stamp only).
            path.write_text(_transcript_record("d-1", sid="sid-1") + _transcript_record("d-2", sid="sid-2"),
                            encoding="utf-8")
            items3 = legacy_dispatch.history()
            info3 = legacy_dispatch._read.cache_info()
            self.assertEqual({x.dispatch for x in items3}, {"d-1", "d-2"})
            self.assertEqual(info3.currsize, 1)

    def test_attach_skips_history_scan_for_dsh_and_owned_sessions(self):
        sessions = [
            {"session_id": "s-dsh", "executor": "dsh", "dispatch_ids": [], "turns": [{"started_ms": 1000}]},
            {"session_id": "s-owned", "executor": "codex", "dispatch_ids": [], "turns": [{"conversation_id": "c1"}]},
        ]
        with mock.patch.object(legacy_dispatch, "history", side_effect=AssertionError("should not scan")):
            legacy_dispatch.attach(sessions)

    def test_attach_preserves_multi_candidate_cross_chat_resume_disambiguation(self):
        launches = (
            legacy_dispatch.Launch("chat-a", "d-a", 100_000, "m1", "medium", "sid-shared"),
            legacy_dispatch.Launch("chat-b", "d-b", 300_000, "m2", "high", "sid-shared"),
        )
        sessions = [{
            "session_id": "sid-shared",
            "executor": "codex",
            "dispatch_ids": [],
            "turns": [
                {"started_ms": 105_000},
                {"started_ms": 310_000},
            ],
        }]
        legacy_dispatch.attach(sessions, launches)
        self.assertEqual(sessions[0]["turns"][0]["conversation_id"], "chat-a")
        self.assertEqual(sessions[0]["turns"][0]["dispatch_id"], "d-a")
        self.assertEqual(sessions[0]["turns"][1]["conversation_id"], "chat-b")
        self.assertEqual(sessions[0]["turns"][1]["dispatch_id"], "d-b")
        self.assertEqual(sessions[0]["conversation_id"], "chat-b")

    def test_chunk_boundary_marker_is_not_missed(self):
        import io
        with mock.patch.object(legacy_dispatch, "_CHUNK_BYTES", 64):
            for marker in legacy_dispatch._MARKERS:
                stream = io.BytesIO(b"x" * 61 + marker + b" trailing")
                self.assertTrue(legacy_dispatch._has_marker(stream), f"missed marker {marker!r}")

    def test_missing_optional_brain_root_still_prunes_deleted_transcripts(self):
        path = self._write_transcript("chat-del", "transcript.jsonl", _transcript_record("d-del", sid="sid-del"))
        missing_root = Path(self.tmp.name) / "nonexistent-cli-brain"
        with mock.patch.object(legacy_dispatch, "brain_roots", return_value=(self.brain, missing_root)), \
             mock.patch.object(legacy_dispatch, "transcript_paths",
                               side_effect=lambda c: [self.brain / c / ".system_generated" / "logs" / "transcript.jsonl"]):
            self.assertEqual(len(legacy_dispatch.history()), 1)
            self.assertEqual(legacy_dispatch._read.cache_info().currsize, 1)
            path.unlink()
            self.assertEqual(legacy_dispatch.history(), ())
            self.assertEqual(legacy_dispatch._read.cache_info().currsize, 0)


if __name__ == "__main__":
    unittest.main()
