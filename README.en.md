# Antigravity Codex Monitor

[简体中文](./README.md) · **English**

[![Version](https://img.shields.io/badge/version-2.1.0-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Antigravity](https://img.shields.io/badge/Antigravity-2.x%20MCP%20App-C96442.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Antigravity Codex Monitor MCP server](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor/badges/score.svg)](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor)
[![Antigravity Codex Monitor publisher badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dpublisher%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)
[![Antigravity Codex Monitor trust badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dtrust%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)

Dispatch tasks from Antigravity to a local Codex CLI or DeepSeek Harness (DSH). The side pane shows commands as they run, highlighted file reads and diffs, and the final reply. Each conversation remembers the executor for future tasks.

## What's new in 2.0

- Codex uses an amber activity bar and DSH uses a blue one. The pace adapts to the task, the duration of similar runs and the work observed so far. With auto-follow on, the bar stays in view as commands scroll past. On completion it fills and briefly brightens before the summary appears.
- A new conversation starts its first task with the sole detected executor. If both Codex and DSH are available, choose once in the panel. Later tasks use the saved choice, which you can change in the header. Task IDs let a retry recover the original receipt. Git write tasks use isolated worktrees. When no project is selected, both executors share a directory for that conversation. Each confirmation starts one task. The first Git write checkout includes local edits, deletions and non-ignored new files in the selected directory. Later tasks reuse that checkout.

Use the confirmation control in a running Codex turn or run `python dispatch_log.py --cancel DISPATCH_ID` from the installed plugin directory to stop that dispatch. Cancelling or killing the launcher also stops its managed CLI. Old standalone records with no process identity show an unverified status after inactivity. Once you have confirmed the old process has exited, use `python dispatch_log.py --mark-ended DISPATCH_ID` to archive its record.

The panel opens on the current conversation. Select all history to search older projects and standalone Codex runs. Long traces keep their latest events and let you load earlier pages. Verification uses the installed MCP environment and checks the version command of each executor. Use `python install.py verify --panel-only` for a monitor-only installation.
- Read PowerShell commands, Markdown and source files with syntax highlighting. Additions and deletions are marked in both themes. DSH retains its blue theme.
- See the recorded dispatcher and executor model and reasoning effort for each turn. Expand token totals, input, output and cache hits where available. The panel labels request, turn and session totals.
- Select Fast, standard or the configured speed for the next Codex task. The Fast switch has a particle animation and a white thumb and border in dark mode. Selecting DSH hides the control and preserves the next Codex preset.

The [installation guide](./INSTALL_SKILL.md) also covers agent-assisted installation.

## Previews

This recording uses sample tasks in the v2.0.2 panel. Watch the amber Codex bar first. Then follow the blue DSH bar as it stays pinned above a growing command list, fills on completion and briefly brightens before the summary appears.

![Codex and DSH task progress, sticky auto-follow and the completion summary](assets/demo.gif?v=2.0.2)

**Codex · Light theme.** The login form has visible focus styles and the keyboard navigation test is running.

![Light Codex panel with the amber task bar and keyboard navigation test](assets/preview-light.png?v=2.0.2)

**DSH · Dark theme.** The command log beneath the blue bar shows the focus order checks.

![Dark DSH panel with the blue task bar and focus order checks](assets/preview-dark.png?v=2.0.2)

*(Open `plugin/ui/app.html?demo=1` or `?demo=1&theme=dark` locally in any browser for an interactive offline demo.)*

---

## Quick Install

### Prerequisites
- **Google Antigravity 2.x**
- At least one configured executor: the official Codex CLI with an active login, or DeepSeek Harness with `dsh headless` and a configured model.
- **Python 3.10+**. Run `python3 -m pip install -r requirements.txt` in the project directory to install the MCP SDK and the dependencies your Python version needs to read Codex configuration and compressed DSH history.

The monitor finds custom installs through Codex's standalone installation and npm's user-level global prefix. It also reads Windows installer records and the current registered PATH, queries macOS for installed app locations, and reads XDG desktop entries on Linux. Run `python3 install.py doctor` to see the detected CLI paths. For an unregistered portable copy, set `ANTIGRAVITY_MONITOR_CODEX_PATH` or `ANTIGRAVITY_MONITOR_DSH_PATH` to the absolute CLI file path in the monitor's MCP environment.

Codex uses its local CLI model selection. Set `ANTIGRAVITY_MONITOR_CODEX_MODEL` in the monitor server environment to pin a model for monitor dispatches only. DSH uses its own configured model. To use credentials saved in DSH Desktop, opt in with `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1`. Fresh installations use workspace-write for write tasks and a read-only sandbox for read tasks.

To upgrade, run `python install.py install --force` from the new version, then `python install.py verify`. Once your active tasks finish, reload the Monitor MCP service or restart Antigravity. The installer retains a working configured Python interpreter, MCP settings and workspace naming preferences. Dispatch history and per-conversation executor choices live outside the plugin directory.

Writing to a Git repository before its first commit requires Git 2.42 or later. The plugin copies tracked files and non-ignored project inputs into an isolated worktree.

### Option 1: One-Prompt Agent Install (Recommended)

Paste this prompt into Antigravity:

> Clone `https://github.com/Lyl101010/antigravity-codex-monitor.git`, read `INSTALL_SKILL.md`, and run `python install.py doctor --json`, `python install.py install --json`, and `python install.py verify --json` to deploy and verify the plugin.

### Option 2: Manual CLI Install

```bash
git clone https://github.com/Lyl101010/antigravity-codex-monitor.git
cd antigravity-codex-monitor

python3 -m pip install -r requirements.txt
python3 install.py doctor
python3 install.py install
python3 install.py verify
```

### Uninstall

```bash
python3 install.py uninstall
```

---

## Local data and permissions

Dispatch history, route preferences, command output and usage counters stay on the user's machine. The MCP pane reads those records locally. The optional HTTP preview binds to 127.0.0.1. Each executor contacts the model provider configured in its own CLI.

Write tasks default to a workspace sandbox. To allow full filesystem access for write tasks in a controlled environment, set `ANTIGRAVITY_MONITOR_WRITE_SANDBOX=full-access` in the monitor server environment. Read-only dispatches keep the read-only sandbox.


## License

[MIT](./LICENSE)
