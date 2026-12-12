"""CLI discovery with installation records outside the process PATH."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import executables


class ExecutableTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        for manager in (patch.dict(os.environ, {"PATH": ""}, clear=True),
                        patch.object(Path, "home", return_value=self.root)):
            manager.start()
            self.addCleanup(manager.stop)
        executables.registered_dirs.cache_clear()
        self.addCleanup(executables.registered_dirs.cache_clear)

    def make_cli(self, relative):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        path.chmod(0o755)
        return path

    def test_custom_npm_prefix_and_explicit_portable_binary(self):
        prefix = self.root / "自定义 tools"
        (self.root / ".npmrc").write_text(f'prefix="{prefix}"\n', encoding="utf-8")
        for name in ("codex", "dsh"):
            rel = name + ".cmd" if os.name == "nt" else "bin/" + name
            cli = self.make_cli(prefix / rel)
            self.assertEqual(executables.executable(name), str(cli))
        extra = self.make_cli("portable/独立程序.exe")
        with patch.dict(os.environ, ANTIGRAVITY_MONITOR_CODEX_PATH=str(extra)):
            self.assertEqual(executables.executable("codex"), str(extra))
            extra.unlink()
            self.assertIsNone(executables.executable("codex"))

    def test_transient_version_probe_retries_before_success_cache_expires(self):
        cli = self.make_cli("temporary.exe")
        with patch.object(executables, "executable", return_value=str(cli)), \
                patch.object(executables, "_probe", side_effect=[{"available": False}, {"available": True}]) as probe, \
                patch.object(executables.time, "monotonic", return_value=10) as now:
            self.assertFalse(executables.probe("codex")["available"])
            now.return_value = 12
            self.assertFalse(executables.probe("codex")["available"])
            now.return_value = 14
            self.assertTrue(executables.probe("codex")["available"])
            now.return_value = 70
            self.assertTrue(executables.probe("codex")["available"])
            self.assertEqual(probe.call_count, 2)

    def test_secondary_bundle_reuses_version_until_replaced_without_skipping_health_checks(self):
        binary = self.make_cli("codex.exe")
        with patch.object(executables.time, "monotonic", return_value=10) as now, \
                patch.object(executables, "_probe", return_value={"available": True, "version": "codex-cli 1.2.3"}) as probe:
            executables._stable_version(binary)
            now.return_value = 80
            self.assertEqual(executables._stable_version(binary), (1, 2, 3))
            self.assertEqual(probe.call_count, 1)
            executables._probe_path("codex", str(binary))
            self.assertEqual(probe.call_count, 2)
            old = binary.stat()
            binary.write_bytes(b"replacement")
            os.utime(binary, ns=(old.st_atime_ns, old.st_mtime_ns))
            probe.return_value = {"available": True, "version": "codex-cli 2.0.0"}
            self.assertEqual(executables._stable_version(binary), (2, 0, 0))
            self.assertEqual(probe.call_count, 3)

    @unittest.skipUnless(os.name == "nt", "Windows pnpm shims")
    def test_versioned_pnpm_shim_uses_the_referenced_package(self):
        shim = self.make_cli("pnpm/codex.cmd")
        entry = self.make_cli("pnpm/global/5/node_modules/@openai/codex/bin/codex.js")
        shim.write_text(r'@node "%~dp0global\5\node_modules\@openai\codex\bin\codex.js" %*', encoding="ascii")
        node = self.make_cli("pnpm/node.exe")
        self.assertEqual(executables.codex_command(str(shim)), [str(node), str(entry)])

    def test_standalone_codex_with_nonstandard_home(self):
        store = self.root / "my codex home"
        cli = self.make_cli(store / "packages/standalone/current/bin" / ("codex.exe" if os.name == "nt" else "codex"))
        with patch.dict(os.environ, CODEX_HOME=str(store)):
            self.assertEqual(executables.executable("codex"), str(cli))

    def test_windows_npm_shims_resolve_without_current_directory_search(self):
        prefix = self.root / "npm prefix"
        entry = self.make_cli(prefix / "node_modules/@openai/codex/bin/codex.js")
        project = self.make_cli("project/node.exe").parent
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(project)
        with patch.object(sys, "platform", "win32"), patch.object(executables.platform, "machine", return_value="AMD64"):
            for filename, reference in (("codex.cmd", r"%dp0%\node_modules\@openai\codex\bin\codex.js"),
                                        ("codex.bat", r"%~dp0node_modules\@openai\codex\bin\codex.js")):
                shim = self.make_cli(prefix / filename)
                shim.write_text('@node "' + reference + '" %*\n', encoding="ascii")
                with patch.dict(os.environ, PATH="."):
                    with self.assertRaisesRegex(ValueError, "安全启动"):
                        executables.codex_command(shim)
                    node = self.make_cli(prefix / "node.exe")
                    self.assertEqual(executables.codex_command(shim), [str(node), str(entry)])
                    native = self.make_cli(prefix / "node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/codex/codex.exe")
                    self.assertEqual(executables.codex_command(shim), [str(native)])
                    node.unlink()
                    native.unlink()
                    colocated = self.make_cli(prefix / "codex.exe")
                    self.assertEqual(executables.codex_command(shim), [str(colocated)])
                    colocated.unlink()
            local = self.make_cli(prefix / "node_modules/.bin/codex.cmd")
            local.write_text(r'@"%dp0%\..\@openai\codex\bin\codex.exe" %*', encoding="ascii")
            binary = self.make_cli(entry.with_suffix(".exe"))
            self.assertEqual(executables.codex_command(local), [str(binary)])

    def test_windows_detects_registered_desktop_and_updated_user_path(self):
        cli = self.make_cli("custom DSH/resources/runtime/cli/bin/dsh.cmd")
        codex = self.make_cli("custom Codex/codex.exe")
        with patch.object(sys, "platform", "win32"), \
             patch.object(executables, "windows_install_dirs", return_value=[self.root / "custom DSH"]), \
             patch.object(executables, "windows_path_dirs", return_value=[str(codex.parent)]):
            self.assertEqual(executables.executable("dsh"), str(cli))
            self.assertEqual(executables.executable("codex"), str(codex))

    def test_windows_desktop_and_standalone_share_the_newer_stable_cli(self):
        standalone = self.make_cli("Programs/OpenAI/Codex/bin/codex.exe")
        runtime = self.make_cli("OpenAI/Codex/bin/0123456789abcdef/codex.exe")
        self.make_cli(runtime.parent / "codex-command-runner.exe")
        self.make_cli("OpenAI/Codex/bin/aaaaaaaaaaaaaaaa/codex.exe")  # stale, incomplete
        self.make_cli("OpenAI/Codex/bin/other/codex.exe")
        portable = self.make_cli("portable/codex.exe")
        versions = {standalone: "0.99.1", runtime: "0.102.0"}
        def probe(name, path, **kwargs):
            self.assertEqual(name, "codex")
            return {"available": True, "path": path, "version": "codex-cli " + versions[Path(path)]}
        with patch.object(sys, "platform", "win32"), patch.dict(os.environ, LOCALAPPDATA=str(self.root),
                PATH=str(standalone.parent)), patch.object(executables, "_probe", side_effect=probe) as read:
            self.assertEqual(executables.executable("codex"), str(runtime))
            self.assertEqual(executables.executable("codex"), str(runtime))
            self.assertEqual(executables.ready_executable("codex"), str(runtime))
            self.assertEqual(read.call_count, 2)
            self.assertLessEqual(read.call_args_list[0].kwargs["timeout"], 3)
            self.assertEqual(read.call_args_list[1].kwargs["timeout"], 2)
            with patch.dict(os.environ, ANTIGRAVITY_MONITOR_CODEX_PATH=str(standalone)):
                self.assertEqual(executables.executable("codex"), str(standalone))
            with patch.dict(os.environ, PATH=str(portable.parent)):
                self.assertEqual(executables.executable("codex"), str(portable))
            with patch.dict(os.environ, PATH=str(runtime.parent)):
                versions[standalone] = "0.177.3"
                executables.refresh()
                self.assertEqual(executables.executable("codex"), str(standalone))
                versions[standalone] = "0.99.1"
                executables.refresh()
            for version in ("0.99.1", "0.90.0", "0.103.0-alpha.1", "invalid"):
                versions[runtime] = version
                executables.refresh()
                self.assertEqual(executables.executable("codex"), str(standalone))
            versions[runtime] = "0.102.0"
            executables.refresh()
            with patch.object(executables, "_probe", side_effect=[probe("codex", str(standalone)), {"available": False}]):
                self.assertEqual(executables.ready_executable("codex"), str(standalone))
            runtime.unlink()
            self.assertEqual(executables.executable("codex"), str(standalone))

    def test_windows_unhealthy_or_prerelease_primary_yields_to_working_stable_cli(self):
        standalone = self.make_cli("Programs/OpenAI/Codex/bin/codex.exe")
        runtime = self.make_cli("OpenAI/Codex/bin/0123456789abcdef/codex.exe")
        self.make_cli(runtime.parent / "codex-command-runner.exe")
        with patch.object(sys, "platform", "win32"), patch.dict(os.environ, LOCALAPPDATA=str(self.root)):
            for primary, other in [(standalone, runtime), (runtime, standalone)]:
                for invalid in (None, "bad", "0.180.0-beta.1"):
                    def fake(name, path, **kwargs):
                        version = invalid if Path(path) == primary else "0.177.3"
                        return {"available": bool(version), "path": path, "version": "codex-cli " + (version or "")}
                    with self.subTest(primary=primary, invalid=invalid), patch.dict(os.environ, PATH=str(primary.parent)), \
                            patch.object(executables, "_probe", side_effect=fake):
                        executables.refresh()
                        self.assertEqual(executables.executable("codex"), str(other))
                        self.assertEqual(executables.ready_executable("codex"), str(other))
                        with patch.dict(os.environ, ANTIGRAVITY_MONITOR_CODEX_PATH=str(primary)):
                            self.assertEqual(executables.executable("codex"), str(primary))

    def test_windows_desktop_only_and_invalid_override(self):
        runtime = self.make_cli("OpenAI/Codex/bin/0123456789abcdef/codex.exe")
        self.make_cli(runtime.parent / "codex-command-runner.exe")
        with patch.object(sys, "platform", "win32"), patch.dict(os.environ, LOCALAPPDATA=str(self.root)), \
                patch.object(executables, "registered_dirs", return_value=[]), \
                patch.object(executables, "_probe", return_value={"available": True, "version": "codex-cli 1.0.0"}):
            self.assertEqual(executables.executable("codex"), str(runtime))
            with patch.dict(os.environ, ANTIGRAVITY_MONITOR_CODEX_PATH=str(self.root / "missing.exe")):
                self.assertIsNone(executables.executable("codex"))

    def test_macos_uses_cli_from_registered_moved_bundle(self):
        for name, relative in (("dsh", "runtime/cli/bin/dsh"), ("codex", "codex")):
            bundle = self.root / "Tools" / (name + ".app")
            cli = self.make_cli(bundle / "Contents/Resources" / relative)
            result = subprocess.CompletedProcess([], 0, str(bundle) + "\n", "")
            with patch.object(sys, "platform", "darwin"), patch.object(subprocess, "run", return_value=result) as lookup:
                self.assertEqual(executables.executable(name), str(cli))
                self.assertIn("URLForApplicationWithBundleIdentifier", lookup.call_args.args[0][-1])

    @unittest.skipUnless(sys.platform == "darwin", "requires native Launch Services")
    def test_native_launch_services_returns_an_installed_application(self):
        finder = executables.mac_app("com.apple.finder")
        self.assertIsNotNone(finder)
        self.assertTrue((finder / "Contents/Info.plist").is_file())

    def test_linux_reads_xdg_launcher_without_executing_it(self):
        data = self.root / "custom-data"
        apps = data / "applications"
        apps.mkdir(parents=True)
        for name, desktop_id, relative in (("dsh", "com.deepseek.dsh", "resources/runtime/cli/bin/dsh"),
                                           ("codex", "com.openai.codex", "resources/codex")):
            root = self.root / ("moved app " + name)
            cli = self.make_cli(root / relative)
            (apps / (desktop_id + ".desktop")).write_text(
                f'[Desktop Entry]\nExec="{(root / "Launcher").as_posix()}" %U\n', encoding="utf-8")
            with patch.object(sys, "platform", "linux"), patch.dict(os.environ, XDG_DATA_HOME=str(data)), \
                 patch.object(subprocess, "run", side_effect=AssertionError("desktop launcher must not run")):
                self.assertEqual(executables.executable(name), str(cli))
