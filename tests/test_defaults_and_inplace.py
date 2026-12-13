from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import dispatch_workspace as workspace
import routing


class DefaultsAndInPlaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "Repo"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "test@example.com"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Test"], check=True)
        (self.repo / "hello.txt").write_text("hi\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "hello.txt"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "-m", "init"], check=True)

        contexts = ExitStack()
        self.addCleanup(contexts.close)
        contexts.enter_context(patch.dict(os.environ, CODEX_HOME=str(self.root / "home"),
            ANTIGRAVITY_SCRATCH_DIR=str(self.root / "scratch"), GIT_CONFIG_COUNT="0"))
        # Both executors available!
        contexts.enter_context(patch.object(routing, "executable", side_effect=lambda name: name in ("codex", "dsh")))
        contexts.enter_context(patch.object(routing, "discover_executable", return_value=None))
        self.spawn = Mock()
        self.spawn.return_value.pid = os.getpid()
        popen = subprocess.Popen
        def launch(args, **kwargs):
            if len(args) > 1 and str(args[1]).endswith("dispatch_worker.py"):
                return self.spawn(args, **kwargs)
            return popen(args, **kwargs)
        contexts.enter_context(patch.object(subprocess, "Popen", launch))

    def test_default_executor_and_full_preset_inheritance(self):
        # Default 'ask': new chat stays pending when both executors are available
        r0 = routing.prepare("chat-ask", "d0", "hello", str(self.repo))
        self.assertEqual(r0["status"], "pending")

        # Configure global defaults: codex + in-place + custom model/effort/speed
        routing.save_global_defaults(default_executor="codex", workspace_mode="in-place", codex_speed="fast")
        routing.save_new_chat_models("codex", policy="allow_override", model="gpt-5.4", effort="high")
        routing.save_new_chat_models("dsh", policy="allow_override", model="deepseek/r1", effort="high", allow_subagents=False)

        # New chat first dispatch immediately starts with codex, in-place, model, effort, speed
        r1 = routing.prepare("chat-auto", "d1", "implement feature", str(self.repo))
        self.assertEqual(r1["status"], "running")
        self.assertEqual(r1["executor"], "codex")
        with routing.connection() as db:
            job = db.execute("SELECT * FROM jobs WHERE id='d1'").fetchone()
            self.assertEqual(job["launch_codex_model"], "gpt-5.4")
            self.assertEqual(job["effort"], "high")
            self.assertEqual(job["codex_speed"], "fast")
            plan = workspace.WorkspacePlan.from_record(json.loads(job["trace"])["workspace_plan"])
            self.assertIsNone(plan.target)
            self.assertEqual(plan.directory, self.repo)
            self.assertFalse((self.root / "scratch" / "worktrees").exists())

        # Per-conversation override does not mutate global defaults
        routing.save_workspace_mode("chat-auto", "worktree")
        ctx = routing.context_state("chat-auto")
        self.assertEqual(ctx["workspace_mode"], "worktree")
        self.assertEqual(ctx["default_workspace_mode"], "in-place")
        self.assertEqual(ctx["default_executor"], "codex")
        self.assertEqual(ctx["global_defaults"]["codex"]["speed"], "fast")
        self.assertEqual(ctx["global_defaults"]["dsh"]["allow_subagents"], False)

    def test_inplace_exclusive_lease_blocks_concurrent_writer(self):
        routing.save_global_defaults(default_executor="codex", workspace_mode="in-place")
        r1 = routing.prepare("chat-1", "w1", "task 1", str(self.repo))
        self.assertEqual(r1["status"], "running")

        # Second concurrent write to the same repo in in-place mode must raise ResourceConflictError
        with self.assertRaises(routing.ResourceConflictError):
            routing.prepare("chat-2", "w2", "task 2", str(self.repo))

        # Explicit per-dispatch workspace_mode='worktree' still isolates into a worktree
        r3 = routing.prepare("chat-3", "w3", "task 3", str(self.repo), workspace_mode="worktree")
        self.assertEqual(r3["status"], "running")
        with routing.connection() as db:
            job = db.execute("SELECT * FROM jobs WHERE id='w3'").fetchone()
            plan = workspace.WorkspacePlan.from_record(json.loads(job["trace"])["workspace_plan"])
            self.assertIsNotNone(plan.target)
            self.assertTrue(plan.directory.is_relative_to(self.root / "scratch" / "worktrees"))

    def test_auto_workspace_mode_inplace_when_idle_worktree_when_busy(self):
        routing.save_global_defaults(default_executor="codex", workspace_mode="auto")
        # First writer on idle repo -> runs in-place without creating worktree
        r1 = routing.prepare("chat-a1", "a1", "task 1", str(self.repo))
        self.assertEqual(r1["status"], "running")
        with routing.connection() as db:
            j1 = db.execute("SELECT * FROM jobs WHERE id='a1'").fetchone()
            p1 = workspace.WorkspacePlan.from_record(json.loads(j1["trace"])["workspace_plan"])
            self.assertIsNone(p1.target)
            self.assertEqual(p1.directory, self.repo)

        # Second concurrent writer on busy repo in 'auto' mode -> automatically isolates into a worktree
        r2 = routing.prepare("chat-a2", "a2", "task 2", str(self.repo))
        self.assertEqual(r2["status"], "running")
        with routing.connection() as db:
            j2 = db.execute("SELECT * FROM jobs WHERE id='a2'").fetchone()
            p2 = workspace.WorkspacePlan.from_record(json.loads(j2["trace"])["workspace_plan"])
            self.assertIsNotNone(p2.target)
            self.assertTrue(p2.directory.is_relative_to(self.root / "scratch" / "worktrees"))

    def test_unavailable_default_executor_falls_back_cleanly(self):
        routing.save_global_defaults(default_executor="dsh", workspace_mode="in-place")
        # If DSH is unavailable and only Codex is available, fall back to Codex automatically
        with patch.object(routing, "executable", side_effect=lambda name: name == "codex"):
            r1 = routing.prepare("chat-fb", "fb1", "task", str(self.repo))
            self.assertEqual(r1["status"], "running")
            self.assertEqual(r1["executor"], "codex")


if __name__ == "__main__":
    unittest.main()
