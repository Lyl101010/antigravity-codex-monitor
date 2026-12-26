# 更新日志 / Changelog

[v2.8.12](https://github.com/Lyl101010/antigravity-codex-monitor/releases/tag/v2.8.12) | [v2.8.11](https://github.com/Lyl101010/antigravity-codex-monitor/releases/tag/v2.8.11) | [历史版本 / Earlier releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases)

## 简体中文

### 查看子代理进度，直接给它插话

在派单详情里切到「子代理」，点选一个子代理就能单独查看它的输出和工具调用。切换时会保留各自的阅读位置。DSH 活跃子代理可以接收本轮插话或下一轮消息。Codex 默认的 `app-server` 支持给活跃子线程插话，`exec` 模式只支持查看。[#109](https://github.com/Lyl101010/antigravity-codex-monitor/issues/109)

允许 DSH 使用子代理时，如果 `headless` 或 `sdk-preset` 没有单独设置子代理模型白名单，Monitor 会沿用 DSH 桌面端已启用的白名单。已有设置优先，包括明确关闭的设置。[#117](https://github.com/Lyl101010/antigravity-codex-monitor/issues/117)

### 同一项目并行派单，聊天之间直接发消息

选择「始终原地」后，Codex 和 DSH 可以同时写入同一目录。面板会标出并发写入的任务，请让它们修改不同文件。「智能决定」会在目录忙时使用独立工作树。源目录正在写入时，新工作树从已提交的版本开始。删除最后一条相关历史时，Monitor 只会清理确认无改动、无人使用的额外并行工作树。[#108](https://github.com/Lyl101010/antigravity-codex-monitor/issues/108)

在「DSH 管理 → 通知与定时 → 项目内通信」开启互发，聊天之间就能直接发送消息。获准通知的 DSH 也可以指定收件对话。对方忙时消息排队，收件方可拒收。派单归属和审批权保持不变。派单标题行和发起对话选择器会显示聊天名称和短 ID。[#110](https://github.com/Lyl101010/antigravity-codex-monitor/issues/110) [#113](https://github.com/Lyl101010/antigravity-codex-monitor/issues/113)

### 自己决定何时派单，升级保留个人规则

「新对话默认配置 → 派单策略」默认选中「主动派单」。改选「仅点名派单」后，反重力会自行处理常规任务，只有你明确要求 Codex 或 DSH 执行时才派单。保存后请重载 Monitor 并新建对话。切换策略不会中断已有任务。[#114](https://github.com/Lyl101010/antigravity-codex-monitor/issues/114)

需要细化分工时，请在插件目录的 `rules/AGENTS.local.md` 中编写个人规则。当前指令优先，其次是已启用的个人规则，再按面板策略执行。升级和覆盖重装会保留个人规则和面板选择。随附的 `rules/AGENTS.md` 会随版本更新。

### 让反重力代答 DSH 提问，单独设置文件权限

在「DSH 管理 → 审批」中勾选「代答 DSH 普通提问」，并在原聊天中告诉反重力如何选择。此项默认关闭，仅在事件跟进时生效。聊天忙时先排队，送达后 60 秒内没有答复或授权到期，就交回你处理。你也可以随时接管。单独授权代答不会授予文件操作权限。[#116](https://github.com/Lyl101010/antigravity-codex-monitor/issues/116)

文件委托可以编辑、续期，按时长或本地截止时间到期。次数和单个文件大小可分别设为不限。调高权限上限不会提升派单本身的权限。委托删除仅限本单独占、已登记的外置工作树或临时工作区中的单个文件。永久删除派单历史会一并清除恢复副本，请先恢复需要保留的文件。命令和联网仍由你审批。[#107](https://github.com/Lyl101010/antigravity-codex-monitor/issues/107)

### Goal 静默记录进度，定时任务忙时等待续派

开启 Goal 进度记录后，例行进度只写入面板，不唤醒原聊天。需要即时报告时，可以授权主动通知并说明何时提醒。定时唤醒经核实后，一次性报告许可适用于各沙箱模式，拒收设置仍然生效。[#105](https://github.com/Lyl101010/antigravity-codex-monitor/issues/105) [#106](https://github.com/Lyl101010/antigravity-codex-monitor/issues/106)

普通 DSH 续派遇到定时任务正在执行时，会在原会话等待最多 30 秒。空闲后自动提交一次，超时仍忙时会明确提示未提交。[#115](https://github.com/Lyl101010/antigravity-codex-monitor/issues/115)

### 安装与升级

已安装的用户可在面板点击「检查更新」。手动安装只需下载 **`antigravity-codex-monitor-v2.8.12.zip`**。`monitor-update.json` 供面板在 GitHub 暂时限制更新查询时读取版本和安装包信息，无需手动下载。

升级后请重载 Monitor 和事件服务。使用桌面桥接的用户还需重启 DSH 桌面端。

### 致谢

感谢 [@Henghada](https://github.com/Henghada) 提供并行派单、子代理、跨对话通信和 DSH 的实测案例，感谢 [@luo1999-alter](https://github.com/luo1999-alter) 提出保留个人规则和增加派单策略开关的建议。

## English

### Follow each subagent and steer it directly

Open **Subagents** under a task to see each child's output and tool calls. Each view remembers its scroll position. Send input to an active DSH subagent now or queue it for the next turn. The default Codex `app-server` transport lets you steer an active child thread. Codex `exec` supports viewing only. [#109](https://github.com/Lyl101010/antigravity-codex-monitor/issues/109)

When subagents are enabled, DSH `headless` and `sdk-preset` inherit the enabled model allowlist from DSH Desktop unless the profile already has its own setting. Explicit settings take priority, including an explicit opt-out. [#117](https://github.com/Lyl101010/antigravity-codex-monitor/issues/117)

### Run tasks in parallel and send messages between project chats

With **In-place**, Codex and DSH can write to the same directory at the same time. The panel shows concurrent writers. Assign different files to each task. **Auto** uses a separate worktree when the directory is busy. If an in-place write is active, the new worktree starts from committed files. When you delete the last linked history entry, Monitor removes an extra parallel worktree only after confirming it is clean and unused. [#108](https://github.com/Lyl101010/antigravity-codex-monitor/issues/108)

Enable **DSH controls → Schedules → Project messages** to let chats in the same project contact each other. DSH sessions with notification permission can also address a specific chat. Messages wait until the recipient is idle. Recipients can mute delivery. Ownership and approval rights stay with the original chat. Task headers and the sending chat picker now show chat titles and short IDs. [#110](https://github.com/Lyl101010/antigravity-codex-monitor/issues/110) [#113](https://github.com/Lyl101010/antigravity-codex-monitor/issues/113)

### Choose when to delegate and keep personal rules through upgrades

**New chat defaults → Dispatch policy** starts on **Proactive**. Choose **On demand** for Antigravity to handle routine work directly until you explicitly ask Codex or DSH to take a task. Save, reload Monitor and start a new chat. Existing tasks keep running. [#114](https://github.com/Lyl101010/antigravity-codex-monitor/issues/114)

For finer control, put personal rules in `rules/AGENTS.local.md` inside the plugin folder. Your current instructions take priority, followed by active personal rules and the panel setting. Upgrades and reinstalls preserve both your rules and your selection. The bundled `rules/AGENTS.md` is updated with each release.

### Delegate DSH questions separately from file approvals

Select **Answer ordinary DSH questions** under **DSH controls → Approvals** and give Antigravity your decision criteria in the original chat. This option is off by default and requires event follow-up. Questions queue while the chat is busy. You can take over at any time. If no answer arrives within 60 seconds of delivery or the grant expires, the question returns to you. Delegating answers alone grants no file access. [#116](https://github.com/Lyl101010/antigravity-codex-monitor/issues/116)

Edit or renew file grants and set a duration or local expiry time. You can remove the limits on uses and file size independently. A higher ceiling cannot raise the task's permissions. Delegated deletion covers one file at a time in a registered external worktree or temporary workspace used exclusively by that task. Restore any files you need before permanently deleting task history, which also removes recovery copies. Commands and network access still require your approval. [#107](https://github.com/Lyl101010/antigravity-codex-monitor/issues/107)

### Record Goal progress quietly and resume after scheduled work

When enabled, routine Goal checkpoints appear in the panel without waking the original chat. To receive immediate alerts, authorize notifications and specify when to send them. Verified scheduled turns can use one-time reporting permission in all sandbox modes. Mute settings still apply. [#105](https://github.com/Lyl101010/antigravity-codex-monitor/issues/105) [#106](https://github.com/Lyl101010/antigravity-codex-monitor/issues/106)

If a scheduled turn is running, a regular DSH follow-up waits up to 30 seconds for the same session to become idle. Monitor submits the follow-up once when the session is free. If the wait times out, the panel tells you that nothing was submitted. [#115](https://github.com/Lyl101010/antigravity-codex-monitor/issues/115)

### Installation and upgrades

Choose **Check for updates** in the panel or download only **`antigravity-codex-monitor-v2.8.12.zip`** for manual installation. The panel uses `monitor-update.json` to find the version and ZIP when GitHub temporarily limits update queries. You can skip that file.

Reload Monitor and the event sidecar after upgrading. If you use the desktop bridge, restart DSH Desktop as well.

### Acknowledgments

Thanks to [@Henghada](https://github.com/Henghada) for testing parallel tasks, subagents, project messages and DSH, and to [@luo1999-alter](https://github.com/luo1999-alter) for suggesting persistent personal rules and a dispatch policy switch.
