"""Two real DSH subagents. Loopback model and simulated local confirmation only."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from test_issue42_dsh_controls import MockDshMessagesHandler, PLUGIN, routing
import dispatch_children as children
import dispatch_worker
import event_followup
import dsh_automation
import dsh_bridge
import dsh_groups
import dsh_native
import dsh_receipts


def run(host):
    with ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))).resolve()
        cwd = home / "project"
        cwd.mkdir()
        peer = stack.enter_context(ThreadingHTTPServer(("127.0.0.1",0), MockDshMessagesHandler))
        peer.requests = []
        threading.Thread(target=peer.serve_forever, daemon=True).start()
        stack.callback(peer.shutdown)
        cli = shutil.which("dsh")
        assert cli
        stack.enter_context(patch.dict(os.environ, ANTIGRAVITY_MONITOR_DSH_PATH=cli, DSH_HOME=str(home/"dsh"),
            HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home/"codex"), ANTIGRAVITY_MONITOR_DSH_STORED_AUTH="0",
            DSH_TELEMETRY="0", DO_NOT_TRACK="1", DEEPSEEK_BASE_URL=f"http://127.0.0.1:{peer.server_port}",
            DEEPSEEK_API_KEY="fixture", NO_PROXY="127.0.0.1,localhost", HTTPS_PROXY="http://127.0.0.1:1",
            HTTP_PROXY="http://127.0.0.1:1"))
        if host == "desktop":
            profile = dsh_groups.home() / "profiles/desktop"
            profile.mkdir(parents=True)
            dsh_groups.configure_desktop(PLUGIN)
            env = routing.codex_environment()
            command = dispatch_worker.dsh_command(cwd,env)
            if os.name == "nt" and cli.lower().endswith(".cmd"):
                command = ["node",str(Path(cli).parent.parent/"@deepseek-ai/dsh/lib/bin.js")]
            log = stack.enter_context((home/"desktop.log").open("w+b"))
            proc = subprocess.Popen([*command, "web", "--patch", str(profile/"cordis.patch.yml"), "--no-open", "--port", "0"],
                                    cwd=cwd, env=env, stdout=log, stderr=log)
            stack.callback(lambda: (proc.kill(), proc.wait(timeout=10)))
            for _ in range(180):
                if dsh_native.descriptor() or proc.poll() is not None:
                    break
                time.sleep(.1)
            assert dsh_native.descriptor(), "Desktop bridge did not activate"
        elif host == "resident":
            def shutdown():
                with dsh_automation.ledger(True) as db:
                    db.execute("INSERT OR REPLACE INTO metadata VALUES('rollback','1')")
                for _ in range(60):
                    if not dsh_automation.sdk_descriptor():
                        break
                    time.sleep(.1)
            stack.callback(shutdown)
            stack.enter_context(patch.object(event_followup, 'host_state', return_value=('active',home)))
        elif host == "sdk":
            stack.enter_context(patch.object(dsh_automation, "prepare", return_value=None))
        elif host == "headless":
            stack.enter_context(patch.object(dsh_native, "prepare", return_value=None))
        else:
            raise ValueError(host)
        # Only Desktop has this route. Use a distinct child model to prove the
        # requested selection reached the adapter, including through the SDK bridge.
        route = dict(provider="deepseek-official", model="deepseek-v4-pro")
        if host != "desktop":
            profile = dsh_groups.home() / "profiles/desktop"
            profile.mkdir(parents=True, exist_ok=True)
            (profile/"cordis.patch.yml").write_text(json.dumps([dict(id="subagent-model-selection-settings",
                config=dict(enabled=True, allowedModels=[route]))]), encoding="utf8")
        received_models = set()
        job = dict(id="dispatch", attempt_id="attempt", conversation="room", cwd=str(cwd), mode="read-only",
                   effort="medium",resume="",status="running",executor="dsh",started=routing.now_ms(),
                   prompt="Start the two fixture agents",dsh_options=dict(mode="normal",agent="standard",permission="read-only"))
        with routing.connection(True) as db:
            db.execute("""INSERT INTO jobs(id,attempt_id,conversation,cwd,mode,effort,resume,status,executor,created,
                started,updated,prompt) VALUES(:id,:attempt_id,:conversation,:cwd,:mode,:effort,:resume,
                :status,:executor,:started,:started,:started,:prompt)""",job)
        ready = threading.Event()
        names = ["alpha","beta"]
        created, seen, sent, consumed = [], set(), set(), set()
        deadline = time.monotonic() + 35

        def respond(_, request):
            if not request.get("tools"):
                return "OK"
            body = json.dumps(request.get("messages"))
            for name in names:
                if "private-task-" + name in body and "Start the two fixture agents" not in body:
                    received_models.add(request["model"])
                    seen.add(name)
                    for mode in ("steer","followup"):
                        if "private-input-"+name+"-"+mode in body:
                            consumed.add((name,mode))
                    ready.wait(max(0,deadline-time.monotonic()))
                    return "private-answer-" + name
            if len(created) < 2:
                name = names[len(created)]
                created.append(name)
                return dict(tool_use=dict(id=name,name="subagent",input=dict(
                    name=name,description="Independent test",prompt="private-task-"+name,
                    **(route if host != "desktop" else {}))))
            ready.wait(max(0,deadline-time.monotonic()))
            return "parent-answer"

        peer.on_stream = respond
        original = dsh_bridge.SteerBridge.poll
        receipts = {}
        def poll(bridge, session, trace, **kwargs):
            result = original(bridge,session,trace,**kwargs)
            snapshot = children.read("room","dispatch",panel=True)
            if len(seen) == 2:
                for target in snapshot["children"]:
                    name = target["name"]
                    if not target.get("token"):
                        continue
                    for mode in ("steer","followup"):
                        rid = name+"-"+mode
                        if rid not in sent:
                            args = dict(sid=target["sid"], attempt=target["attempt"], token=target["token"],
                                mode=mode, request=rid, message="private-input-"+rid)
                            first = children.send("room","dispatch",**args)
                            assert children.send("room","dispatch",**args) == first
                            sent.add(rid)
                    data = children.read("room","dispatch",sid=target["sid"],attempt=target["attempt"])
                    receipts.update({r["id"]: r for r in data["receipts"] if r["state"] in ("accepted","failed","unknown")})
                if len(receipts) == 4:
                    ready.set()
            return result
        stack.enter_context(patch.object(dsh_bridge.SteerBridge, "poll", poll))
        stack.enter_context(patch.object(dsh_receipts, "confirm"))
        diag = stack.enter_context(tempfile.TemporaryFile())
        trace = dict(events=[],workdir=str(cwd))
        state = dispatch_worker.run_dsh(job, trace, diag)
        dispatch_worker.save(job, trace, state)
        diag.seek(0)
        snapshot = children.read("room","dispatch")
        assert state == "completed" and len(receipts) == 4, (state, snapshot, receipts, seen, str(trace)[-1400:],diag.read()[:1200])
        assert all(r["state"] == "accepted" for r in receipts.values()), receipts
        assert len(consumed) == 4, (consumed, receipts)
        if host != "desktop":
            assert received_models == {route["model"]}, received_models
        assert "private-input-" not in str(trace) and "private-answer-" not in str(trace), trace
        for target in snapshot["children"]:
            data = children.read("room","dispatch",sid=target["sid"], attempt=target["attempt"])
            name = target["name"]
            assert target["task"] == "private-task-"+name, data
            by_id = {m["mid"]:m["body"] for m in data["messages"]}
            assert "private-answer-"+name in by_id.values(), by_id
            for mode in ("steer","followup"):
                receipt = receipts[name+"-"+mode]
                assert by_id.get(receipt["native"]) == "private-input-"+name+"-"+mode, (by_id,receipt,consumed)
                assert receipt["sid"] == target["sid"], receipt
        print(host,trace["transport_kind"],"2 child tasks, 4 inbox receipts matched native child messages",
              [(r["sid"],r["mode"],r["native"]) for r in receipts.values()])
        if host != "headless":
            if host == "desktop":
                # Verify recovery via a different host after the original process exits.
                proc.kill()
                proc.wait(timeout=10)
            with patch.object(dsh_native, "descriptor", return_value=None):
                recovered = children.native_history("room","dispatch")
            assert len(recovered["children"]) == 2, recovered
            for node in recovered["children"]:
                data = children.read("room","dispatch",sid=node["sid"],attempt="attempt")
                assert [(m["mid"],m["body"]) for m in data["messages"]] == [
                    (m["mid"],m["body"]) for m in node["messages"]], (data,node)
            print(host,"cold SDK recovery matched local message IDs, order and content")


if __name__ == "__main__":
    for name in sys.argv[1:] or ("desktop", "sdk", "headless"):
        run(name)
