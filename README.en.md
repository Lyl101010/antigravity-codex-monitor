# Antigravity Codex Monitor

[简体中文](./README.md) · **English**

The panel opens in Simplified Chinese the first time. Choose **⋯ → Language / 语言 → English** in the side pane, or **Language / 语言** beside the theme button in a wide window. Your choice is shared by all local chats and survives upgrades.

[![Version](https://img.shields.io/badge/version-2.5.0-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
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

> 🤖 Want your AI agent to install it for you? See [`INSTALL_SKILL.en.md`](./INSTALL_SKILL.en.md) or jump to [One-Prompt Agent Install](#option-1-let-antigravity-install-it-for-you-recommended).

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
  Only have one executor installed? Your first task in a new conversation starts immediately with no extra prompt. Have both? Pick once per conversation and switch anytime from the header. Both executors run write tasks with full access by default, including files outside the workspace. Read-only dispatches use read-only permissions.
- **Adaptive Executor-Colored Progress Bars**  
  Amber for Codex, blue for DSH. Pace adapts to the task description, similar completed runs, and observed work. With auto-follow enabled, the bar stays pinned above long command lists and briefly brightens on completion before revealing the summary.
- **Live Commands, Highlighted Diffs & Token Breakdown**  
  Expand live shell/PowerShell output, syntax-highlighted source & Markdown reads, and red/green diffs. Check the real dispatcher and executor model, reasoning effort, and input/output/cache token totals at a glance. When long logs shorten a prompt or reply in the panel, use the inline button to read the full text. A terminal receipt previews 4,000 characters and links to the full reply when it is longer. Manual status lookups support paging.
- **Two-Mode Codex Model Control (v2.2)**  
  Defaults to **Follow configuration** (`ANTIGRAVITY_MONITOR_CODEX_MODEL` or local CLI default, blocking accidental model overrides). Switch to **Customize** in the toolbar's Codex model settings to pick a default for the current conversation from your live Codex CLI catalog, or pass an explicit `codex_model` for a single dispatch (`param > panel default > env > CLI default`). DSH preserves the selection, returning to **Follow configuration** suspends it, and Antigravity chooses the task effort by default. The Codex model dialog lets you choose a reasoning effort for all Codex dispatches and resumes in this conversation until you change it. Available levels come from the selected model and can include `max` and `ultra`. Both new and resumed dispatches accept `effort`. Choose Confirm to apply the policy, model and reasoning effort together. Closing the dialog discards your edits. On first open or after clearing history, use the model buttons at the top of the panel. In an unbound panel, choose Customize and confirm to set defaults for new chats, starting with their first dispatch. In a bound panel, changes apply to the current chat.

  You can also open DSH settings before the first dispatch. Later, use the blue **DSH model** control in the toolbar to choose a model and reasoning effort from your local DeepSeek Harness. Confirm your selection to apply it to new and resumed DSH tasks in this conversation. Codex keeps its own settings.
- **Answer Codex and DSH questions in the task card**
  Draft a reply while a task runs. When the executor asks a question, select its notification to jump to the right card, then pick an option or enter your own text. The card keeps the submitted answers under each question and shows delivery status. You can reopen the panel to read them. After a task finishes, use the reply button to continue in the same executor session and working directory.
- **Built-in proactive delegation rules**
  Enabling the plugin automatically loads collaboration rules in new conversations: Antigravity focuses on architecture planning, independent verification, and user-facing summaries, and **proactively dispatches** feature coding, refactoring, scripting, test authoring, batch work, visualizations, and read-only reviews to the active executor (Codex or DSH) without needing repeated reminders. Antigravity still handles 1–3 line micro-edits and quick lookups directly, and strictly honors explicit requests to edit directly, plan only, or pause. Copy `examples/codex-delegation-rule.md` into `~/.gemini/config/rules/` to customize the split further.
- **Automatic dispatch follow-up**
  The top of the panel shows **Event notification** or **Timer follow-up** for the selected dispatch. Each round also shows its own method. By default, Monitor prefers event notifications. When installing or upgrading in the standard Antigravity App plugin directory, the installer enables Monitor’s own followup sidecar. The App starts it automatically. New installs and upgrades use the same `monitor` connection name. An App chat left open during a v2.4.6 upgrade can submit its next dispatch immediately. The plugin registers event delivery even while the original MCP process handles that call. The first dispatch waits up to 30 seconds for the sidecar. Results, failures, stops and questions arrive in the original chat once it is idle. Delivery continues after switching chats or closing the panel, and child dispatches inherit follow-up. Waiting uses no model checks and has no 20-check cap. Processing a notification uses normal host model usage. [Sidecar configuration](https://antigravity.google/docs/sidecars/#user-configuration-configjson)

  If the sidecar or App conversation state is unavailable at dispatch time, Monitor selects timer follow-up. This requires Antigravity’s scheduler and the plugin’s follow-up hook. Each dispatch has at most 20 timer checks, and each wake uses normal host model usage. Upgrades preserve a user-selected timer mode or a sidecar explicitly turned off. Use `--followup-mode timer` to always use timers or `--followup-mode auto` to restore automatic selection.

- **Per-Task Codex Fast Toggle**  
  In the first-dispatch dialog, leave Fast off for standard speed or turn it on for that Codex task. For subsequent tasks, the toolbar offers Fast, standard, or the project's CLI-configured speed. A manual speed change applies to future Codex tasks and resumes in this conversation. Choose Follow configuration to return to the project setting.
- **Parallel Codex edits from one Antigravity chat**
  Ask Codex to handle frontend and backend changes as two concurrent tasks in the same Git project. When the chat's worktree is occupied, a new write dispatch gets its own worktree from the source project. Use **Reply and continue** on a task to return to its files. Review the changes in each worktree before merging.
- **Concurrent Codex edits in ordinary folders**
  Select the same folder in one or more chats and give each Codex task its own files. For example, assign `frontend/` to one and `backend/` to another. Dispatch the second while the first is running. Both write directly to the folder and see each other's saved edits. Assign any given file to one writer at a time.
- **Read-Only → Write Resumes & Safe Git Checkouts**  
  Start with a read-only inspection in a Git repo and continue seamlessly in an isolated writable worktree. The initial checkout carries over your **uncommitted edits/deletions/new files** as well as **initialized Git submodules** (Git 2.42+ required before a repo's first commit). If Git is missing or a submodule isn't ready, write tasks pause safely before launching so you can retry with the same dispatch ID once fixed; plain folders and read-only runs don't require Git, and no-project conversations share one scratch directory across both executors.
- **Conversation-Scoped History, One-Click Cancel & Cleanup**  
  Opens on the current conversation by default; switch to **All History** to search across projects or inspect standalone Codex runs (even in narrow panes). Confirmations launch only the active task (with a cancel option for pending dispatches), you can stop a running Codex or DSH dispatch from its row’s **`⋮` → 立即终止本单** menu, and finished conversations can be permanently deleted from their **`⋮`** menu with a clear scope preview.
- **Opt-In In-Panel Updates**  
  Checks GitHub Releases on open (and every 6 hours while open). Nothing downloads until you click **Update to v…**; active tasks finish safely first, and local history stays readable offline.

---

## Quick Install (New Users)

### Prerequisites
1. **Google Antigravity 2.x** desktop app
2. **Python 3.10+** (the UI is precompiled into a single HTML file—**no Node.js required**)
3. **At least one local executor**: official **Codex CLI** (logged in) or **DeepSeek Harness** (`dsh headless` configured)

> 💡 **Codex Desktop & Login FAQ**:
> - **Windows users**: Run `python install.py doctor --lang en` first. If no usable Codex CLI is found (for example, if you only installed the desktop app), install the standalone Codex CLI (`powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"` or `npm install -g @openai/codex`).
> - **macOS users**: Official `Codex.app` bundles an internal `codex` binary that the monitor auto-detects.
> - **Where do I sign in?** The plugin never handles login itself—it reuses your local Codex session (shared with the desktop app). Check with `codex login status`, or sign in via `codex login`.
> - **Why do dispatched chats appear in Codex Desktop?** Monitor starts the session through the local CLI's `codex app-server`. The desktop app can open that same chat. On CLI versions that support sidebar organization, new chats appear under the desktop project containing the dispatch directory. Chats from other directories share the **Monitor 派单** section. Resuming a chat preserves its placement.

<details>
<summary><strong>🔑 Using DeepSeek Harness (DSH)? Click for credentials & stored-auth setup</strong></summary>

Pick the case that matches your setup:

- **Case A: `dsh headless` already works via system environment variables or global CLI config** (not only in a `.gitignore`'d project `.env` file)  
  No extra setup needed—install the plugin and start dispatching.
- **Case B: Your API key is only saved inside DSH Desktop**  
  Stored desktop credentials are opt-in. After installing, open `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`, add `"ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"` under `env` in the `mcpServers` entry that launches `${PLUGIN_ROOT}/server.py` (create `env` if missing), and restart Monitor MCP:
  ```json
  "monitor": {
    "...": "...",
    "env": {
      "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"
    }
  }
  ```
  > **Prefer not to edit JSON by hand?** Paste into Antigravity:  
  > `Please add "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1" to the env of the MCP service that launches server.py in ~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json (keeping all existing fields) and let me know when done.`
  
  DSH reads the key through its own credential service—you never put API keys into this plugin, and future upgrades preserve this setting.
- **Case C: DSH is not detected after install (portable / custom path)**  
  Run `python3 install.py doctor --lang en` to inspect detected paths. For an unregistered portable binary, add `"ANTIGRAVITY_MONITOR_DSH_PATH": "/absolute/path/to/dsh"` under the same `env` block and restart Monitor MCP.

</details>

### Option 1: Let Antigravity Install It for You (Recommended)

Paste this prompt into Antigravity:

> Clone `https://github.com/Lyl101010/antigravity-codex-monitor.git`, read `INSTALL_SKILL.en.md`, and run `python3 -m pip install -r requirements.txt`, `python3 install.py doctor --lang en --json`, `python3 install.py install --lang en --json`, and `python3 install.py verify --lang en --json` to deploy and verify the plugin.

### Option 2: Manual CLI Install

Clone the repo or download and unzip the latest release from [Releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest), then run:

```bash
git clone https://github.com/Lyl101010/antigravity-codex-monitor.git
cd antigravity-codex-monitor

python3 -m pip install -r requirements.txt
python3 install.py doctor --lang en
python3 install.py install --lang en
python3 install.py verify --lang en
```

> **Tips**:
> - On Windows, use `python` if `python3` is unavailable. To verify only the MCP panel without checking executors, run `python3 install.py verify --lang en --panel-only`.
> - If `pip` reports `externally-managed-environment`, create and activate a dedicated venv first in the same terminal (and keep it for Monitor):  
>   `python3 -m venv ~/.local/share/antigravity-monitor/venv && . ~/.local/share/antigravity-monitor/venv/bin/activate`

### Restart Monitor MCP in Antigravity

After installing, updating, or changing `mcp_config.json`, apply the changes in 3 quick steps:

1. In the Antigravity sidebar, open **Customizations** → **Installed**.
2. Scroll to **MCP Servers** and find `antigravity-codex-monitor_monitor`.
3. Click **`⋮`** on that row → select **Restart**, then reopen the Monitor panel once reconnected.

*(If the service isn't listed, quit Antigravity completely and reopen it. See the [Antigravity MCP guide](https://antigravity.google/docs/mcp?app=antigravity).)*

---

## Updating Monitor

### Already on `v2.1.1+`: One-Click In-Panel Update
- **Auto-check**: Opening the panel checks GitHub's latest stable release (and rechecks every 6 hours while open; local history stays available offline).
- **Manual check**: Click **检查更新 (Check for updates)** in the wide toolbar, or **`⋯` → 检查版本更新** in narrow panes.
- From v2.1.5, the update dialog shows up to four highlights and a link to the matching GitHub Release. Choose **稍后再更新 (Later)** or press Esc to dismiss it. A manual check reopens the offer.
- **Safe install**: Downloads only after you click **更新到 v… (Update)** and waits if a task is running (with a **Cancel waiting** option). Afterward, [restart Monitor MCP](#restart-monitor-mcp-in-antigravity).

### First Upgrade from `v1.x` or `v2.0.0–v2.1.0`
- **From 1.x**: Version 2 adds optional **DeepSeek Harness (DSH)** support—**Codex-only workflows keep working unchanged** (the upgraded panel shows a one-time dismissible notice).
- **Safe in-place upgrade**: Your dispatch history, per-conversation executor choices, working Python interpreter, MCP environment variables, and workspace naming preferences are all preserved. Once upgraded, future updates happen inside the panel.

Download and unzip the latest release (or run `git pull` inside your clone), then run:

```bash
python3 -m pip install -r requirements.txt
python3 install.py install --lang en --force
python3 install.py verify --lang en
```

Then [restart Monitor MCP](#restart-monitor-mcp-in-antigravity) to load the new version.

---

## Advanced Configuration & Troubleshooting

<details>
<summary><strong>🛠️ Environment variables, portable CLI paths & manual cancel/archive commands</strong></summary>

Add any of these under `env` in the MCP entry that launches `server.py` in `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`, then restart Monitor MCP:

| Variable | Purpose | Default |
| :--- | :--- | :--- |
| `ANTIGRAVITY_MONITOR_CODEX_PATH` | Absolute path to a portable Codex CLI binary | Auto-detected |
| `ANTIGRAVITY_MONITOR_DSH_PATH` | Absolute path to a portable DSH CLI binary | Auto-detected |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL_POLICY` | Override the panel policy with `inherit_only` or `allow_override` | Follow configuration, editable in the panel |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL` | Pin a Codex model for monitor dispatches only | Uses local Codex CLI config |
| `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1` | Opt in to credentials saved in DSH Desktop | Disabled |
| `ANTIGRAVITY_MONITOR_WRITE_SANDBOX` | Codex and DSH write tasks use full access by default. Set `workspace-write` to restrict them to the workspace. Upgrades preserve explicit settings. | `full-access` (read-only dispatches use `read-only`) |

**Manual CLI cancellation & archiving** (run inside the installed plugin directory):
- Stop a running Codex dispatch: `python3 dispatch_log.py --cancel DISPATCH_ID` (or use the in-panel Cancel control)
- Archive an older unverified standalone record after confirming the process exited: `python3 dispatch_log.py --mark-ended DISPATCH_ID`

</details>

### Uninstall
```bash
python3 install.py uninstall --lang en
```
The default uninstall removes the plugin directory. When `CODEX_HOME` or `DSH_HOME` is inside it, upgrades and uninstall keep the data subtree and MCP settings in place, lists the retained paths, and supports reinstalling in the same location.

---

## How It Works & Local Data

![Antigravity dispatches tasks through the local Monitor MCP server to Codex or DeepSeek. The monitor panel syncs progress every 0.8 seconds.](assets/architecture-en-light.svg)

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
