import argparse
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import venv

import install
from plugin import dsh_groups, updates


class InstallerRegressions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.target = self.base / "plugin"
        self.target.mkdir()
        self.manifest = self.target / "plugin.json"
        self.manifest.write_text(json.dumps({"name": install.PLUGIN_NAME, "version": "2.2.3"}))
        self.config = self.target / "mcp_config.json"
        self.history = self.base / "history"
        self.terminal_dsh = self.base / "terminal-dsh"
        env = patch.dict(os.environ, CODEX_HOME=str(self.history), DSH_HOME=str(self.terminal_dsh))
        env.start()
        self.addCleanup(env.stop)
        self.args = argparse.Namespace(target_dir=self.target, python=None, force=True, update_from=None)

    def test_upgrade_preserves_nested_interpreter_and_rolls_back_on_failure(self):
        nested = self.target / ".venv"
        venv.EnvBuilder(with_pip=False, system_site_packages=True, symlinks=os.name != "nt").create(nested)
        python = nested / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        self.config.write_text(json.dumps({"mcpServers": {"monitor": {"command": str(python)}}}))
        before = self.manifest.read_bytes()
        self.args.update_from = "2.2.3"
        info = {"python": {"path": str(python)}, "standalone_skill_conflict": False}
        with patch.object(install, "doctor", return_value=info):
            with patch.object(install, "verify", side_effect=RuntimeError("MCP verification failed")):
                with self.assertRaisesRegex(RuntimeError, "MCP verification failed"):
                    install.install(self.args)
            self.assertEqual(self.manifest.read_bytes(), before)
            self.assertTrue(python.is_file())
            self.assertFalse((self.target / "server.py").exists())
            self.args.update_from = None
            installed = install.install(self.args)
        self.assertEqual(installed["python"]["path"], str(python))
        prefix = subprocess.check_output([python, "-c", "import sys; print(sys.prefix)"], text=True).strip()
        self.assertEqual(Path(prefix).resolve(), nested)

    def test_registration_and_uninstall_use_configured_relative_dsh_home(self):
        configured_home = self.target / "user-data" / "dsh"
        profiles = []
        for home in (self.terminal_dsh, configured_home):
            patch_file = home / "profiles/desktop/cordis.patch.yml"
            patch_file.parent.mkdir(parents=True)
            patch_file.write_bytes(b"---\n[] # user's profile\n")
            profiles.append(patch_file)
        before = profiles[0].read_bytes()
        entry = {"env": {"DSH_HOME": "user-data/dsh"}}
        self.config.write_text(json.dumps({"mcpServers": {"monitor": entry}}))
        info = {"python": {"path": sys.executable}, "standalone_skill_conflict": False}
        with patch.object(install, "DEFAULT_TARGET", self.target), patch.object(install, "doctor", return_value=info):
            self.assertTrue(install.install(self.args)["dsh_desktop_groups"])
            self.assertEqual(profiles[0].read_bytes(), before)
            self.assertIn(b"antigravity-monitor-workspaces", profiles[1].read_bytes())
            self.assertEqual(install.uninstall(self.args)["preserved_data"], [str(configured_home)])
        for profile in profiles:
            self.assertEqual(profile.read_bytes(), before)

    def test_running_jobs_block_uninstall_with_external_or_nested_history(self):
        for home in (self.history, self.target / "history"):
            with self.subTest(home=home):
                home.mkdir()
                entry = {"env": {"CODEX_HOME": str(home)}}
                self.config.write_text(json.dumps({"mcpServers": {"monitor": entry}}))
                with sqlite3.connect(home / "antigravity-monitor.sqlite") as db:
                    db.execute("CREATE TABLE jobs (updated INTEGER, trace TEXT, status TEXT)")
                    db.execute("INSERT INTO jobs VALUES (0, ?, 'running')", (json.dumps({"worker": os.getpid()}),))
                db.close()
                with self.assertRaises(updates.TasksRunning):
                    install.uninstall(self.args)
                self.assertTrue(self.manifest.is_file())

    def test_patch_lists_preserve_entries_comments_encoding_and_document_markers(self):
        overlay = self.terminal_dsh / "profiles/desktop/cordis.patch.yml"
        overlay.parent.mkdir(parents=True)
        for source in ("---\n[] # no overrides\n...\n", "--- [{id: first}, {id: other}] # keep\n",
                       "---\n&items [\n  {id: user}, # note\n]\n",
                       "# local\r\n---\r\n  - id: example\r\n... # end\r\n",
                       "---\n- value: |+\n    no final newline"):
            with self.subTest(source=source):
                overlay.write_bytes(source.encode("utf-8-sig"))
                dsh_groups.configure_desktop(self.target)
                installed = overlay.read_bytes()
                self.assertEqual(installed.count(b"antigravity-monitor-workspaces"), 1)
                if "[" in source:
                    self.assertIn(b"[ # BEGIN antigravity-codex-monitor", installed)
                if "..." in source:
                    self.assertLess(installed.index(b"antigravity-monitor-workspaces"), installed.index(b"..."))
                dsh_groups.configure_desktop(self.target)
                self.assertEqual(overlay.read_bytes(), installed)
                dsh_groups.configure_desktop(self.target, enable=False)
                self.assertEqual(overlay.read_bytes(), source.encode("utf-8-sig"))
        overlay.write_bytes(b"settings: {user: value}\n")
        with self.assertRaisesRegex(ValueError, "cordis.patch.yml"):
            dsh_groups.configure_desktop(self.target)
        self.assertEqual(overlay.read_bytes(), b"settings: {user: value}\n")
