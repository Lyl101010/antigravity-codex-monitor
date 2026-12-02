import argparse
import json
import os
from pathlib import Path
import queue
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading

from plugin import dsh_groups, updates
from plugin.codex_paths import codex_home, dsh_home, monitor_env

ROOT = Path(__file__).resolve().parent
DEFAULT_TARGET = Path.home() / '.gemini/config/plugins/antigravity-codex-monitor'
APP_URI = 'ui://antigravity-codex-monitor/app.html'
PLUGIN_NAME = 'antigravity-codex-monitor'


def run_checked(args):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8',
                          errors='replace', env={**os.environ, 'PYTHONIOENCODING': 'utf-8'}, timeout=12, check=False)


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


def executor_report(target, entry, script, python):
    result = subprocess.run([python, str(script)], env=monitor_env(entry, target), capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=25, check=True)
    return json.loads(result.stdout)


def doctor(args):
    config = args.target_dir / 'mcp_config.json'
    entry = (json.loads(config.read_text(encoding='utf-8-sig')).get('mcpServers', {}).get('monitor', {})
             if config.is_file() else {})
    python = discover_python(args.python or entry.get('command'))
    if not python and not args.python and entry.get('command'):
        python = discover_python()
    report = executor_report(args.target_dir, entry, ROOT / 'plugin/executables.py', sys.executable)
    conflict = Path.home()/'.gemini/config/skills/codex-worker'
    previous = updates.installed_version(args.target_dir)
    package = updates.installed_version(ROOT / 'plugin')
    return {'installed_version': previous, 'package_version': package,
            'major_upgrade': updates.major_notice(previous, package), 'python':python, 'codex':report['codex']['path'], 'codex_version':report['codex'].get('version'), 'dsh':report['dsh']['path'], 'executors':report, 'installed':(args.target_dir/'plugin.json').is_file(), 'source_ui_exists':(ROOT/'plugin/ui/app.html').is_file(), 'installed_ui_exists':(args.target_dir/'ui/app.html').is_file(), 'standalone_skill_conflict':conflict.exists(), 'warning':'Standalone codex-worker skill exists; it will not be overwritten.' if conflict.exists() else None}


def check_target(target):
    target = target.expanduser().resolve()
    data_homes = (codex_home(), dsh_home(), (Path.home()/'.codex').resolve(), (Path.home()/'.dsh').resolve())
    if (
        target == target.parent or target == Path.home().resolve()
        or target == ROOT or target in ROOT.parents or ROOT in target.parents
        or any(target == home or home in target.parents for home in data_homes)
    ):
        raise ValueError('Unsafe target directory')
    return target


RETAINED_MANIFEST = '.monitor-retained.json'


def retained_install(target):
    return not (target / 'plugin.json').exists() and (target / RETAINED_MANIFEST).is_file()


def require_owned_plugin(target):
    manifest = target / (RETAINED_MANIFEST if retained_install(target) else 'plugin.json')
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding='utf-8-sig'))
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get('name') == PLUGIN_NAME:
            return
    raise ValueError(f'Refusing to modify a directory without an owned {PLUGIN_NAME} manifest')


def configured_homes(target, config):
    entry = config.get('mcpServers', {}).get('monitor', {})
    service_env = monitor_env(entry, target)
    homes = {(Path.home() / name).resolve() for name in ('.codex', '.dsh')}
    for env in (service_env, os.environ):
        for data_home in (codex_home, dsh_home):
            path = data_home(env, cwd=target, resolve=False)
            homes.update((path, path.resolve()))
    if any(target.is_relative_to(home) for home in homes):
        raise ValueError('插件目录与执行器数据目录重叠，请将插件安装在独立目录。')
    return codex_home(service_env, cwd=target), {home for home in homes if home.is_relative_to(target)}


def read_install_config(target):
    path = target / 'mcp_config.json'
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}


def replace_locked_install(staged, target, finish=None, protected=()):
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
            if any(dest.is_relative_to(home) or home.is_relative_to(dest) for home in protected):
                raise ValueError(f'插件文件与需要保留的目录重叠：{dest}。请先迁移该目录。')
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
        if finish:
            finish()
    except BaseException:
        for dest, original in reversed(changed):
            if original is None:
                dest.unlink()
            else:
                original.replace(dest)
        raise


def install(args):
    target = check_target(args.target_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    with updates.install_lock(target):
        if target.exists() and (args.force or retained_install(target)):
            require_owned_plugin(target)
            config = read_install_config(target)
            active, protected = configured_homes(target, config)
            with updates.idle_dispatches(active):
                return install_locked(args, target, config, protected=protected)
        return install_locked(args, target)


def install_locked(args, target, config=None, *, protected=()):
    previous = updates.installed_version(target)
    version = updates.installed_version(ROOT / 'plugin')
    expected = getattr(args, 'update_from', None)
    if expected and (previous != expected or not updates.version_number(previous)
                     or updates.version_number(version) <= updates.version_number(previous)):
        raise ValueError('本机版本已变化，请重新检查更新')
    notice = updates.major_notice(previous, version)
    if target.exists():
        require_owned_plugin(target)
        if not args.force and not retained_install(target):
            raise FileExistsError('Target exists; use --force to replace it')
    if notice:
        print(f"大版本更新 v{previous} → v{version}。{notice['message']}", file=sys.stderr, flush=True)
    config_file = target / 'mcp_config.json'
    if config is None:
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
    # A virtualenv's python can resolve to the system binary. Preserve the
    # environment at its launch path as well as a runtime reached via a symlink.
    protected = set(protected)
    for command in (configured, py['path']):
        if isinstance(command, str) and Path(command).is_absolute():
            executable = Path(command)
            for path in (executable, executable.parent.resolve() / executable.name, executable.resolve()):
                if path.is_relative_to(target) and path != target:
                    protected.add(target / path.relative_to(target).parts[0])
    monitor.update(command=py['path'], args=launch_args)
    service_env = monitor_env(monitor, target)
    desktop_home = dsh_home(service_env, cwd=target, resolve=False)
    change = dsh_groups.desktop_change(target, data_home=desktop_home) if target == DEFAULT_TARGET.resolve() else None
    def finish():
        if expected:
            verify(argparse.Namespace(target_dir=target, python=py['path'], panel_only=True))
        dsh_groups.publish_desktop(change)

    with tempfile.TemporaryDirectory(dir=target.parent, prefix=f'.{target.name}-') as staging:
        staged = Path(staging)/'plugin'
        shutil.copytree(ROOT/'plugin', staged, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        migration = notice or updates.read_notice(target)
        if migration:
            (staged / updates.NOTICE_FILE).write_text(json.dumps(migration, ensure_ascii=False), encoding='utf-8')
        policy = target / 'workspace-names.json'
        if policy.is_file() and not policy.is_symlink():
            shutil.copy2(policy, staged / policy.name)
        (staged/'mcp_config.json').write_text(json.dumps(config, indent=2)+'\n',encoding='utf-8')
        hooks_path = staged/'hooks.json'
        hooks = json.loads(hooks_path.read_text(encoding='utf-8'))
        commands = [(hooks['monitor-conversation']['PreToolUse'][0]['hooks'][0], 'scripts/conversation.py'),
                    (hooks['monitor-followup']['PostToolUse'][0]['hooks'][0], 'followup_hook.py'),
                    (hooks['monitor-followup']['PreInvocation'][0], 'followup_hook.py')]
        for handler, script in commands:
            command = [py['path'], str(target / script)]
            handler['command'] = subprocess.list2cmdline(command) if os.name == 'nt' else shlex.join(command)
        hooks_path.write_text(json.dumps(hooks, indent=2)+'\n', encoding='utf-8')
        if os.name != 'nt':
            (staged/'scripts/run-codex.sh').chmod(0o755)
        backup = None
        if target.exists():
            require_owned_plugin(target)
            if protected or retained_install(target):
                replace_locked_install(staged, target, finish, protected)
                (target / RETAINED_MANIFEST).unlink(missing_ok=True)
            else:
                backup = Path(staging + '.backup')
        published = False
        try:
            if backup:
                try:
                    target.rename(backup)
                except OSError as exc:
                    if os.name != 'nt' or getattr(exc, 'winerror', None) not in (5, 32, 33):
                        raise
                    replace_locked_install(staged, target, finish)
                    backup = None
            if not target.exists():
                staged.rename(target)
                published = True
                finish()
        except BaseException:
            if published:
                target.rename(staged)
            if backup and backup.exists() and not target.exists():
                backup.rename(target)
            raise
        if backup:
            shutil.rmtree(backup)
    grouped = bool(change)
    if grouped:
        try:
            subprocess.run([py['path'], str(target / 'workspace_names.py')], check=True, env=service_env, cwd=target)
        except (OSError, subprocess.SubprocessError) as exc:
            warning = f"插件已安装，已有工作区名称同步失败：{exc}"
    return {'installed':str(target), 'version':version, 'major_upgrade':notice, 'python':py, 'warning':warning, 'standalone_skill_conflict':info['standalone_skill_conflict'], 'dsh_desktop_groups':grouped}


def verify(args):
    target = check_target(args.target_dir)
    config = json.loads((target/'mcp_config.json').read_text(encoding='utf-8-sig'))
    entry = config['mcpServers']['monitor']
    command = args.python or entry['command']
    cmd = [command] + [x.replace('${PLUGIN_ROOT}', str(target)) for x in entry['args']]
    env = {**monitor_env(entry, target), 'ANTIGRAVITY_MONITOR_VERIFY_READ_ONLY': '1'}
    proc = subprocess.Popen(cmd, env=env, cwd=target, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', bufsize=1)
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
        listed = {tool['name']: tool for tool in tools['tools']}
        names = set(listed)
        panel_tools = {'set_codex_model_policy', 'set_default_codex_model', 'list_codex_models',
                       'cancel_pending_dispatch', 'get_monitor_text'}
        required = {'open_codex_monitor', 'get_codex_state', 'get_dispatch_status', 'get_monitor_events', 'cancel_monitor_dispatch', 'delete_monitor_chat',
                    'confirm_monitor_dispatch', 'set_monitor_executor', 'set_codex_dispatch_speed',
                    'check_monitor_update', 'install_monitor_update', 'dismiss_monitor_upgrade'} | panel_tools
        invalid = [name for name in names if len("mcp_antigravity-codex-monitor_monitor_" + name) > 64]
        if invalid:
            raise RuntimeError("MCP tool name exceeds the Antigravity host limit: " + ", ".join(sorted(invalid)))
        if not required <= names:
            raise RuntimeError('Missing MCP tools: ' + ', '.join(sorted(required - names)))
        for name in sorted(panel_tools):
            meta = listed[name].get('_meta') or {}
            ui = meta.get('ui') if isinstance(meta, dict) else None
            if not isinstance(ui, dict) or ui.get('visibility') != ['app']:
                raise RuntimeError('Expected app-only visibility for ' + name)
        resource = request(3,'resources/read',{'uri':APP_URI})
        html = resource['contents'][0].get('text','')
        size = len(html.encode('utf-8'))
        if not 0 < size < 10*1024*1024 or '<html' not in html.lower():
            raise RuntimeError('Invalid UI resource')
        state = request(4, 'tools/call', {'name': 'get_codex_state', 'arguments': {'all_history': True, 'limit': 1}})
        if state.get('isError') or not isinstance((state.get('structuredContent') or {}).get('sessions'), list):
            raise RuntimeError('无法读取已安装面板的任务状态，请检查配置和本地历史记录。')
        panel_only = getattr(args, 'panel_only', False)
        facts = {'verified': True, 'panel_verified': True, 'state_verified': True, 'html_bytes': size, 'tools': sorted(names)}
        if not panel_only:
            executors = executor_report(target, entry, target / 'executables.py', command)
            if not any(item['available'] for item in executors.values()):
                reasons = ', '.join(f"{name}: {info['reason']}" for name, info in executors.items())
                raise RuntimeError(f'MCP 面板正常，两个执行器均未通过启动检测。{reasons}')
            facts['executors'] = executors
        return facts
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()
        proc.stdin.close(); proc.stdout.close()


def uninstall(args):
    target = check_target(args.target_dir)
    if not target.exists():
        return {'uninstalled':str(target), 'warning':None}
    with updates.install_lock(target):
        return uninstall_locked(target)


def uninstall_locked(target):
    warning = None
    if target.exists():
        require_owned_plugin(target)
        if retained_install(target):
            return {'uninstalled': str(target), 'warning': None}
        config = read_install_config(target)
        active, protected = configured_homes(target, config)
        with updates.idle_dispatches(active):
            if target == DEFAULT_TARGET.resolve():
                entry = config.get('mcpServers', {}).get('monitor', {})
                desktop_home = dsh_home(monitor_env(entry, target), cwd=target, resolve=False)
                try:
                    dsh_groups.configure_desktop(target, enable=False, data_home=desktop_home)
                except ValueError as exc:
                    warning = f"已保留原 DSH 配置，请手动移除 antigravity-monitor workspace groups 分组段。{exc}"
            if protected:
                # Retain the top-level directories containing history, including links.
                keep = {target / home.relative_to(target).parts[0] for home in protected}
                keep.update(target / name for name in ('plugin.json', 'mcp_config.json', RETAINED_MANIFEST))
                for path in target.iterdir():
                    if path not in keep:
                        if path.is_dir() and not path.is_symlink():
                            shutil.rmtree(path)
                        else:
                            path.unlink()
                manifest = target / 'plugin.json'
                if manifest.exists():
                    manifest.replace(target / RETAINED_MANIFEST)
                return {'uninstalled': str(target), 'preserved_data': sorted(map(str, protected)), 'warning': warning}
            shutil.rmtree(target)
    return {'uninstalled':str(target), 'warning':warning}


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--target-dir', type=Path, default=DEFAULT_TARGET)
    common.add_argument('--python')
    common.add_argument('--json', action='store_true')
    common.add_argument('--panel-only', action='store_true', help='Verify just the MCP tools and panel (no executors required)')
    common.add_argument('--force', action='store_true')
    common.add_argument('--update-from', help='Apply a panel update only to this installed version and verify before committing')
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
        if args.json:
            print(json.dumps(result))  # A machine-readable receipt must survive any redirected code page.
        else:
            try:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            except UnicodeEncodeError:
                print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, sqlite3.Error, subprocess.SubprocessError) as exc:
        failure = {'error': str(exc)}
        if isinstance(exc, updates.TasksRunning):
            failure['waiting_for_tasks'] = True
        print(json.dumps(failure) if args.json else str(exc), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
