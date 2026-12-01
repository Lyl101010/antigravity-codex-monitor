import argparse
import json
import os
from pathlib import Path
import queue
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading

from plugin import dsh_groups
from plugin.executables import executable

ROOT = Path(__file__).resolve().parent
DEFAULT_TARGET = Path.home() / '.gemini/config/plugins/antigravity-codex-monitor'
APP_URI = 'ui://antigravity-codex-monitor/app.html'
PLUGIN_NAME = 'antigravity-codex-monitor'


def run_checked(args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=12, check=False)


def python_candidates():
    candidates = [[sys.executable]]
    for name in ('python3', 'python'):
        found = shutil.which(name)
        if found:
            candidates.append([found])
    if os.name == 'nt' and shutil.which('py'):
        candidates.append([shutil.which('py'), '-3'])
    for p in (Path.home()/'.local/bin/python3', Path.home()/'.venv/bin/python', Path.home()/'.venv/Scripts/python.exe'):
        if p.is_file():
            candidates.append([str(p)])
    return candidates


def discover_python(explicit=None):
    probe = '''
import importlib.metadata
import sys

from mcp.types import CallToolResult, TextContent

try:
    from mcp.server import MCPServer
except ImportError:
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError:
        from mcp.server.fastmcp import FastMCP as MCPServer

print(sys.executable)
print(importlib.metadata.version("mcp"))
'''
    for cmd in ([[explicit]] if explicit is not None else python_candidates()):
        try:
            p = run_checked(cmd + ['-c', probe])
            lines = p.stdout.strip().splitlines()
            if p.returncode == 0 and len(lines) >= 2 and Path(lines[-2]).is_file():
                return {'path': os.path.abspath(lines[-2]), 'mcp_version': lines[-1]}
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def doctor(args):
    python = discover_python(args.python)
    codex = executable('codex')
    version = None
    if codex:
        try:
            result = run_checked([codex, '--version'])
            version = result.stdout.strip() or result.stderr.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    conflict = Path.home()/'.gemini/config/skills/codex-worker'
    return {'python':python, 'codex':codex, 'codex_version':version, 'dsh':executable('dsh'), 'installed':(args.target_dir/'plugin.json').is_file(), 'source_ui_exists':(ROOT/'plugin/ui/app.html').is_file(), 'installed_ui_exists':(args.target_dir/'ui/app.html').is_file(), 'standalone_skill_conflict':conflict.exists(), 'warning':'Standalone codex-worker skill exists; it will not be overwritten.' if conflict.exists() else None}


def check_target(target):
    target = target.expanduser().resolve()
    default_home = (Path.home()/'.codex').resolve()
    codex_home = Path(os.path.abspath(os.path.expanduser(os.environ.get('CODEX_HOME') or default_home))).resolve()
    if (
        target == target.parent or target == Path.home().resolve()
        or target == ROOT or target in ROOT.parents or ROOT in target.parents
        or any(target == home or home in target.parents for home in (default_home, codex_home))
    ):
        raise ValueError('Unsafe target directory')
    return target


def require_owned_plugin(target):
    manifest = target/'plugin.json'
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding='utf-8'))
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get('name') == PLUGIN_NAME:
            return
    raise ValueError(f'Refusing to modify a directory without an owned {PLUGIN_NAME} manifest')


def replace_locked_install(staged, target):
    # Windows hosts can hold the plugin directory as their working directory.
    # In that case its files can still be replaced atomically, one at a time.
    saved = staged.parent / 'rollback'
    changed = []
    sources = [p for p in staged.rglob('*') if p.is_file()]
    sources.sort(key=lambda p: (p.name == 'plugin.json', (target / p.relative_to(staged)).exists()))
    try:
        for src in sources:
            rel = src.relative_to(staged)
            dest = target / rel
            if dest.resolve() != dest or not dest.is_relative_to(target):
                raise ValueError(f'Unexpected linked plugin path: {rel}')
            original = None
            if dest.exists():
                if src.read_bytes() == dest.read_bytes():
                    continue
                original = saved / rel
                original.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, original)
            dest.parent.mkdir(parents=True, exist_ok=True)
            src.replace(dest)
            changed.append((dest, original))
    except BaseException:
        for dest, original in reversed(changed):
            if original is None:
                dest.unlink()
            else:
                original.replace(dest)
        raise


def install(args):
    target = check_target(args.target_dir)
    if target.exists():
        require_owned_plugin(target)
        if not args.force:
            raise FileExistsError('Target exists; use --force to replace it')
    config_file = target / 'mcp_config.json'
    config = json.loads(config_file.read_text(encoding='utf-8-sig')) if config_file.is_file() else {}
    monitor = config.setdefault('mcpServers', {}).setdefault('monitor', {})
    info = doctor(args)
    py = info['python']
    configured = monitor.get('command')
    if args.python is None and isinstance(configured, str) and Path(configured).is_absolute():
        if not py or os.path.normcase(configured) != os.path.normcase(py['path']):
            py = discover_python(configured) or py
    warning = None
    if not py:
        if args.python is not None:
            raise RuntimeError(f'Explicit Python interpreter failed the mcp check: {args.python}')
        if not args.force or target.exists():
            raise RuntimeError('No Python with mcp found. Run: python -m pip install -r requirements.txt')
        py = {'path':os.path.abspath(sys.executable), 'mcp_version':None}
        warning = 'Forced installation without a verified mcp interpreter; run python -m pip install -r requirements.txt.'
    server_script = '${PLUGIN_ROOT}/server.py'
    launch_args = monitor.get('args', [])
    if server_script not in launch_args:
        launch_args = [server_script] + [flag for flag in launch_args if flag == '--enable-http']
    monitor.update(command=py['path'], args=launch_args)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=f'.{target.name}-') as staging:
        staged = Path(staging)/'plugin'
        shutil.copytree(ROOT/'plugin', staged, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        policy = target / 'workspace-names.json'
        if policy.is_file() and not policy.is_symlink():
            shutil.copy2(policy, staged / policy.name)
        (staged/'mcp_config.json').write_text(json.dumps(config, indent=2)+'\n',encoding='utf-8')
        hooks_path = staged/'hooks.json'
        hooks = json.loads(hooks_path.read_text(encoding='utf-8'))
        command = [py['path'], './scripts/conversation.py']
        hooks['monitor-conversation']['PreToolUse'][0]['hooks'][0]['command'] = (
            subprocess.list2cmdline(command) if os.name == 'nt' else shlex.join(command))
        hooks_path.write_text(json.dumps(hooks, indent=2)+'\n', encoding='utf-8')
        if os.name != 'nt':
            (staged/'scripts/run-codex.sh').chmod(0o755)
        backup = None
        if target.exists():
            require_owned_plugin(target)
            if not args.force:
                raise FileExistsError('Target exists; use --force to replace it')
            backup = Path(staging + '.backup')
        try:
            if backup:
                try:
                    target.rename(backup)
                except OSError as exc:
                    if os.name != 'nt' or getattr(exc, 'winerror', None) not in (5, 32, 33):
                        raise
                    replace_locked_install(staged, target)
                    backup = None
            if not target.exists():
                staged.rename(target)
        except BaseException:
            if backup and backup.exists() and not target.exists():
                backup.rename(target)
            raise
        if backup:
            shutil.rmtree(backup)
    grouped = target == DEFAULT_TARGET.resolve() and dsh_groups.configure_desktop(target)
    if grouped:
        subprocess.run([py['path'], str(target / 'workspace_names.py')], check=True)
    return {'installed':str(target), 'python':py, 'warning':warning, 'standalone_skill_conflict':info['standalone_skill_conflict'], 'dsh_desktop_groups':grouped}


def verify(args):
    target = check_target(args.target_dir)
    config = json.loads((target/'mcp_config.json').read_text(encoding='utf-8'))
    entry = config['mcpServers']['monitor']
    command = args.python or entry['command']
    cmd = [command] + [x.replace('${PLUGIN_ROOT}', str(target)) for x in entry['args']]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1)
    responses = queue.Queue()
    def read():
        for line in proc.stdout:
            try:
                responses.put(json.loads(line))
            except json.JSONDecodeError:
                continue
        responses.put(None)
    threading.Thread(target=read, daemon=True).start()
    def send(message):
        proc.stdin.write(json.dumps(message)+'\n')
        proc.stdin.flush()
    def request(number, method, params):
        send({'jsonrpc':'2.0','id':number,'method':method,'params':params})
        while True:
            try:
                item = responses.get(timeout=15)
            except queue.Empty as exc:
                raise RuntimeError('MCP response timed out: '+method) from exc
            if item is None:
                raise RuntimeError('MCP server closed unexpectedly: '+method)
            if item.get('id') == number:
                if 'error' in item:
                    raise RuntimeError(str(item['error']))
                return item['result']
    try:
        request(1,'initialize',{'protocolVersion':'2025-03-26','capabilities':{},'clientInfo':{'name':'monitor-verify','version':'1.0'}})
        send({'jsonrpc':'2.0','method':'notifications/initialized'})
        tools = request(2,'tools/list',{})
        names = {x['name'] for x in tools['tools']}
        if not {'open_codex_monitor', 'get_codex_state', 'confirm_monitor_dispatch', 'set_monitor_executor', 'set_codex_dispatch_speed'} <= names:
            raise RuntimeError('Missing MCP tools')
        resource = request(3,'resources/read',{'uri':APP_URI})
        html = resource['contents'][0].get('text','')
        size = len(html.encode('utf-8'))
        if not 0 < size < 10*1024*1024 or '<html' not in html.lower():
            raise RuntimeError('Invalid UI resource')
        return {'verified':True, 'html_bytes':size, 'tools':sorted(names)}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()
        proc.stdin.close(); proc.stdout.close()


def uninstall(args):
    target = check_target(args.target_dir)
    if target.exists():
        require_owned_plugin(target)
        if target == DEFAULT_TARGET.resolve():
            dsh_groups.configure_desktop(target, enable=False)
        shutil.rmtree(target)
    return {'uninstalled':str(target)}


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--target-dir', type=Path, default=DEFAULT_TARGET)
    common.add_argument('--python')
    common.add_argument('--json', action='store_true')
    common.add_argument('--force', action='store_true')
    parser = argparse.ArgumentParser(parents=[common])
    subs = parser.add_subparsers(dest='command', required=True)
    for name in ('doctor','install','verify','uninstall'):
        sub = subs.add_parser(name)
        for action in common._actions:
            if action.dest != 'help':
                import copy
                clone = copy.copy(action)
                clone.default = argparse.SUPPRESS
                sub._add_action(clone)
    args = parser.parse_args(argv)
    try:
        result = globals()[args.command](args)
        print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({'error':str(exc)}, ensure_ascii=False) if args.json else str(exc), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
