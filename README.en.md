# Antigravity Codex Monitor

[简体中文](./README.md) · **English**

[![Version](https://img.shields.io/badge/version-2.1.4-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Antigravity](https://img.shields.io/badge/Antigravity-2.x%20MCP%20App-C96442.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Zero Patch](https://img.shields.io/badge/Zero%20CDP%20%2F%20No%20ASAR-2E7D5B.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Antigravity Codex Monitor MCP server](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor/badges/score.svg)](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor)
[![Antigravity Codex Monitor publisher badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dpublisher%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)
[![Antigravity Codex Monitor trust badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dtrust%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)

> **Stop guessing what your background CLI agent is doing.**  
> Dispatch coding, refactoring, and test tasks straight from **Google Antigravity** to your local **Codex CLI** or **DeepSeek Harness (DSH)**—and watch commands, syntax-highlighted diffs, adaptive progress bars, and token usage live in the side pane.

Task history is polled locally every 0.8s with **zero extra LLM cost**, built as a native **MCP App** with **no `.asar` patching and no CDP injection**, so Antigravity updates won't break it.

> 🤖 Want your AI agent to install it for you? See [`INSTALL_SKILL.md`](./INSTALL_SKILL.md) or jump to [One-Prompt Agent Install](#option-1-let-antigravity-install-it-for-you-recommended).

---

## See It in Action

Recorded from the v2.0.2 panel using sample tasks: first watch the amber **Codex** progress bar, then see how the blue **DSH** bar stays pinned at the top of a growing command log before filling, brightening, and revealing the final summary.

![Codex and DSH task progress, sticky auto-follow and the completion summary](assets/demo.gif?v=2.0.2)

### ☀️ Codex · Warm Light Theme
Switch the next task's executor or toggle **Codex Fast** right in the header while watching live commands and the amber progress bar.

![Light Codex panel with the amber task bar and keyboard navigation test](assets/preview-light.png?v=2.0.2)

### 🌙 DSH · Dark Theme
Switch to DeepSeek Harness and the panel shifts into its signature blue theme with live command logs.

![Dark DSH panel with the blue task bar and focus order checks](assets/preview-dark.png?v=2.0.2)

> 💡 **Want to click around before installing?** Open `plugin/ui/app.html?demo=1` (or `?demo=1&theme=dark`) locally in any browser for an interactive offline demo.

---

## Highlights in 2.x

- **Codex & DSH in One Panel**  
  Only have one executor installed? Your first task in a new conversation starts immediately with no extra prompt. Have both? Pick once per conversation and switch anytime from the header.
- **Adaptive Executor-Colored Progress Bars**  
  Amber for Codex, blue for DSH. Pace adapts to the task description, similar completed runs, and observed work. With auto-follow enabled, the bar stays pinned above long command lists and briefly brightens on completion before revealing the summary.
- **Live Commands, Highlighted Diffs & Token Breakdown**  
  Expand live shell/PowerShell output, syntax-highlighted source & Markdown reads, and red/green diffs. Check the real dispatcher and executor model, reasoning effort, and input/output/cache token totals at a glance.
- **Per-Task Codex Fast Toggle**  
  Choose Fast, standard, or CLI-configured speed for the next Codex task (complete with particle motion). Switching to DSH neatly hides the toggle while keeping your next Codex preset intact.
- **Conversation-Scoped History (v2.1)**  
  Opens on the current conversation by default—even when multiple conversations resume the same Codex session. Switch to **All History** to search across projects or inspect standalone Codex runs, even in a narrow side pane.
- **Safe Git Checkouts That Keep Uncommitted Work (v2.1)**  
  Git write tasks run in isolated worktrees, and the first checkout automatically carries over your local edits, deletions, and non-ignored new files (Git 2.42+ required before a repo's first commit). Without an open project, both executors share one temporary directory for the conversation.
  If Antigravity cannot find Git or Git cannot read the repository, the write task stops before the executor starts. Restore Git access and retry the same dispatch ID. Plain folders and read-only tasks also work without Git.
  Git submodules in the selected directory are copied from the local checkout, including uncommitted files. If Monitor reports that a submodule is not ready, initialize the named module in the original project and retry the same dispatch ID.
- **One-Click Cancel & Clean Recovery (v2.1)**  
  Each confirmation launches only the task in front of you. Need to stop a running Codex turn? Hit **Cancel** right inside the run details; external cancellations and killed launchers are reconciled automatically instead of staying stuck in "running".

---

## Quick Install (New Users)

### Prerequisites
1. **Google Antigravity 2.x** desktop app
2. **Python 3.10+** (the UI is precompiled into a single HTML file—**no Node.js required**)
3. **At least one local executor**: official **Codex CLI** (logged in) or **DeepSeek Harness** (`dsh headless` configured)

> 💡 **Codex Desktop & Login FAQ**:
> - **Windows users**: Run `python install.py doctor` first. If no usable Codex CLI is detected (for example, if you only installed the desktop app), install the standalone Codex CLI (`powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"` or `npm install -g @openai/codex`).
> - **macOS users**: Official `Codex.app` bundles an internal `codex` binary that the monitor auto-detects.
> - **Where do I sign in?** The plugin never handles login itself—it reuses your local Codex login session (shared with the desktop app). Check with `codex login status`, or sign in via `codex login`.
> - **Custom installs**: The monitor checks standard install paths, npm global prefixes, Windows registry/PATH, macOS app locations, and Linux XDG entries. For unregistered portable binaries, see Advanced Configuration below.

### DeepSeek Harness (DSH) Credentials & Setup

- **Case A: `dsh headless` already works via system environment variables or global CLI config** (not only in a `.gitignore`'d project `.env` file)  
  No extra setup needed—install the plugin and start dispatching.

- **Case B: Your API key is only saved inside DSH Desktop**  
  Stored desktop credentials are opt-in. After installing the plugin, open `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`. If `env` already exists under `monitor`, add `"ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"` inside it; otherwise create `env` under `monitor` as shown below, then reload Monitor MCP (or restart Antigravity):

  ```json
  "monitor": {
    "...": "...",
    "env": {
      "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"
    }
  }
  ```

  > **Prefer not to edit JSON by hand?** Paste this prompt into Antigravity:  
  > `Please add "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1" to mcpServers.monitor.env in ~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json (keeping all existing fields) and let me know when done.`

  DSH reads the key through its own credential service—you never enter API keys into this plugin, and future upgrades preserve this setting automatically.

- **Case C: DSH is not detected after install (portable / custom path)**  
  Run `python3 install.py doctor` to inspect detected paths. For an unregistered portable binary, add `"ANTIGRAVITY_MONITOR_DSH_PATH": "/absolute/path/to/dsh"` under the same `env` block and reload Monitor MCP.

### Option 1: Let Antigravity Install It for You (Recommended)

Paste this prompt into Antigravity:

> Clone `https://github.com/Lyl101010/antigravity-codex-monitor.git`, read `INSTALL_SKILL.md`, and run `python3 -m pip install -r requirements.txt`, `python3 install.py doctor --json`, `python3 install.py install --json`, and `python3 install.py verify --json` to deploy and verify the plugin.

### Option 2: Manual CLI Install

If pip reports `externally-managed-environment`, run `python3 -m venv ~/.local/share/antigravity-monitor/venv` and `. ~/.local/share/antigravity-monitor/venv/bin/activate` first. Continue the installation in the same terminal and keep this environment for Monitor.

Clone the repo or download and unzip the latest release from [Releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest), then run:

```bash
git clone https://github.com/Lyl101010/antigravity-codex-monitor.git
cd antigravity-codex-monitor

python3 -m pip install -r requirements.txt
python3 install.py doctor
python3 install.py install
python3 install.py verify
```

*(On Windows, use `python` if `python3` is unavailable. To verify only the MCP panel without checking executors, run `python3 install.py verify --panel-only`.)*

### Restart Monitor MCP in Antigravity

After installing or updating the plugin, or after changing its MCP configuration, restart the service to load the changes.

1. In the Antigravity app sidebar, open **Customizations**, then select **Installed**.
2. Scroll to **MCP Servers** and find `antigravity-codex-monitor_monitor`.
3. Open the **⋮** menu on that row and select **Restart**. Once the service reconnects, reopen the Monitor panel.

If the service is missing from the list, quit Antigravity completely and reopen it. [Antigravity MCP guide](https://antigravity.google/docs/mcp?app=antigravity)

---

## Updating Monitor

Starting in v2.1.1, opening the panel checks this project's latest stable GitHub release. An open panel checks again every six hours. Checks close together share a result. To check manually, select **检查更新 (Check for updates)** in the wide toolbar or **⋯ → 检查版本更新** in the narrow panel. Select **更新到 v… (Update)** to download and install the exact version shown. If a task is active, the panel waits. Close the panel or select **取消等待 (Cancel waiting)** to cancel the wait. After installation, [restart Monitor MCP](#restart-monitor-mcp-in-antigravity) to load the update. Your local task history remains available offline.

### First upgrade from v1.x or v2.0.0–v2.1.0

**Upgrading from 1.x crosses a major version.** Version 2 adds DeepSeek Harness (DSH) as an optional executor. Codex-only setups continue to work, and users with both executors can choose one per conversation. The installer announces this change before replacing version 1. The upgraded panel also shows a notice you can dismiss.

Use the existing installation method once to reach v2.1.1 or later. Future updates appear in the panel.

**In-place upgrades are safe:** your dispatch history, per-conversation executor choices, working Python interpreter, MCP environment variables, and workspace naming preferences are all preserved. Wait for active tasks to finish before reloading the panel.

Download and unzip the latest release (or run `git pull` inside your existing clone), then run:

```bash
python3 -m pip install -r requirements.txt
python3 install.py install --force
python3 install.py verify
```

Once verification succeeds, [restart Monitor MCP](#restart-monitor-mcp-in-antigravity) to load the update.

---

## Advanced Configuration & Troubleshooting

<details>
<summary><strong>🛠️ Environment variables, portable CLI paths & manual cancel/archive commands</strong></summary>

Add any of these under `mcpServers.monitor.env` in `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`, then reload Monitor MCP:

| Variable | Purpose | Default |
| :--- | :--- | :--- |
| `ANTIGRAVITY_MONITOR_CODEX_PATH` | Absolute path to a portable Codex CLI binary | Auto-detected |
| `ANTIGRAVITY_MONITOR_DSH_PATH` | Absolute path to a portable DSH CLI binary | Auto-detected |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL` | Pin a Codex model for monitor dispatches only | Uses local Codex CLI config |
| `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1` | Opt in to credentials saved in DSH Desktop | Disabled |
| `ANTIGRAVITY_MONITOR_WRITE_SANDBOX=full-access` | Allow full filesystem access for write tasks in controlled environments | `workspace-write` (read tasks stay `read-only`) |

**Manual CLI cancellation & archiving** (run inside the installed plugin directory):
- Stop a running Codex dispatch: `python3 dispatch_log.py --cancel DISPATCH_ID` (or use the in-panel Cancel control)
- Archive an older unverified standalone record after confirming the process exited: `python3 dispatch_log.py --mark-ended DISPATCH_ID`

</details>

### Uninstall
```bash
python3 install.py uninstall
```
Removes only the plugin directory—never touches `~/.codex/` or your project files.

---

## How It Works & Local Data

```mermaid
flowchart LR
  User["You"] --> AG["Antigravity (Plan / Review / Verify)"]
  AG -- "Dispatch with conversation ID" --> Server["Monitor MCP Server"]
  Server -- "Codex" --> Codex["codex exec"]
  Server -- "DSH" --> DSH["DeepSeek Harness headless"]
  Codex -- "Local session logs" --> Server
  DSH -- "Tool & event stream" --> Server
  Server -- "0.8s sync" --> UI["Antigravity Side Pane"]
```

Monitor stores its own dispatch history, executor choices, command output, and usage counters locally (the optional HTTP preview binds strictly to `127.0.0.1`). Each executor communicates with its configured model service according to its own settings.

---

## Contributing & UI Development

```bash
cd ui-src
npm install
npm run build   # Rebuilds plugin/ui/app.html
cd ..
python3 -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
