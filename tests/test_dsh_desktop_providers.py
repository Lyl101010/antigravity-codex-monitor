import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN))
import codex_paths
import dispatch_worker
import dsh_desktop_providers
import model_catalog
import routing


DESKTOP_PATCH = """\
# Desktop profile overrides
- id: ui-settings-general
  name: "@deepseek-ai/dsh-client-ui-settings-general"
  config:
    welcomeNoticeVersion: 2026-08-13.1
- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    providers:
      opencodex:
        displayName: OpenCodex
        api: openai-responses
        baseURL: "http://127.0.0.1:10100/v1"
        headers:
          Authorization: "Bearer desktop-secret"
        models:
          - id: OpayAI/test-model
            name: "test-model (OpayAI)"
            reasoningEfforts:
              low: low
              high: high
      local:
        displayName: Local
        apiKey: "sk-local-secret"
        baseURL: http://127.0.0.1:9000/v1
        models:
          - id: local/one
            name: Local One
- id: agent-default-model
  name: "@deepseek-ai/dsh-agent-default-model"
  config:
    provider: opencodex
    model: OpayAI/test-model
- id: ui-chat
  name: "@deepseek-ai/dsh-client-ui-chat"
  config:
    transcriptView: standard
- insert:
    - id: antigravity-monitor-workspaces
      name: "/tmp/dsh-workspaces.mjs"
      inject: [ workspaceRegistry, sessionController ]
"""


class DesktopProvidersTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name).resolve()
        self.dsh_home = self.root / "dsh"
        self.desktop = self.dsh_home / "profiles" / "desktop"
        self.desktop.mkdir(parents=True)
        self.patch_file = self.desktop / "cordis.patch.yml"

    def env(self, flag="1"):
        values = {"DSH_HOME": str(self.dsh_home), "HOME": str(self.root),
                  "CODEX_HOME": str(self.root / "codex")}
        if flag is not None:
            values[dsh_desktop_providers.FLAG] = flag
        return values

    def test_codex_environment_forwards_only_known_monitor_flags(self):
        values = {dsh_desktop_providers.FLAG: "1", "ANTIGRAVITY_MONITOR_UNRELATED": "1"}
        with patch.dict(os.environ, values):
            env = codex_paths.codex_environment()
        self.assertEqual(env.get(dsh_desktop_providers.FLAG), "1")
        self.assertNotIn("ANTIGRAVITY_MONITOR_UNRELATED", env)
        with patch.dict(os.environ):
            os.environ.pop(dsh_desktop_providers.FLAG, None)
            self.assertNotIn(dsh_desktop_providers.FLAG, codex_paths.codex_environment())

    def test_extracts_only_llm_pi_ai_providers(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        overlay = dsh_desktop_providers.extract_overlay(self.patch_file)
        self.assertIsNotNone(overlay)
        entries = [line for line in overlay.splitlines() if line.startswith("- ")]
        self.assertEqual(entries, ["- id: llm-pi-ai"])
        for omitted in ("ui-settings-general", "welcomeNoticeVersion", "agent-default-model",
                        "ui-chat", "antigravity-monitor-workspaces", "dsh-workspaces.mjs"):
            self.assertNotIn(omitted, overlay)
        for included in ("opencodex:", "Authorization: \"Bearer desktop-secret\"",
                         "apiKey: \"sk-local-secret\"", "local/one", "reasoningEfforts:"):
            self.assertIn(included, overlay)

    def test_flow_entries_flow_providers_and_utf16_are_tolerated(self):
        self.patch_file.write_text(
            "---\n"
            "- {id: ui-chat, config: {transcriptView: standard}}\n"
            "- id: llm-pi-ai\n"
            "  config:\n"
            "    providers: {opencodex: {api: openai-responses, models: [{id: m}]}}\n"
            "...\n",
            encoding="utf-8",
        )
        overlay = dsh_desktop_providers.extract_overlay(self.patch_file)
        self.assertIn("providers: {opencodex: {api: openai-responses, models: [{id: m}]}}", overlay)
        self.assertNotIn("ui-chat", overlay)

        self.patch_file.write_bytes(
            b"\xff\xfe" + ("- id: llm-pi-ai\n  config:\n    providers:\n      local:\n        apiKey: k\n").encode("utf-16-le")
        )
        overlay = dsh_desktop_providers.extract_overlay(self.patch_file)
        self.assertIn("      local:\n        apiKey: k", overlay)

    def test_disabled_by_default_even_when_desktop_profile_exists(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        for flag in (None, "", "0"):
            env = self.env(flag=flag)
            with self.subTest(flag=flag), dsh_desktop_providers.overlay_patch(env) as path:
                self.assertIsNone(path)

    def test_missing_unreadable_malformed_and_providerless_degrade_cleanly(self):
        cases = {
            "missing": None,
            "malformed_root": "not: a patch list\n",
            "malformed_flow": "- id: llm-pi-ai\n  config:\n    providers: {\n",
            "malformed_list": "- id: llm-pi-ai\n  config:\n    providers: [\n",
            "malformed_nested": "- id: llm-pi-ai\n  config:\n    providers:\n      opencodex: {bad\n",
            "unclosed_entry": "- id: llm-pi-ai\n  config:\n    providers:\n      opencodex:\n        api: x\n - bad indentation\n",
            "no_llm_entry": "- id: ui-chat\n  config:\n    transcriptView: standard\n",
            "no_providers": "- id: llm-pi-ai\n  name: '@deepseek-ai/dsh-llm-pi-ai'\n  config:\n    other: true\n",
            "empty_providers": "- id: llm-pi-ai\n  config:\n    providers: {}\n",
            "null_providers": "- id: llm-pi-ai\n  config:\n    providers: null\n",
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                if content is None:
                    if self.patch_file.is_dir():
                        self.patch_file.rmdir()
                    else:
                        self.patch_file.unlink(missing_ok=True)
                else:
                    self.patch_file.write_text(content, encoding="utf-8")
                self.assertIsNone(dsh_desktop_providers.extract_overlay(self.patch_file))
                with dsh_desktop_providers.overlay_patch(self.env()) as path:
                    self.assertIsNone(path)
        self.patch_file.unlink(missing_ok=True)
        self.patch_file.mkdir()
        self.assertIsNone(dsh_desktop_providers.extract_overlay(self.patch_file))
        with dsh_desktop_providers.overlay_patch(self.env()) as path:
            self.assertIsNone(path)

    def test_overlay_temp_file_is_private_and_removed_on_exit(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        saved = None
        with dsh_desktop_providers.overlay_patch(self.env()) as path:
            self.assertIsNotNone(path)
            saved = Path(path)
            self.assertTrue(saved.is_file())
            self.assertIn("Authorization", saved.read_text(encoding="utf-8"))
            if os.name != "nt":
                self.assertEqual(stat.S_IMODE(saved.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(saved.parent.stat().st_mode), 0o700)
        self.assertFalse(saved.exists())
        self.assertFalse(saved.parent.exists())

    def test_dsh_models_attaches_overlay_and_cleans_up(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        captured = {}

        def fake_run(args, **kwargs):
            captured["args"] = args
            patches = [Path(args[i + 1]) for i, value in enumerate(args[:-1]) if value == "--patch"]
            overlays = [path for path in patches if path.name == "desktop-providers.yml"]
            if overlays:
                captured["overlay"] = overlays[0]
                captured["overlay_text"] = overlays[0].read_text(encoding="utf-8")
                if os.name != "nt":
                    captured["overlay_mode"] = stat.S_IMODE(overlays[0].stat().st_mode)
            return subprocess.CompletedProcess(args, 0, stdout=b"[]", stderr=b"")

        env = {**self.env(), "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "0"}
        with patch.dict(os.environ, env), patch.object(routing, "executable", return_value="dsh"), \
                patch.object(model_catalog.subprocess, "run", side_effect=fake_run):
            self.assertEqual(model_catalog.dsh_models("", str(self.root)), [])
        self.assertTrue(captured["args"][0] == "dsh" and captured["args"][1] == "headless")
        self.assertIn(str(PLUGIN / "dsh-catalog.yml"), captured["args"])
        overlay = captured.get("overlay")
        self.assertIsNotNone(overlay)
        self.assertIn("Authorization: \"Bearer desktop-secret\"", captured["overlay_text"])
        self.assertNotIn("ui-settings-general", captured["overlay_text"])
        self.assertNotIn("agent-default-model", captured["overlay_text"])
        if os.name != "nt":
            self.assertEqual(captured["overlay_mode"], 0o600)
        self.assertFalse(overlay.exists())
        self.assertFalse(overlay.parent.exists())

    def test_dsh_models_omits_overlay_by_default(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        captured = {}

        def fake_run(args, **kwargs):
            captured["args"] = args
            return subprocess.CompletedProcess(args, 0, stdout=b"[]", stderr=b"")

        env = {**self.env(flag=None), "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "0"}
        with patch.dict(os.environ, env), patch.object(routing, "executable", return_value="dsh"), \
                patch.object(model_catalog.subprocess, "run", side_effect=fake_run):
            os.environ.pop(dsh_desktop_providers.FLAG, None)
            self.assertEqual(model_catalog.dsh_models("", str(self.root)), [])
        patches = [captured["args"][i + 1] for i, value in enumerate(captured["args"][:-1]) if value == "--patch"]
        self.assertEqual(patches, [str(PLUGIN / "dsh-catalog.yml")])

    def test_run_dsh_attaches_overlay_and_cleans_up(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        captured = {}
        cwd = str(self.root)

        class FakeProc:
            def __init__(self, args, **kwargs):
                captured["args"] = args
                patches = [Path(args[i + 1]) for i, value in enumerate(args[:-1]) if value == "--patch"]
                overlays = [path for path in patches if path.name == "desktop-providers.yml"]
                if overlays:
                    captured["overlay"] = overlays[0]
                    captured["overlay_text"] = overlays[0].read_text(encoding="utf-8")
                    if os.name != "nt":
                        captured["overlay_mode"] = stat.S_IMODE(overlays[0].stat().st_mode)
                self.stdout = iter([
                    json.dumps({"type": "session", "sessionId": "s-1", "cwd": cwd}) + "\n",
                    json.dumps({"type": "final", "text": "ok", "reason": {"kind": "completed"}}) + "\n",
                ])

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def poll(self):
                return 0

            def wait(self):
                return 0

        job = dict(id="j", conversation="", cwd=cwd, mode="read-only", effort="low",
                   resume="", prompt="hi", attempt_id="", dsh_model="", dsh_effort="",
                   dsh_allow_subagents=1)
        env = {**self.env(), "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "0"}
        with patch.dict(os.environ, env), patch.object(routing, "executable", return_value="dsh"), \
                patch.object(dispatch_worker, "save"), \
                patch.object(dispatch_worker.subprocess, "Popen", FakeProc), \
                tempfile.TemporaryFile() as diagnostics:
            status = dispatch_worker.run_dsh(job, {"events": []}, diagnostics)
        self.assertEqual(status, "completed")
        self.assertIn(str(PLUGIN / "dsh-effort.yml"), captured["args"])
        overlay = captured.get("overlay")
        self.assertIsNotNone(overlay)
        self.assertIn("Authorization: \"Bearer desktop-secret\"", captured["overlay_text"])
        self.assertNotIn("ui-settings-general", captured["overlay_text"])
        self.assertNotIn("agent-default-model", captured["overlay_text"])
        if os.name != "nt":
            self.assertEqual(captured["overlay_mode"], 0o600)
        self.assertFalse(overlay.exists())
        self.assertFalse(overlay.parent.exists())

    def test_run_dsh_omits_overlay_by_default(self):
        self.patch_file.write_text(DESKTOP_PATCH, encoding="utf-8")
        captured = {}
        cwd = str(self.root)

        class FakeProc:
            def __init__(self, args, **kwargs):
                captured["args"] = args
                self.stdout = iter([
                    json.dumps({"type": "session", "sessionId": "s-2", "cwd": cwd}) + "\n",
                    json.dumps({"type": "final", "text": "ok", "reason": {"kind": "completed"}}) + "\n",
                ])

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def poll(self):
                return 0

            def wait(self):
                return 0

        job = dict(id="j", conversation="", cwd=cwd, mode="read-only", effort="low",
                   resume="", prompt="hi", attempt_id="", dsh_model="", dsh_effort="",
                   dsh_allow_subagents=1)
        env = {**self.env(flag=None), "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "0"}
        with patch.dict(os.environ, env), patch.object(routing, "executable", return_value="dsh"), \
                patch.object(dispatch_worker, "save"), \
                patch.object(dispatch_worker.subprocess, "Popen", FakeProc), \
                tempfile.TemporaryFile() as diagnostics:
            os.environ.pop(dsh_desktop_providers.FLAG, None)
            status = dispatch_worker.run_dsh(job, {"events": []}, diagnostics)
        self.assertEqual(status, "completed")
        patches = [captured["args"][i + 1] for i, value in enumerate(captured["args"][:-1]) if value == "--patch"]
        self.assertNotIn("desktop-providers.yml", [Path(path).name for path in patches])
        self.assertIn(str(PLUGIN / "dsh-effort.yml"), patches)


if __name__ == "__main__":
    unittest.main()
