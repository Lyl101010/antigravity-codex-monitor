import asyncio
from contextlib import suppress
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import ANY, AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import model_catalog
import routing


class DispatchEffortTests(unittest.TestCase):
    def test_advanced_levels_checked_before_prompt_without_a_second_cli(self):
        from codex_app_server import check_advanced_effort
        calls = []
        def rpc(method, params):
            calls.append(method)
            if method == "config/read":
                return {"config": {"model": "old"}}
            if not params["cursor"]:
                return {"data": [{"model": "new", "supportedReasoningEfforts": [
                    {"reasoningEffort": "ultra"}, {"reasoningEffort": "persistent"}]}], "nextCursor": "page"}
            return {"data": [{"model": "old", "supportedReasoningEfforts": [{"reasoningEffort": "max"}]}]}
        job = {"cwd": "/project", "effort": "medium"}
        check_advanced_effort(job, None, rpc)
        self.assertFalse(calls)
        for effort in ("ultra", "persistent"):
            job["effort"] = effort
            with self.assertRaisesRegex(ValueError, "old.*" + effort + ".*max"):
                check_advanced_effort(job, None, rpc)
            self.assertEqual(calls[-3:], ["config/read", "model/list", "model/list"])
            check_advanced_effort(job, "new", rpc)
            check_advanced_effort(job, "unlisted/custom", rpc)
        self.assertNotIn("turn/start", calls)

    def test_exec_mode_checks_the_same_catalog_contract(self):
        import dispatch_worker
        job = {"effort": "persistent", "cwd": str(Path.cwd()), "codex_model_source": "request",
               "launch_codex_model": "old"}
        with patch.dict(os.environ, ANTIGRAVITY_MONITOR_CODEX_TRANSPORT="exec"), \
                patch.object(routing, "executable", return_value=sys.executable), \
                patch.object(model_catalog, "query", new_callable=AsyncMock, return_value={
                    "models": [{"model": "old", "efforts": ["medium"]}]}):
            with self.assertRaisesRegex(ValueError, "old.*persistent.*medium"):
                dispatch_worker.run_codex(job, {}, None)


class ModelCatalogTests(unittest.IsolatedAsyncioTestCase):
    def test_panel_reuses_selected_cli_only_for_the_current_poll(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CODEX_HOME=folder,
                ANTIGRAVITY_SCRATCH_DIR=folder), patch.object(model_catalog.executables, "executable",
                return_value=sys.executable) as discover, patch.object(model_catalog, "_speed_pending", set()), \
                patch.object(model_catalog._speed_pool, "submit") as submit:
            with patch.object(routing, "executable", side_effect={"codex": sys.executable, "dsh": None}.get) as ready:
                context, cli = routing.context_with_cli("room")
                self.assertTrue(context["executors"]["codex"]["available"])
                self.assertEqual(cli, sys.executable)
                self.assertEqual(ready.call_count, len(routing.EXECUTORS))
            model_catalog.configured_fast("room", folder, cli=cli)
            discover.assert_not_called()
            submit.assert_called_once()
            model_catalog._configuration("room", folder)
            discover.assert_called_once_with("codex")

    async def test_speed_uses_native_project_config_read(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "codex.py"
            script.write_text("""import json, os
init = json.loads(input())
print(json.dumps({"id": init["id"], "result": {}}), flush=True)
assert json.loads(input())["method"] == "initialized"
req = json.loads(input())
assert req["method"] == "config/read" and os.path.samefile(req["params"]["cwd"], os.getcwd())
print(json.dumps({"id":req["id"], "result":{"config":{"profile":"work","profiles":{"work":{"service_tier":None}},"service_tier":"fast"}}}), flush=True)
""", encoding="utf-8")
            self.assertIs(await model_catalog.query([sys.executable, str(script)], Path(folder), read_speed=True), True)

    async def test_speed_uses_the_reused_worker_checkout(self):
        import dispatch_workspace
        import subprocess
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CODEX_HOME=folder, GIT_CONFIG_COUNT="0",
                ANTIGRAVITY_SCRATCH_DIR=str(Path(folder) / "scratch")):
            project = Path(folder).resolve() / "repo"
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            config = project / ".codex/config.toml"
            config.parent.mkdir()
            config.write_text('service_tier="fast"')
            with patch.object(model_catalog.executables, "executable", return_value=sys.executable):
                self.assertEqual(model_catalog._configuration("room", str(project), catalog=False)[2], project)
                self.assertFalse((Path(folder) / "scratch/worktrees").exists())
                job = dict(id="first", mode="write", executor="codex", resume="", cwd=str(project), conversation="room")
                checkout = dispatch_workspace.working_directory(job)
                config.write_text('service_tier="default"')
                key, _, speed_cwd, _ = model_catalog._configuration("room", str(project), catalog=False)
                self.assertEqual(speed_cwd, checkout)
                self.assertIn('"fast"', (speed_cwd / ".codex/config.toml").read_text())
                (checkout / ".codex/config.toml").write_text('service_tier="default"')
                self.assertNotEqual(key, model_catalog._configuration("room", str(project), catalog=False)[0])
                self.assertEqual(model_catalog._configuration("room", str(project))[2], project)

    async def test_scratch_speed_is_known_before_launch_and_reused_while_running(self):
        import dispatch_workspace
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CODEX_HOME=folder,
                ANTIGRAVITY_SCRATCH_DIR=str(Path(folder) / "scratch")):
            root = Path(folder).resolve()
            script = root / "speed_cli.py"
            script.write_text("""import json, os, sys
from pathlib import Path
print(json.dumps({"id":json.loads(input())["id"],"result":{}}), flush=True)
assert json.loads(input())["method"] == "initialized"
req = json.loads(input())
target = Path(req["params"]["cwd"])
assert req["method"] == "config/read" and not target.exists()
assert Path.cwd() == Path(__file__).parent and target.is_relative_to(Path.cwd())
print(json.dumps({"id":req["id"],"result":{"config":{"profile":"work","profiles":{"work":{"service_tier":None}},"service_tier":"fast"}}}), flush=True)
""", encoding="utf-8")
            pending = dict(dispatch_id="job", cwd="", resume="", mode="read-only")
            with patch.object(model_catalog.executables, "executable", return_value=sys.executable), \
                 patch.object(model_catalog.executables, "codex_command", return_value=[sys.executable, str(script)]):
                key, _, target, _ = model_catalog._configuration("room", catalog=False, pending=pending)
                plan = dispatch_workspace.plan_working_directory(dict(id="job", conversation="room",
                    cwd="", mode="read-only", executor="codex", resume=""))
                self.assertEqual(target, plan.directory)
                try:
                    self.assertIsNone(model_catalog.configured_fast("room", pending=pending))
                    deadline = asyncio.get_running_loop().time() + 6
                    while key in model_catalog._speed_pending and asyncio.get_running_loop().time() < deadline:
                        await asyncio.sleep(.025)
                    self.assertIs(model_catalog.configured_fast("room", pending=pending), True)
                    self.assertFalse(target.exists())
                    with routing.connection(True) as db:
                        db.execute("""INSERT INTO jobs(id,conversation,prompt,cwd,mode,effort,resume,executor,status,
                            created,started,updated,codex_speed) VALUES
                            ('job','room','test','','read-only','low','','codex','running',1,1,1,'standard')""")
                    # Receipt before directory creation, then the first poll with the worker's recorded cwd.
                    self.assertIs(model_catalog.configured_fast("room"), True)
                    target.mkdir(parents=True)
                    with routing.connection(True) as db:
                        db.execute("UPDATE jobs SET trace=? WHERE id='job'", (json.dumps({"workdir":str(target)}),))
                    self.assertIs(model_catalog.configured_fast("room"), True)
                finally:
                    model_catalog._speed_cache.pop(key, None)

    async def test_stdio_handshake_paging_and_filtering(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "fake_codex.py"
            script.write_text('''
import json, sys
assert sys.argv[1:] == ["app-server"]
def receive():
    return json.loads(input())
def respond(request, result):
    print(json.dumps({"id": request["id"], "result": result}), flush=True)
init = receive()
assert init["method"] == "initialize" and init["params"]["clientInfo"]["name"]
respond(init, {})
assert receive()["method"] == "initialized"
for cursor in (None, "page-2"):
    req = receive()
    if req["method"] == "config/read":
        respond(req, {"config":{"model":"vendor/B"}})
        req = receive()
    assert req["method"] == "model/list"
    assert req["params"]["cursor"] == cursor and req["params"]["includeHidden"] is False
    print(json.dumps({"method": "notice", "params": {}}), flush=True)
    respond(req, {"nextCursor": None if cursor else "page-2",
        "data": [{"id": "display-key", "model": "vendor/B" if cursor else "vendor/A",
                  "displayName": "Example", "supportedReasoningEfforts": [{"reasoningEffort":"low"}]},
                 {"model":"private", "hidden":True}, {"model":"-bad"}]})
''', encoding="utf-8")
            catalog = await asyncio.wait_for(model_catalog.query([sys.executable, str(script)], folder), 5)
            self.assertNotIn("unlistedConfiguredModel", catalog)
            models = catalog["models"]
            self.assertEqual([m["model"] for m in models], ["vendor/A", "vendor/B"])
            self.assertEqual(models[0]["efforts"], ["low"])
            self.assertTrue(models[1]["configured"])
            with patch.dict(os.environ, ANTIGRAVITY_MONITOR_CODEX_MODEL="vendor/new"):
                missing = await model_catalog.query([sys.executable, str(script)], folder)
            self.assertEqual(missing["unlistedConfiguredModel"], "vendor/new")
            self.assertEqual([m["model"] for m in missing["models"]], ["vendor/A", "vendor/B"])
            self.assertFalse(any(m.get("configured") for m in missing["models"]))
            script.write_text("print('invalid protocol', flush=True)", encoding="utf-8")
            with self.assertRaises((ValueError, OSError)):
                await model_catalog.query([sys.executable, str(script)], folder)

    async def test_catalog_cache_tracks_cli_project_home_and_config(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CODEX_HOME=folder), \
                patch.object(model_catalog.executables, "executable", return_value=sys.executable) as executable, \
                patch.object(model_catalog, "query", new_callable=AsyncMock, return_value=[]) as query:
            project = Path(folder) / "project"
            project.mkdir()
            with routing.connection(True) as db:
                db.execute("""INSERT INTO jobs(id,conversation,prompt,cwd,mode,effort,resume,status,created,updated)
                    VALUES ('job','chat','task',?,'read-only','low','','pending',1,1)""", (str(project),))
            for _ in range(2):
                await model_catalog.available_models("chat")
            query.assert_awaited_once_with([sys.executable], project, ANY)
            self.assertEqual(query.await_args.args[2]["CODEX_HOME"], str(Path(folder).resolve()))
            (Path(folder) / "config.toml").touch()
            await model_catalog.available_models("chat")
            executable.return_value = str(Path(folder) / "other-cli")
            await model_catalog.available_models("chat")
            self.assertEqual(query.await_count, 3)
            executable.return_value = None
            with self.assertRaisesRegex(ValueError, "Codex CLI"):
                await model_catalog.available_models("chat")

    async def test_custom_batch_falls_back_without_probe_or_query(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CODEX_HOME=folder):
            shim = Path(folder) / "codex.cmd"
            shim.write_text("@echo custom launcher", encoding="ascii")
            with patch.object(model_catalog.executables, "executable", return_value=str(shim)), \
                 patch.object(sys, "platform", "win32"), patch.object(model_catalog, "query") as query, \
                 patch.object(model_catalog.executables, "probe") as probe:
                with self.assertRaisesRegex(ValueError, "自定义批处理"):
                    await model_catalog.available_models("chat")
                query.assert_not_called()
                probe.assert_not_called()

    async def test_singleflight_survives_cancelled_waiter_and_limits_concurrency(self):
        started, release = asyncio.Event(), asyncio.Event()
        calls = []
        active = peak = 0
        loop_thread = threading.get_ident()

        def config(chat, cwd):
            self.assertNotEqual(threading.get_ident(), loop_thread)
            return ("singleflight", chat), [chat], Path.cwd(), {}

        async def query(command, cwd, env):
            nonlocal active, peak
            calls.append(command[0])
            active += 1
            peak = max(active, peak)
            if active == model_catalog.MAX_CONCURRENT:
                started.set()
            try:
                await release.wait()
                return [command[0]]
            finally:
                active -= 1

        with patch.object(model_catalog, "_configuration", side_effect=config), patch.object(model_catalog, "query", query):
            chats = ["shared"] * 6 + [str(i) for i in range(model_catalog.MAX_CONCURRENT + 2)]
            tasks = [asyncio.create_task(model_catalog.available_models(chat)) for chat in chats]
            try:
                await asyncio.wait_for(started.wait(), 3)
                tasks[0].cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await tasks[0]
            finally:
                release.set()
            self.assertEqual(await asyncio.gather(*tasks[1:]), [[chat] for chat in chats[1:]])
            self.assertCountEqual(calls, set(chats))
            self.assertEqual(peak, model_catalog.MAX_CONCURRENT)

    async def test_timeout_includes_off_loop_configuration(self):
        release = threading.Event()
        def blocked(chat, cwd):
            release.wait(2)
            return chat, [], Path.cwd(), {}
        with patch.object(model_catalog, "_configuration", blocked), patch.object(model_catalog, "TIMEOUT", .03), \
             patch.object(model_catalog, "query") as query:
            try:
                with self.assertRaises(asyncio.TimeoutError):
                    await model_catalog.available_models("slow")
                query.assert_not_called()
            finally:
                release.set()

    async def test_catalog_count_efforts_and_serialized_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "large.py"
            script.write_text('''
import json
req = json.loads(input())
print(json.dumps({"id": req["id"], "result": {}}), flush=True)
input()
req = json.loads(input())
row = {"displayName": "字" * 90, "supportedReasoningEfforts": [{"reasoningEffort": "high"}] * 30}
print(json.dumps({"id": req["id"], "result": {"data": [dict(row, model=str(i)) for i in range(300)]}}), flush=True)
''', encoding="utf-8")
            for cap, budget in ((3, 64 * 1024), (256, 3000)):
                with patch.object(model_catalog, "MAX_MODELS", cap), patch.object(model_catalog, "MAX_BYTES", budget):
                    catalog = await model_catalog.query([sys.executable, str(script)], folder)
                    rows = catalog["models"]
                    self.assertGreater(len(rows), 0)
                    self.assertEqual(len(rows[0]["efforts"]), model_catalog.MAX_EFFORTS)
                    self.assertLessEqual(len(json.dumps(catalog).encode()), budget)
                    if cap == 3:
                        self.assertEqual(len(rows), 3)
                    else:
                        self.assertLess(len(rows), cap)

    async def test_tree_and_pipes_closed_on_timeout_recancellation_and_leader_exit(self):
        # The grandchild holds both stdout and a loopback connection. EOF on the
        # latter independently verifies that killing/closing the parent's pipe wasn't enough.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            child = root / "hold.py"
            child.write_text('''
import pathlib, socket, sys, time
sock = socket.create_connection(("127.0.0.1", int(sys.argv[1])))
pathlib.Path(sys.argv[2]).touch()
time.sleep(15)
''', encoding="utf-8")
            cli = root / "cli.py"
            cli.write_text('''
import json, pathlib, subprocess, sys, time
port, mode = sys.argv[1:3]
ready = pathlib.Path(mode)
subprocess.Popen([sys.executable, "hold.py", port, mode], stdout=sys.stdout)
while not ready.exists():
    time.sleep(.01)
req = json.loads(input())
print(json.dumps({"id": req["id"], "result": {}}), flush=True)
input()
req = json.loads(input())
print(json.dumps({"id": req["id"], "result": {"data":[]}}), flush=True)
if mode != "leader-exits":
    time.sleep(15)
''', encoding="utf-8")
            for mode in ("timeout", "twice", "leader-exits"):
                with self.subTest(mode=mode):
                    loop = asyncio.get_running_loop()
                    connected = loop.create_future()
                    server = await asyncio.start_server(lambda r,w: connected.set_result((r,w)), "127.0.0.1", 0)
                    port = str(server.sockets[0].getsockname()[1])
                    entered = asyncio.Event()
                    cleanup = model_catalog._cleanup
                    async def observe(proc):
                        entered.set()
                        await cleanup(proc)
                    async with server:
                        with patch.object(model_catalog, "_cleanup", observe):
                            query = asyncio.create_task(model_catalog.query([sys.executable, str(cli), port, mode], root))
                            reader, writer = await asyncio.wait_for(connected, 4)
                            try:
                                await asyncio.wait_for(entered.wait(), 4)
                                before = loop.time()
                                if mode == "leader-exits":
                                    self.assertEqual(await asyncio.wait_for(query, 3), {"models": []})
                                else:
                                    if mode == "twice":
                                        loop.call_later(.10, query.cancel)
                                    with self.assertRaises(asyncio.TimeoutError):
                                        await asyncio.wait_for(query, .04)
                                try:
                                    self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b"")
                                except ConnectionResetError:
                                    pass
                                self.assertLess(loop.time() - before, 3)
                            finally:
                                writer.close()
                                with suppress(ConnectionResetError):
                                    await writer.wait_closed()
