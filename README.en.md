# Antigravity Codex Monitor

[简体中文](./README.md) · **English** · [🎮 Live Interactive Demo (No Install)](https://lyl101010.github.io/antigravity-codex-monitor/?lang=en)

[![Version](https://img.shields.io/badge/version-2.8.12-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest)
[![GitHub stars](https://img.shields.io/github/stars/Lyl101010/antigravity-codex-monitor?style=flat-square)](https://github.com/Lyl101010/antigravity-codex-monitor/stargazers)
[![Antigravity](https://img.shields.io/badge/Antigravity-2.x%20MCP%20App-C96442.svg)](#quick-install-new-users)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563.svg)](#quick-install-new-users)
[![Windows, macOS, and Linux verification](https://github.com/Lyl101010/antigravity-codex-monitor/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/Lyl101010/antigravity-codex-monitor/actions/workflows/verify.yml?query=branch%3Amain)
[![Zero Patch](https://img.shields.io/badge/Zero%20CDP%20%2F%20No%20ASAR-2E7D5B.svg)](#how-it-works--local-data)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Antigravity Codex Monitor MCP server](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor/badges/score.svg)](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor)
[![Listed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-lyl101010-antigravity-codex-monitor-df339f8a/badge.svg)](https://www.tensorblock.co/mcp/servers/github-lyl101010-antigravity-codex-monitor-df339f8a)
[![Listed in Awesome MCP Servers (Sagargupta16)](https://sagargupta.online/awesome-mcp-servers/badge.svg)](https://github.com/Sagargupta16/awesome-mcp-servers#developer-tools)
[![Listed on mcpHQ](https://img.shields.io/badge/Listed%20on-mcpHQ-8A2BE2)](https://github.com/mcpHQ/awesome-mcp-servers#developer-tools-and-code-intelligence)
[![Listed in Awesome MCP ZH](https://img.shields.io/badge/Awesome%20MCP%20ZH-Listed-9D474B.svg)](https://github.com/yzfly/Awesome-MCP-ZH#-%E5%BC%80%E5%8F%91%E4%B8%8E%E4%BB%A3%E7%A0%81%E6%89%A7%E8%A1%8C)
[![Mentioned in Awesome Antigravity Plugins](https://img.shields.io/badge/Awesome-Antigravity%20Plugins-6366f1?logo=google&logoColor=white)](https://github.com/biTQ-m/awesome-antigravity-plugins)
[![Listed in Awesome Codex CLI](https://img.shields.io/badge/Awesome-Codex%20CLI-FC60A8?logo=awesomelists&logoColor=white)](https://github.com/RoggeOhta/awesome-codex-cli#monitoring--analytics)
[![Antigravity Codex Monitor publisher badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dpublisher%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)
[![Antigravity Codex Monitor trust badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dtrust%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)

> **Stop guessing what your background CLI agent is doing.**<br>
> Dispatch coding, refactoring, and test runs straight from **Google Antigravity** to your local **Codex CLI** or **DeepSeek Harness (DSH)**—watch live commands, syntax-highlighted diffs, adaptive progress bars, and token usage in the side pane, **steer tasks mid-turn**, and answer agent questions right inside the card.

During a task, the panel reads local state about every 0.8 seconds. When idle, it gradually backs off to 4.8 seconds. Hiding the panel pauses polling, and reopening it requests fresh state immediately. These reads use **no extra model tokens**. Built as a native **MCP App** with **no `.asar` patching and no CDP injection**, so Antigravity client updates never break your setup.

> **Installed Codex from the Microsoft Store on Windows? You can skip the separate CLI installation.** Monitor v2.7.3 and later automatically detect the CLI bundled with the desktop app.<br>
> 🤖 **Want your AI agent to install it for you?** See [`INSTALL_SKILL.en.md`](./INSTALL_SKILL.en.md) or jump to [One-Prompt Agent Install](#option-1-let-antigravity-install-it-for-you-recommended).<br>
> 💡 **Want to click around first?** Try the zero-install [Live Interactive Demo (Light Codex)](https://lyl101010.github.io/antigravity-codex-monitor/?lang=en) / [Dark DSH Theme](https://lyl101010.github.io/antigravity-codex-monitor/?theme=dark&lang=en), or open `plugin/ui/app.html?demo=1&lang=en` locally in any browser.

---

## What’s new in v2.8.12?

**See where a subagent got stuck and send it a message.** Open **Subagents** under a task to inspect each child's progress. You can steer active DSH subagents and Codex app-server threads. Codex `exec` supports viewing their history.

Codex and DSH can **edit different files in parallel** in the same checkout or use separate worktrees. Turn on **Project messages** so a review chat can send its findings directly to the chat implementing the change. Messages wait until the recipient is idle.

Prefer to choose when to delegate? Select **New chat defaults → Dispatch policy → On demand**, save, reload Monitor and start a new chat. You can also authorize Antigravity to answer ordinary DSH questions. By default, you still answer them yourself.

Thanks to [@Henghada](https://github.com/Henghada) for testing parallel tasks, subagents and DSH, and to [@luo1999-alter](https://github.com/luo1999-alter) for suggesting persistent personal rules and a dispatch policy switch. See the [full changelog and upgrade instructions](https://github.com/Lyl101010/antigravity-codex-monitor/releases/tag/v2.8.12).

---

## See It in Action

Watch **Codex** run with its warm amber progress bar, live TypeScript diff, and test output—then switch to **DSH** in dark blue as the sticky progress bar tracks each command check before brightening on completion to reveal the summary.

![Animated demo of Codex and DSH live progress, sticky auto-follow, and completion summary](assets/demo.gif?v=2.6.0)

### ☀️ Codex · Warm Light Theme
Switch the next task's executor, adjust **Codex model / Fast speed**, or toggle **UI language** right from the toolbar while inspecting highlighted diffs and test runs.

![Light Codex panel showing the amber progress bar, highlighted TypeScript diff, and passing test command](assets/preview-light.png?v=2.6.0)

### 🌙 DSH · Dark Blue Theme
Switching to DeepSeek Harness shifts the panel into its signature blue palette with cross-provider model controls, subagent toggles, and live command checks.

![Dark DSH panel showing the blue task progress bar and session verification commands](assets/preview-dark.png?v=2.6.0)

---

## Highlights

### 1. Zero-Cost Live Observability

- **Adaptive Executor-Colored Sticky Progress Bars**<br>
  Warm amber for Codex, signature blue for DSH. Pace adapts dynamically from the task description, similar completed runs, and live work. With **Auto-follow** enabled, the progress bar stays pinned above growing command logs and brightens on completion before revealing the summary.
- **Live Commands, Highlighted Diffs & Token Breakdown**<br>
  Expand live shell/PowerShell output, syntax-highlighted source & Markdown reads, and red/green diffs. Audit the real dispatcher and executor models, reasoning effort, and input/output/cached token totals at a glance—and page through truncated long prompts or replies inline.
- **Codex context and manual compaction**<br>
  Expand **Context** above a task to see the latest reported tokens used, remaining space, window size, update time and compaction count. Monitor highlights 70% and 85% usage. Codex decides when to compact automatically.<br>
  In the latest Monitor dispatch for a Codex thread, choose **Compact context** and confirm. Codex summarizes older context and may use quota. During a task you can queue compaction for the end of a successful turn or cancel before it starts. Monitor skips the request if Codex compacts first. Use the original client for standalone threads.<br>
  After upgrading, restart Monitor MCP and reopen the panel. If the latest task in an existing thread can resume and still has its native thread and turn IDs, you can compact it immediately. When historical usage is missing, the percentage appears with the next Codex usage report.<br>
  The task list collapses once all tasks finish successfully. Expand the task heading to see the list, or open **Steer this turn** or **Reply and continue** to write a message. Folding the editor preserves drafts.
- **Conversation-Scoped Focus & Global History Search**<br>
  Opens on the current chat's tasks by default; switch to **All History** to search across projects or inspect standalone Codex runs started in your terminal (even in narrow side panes).

### 2. Two-Way Control & Fine-Grained Model Routing (Expanded in v2.6)

- **Codex & DSH in One Panel**<br>
  If only one executor is available, the first task starts immediately. With both installed, choose once per chat or set a default. With a fixed default, you can ask the main chat to switch to Codex or DSH before the first task. New tasks in that chat keep using your choice until you switch again. Write tasks use full access by default, with optional workspace-only sandboxing. Reviews keep read-only access.
- **New chat defaults**<br>
  Select the sliders in the wide header or **⋯ → New chat defaults** in a narrow pane. Set the dispatch policy, default executor, Git workspace, Codex speed, models, reasoning effort and DSH subagent permission. Each chat keeps its own settings from the first dispatch or settings edit, even when you change the defaults later.
- **Workspace for this chat**<br>
  Select the folder button on the main panel or **⋯ → Workspace** in a narrow pane. Choosing Auto, In-place or Worktree immediately saves the mode for new Git tasks in this chat. Running and resumed tasks keep their original directory.
- **Mid-Turn Steer, In-Card Question Replies & Multi-Turn Recovery**<br>
  - **Course-correct without restarting**: Inject guidance into a running Codex or DSH task from the panel's **Steer** composer or directly from chat via `steer_monitor_dispatch` (if the turn just finished, it automatically continues in a child run with your overrides preserved).
  - **Answer questions inline**: Jump from the top banner straight to open executor questions, pick options or type free-text answers (or pre-draft while the task runs), and track delivery confirmation persistently.
  - **Multi-turn continuation & failed-run recovery**: Click **Reply and continue** (or call `continue_monitor_dispatch`) across multiple rounds in the same native session and workdir—even recovering from a failed or timed-out child turn while switching `dsh_model` or subagent permissions on retry.
- **Two-Mode Model Control, Codex Fast & DSH Subagent Toggle**<br>
  **Follow configuration** uses the local CLI or environment default. An explicit `codex_model` or `dsh_model` (including `provider/model`) on a task or continuation turns on **Customize** for that executor in the sending chat. The named model applies to that task only. Omit it to use the panel default. Save a preferred model and effort using **Codex model** or **DSH model** in the toolbar. Use **Fast** to set the speed for this chat. After a manual change, the reset arrow beside the switch restores the Codex speed setting. DSH supports **Allow subagent calls** (`dsh_allow_subagents`) per chat or dispatch.

  When subagents are allowed, Monitor reads the enabled Desktop child model allowlist for each dispatch. An explicit setting in `headless`, `sdk-preset` or the shared DSH profile takes precedence, including an explicit opt-out. Monitor leaves those files unchanged.
- **Event-Driven Automatic Follow-Up**<br>
  Installing or upgrading in the standard Antigravity App plugin directory automatically enables Monitor's **Followup Sidecar**: completions, errors, stops, and pending questions arrive back in the originating chat once idle—even if you switch chats or close the panel—with **zero model polling and no 20-check cap** while waiting ([Sidecar docs](https://antigravity.google/docs/sidecars/#user-configuration-configjson)). Automatically falls back to host timer follow-up (up to 20 checks) when the sidecar is unavailable.

  Windows users with non-ASCII profile paths can keep their current code page. Notifications prefer the executable supplied by `ANTIGRAVITY_AGENTAPI_EXE` and can also resolve the native executable from a standard UTF-8 batch wrapper. For pending receipts, check the event ID, exit code and diagnostic excerpt in `sidecar.log`.
- **Choose when to dispatch**<br>
  With **Proactive** (the default), Antigravity delegates coding, tests, charts and reviews to Codex or DSH. To have Antigravity handle routine work itself, select **New chat defaults → Dispatch policy → On demand**. Save, reload Monitor and start a new chat. Both modes honor requests to edit directly, plan only or pause.

### 3. Safe Concurrency & Effortless Maintenance

- **Parallel Dispatches & Isolated Git Worktrees**<br>
  - **Worktree** remains the default after installing or upgrading. A new worktree carries over uncommitted changes, deletions, new files and initialized submodules in the selected scope. Repositories without a first commit require Git 2.42 or later.
  - **In-place** writes directly in your project. New tasks in the same chat inherit this setting. Monitor warns you about active writers and lets the tasks run in parallel. You can resume a finished in-place writer in its original directory while other sessions are still working. Assign separate files to each task. Check the active writers and physical paths in workspace details. Monitor does not merge concurrent changes to one file.
  - **Auto** writes in place when idle and uses a separate worktree when busy. Both executors can override the chat setting for a new write. Switching a fixed worktree choice to in-place requires confirmation. During an in-place write, new worktrees start from committed files. Wait if you need local edits.
  - When you permanently delete the last linked conversation, Monitor tries to remove the extra worktree created for a parallel dispatch. It keeps fixed worktrees, those still used by tasks or schedules, and those with edits, new files (including Git-ignored files) or local commits.
  - Before cleanup, Monitor checks Codex threads (including archived threads) and native DSH sessions in the current profiles, including sessions started outside Monitor. It keeps the worktree if a session references it or a subdirectory, if the history cannot be verified, or if the check times out or detects a change.
  - Under **New worktrees**, select **Use external location** to change where new tasks run. Select **Copy and use for new tasks** to include edits from an existing checkout. Existing sessions, continuations and schedules keep their original paths.
  - If copying stops before registration, the unfinished copy stays in place and new tasks cannot use it. **Retry copy** copies the latest source checkout into a new folder. Review any edits you made in the unfinished copy separately.

Open **Subagents** under a task to read verified child histories. Interactive DSH children accept steering or next-turn input. Codex app-server can steer a matching active turn. Codex exec supports reading only. An inbox receipt confirms acceptance. Check history before retrying an uncertain result. From the plugin folder run `python dispatch_children.py <chat-id> <dispatch-id>` to inspect a task locally.
  - **Sparse checkouts** carry over newly included files when you dispatch to a newly selected directory in the same chat. Existing worktree edits, staged changes and deletions stay in place.
  - **Plain-folder concurrency**: Run concurrent tasks on distinct subdirectories/files in non-Git folders (e.g., `frontend/` vs `backend/`); no-workspace chats share one clean scratch directory across both executors.
- **Instant Stop, Safe Cleanup & Opt-In In-Panel Updates**<br>
  Stop any running or queued dispatch from its row menu (**`⋮` → Stop task immediately**) or straight from chat (`cancel_monitor_dispatch`), and permanently delete finished dispatch sessions after reviewing a clear scope preview. Opening the panel checks GitHub Releases automatically (and every 6 hours while open), downloading only after you click **Update to v…** and waiting safely for active tasks to finish.

### 4. Session review and DSH integration (v2.8.8)

In history, open **⋮** beside a session to **Copy Session ID** or **Export full session**. The export includes all dispatches and follow-ups in that chat with the same executor and native Session ID. Choose **⋯ → Export entire Antigravity chat** at the top of the panel to save the main transcript and all Codex and DSH dispatches to one ZIP.

Open `README.md` in the ZIP for the overview and `manifest.json` for parent IDs and session IDs. Optional native logs are scoped to matching turns. The archive lists missing logs. Review files in `~/Downloads/Antigravity Monitor` for code and secrets before sharing.

The compact list shows one task with priority given to running work. Drag the divider to resize the expanded list. Wide and narrow panels remember separate heights. Double-click to reset.

Open **Workspace → DSH workspace and goals**. The Workspace tab controls folders, shared instructions and past sessions. Use Execution for the agent preset, permissions and goals. Switching tabs keeps your edits. Select an info button for details. Use **New chat defaults** for future chats. Resumed sessions keep their preset and respect the task permission limit.

**Workspace location** lets you use the project folder, register an existing folder as a new workspace or select a DSH workspace. Use Browse to choose a folder or enter its absolute path. A rename affects all sessions in that workspace. Return to the project folder to unlink an external workspace. You can bind other folders from the same Antigravity project. Select **Review changes** to check the affected paths before confirming. Project settings take priority over new chat defaults. Temporary chats use Scratch.

**Shared instructions** come from `AGENTS.md`, `CLAUDE.md`, `AGENTS.local.md` and `CLAUDE.local.md` in the selected workspace root by default. If the local files contain private instructions, uncheck the local files option before saving to exclude them from sharing and one-time copies. DSH still loads its own checkout instructions. Monitor skips identical content. A one-time copy lists replacements for confirmation. Edits in a checkout stay in that checkout.

When a session resumes in Monitor or DSH Desktop, the plugin repairs missing or stale instruction bindings using the native workspace and keeps the original execution directory. An explicit instructions-only source stays in effect until the next move. The panel and `copy_dsh_project_memory` default to previewing the same four files. Copying requires confirmation.

Choose **Resume a native session** in the panel menu, or use `list_dsh_sessions` or `list_codex_sessions` to find root sessions in this project. Use `read_dsh_session` to page through DSH messages. `get_dispatch_status` reports the latest desktop turn separately. Pass `resume_session_id` to `open_codex_monitor` with the original `cwd` or omit the directory. Initial binding needs no confirmation. Directory checks and action approvals still apply. Check native history before retrying an unconfirmed delivery.

Sessions can move between chats in the same project. In projects without a linked folder, a new chat can resume a session after Monitor verifies both chats’ project IDs and the native session’s working directory. The standalone browser panel also lets you select a chat in the same project that has never dispatched a task. The header shows the current owner. When replying across chats, choose whether to switch or keep ownership in the panel. On both `open_codex_monitor` and `continue_monitor_dispatch`, `ownership` defaults to `switch` for delivery of this receipt and future notifications to the sending chat. Use `keep` to continue on behalf of the current owner. Earlier receipts and queued notices retain their recipients. Granting access in the new chat leaves queued notices intact. Revoking the original permission stops their delivery.

The panel shows chat titles with short IDs. Hover for full IDs. If a scheduled turn is active, a normal DSH continuation waits up to 30 seconds in the same session. A timeout reports that no input was submitted. Check history before retrying an uncertain submission.

### Personal dispatch rules

In **On demand** mode, Antigravity handles “Write a script” itself and sends “Ask DSH to write a script” to DSH. The default executor only determines who handles a dispatch. Changing the policy leaves running tasks alone.

Monitor saves **On demand** as `rules/monitor-on-demand.md` in the installed plugin. Switching back to **Proactive** removes only the rule the panel created. If you edited that file, the panel asks you to check it and leaves it intact.

For finer control, create `rules/AGENTS.local.md` in the installed plugin. Your current instructions take priority, followed by active personal rules and then the panel preference. The switch leaves personal rules untouched. Upgrades and reinstalls preserve both files. Reload Monitor and start a new chat after changes.

```markdown
---
trigger: always_on
---
Handle routine tasks directly. Only delegate through Monitor when I explicitly name Codex or DSH.
```

Before resuming Codex, exit any other CLI holding the session, even one waiting at a prompt. Recent rollout activity triggers an advisory warning. Monitor cannot lock external Codex processes. DSH retains its host busy check. Both use Monitor session and workspace leases.

**Past sessions** default to **Move to the selected workspace** when DSH Desktop is connected and supports migration. Sessions already there refresh their instructions without rewriting logs. Select **Review changes** to check sessions. Expand a working folder to see the session ID. Uncheck any sessions to skip them. Choose **Leave unchanged** to apply settings only to new tasks or **Update shared instructions only** to change instructions without moving sessions.

**Standalone native sessions** in the selected source are included by default, even if Monitor never resumed them. Change the source, exclude standalone sessions as a group, or select all, clear all and adjust individual sessions in the preview. Native sessions keep their identity without a Monitor badge. Moves preserve IDs, execution directories and uncommitted work. Close open sessions before retrying. Sessions with unverified sources or changed checkouts are skipped.

Native moves require per-session JSONL storage (including Zstandard), write leases and a compatible registry. For other providers, try updating instructions only. Keep the original logs in `$DSH_HOME/antigravity-monitor/backups/moved/` private. Desktop and remote sidebars use native workspaces. Review and explicitly migrate any previous virtual groups. Restore missing or replaced checkouts before resuming.

Monitor confirms each session separately. If the database write fails, Monitor restores that session’s previous workspace and instruction settings. Saved project settings and other successful moves stay in place. If recovery is pending, close the affected session, restart DSH and reload Monitor. Monitor checks the database to finish committed moves and undo uncommitted ones. Keep the backup and original checkout until recovery finishes.

Monitor uses the connected DSH host when available and SDK-Preset when the desktop is offline and the profile is supported. Older installations retain the compatible headless path. Desktop messages appear separately and do not trigger dispatch receipts. Available presets, permissions and models depend on the active host. Third-party providers must be registered in that profile.

Expand **Context** to review the usage estimate and capacity reported by DSH. Compact an idle session or queue and cancel a request while a task runs. Later user input invalidates a stale compaction request. Summarization may consume model credits. With a supported DSH compaction engine, Monitor limits the default summary length to the output budget reported by Magpie and adjusts the reserve if it would leave too little space for history. Per-model policies and dedicated summary models take precedence. If a model switch fails, check the task status before retrying.

After upgrading through the installer or panel, reload Monitor MCP and reopen the panel. DSH Desktop switches to the new bridge automatically when profile hot reload is enabled. Allow a few seconds. If DSH settings still show “Restart DSH”, fully quit and reopen DSH. The installer preserves your hot reload preference.

Monitor checks the contents of runtime and panel files even when the version stays the same. In the global panel, **This chat** follows the displayed task's Antigravity conversation. Switching back to **All history** restores dispatch prompts across chats and keeps your manual selection as a viewing preference. A panel opened for a specific chat handles dispatch choices only for that chat. **All history** also shows standalone tasks.

If Monitor cannot verify `plugin.json` or read its runtime files, it pauses new dispatches and keeps history accessible. Check directory permissions and restore damaged files from the matching package. The panel checks again automatically. If the reload notice remains, reload the plugin and reopen the panel. The loader reads its own source at startup, so there is no need to clear the Python cache.

The notification service loads updated code between deliveries. Older listeners may need a one-time restart. When idle, open **Automations** in the plugin details, select **Monitor event follow-up** and click **Restart**. With web preview enabled, `http://127.0.0.1:18423/api/health` reports the builds loaded by MCP and the listener separately.

If the connection drops during an update, reload Monitor and reopen the panel to check the version. Once the package is verified and the recovery records are ready, Monitor resumes the update and checks the DSH bridge path. This works even on the first upgrade from an older version, before the main files are replaced. If a task is running, Monitor switches to the new version automatically once it finishes. You do not need to reload again. The switch does not resend submitted tool calls.

If the download, verification or recovery preparation was incomplete, the previous version remains available. Click update again to retry. If the main record is damaged, Monitor uses the backup. If both are damaged, it uses the rollback record to restore the previous version. Monitor leaves removed or customized bridge entries alone.

During recovery the panel keeps history available. If it reports a file conflict, review the warning and run `python install.py install --force` from the full package. The installer backs up conflicting files under `plugin-backups/antigravity-codex-monitor/` in the host configuration directory. To delete a native session shared across chats, review all affected chats in All history and confirm the scope.

An identical continuation request to the same parent without a `dispatch_id` reuses its receipt. Supply a fresh child ID to deliberately repeat a request. If the desktop created a workspace but linking failed, preview again to review reuse of the existing directory.

Changes to the desktop configuration create backups under DSH_HOME/antigravity-monitor/backups. Upgrades back up the existing dispatch database under CODEX_HOME/antigravity-monitor-backups. Keep these files private.

Ordinary tasks run one turn by default. Select **Long-term goal** or prefix a single DSH task with `/goal ` to use the native goal service on a supported DSH installation. The default limit is 10 rounds. Checkpoints are off by default. Set an interval in minutes to save round counts and file changes without waking the original chat. Selecting silent receipts preserves existing permission to send proactive notices. Resuming a goal at its limit adds the chat's configured number of rounds. Pause and clear stop further rounds. The final receipt includes the phase and cumulative round count.

### Automatic Reasoning Effort Matching

Monitor uses its bundled `monitor-dispatch` skill. The installer preserves a standalone `codex-worker` and provides the legacy alias only when the name is free. Update custom Monitor rules that reference the old skill to use `monitor-dispatch`.

Panel choices and explicit user instructions take priority. One-off model requests use an effort supported by that model. Subsequent ordinary dispatches keep the chat defaults. DSH maps the requested effort to a level its selected model supports.

| Effort Tier | Best For | Behavior |
| :--- | :--- | :--- |
| `low` | Batch renames, formatting, fixed boilerplate | Fastest, lowest token cost |
| `medium` (default) | Everyday scripts, unit tests, single-module bug fixes | Balanced speed and first-pass accuracy |
| `high` | Multi-file refactors, tricky debugging, training/eval pipelines | Fewer detours and reworks |
| `xhigh` | Core algorithms, auth/security logic, complex concurrency | Deep reasoning verification |
| `max`, `ultra` | Maximum-depth reasoning tasks | Shown only when supported by the selected Codex model |
| `persistent` | Long-running tasks | Managed by Codex and shown only for supported models |

---

## Quick Install (New Users)

### Prerequisites
1. **Google Antigravity 2.x** desktop app
2. **Python 3.10+** (the UI is precompiled into a single `app.html`—**no Node.js required**)
3. Choose a local executor. For **Codex**, sign in to Codex Desktop (Microsoft Store on Windows or the macOS app) or the standalone Codex CLI. For **DeepSeek Harness**, configure `dsh headless`.

> 💡 **Panel Language & Codex Desktop FAQ**:
> - **Switching the panel to English**: On first launch the panel opens in Simplified Chinese. Click **Language / 语言 → English** in the wide toolbar (or **`⋯` → Language / 语言 → English** in a narrow side pane). Your choice applies across all local chats and persists across upgrades.
> - **Already have Codex from the Microsoft Store?** Go straight to installing Monitor. Monitor can find the bundled CLI even if your terminal cannot find `codex`. Run `python install.py doctor --lang en` in the extracted folder to see the selected path and version.
> - **Have multiple versions installed?** On Windows, macOS and Linux, Monitor compares detected Desktop CLIs with the official standalone CLI and uses the newest working stable version for model discovery and dispatch. If only a prerelease works, Monitor can use it. An explicit `ANTIGRAVITY_MONITOR_CODEX_PATH` or custom PATH entry takes priority. If you pinned an outdated Store path, clear that setting and restart Monitor MCP.
> - **Need a separate CLI?** See the [official Codex CLI installation guide](https://developers.openai.com/codex/cli/).
> - **On macOS and Linux**, run `python3 install.py doctor` to see which CLI Monitor selected. Monitor searches `Codex.app` on macOS and reads Linux desktop entries such as `codex-desktop.desktop` to locate the bundled CLI.
> - **Sign-in & Codex Desktop sync**: Monitor reuses your local Codex sign-in. With the default `codex app-server` transport, dispatched chats also appear in Codex Desktop under the matching workspace project (or the fallback `Monitor 派单` group for scratch folders).
> - **Codex transport**: In **New chat defaults**, choose `app-server` (default) or `exec` and save. Try `exec` if your provider works with the CLI but fails with app-server. Mid-turn steering is unavailable in exec mode. The choice persists across upgrades in the Monitor database under `CODEX_HOME` and applies to subsequent Codex tasks and follow-ups in all chats. Until you save a choice, Monitor honors `ANTIGRAVITY_MONITOR_CODEX_TRANSPORT`. Failed receipts prioritize the turn error in `error_detail`.

<details>
<summary><strong>🔑 Using DeepSeek Harness (DSH)? Click for credentials & portable path setup</strong></summary>

Pick the case that matches your machine:

- **Case A: `dsh headless` already works via system environment variables or global CLI config** (not only in a `.gitignore`'d project `.env` file)<br>
  No extra setup needed—install the plugin and start dispatching.
- **Case B: Your API key is only saved inside DSH Desktop**<br>
  Stored desktop credentials are opt-in. After installing, open `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`, add `"ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"` under `env` in the `mcpServers` entry that launches `${PLUGIN_ROOT}/server.py` (create `env` if missing), and restart Monitor MCP:
  ```json
  "monitor": {
    "...": "...",
    "env": {
      "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"
    }
  }
  ```
  > **Prefer not to edit JSON by hand?** Paste into Antigravity:<br>
  > `Please add "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1" to the env of the MCP service that launches server.py in ~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json (keeping all existing fields) and let me know when done.`
<br>
  DSH reads the key through its own credential service—you never enter API keys into Monitor, and upgrades preserve this setting.
- **Case C: Portable / custom DSH binary path not detected**<br>
  Run `python3 install.py doctor --lang en` to check detected paths. Add `"ANTIGRAVITY_MONITOR_DSH_PATH": "/absolute/path/to/dsh"` under the same `env` block and restart Monitor MCP.

</details>

### Option 1: Let Antigravity Install It for You (Recommended)

Paste this prompt into Antigravity:

> Clone `https://github.com/Lyl101010/antigravity-codex-monitor.git`, read `INSTALL_SKILL.en.md`, and run `python3 -m pip install -r requirements.txt`, `python3 install.py doctor --lang en --json`, `python3 install.py install --lang en --json`, and `python3 install.py verify --lang en --json` to deploy and verify the plugin. If `executors.codex.available` is `true`, use the detected CLI and skip the standalone installation.

### Option 2: Install Monitor Manually

For a manual install, download only **`antigravity-codex-monitor-v2.8.12.zip`** from [Releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest). Extract it and open the folder containing `install.py`. The panel reads `monitor-update.json` for version and ZIP information when GitHub temporarily limits update queries. You can skip that file.

If you prefer to use Git, clone the repository. Skip this step if you extracted the ZIP.

```bash
git clone https://github.com/Lyl101010/antigravity-codex-monitor.git
cd antigravity-codex-monitor
```

Run the following commands in the installation folder.

```bash
python3 -m pip install -r requirements.txt
python3 install.py doctor --lang en
python3 install.py install --lang en
python3 install.py verify --lang en
```

> **Tips**:
> - On Windows, replace `python3` with `python`. To verify the MCP panel without testing executors, add `--panel-only`. Pass `--followup-mode timer` during `install` if you prefer timer follow-up over the default event sidecar (`--followup-mode auto` restores event preference).
> - If `pip` reports `externally-managed-environment`, create and activate a dedicated venv first and keep that directory for Monitor:<br>
>   `python3 -m venv ~/.local/share/antigravity-monitor/venv && . ~/.local/share/antigravity-monitor/venv/bin/activate`

### Restart Monitor MCP in Antigravity

After installing, updating, or editing `mcp_config.json`, reload the server in 3 steps:

1. In the Antigravity sidebar, open **Customizations** → **Installed**.
2. Scroll to **MCP Servers** and locate `antigravity-codex-monitor_monitor`.
3. Click **`⋮`** on that row → select **Restart**, then reopen the Monitor panel once reconnected.

*(If the entry isn't listed yet, quit Antigravity completely and reopen it. See the [Antigravity MCP guide](https://antigravity.google/docs/mcp?app=antigravity).)*

---

## Updating Monitor

**With ChatGPT sign-in, GPT-6.3 Astra requires Codex CLI 0.177.1 or later.** [See OpenAI’s version requirements](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex). The badge at the bottom of the panel shows the CLI version Monitor uses. It changes color and says **Update available** when a newer stable version is available. Click the bottom-left badge to check only the CLI. **Check for updates** in the toolbar or menu checks only Monitor and briefly displays its version if it is up to date.

**If you only use Codex from the Microsoft Store, update the desktop app.** The bundled CLI may differ from the latest standalone release. You can skip the standalone installation even if Monitor shows **Update available**.

Updating Monitor leaves the CLI unchanged by default. For an official standalone installation with its standard launcher, choose **Update Codex CLI** or enable **Auto-update the standalone CLI when idle**. Once enabled, opening the panel and periodic checks run `codex update` when an update is available and no tasks are running. The bundled Desktop CLI stays untouched. Recognized global npm installations offer **Update via npm**. Other installations use their original channel. CLI updates appear on the footer badge. Click it to choose **Skip this version**.

The dialog shows the Monitor and terminal versions separately. If an older Desktop CLI precedes the standalone CLI in your Windows user PATH, choose **Update and sync terminal** to move the standalone entry ahead of it. If the standalone CLI is already current, choose **Sync terminal**. Automatic updates preserve PATH order. Open a new terminal and run `codex --version`. If the old version still appears, check command precedence with `where.exe codex` on Windows or `type -a codex` on macOS and Linux.

### Already on `v2.1.1+`: One-Click In-Panel Update
- **Auto & manual check**: The panel checks GitHub's latest stable release on open (and every 6 hours while open), or whenever you click **Check for updates** in the wide toolbar (**`⋯` → Check for updates** in narrow panes), displaying up to four release highlights and a link to the GitHub Release.
- **Safe in-place install**: Nothing downloads until you click **Update to v…** (press **Later** or `Esc` to dismiss). If a task is running, the updater waits safely first; once installed, [restart Monitor MCP](#restart-monitor-mcp-in-antigravity) and continue dispatching right in your existing chat.

### First Upgrade from `v1.x` or `v2.0.0–v2.1.0`
- **Zero data loss**: Version 2 adds optional DSH support while **keeping Codex-only workflows completely unchanged**. Your history, per-chat executor choices, Python environment, MCP env settings, and workspace naming rules all carry over automatically.
- **One-Prompt Agent Upgrade (paste into Antigravity)**:
  > Please update `antigravity-codex-monitor` to the latest release (download the latest Release ZIP or run `git pull` in my local clone), run `python3 -m pip install -r requirements.txt`, `python3 install.py install --lang en --force`, and `python3 install.py verify --lang en`, and report the result.
- **Manual CLI Upgrade**: Extract the [latest Release](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest) (or `git pull`) and run:
  ```bash
  python3 -m pip install -r requirements.txt
  python3 install.py install --lang en --force
  python3 install.py verify --lang en
  ```
  Then [restart Monitor MCP](#restart-monitor-mcp-in-antigravity). Future updates happen right inside the panel.

---

## Advanced Configuration & Troubleshooting

### Optional: Customizing Global Delegation Rules
To change when Monitor delegates tasks, see [Personal dispatch rules](#personal-dispatch-rules). For a workflow that spans projects, such as writing code locally and running training on a remote GPU server, copy [`examples/codex-delegation-rule.md`](./examples/codex-delegation-rule.md) to `~/.gemini/config/rules/` and customize it.

<details>
<summary><strong>🛠️ Environment variables, portable CLI paths & manual cancel/archive commands</strong></summary>

Add any of these under `env` in the MCP entry launching `server.py` inside `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`, then restart Monitor MCP:

| Variable | Purpose | Default |
| :--- | :--- | :--- |
| `ANTIGRAVITY_MONITOR_CODEX_PATH` | Absolute path to a portable Codex CLI binary | Auto-detected |
| `ANTIGRAVITY_MONITOR_DSH_PATH` | Absolute path to a portable DSH CLI binary | Auto-detected |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL_POLICY` | Override panel Codex policy (`inherit_only` or `allow_override`) | Follow configuration (editable in panel) |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL` | Pin a specific Codex model for Monitor dispatches | Uses local Codex CLI config |
| `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1` | Opt in to credentials saved in DSH Desktop | Disabled |
| `ANTIGRAVITY_MONITOR_WRITE_SANDBOX` | Set `workspace-write` to restrict write tasks to the workspace (preserved across upgrades) | `full-access` (read-only tasks always use `read-only`) |
| `ANTIGRAVITY_MONITOR_FOLLOWUP_MODE` | Override follow-up delivery (`auto`, `event`, or `timer`) | `auto` (prefers event sidecar, falls back to timer) |

**Manual CLI cancellation & archiving** (run inside the installed plugin directory):
- Stop a running dispatch: `python3 dispatch_log.py --cancel DISPATCH_ID` (or stop from the panel menu / chat)
- Archive an older unverified standalone record after confirming the process exited: `python3 dispatch_log.py --mark-ended DISPATCH_ID`

</details>

### Uninstall
```bash
python3 install.py uninstall --lang en
```
Removes the installed plugin directory and its managed DSH desktop workspace group. When `CODEX_HOME` or `DSH_HOME` lives inside the plugin directory, upgrades and uninstall keep the data subtree and MCP settings in place, list the retained paths, and support reinstalling in the same location.

---

### DSH receipts, schedules, notifications and approvals

With DSH selected, click the bell in the dispatch bar to set the next task only. Open **⋯ → DSH controls → Receipts** to set a chat preference or inherit the global default. The receipt setting under **New chat defaults** applies to all inheriting chats, including existing ones. Confirm changes locally. Previously saved chat choices are preserved.

You can also choose a receipt when confirming a pending dispatch. An explicit task choice takes priority, followed by the next-task setting, the chat preference and the global default. Normal delivery is the fallback. The next new DSH dispatch consumes the one-time setting even when overridden. Cancellations, failed launches, retries, Codex and replies leave it available. Running tasks keep their settings. Replies inherit the parent choice unless overridden in the reply form. Silent completion needs App events. Timer follow-up keeps its usual behavior.

In **Schedules**, inspect bound sessions, actual hosts, presets and plans. Set notification defaults globally or for a chat. A session may inherit, allow or deny. Denials take priority. Revoking access cancels queued notices. Pause or delete schedules separately to stop further quota use.

Stop unwanted schedules before deleting the original chat. When the sidecar confirms that the chat index entry, local session database and chat directory have all been missing for at least a minute, it revokes that chat's notification access and clears queued message text. A temporary outage or a missing index entry alone does not trigger cleanup. Messages never move to another chat. Forks and side conversations do not inherit permission to manage the original session's schedules.

Ask an ordinary DSH session to check a training log every five minutes, report two consecutive failures and stop when training finishes. Use native `schedule_create` with `this_session`, then `schedule_list`, `schedule_view` and `schedule_edit` for that session. Verify the ID and next occurrence. Edit with the latest version. Keep credentials out of prompts and use only approved directories.

Request `notify_mode="session"` and choose this turn, session, chat or all bound chats in the local dialog. Omit to inherit or use `off` to silence this dispatch. In Notifications and schedules, allow individual `this_session` plans to report on verified occurrences. Check the grant again after pausing or changing the plan. Independent targets and children never inherit it.

Goal checkpoints are silent. Set `report_minutes` to 0 to disable them. Open **Goal checkpoints** to inspect changes by interval. Questions, approvals and final results are handled separately. Specify reporting conditions and approve proactive notices if needed. A single Goal grant covers automatic rounds of that execution. Additional timer polling consumes model turns.

Use `notify_commander({"message":"Training finished"})` to wake the owner. Use `delivery="record"` for local notes and `dedupe_key` to group repeats. Messages over 4,000 characters include a full attachment.

Enable messaging under **DSH controls → Schedules → Project messages** and look up the full chat ID there. A DSH session with notification permission can set `target` for one message. App chats can use `notify_conversation(target, message)` directly. Recipients can mute delivery. Messages wait until the recipient is idle and permissions are checked again before delivery. Ownership, schedules and approvals stay with the original chat.

In the reporting chat, you can specify the task, recipient and reporting conditions in advance. For example, “After each review, send Carbon the verdict on that proposal. Notify Carbon separately if you need my decision to proceed.” The chat can send those updates without asking you each time. An incoming message grants no permissions. Without new progress, results or blockers, the chat should stay silent.

When replying to the sender, set `related` to the original item's `id` in `notices`. Two reviews in one batch can both receive “Approved” without losing either reply. Repeated replies to the same item are still grouped by text or `dedupe_key`. Omit `related` for a new message.

Describe schedules in natural language with the timezone and stop conditions. Correct definite input errors using the returned reason. Check uncertain results under Sessions and schedules before retrying. Desktop and the resident SDK use separate stores. The surviving host can resume `this_session` after the owner exits. Independent targets stay on the creating host. Use `new_once` to reuse one new session and `new` for a fresh session each time. Silent scheduled turns remain visible in the original dispatch. Reload Monitor, the event sidecar and the desktop bridge after upgrading. Confirm conversion of legacy checks only after the old host stops them. The SDK requires DSH authentication, native schedules and Node SQLite.

For unattended work, open **⋯ → DSH controls → Approvals**, select **Answer ordinary DSH questions**, choose the scope, limit and expiry, then confirm. This option is off by default. Agree on decision criteria with Antigravity in the original chat. In event mode it can answer forms and choices detected at the end of a turn. You can answer first or take over. Questions wait while the chat is busy. The 60-second reply window starts when Antigravity confirms delivery. Unanswered questions return to you when the window closes, delegation expires or you switch to timer mode. Each reply counts once toward the limit shared with any selected file actions. Delegating questions alone requires no folder and grants no file, command or network access.

Ordinary and Goal write tasks default to human review. Resume a read-only task with explicit `mode="write"` after authorization. In **⋯ → DSH controls → Approvals**, choose scope and grant reports, creation, edits, replacement or single-file deletion individually. Edit or renew grants with a duration or local end time. The earlier limit applies. Uses and bytes may each be unlimited. Zero remaining uses means exhausted.

Use `write` or `edit` with an absolute path directly inside the selected external folder. Report grants cover only new .txt or .md files via `create_text_report`. The separate `delete_dispatch_file(file_path)` request requires an exclusive registered external worktree or temporary dispatch workspace. Recovery copies cannot overwrite new files. Restore any files you want to keep before permanently deleting dispatch history. This also removes the associated recovery copies and Goal checkpoints. Main checkouts, host data and linked files are excluded. A higher ceiling only affects controlled requests on already authorized jobs. Native commands still follow host policy. Keep commands, network access, remote work and escalation under human control. Timeout after 60 seconds, handback or revocation returns control to the user.

File grants cannot constrain what a command does or which hosts it contacts, so command and network approvals cannot currently be delegated. Future support would require allowlists for executables and argument prefixes, and for destination hosts and permitted uses. Before each operation the executor would need to check the grant revision, expiry and remaining uses, block out-of-scope requests and log the approval decision and execution result.

Before downgrading, use the same DSH_HOME and CODEX_HOME and run `python plugin/dsh_automation.py status` from the package root. Pause legacy watches. To pause all managed plans and revoke notifications, explicitly run `python plugin/dsh_automation.py pause-and-revoke`. Resolve any unconfirmed state before downgrading. After reinstalling, use `enable-host` and separately restore desired plans and access.

## How It Works & Local Data

![Antigravity dispatches, steers, and resumes tasks through the local Monitor MCP server to Codex or DeepSeek, receiving zero-poll event receipts while the panel syncs about every 0.8 seconds during a task.](assets/architecture-en-light.svg)

- **Local-only telemetry**: Monitor stores dispatch history, executor preferences, command logs, and token counters strictly on your machine (the optional HTTP preview binds only to `127.0.0.1`). Each executor talks directly to its configured model provider using its own local settings.

<details>
<summary><strong>📂 Repository Layout (click to expand)</strong></summary>

```text
antigravity-codex-monitor/
├── install.py                       # Cross-platform installer (doctor / install / verify / uninstall)
├── requirements.txt                 # Python dependencies
├── INSTALL_SKILL.en.md              # AI Agent deployment contract (Chinese: INSTALL_SKILL.md)
├── plugin/                          # Self-contained native Antigravity plugin bundle
│   ├── plugin.json                  # Plugin manifest and suggested prompts
│   ├── server.py                    # MCP server (dispatch, steer, continue, models, stop & UI state)
│   ├── routing.py                   # Per-chat executor routing, lineage recovery & deduplication
│   ├── event_followup.py            # Event follow-up watcher & App sidecar delivery
│   ├── followup_hook.py             # Timer/event receipt writer & pending-question reminders
│   ├── codex_app_server.py          # Codex app-server sessions, mid-turn steer & event stream
│   ├── dsh_bridge.py                # DSH interactive form questions & answer confirmation
│   ├── dsh_control.py               # DSH model overrides, subagent toggle & mid-turn steer
│   ├── dashboard_server.py          # Local session parser, log streaming & fingerprint engine
│   ├── dispatch_worker.py           # Cross-platform background worker supervisor
│   ├── dispatch_workspace.py        # Isolated Git worktrees, submodule carryover & scratch dirs
│   ├── dispatch_status.py           # Per-dispatch status summary & paged final-reply reader
│   ├── dispatch_log.py              # Dispatch log maintenance, cancellation & archiving
│   ├── model_catalog.py             # Live local Codex & multi-provider DSH model catalogs
│   ├── executables.py               # Windows / macOS / Linux binary auto-detection
│   ├── conversation_delete.py       # Two-step scope preview & permanent session deletion
│   ├── updates.py                   # Opt-in release check & safe in-place updater
│   ├── sidecars/followup/           # Antigravity App event-notification sidecar manifest
│   ├── rules/AGENTS.md              # Bundled default proactive collaboration rules
│   ├── skills/monitor-dispatch/SKILL.md # Bundled cross-platform delegation & follow-up skill
│   ├── scripts/                     # Cross-platform runner & DSH helper scripts (ps1 / sh / py / mjs)
│   └── ui/app.html                  # Precompiled single-file UI (no Node.js required for users)
├── ui-src/                          # Frontend source (TypeScript + esbuild, i18n & offline demo)
├── examples/
│   └── codex-delegation-rule.md     # Optional custom global delegation rule template
├── assets/                          # Animated demo, light/dark v2.6 captures & architecture SVGs
└── tests/                           # Automated regression test suite
```

</details>

---

## Contributing & UI Development

Frontend sources live in `ui-src/`:

```bash
cd ui-src
npm install
npm run build   # Rebuilds single-file plugin/ui/app.html
cd ..
python3 -m unittest discover -s tests -v
```

## Star History

<a href="https://www.star-history.com/?repos=Lyl101010%2Fantigravity-codex-monitor&type=date&legend=top-left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/chart?repos=Lyl101010/antigravity-codex-monitor&type=date&theme=dark&legend=top-left" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/chart?repos=Lyl101010/antigravity-codex-monitor&type=date&legend=top-left" />
    <img alt="Star History Chart" src="https://api.star-history.com/chart?repos=Lyl101010/antigravity-codex-monitor&type=date&legend=top-left" />
  </picture>
</a>

## License

[MIT](./LICENSE)
