"""Route one DSH request. Once sent, never replay on a different transport."""

from functools import lru_cache
import hmac
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parent
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def connect(descriptor):
    sock = socket.create_connection(("127.0.0.1", descriptor["port"]), timeout=3)
    try:
        nonce = uuid.uuid4().hex
        sock.sendall((nonce + "\n").encode())
        response = sock.makefile("rb").readline(200).strip().decode()
        key = bytes.fromhex(descriptor["key"])
        proof = hmac.digest(key, ("host:" + nonce).encode(), "sha256").hex()
        if not hmac.compare_digest(proof, response):
            raise ValueError("DSH host identity changed")
        return sock, key, nonce
    except BaseException:
        sock.close()
        raise


def descriptor():
    import dsh_groups

    path = dsh_groups.home() / "antigravity-monitor/bridge.json"
    try:
        if path.is_symlink() or (os.name != "nt" and path.stat().st_mode & 0o077):
            return None
        desc = json.loads(path.read_bytes())
        if desc.get("version") == 1 and time.time() - path.stat().st_mtime < 15:
            return desc
    except (OSError, AttributeError, ValueError):
        pass
    return None


def models():
    host = descriptor()
    if not host:
        return None
    try:
        for row in desktop_rows(dict(action="models", host=host), timeout=12):
            if row.get("type") == "models" and isinstance(row.get("rows"), list):
                return row["rows"]
    except (ValueError, KeyError, OSError):
        pass
    return None


def desktop_rows(body, timeout=None):
    sock, key, nonce = connect(body.pop("host"))
    with sock:
        raw = json.dumps(body, ensure_ascii=False).encode()
        sig = hmac.digest(key, nonce.encode() + raw, "sha256").hex()
        sock.sendall(sig.encode() + raw + b"\n")
        sock.settimeout(timeout)
        for line in sock.makefile("rb"):
            row = json.loads(line)
            yield row
            if row.get("type") == "closed":
                return
        raise ValueError("Desktop disconnected. Check the session before retrying.")


@lru_cache(maxsize=16)
def supports_sdk(command, home, stamp):
    import routing
    from dispatch_worker import dsh_command

    env = routing.codex_environment()
    try:
        args = dsh_command(ROOT, env)
        # Custom wrappers may treat all arguments other than --version as prompts.
        # Probe profiles only on native DSH launchers with a recognized version.
        info = subprocess.run(
            [*args, "--version"],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=5,
            creationflags=FLAGS,
        )
        if info.returncode or not re.fullmatch(rb"\d+\.\d+\.\d+(?:[-+][\w.-]+)?", info.stdout.strip()):
            return False
        p = subprocess.run(
            [*args, "sdk-preset", "--dump-default-config"],
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
            creationflags=FLAGS,
        )
        return (
            p.returncode == 0 and b"agent-preset-registry" in p.stdout and b"sdk-jsonrpc-server" in p.stdout
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


def available():
    import routing
    import dsh_groups

    path = routing.executable("dsh")
    if not path:
        return False
    try:
        return supports_sdk(path, str(dsh_groups.home()), Path(path).stat().st_mtime_ns)
    except OSError:
        return False


def sdk_args(env, cwd):
    from dispatch_worker import dsh_command

    args = [*dsh_command(cwd, env), "sdk-preset", "--patch", str(ROOT / "dsh-native.yml")]
    if env.get("ANTIGRAVITY_MONITOR_DSH_STORED_AUTH") == "1":
        args += ["--patch", str(ROOT / "dsh-stored-auth.yml")]
    return args


def prepare(job, trace, private, env, *, action="run"):
    import dsh_options
    import routing
    import dispatch_workspace as ws

    host = descriptor()
    opts = job.get("dsh_options") if job.get("dsh_options") is not None else {}
    cwd = Path(job["cwd"]).resolve(strict=True)
    source = job.get("workspace_source")
    project = dsh_options.source_project(job["conversation"], cwd, source)
    if not job.get("resume") and project:
        with routing.connection() as db:
            opts.update(dsh_options.project_choice(db, project))
    if host:
        try:
            probe, _, _ = connect(host)
            probe.close()
        except ConnectionRefusedError:
            # No request body was sent. A stale descriptor can survive a host crash.
            host = None
    if not host and not available():
        if (
            opts.get("agent")
            or opts.get("permission")
            or opts.get("imported")
            or opts.get("group") == "existing"
            or action == "compact"
            or trace.get("source_workdir")
            and job.get("resume")
        ):
            raise ValueError("DSH SDK-Preset unavailable. Check the DSH path and version.")
        return None
    origin = opts.get("native_origin") if job.get("resume") else None
    if not origin and not job.get("resume") and opts.get("group") == "existing":
        selected = next((item for item in dsh_options.groups() if item["id"] == opts.get("target")), None)
        if not selected or not Path(selected["path"]).is_absolute():
            raise ValueError("DSH workspace is no longer available")
        origin = selected["path"]
    if not origin and (opts.get("group") == "project" or trace.get("source_workdir")):
        origin = project
    if not origin and not project and not job.get("resume") and ws.scratch_session(cwd, ws.scratch_root()):
        origin = ws.scratch_root() / "Scratch"
        origin.mkdir(parents=True, exist_ok=True)
        opts.update(group="project", scratch=True)
    origin = Path(origin or cwd).resolve(strict=True)
    if not origin.is_dir():
        raise ValueError("Missing DSH project directory")
    if origin != cwd and not (source or trace.get("source_workdir") or cwd.is_relative_to(origin)
            or opts.get("native_origin") or opts.get("group") in ("existing", "project")):
        raise ValueError("Cannot verify the DSH worktree source")
    request = trace.setdefault("dsh_request", "monitor-" + uuid.uuid4().hex)
    body = dict(
        action=action,
        request=request,
        session=job.get("resume") or "",
        cwd=str(cwd),
        origin=str(origin),
        worktree=origin != cwd,
        shared=origin != cwd and opts.get("group") in ("existing", "project") and not opts.get("scratch"),
        agent=opts.get("agent", ""),
        permission=opts.get("permission", ""),
        sandbox=routing.dispatch_sandbox(job["mode"]).replace("full-access", "danger-full-access"),
        model=job.get("dsh_model"),
        effort=job["effort"],
        effortOverride=job.get("dsh_effort"),
        private=str(private),
        attempt=job.get("attempt_id"),
        prompt=job["prompt"],
        noSubagents=job.get("dsh_allow_subagents") == 0,
    )
    if opts.get("mode") == "goal" and action == "run":
        body["goal"] = dict(rounds=opts["rounds"], dir=str(private), resume_goal=opts.get("resume_goal"))
    if host:
        body["host"] = host
        args = [sys._base_executable, "-I", __file__]
    else:
        args = sdk_args(env, cwd)
    trace.update(transport_kind="dsh_desktop" if host else "dsh_sdk_preset", dsh_delivery="prepared")
    return args, json.dumps(body, ensure_ascii=False).encode()


def project(trace, row, now):
    if row.get("sessionId") and row["sessionId"] != trace.get("session_id"):
        return False
    if row.get("type") == "accepted" and row.get("request") == trace.get("dsh_request"):
        trace.update(
            dsh_delivery="accepted", prompt_received=True, _ack_forwarded=True, dsh_user_seq=row.get("seq")
        )
        return True
    if row.get("type") == "rejected":
        if (
            not trace.get("dsh_request")
            or row.get("request") != trace["dsh_request"]
            or not row.get("sessionId")
            or trace.get("dsh_delivery") != "opened"
            or trace.get("prompt_received")
        ):
            return False
        trace["dsh_delivery"] = "rejected"
        return True
    if row.get("type") == "context":
        used = row.get("projectedTokens", row.get("pressureTokens"))
        window = row.get("contextWindow")
        context = dict(updated_ms=now, estimated="projectedTokens" in row)
        if type(used) is int and used >= 0:
            context["used"] = used
        if type(window) is int and window > 0:
            context["window"] = window
        trace["dsh_context"] = context
        return True
    return False


@lru_cache(maxsize=4)
def _catalog(path, home, bucket):
    import routing

    env = routing.codex_environment()
    if not available():
        return {}
    try:
        result = subprocess.run(
            sdk_args(env, ROOT),
            input=b'{"action":"capabilities"}',
            capture_output=True,
            env=env,
            timeout=12,
            creationflags=FLAGS,
        )
        return json.loads(result.stdout.splitlines()[-1]) if result.returncode == 0 else {}
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return {}


def query(action, **params):
    """Issue one local control request, never a prompt. Mutations require the desktop registry."""
    import routing

    body = dict(action=action, **params)
    host = descriptor()
    if host:
        try:
            rows = list(desktop_rows(dict(body, host=host), timeout=30))
        except (OSError, ValueError):
            if action == "workspace":
                raise
            host = None  # Only reads can fall back after a desktop disconnect.
    if not host:
        if action == "workspace":
            raise ValueError("Open DSH Desktop and load the Monitor integration first.")
        if not available():
            raise ValueError("DSH SDK-Preset unavailable. Check the DSH path and version.")
        env = routing.codex_environment()
        try:
            child = subprocess.run(sdk_args(env, ROOT), input=json.dumps(body).encode(),
                                   cwd=ROOT, capture_output=True, env=env, timeout=30, creationflags=FLAGS)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("DSH session query timed out") from exc
        rows = [json.loads(line) for line in child.stdout.splitlines() if line.startswith(b"{")]
    result = None
    for row in rows:
        if row.get("type") == "error":
            raise ValueError(str(row.get("message", "DSH request failed"))[:500])
        if row.get("type") == "result":
            result = row["data"]
    if not isinstance(result, dict):
        raise ValueError("DSH did not return the requested data. Reload the DSH desktop integration.")
    return result


def catalog():
    import dsh_groups
    import routing

    host = descriptor()
    if host:
        return {k: host.get(k, []) for k in ("agents", "permissions")}
    return _catalog(routing.executable("dsh"), str(dsh_groups.home()), int(time.time() / 300))


if __name__ == "__main__":
    try:
        for row in desktop_rows(json.load(sys.stdin.buffer)):
            if row.get("type") == "closed":
                sys.exit(0 if row.get("ok") else 1)
            print(json.dumps(row), flush=True)
        sys.exit(1)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps(dict(type="error", message=str(exc))))
        sys.exit(1)
