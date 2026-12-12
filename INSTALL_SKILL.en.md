# Install Antigravity Codex Monitor

[简体中文](./INSTALL_SKILL.md)

Download the plugin ZIP for the release and extract it. The panel is prebuilt. The separate `monitor-update.json` asset supplies the version, ZIP URL and release notes to the panel when GitHub limits update queries. Manual installation uses the ZIP alone.

## Check the environment

Run the following commands in the extracted directory with Python 3.10 or later. On Windows, use `python` or `py -3` in place of `python3`. If your system Python is externally managed, create a virtual environment, use its Python for every command and keep it after installation.

```sh
python3 -m pip install -r requirements.txt
python3 install.py doctor --lang en --json
```

Check that the report lists a Python interpreter with MCP and at least one working executor, Codex CLI or DeepSeek Harness. For a portable CLI, set `ANTIGRAVITY_MONITOR_CODEX_PATH` or `ANTIGRAVITY_MONITOR_DSH_PATH` to its absolute executable path in the Monitor MCP environment. For Codex, check the local sign-in with `codex login status`. Monitor dispatches use the bundled `monitor-dispatch` skill. A standalone `codex-worker` is preserved and the installer omits the legacy alias in that case. Point any custom Monitor delegation rules at `monitor-dispatch`.

## Install or upgrade

```sh
python3 install.py install --lang en --json
python3 install.py verify --lang en --json
```

In the standard Antigravity App plugin directory the installer enables Monitor’s followup sidecar. The App starts it automatically. The MCP connection name stays `monitor` across upgrades. After the upgrade returns, the first dispatch can be submitted in the existing chat. The first dispatch waits for the sidecar to become ready. An explicit timer selection or disabled sidecar is preserved.

For an existing installation, wait for active tasks to finish, then use `install --force --lang en` from the new ZIP. To select a Python interpreter explicitly, add `--python "/absolute/path/to/python"`. The default destination is `~/.gemini/config/plugins/antigravity-codex-monitor`. Verification opens an MCP connection to the installed plugin. Look for `"verified": true`, a nonempty HTML resource, and the Monitor tools (`open_codex_monitor`, `continue_monitor_dispatch`, `steer_monitor_dispatch`, `reply_to_monitor_question`, `get_dispatch_status`, `cancel_monitor_dispatch`, `list_codex_models`, `list_dsh_models`, `set_monitor_executor`, plus panel state, model settings, history, and update tools). The `--panel-only` option verifies the panel when no executor is available.

## Open the English panel

Open Codex Monitor in the side pane. On first use the panel shows Simplified Chinese. Choose **⋯ → Language / 语言 → English**. A wide panel has the same control beside the theme button. The first-dispatch dialog also has a language button. The choice is shared across chats on this installation and survives upgrades. Installer `--lang en` applies to the current command.

## Uninstall

```sh
python3 install.py uninstall --lang en --json
```

The uninstaller removes the plugin and its managed DSH desktop group. Executor data configured inside the plugin directory is preserved.
