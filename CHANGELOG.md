# 更新日志 / Changelog

[v2.8.11](https://github.com/Lyl101010/antigravity-codex-monitor/releases/tag/v2.8.11) | [历史版本 / Earlier releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases)

## 简体中文

### 换个聊天继续原会话，自己选谁收回执

同一项目里，打开「续接原生会话」或回复已有派单，就能从另一个聊天继续 Codex 或 DSH 会话。新聊天没有派过单、项目没有绑定文件夹也可以。面板会显示当前归属、项目目录和近期活动。第一次续接无需额外确认归属，仍会核对项目和目录。续接 Codex 前，请先退出占用该会话的其他 CLI，包括正在等待输入的终端。

假设你从聊天 B 继续聊天 A 的任务。选「继续发到原对话」，A 仍然收件。选「切换到当前对话」，本次回执和后续通知就发给 B。之后还可以切回 A。已排队的提醒保留原收件人。

### DSH 定时结果回到原派单，通知可以只开一次

定时检查没有主动提醒时，也能在原派单里看到回答。DSH 桌面端和常驻 SDK 都支持。原宿主退出后，可用的另一端能接续指向当前会话的 `this_session` 计划。独立会话计划仍由创建它的宿主执行。创建失败时可根据具体原因修正时间参数。若结果不明，请先在「DSH 管理 → 通知与定时」中核对计划，再决定是否重试。

只想让本次派单发通知，可以用 `notify_mode="session"` 打开授权窗口并选「仅本次」。旧的 `turn` 参数值已停用。主动通知可唤醒聊天，也可只留记录。长通知会附上全文。**撤销通知后，计划仍会运行并消耗额度。** 要结束检查，请单独停止计划。

### 普通任务和 Goal 任务都能审批，也能限范围代批

DSH 默认等你亲自决定。在「DSH 管理 → 审批」中明确授权后，可委托新建报告、新建文本文件、编辑指定文本或替换文件内容。你可以限制目录、扩展名、大小、次数和有效期，随时接管、撤销或查看记录。超时或授权失效会转回人工。删除、执行命令、联网和完全访问不能代批。

### 直接指定本次用的模型，保留常用设置

派单或续派时明确传入 `codex_model` 或 `dsh_model`，发起聊天会自动为对应执行器开启「自定义」。指定型号只用于这一单。省略参数时沿用面板默认值。

### 安装与升级

使用旧版只读巡检的用户，请在升级前先暂停巡检。可以在面板里点「检查更新」，也可以下载 `antigravity-codex-monitor-v2.8.11.zip` 手动安装。升级后请重载 Monitor 和事件服务。使用 DSH 桌面桥接时，请重启 DSH。确认旧巡检已经停止后，再在面板确认转换。

### 致谢

感谢 [@Henghada](https://github.com/Henghada) 对比桌面端和常驻 SDK 的实测结果，提供定时与通知的失败案例 [#98](https://github.com/Lyl101010/antigravity-codex-monitor/issues/98)，指出 Goal 审批和委托审批的缺口 [#99](https://github.com/Lyl101010/antigravity-codex-monitor/issues/99)，定位静默结果缺失 [#101](https://github.com/Lyl101010/antigravity-codex-monitor/issues/101)，并用跨聊天续接 [#102](https://github.com/Lyl101010/antigravity-codex-monitor/issues/102) 和指定模型 [#103](https://github.com/Lyl101010/antigravity-codex-monitor/issues/103) 的具体例子说明期望的行为。

## English

### Resume a session in another chat and choose who gets the receipt

Use **Resume a native session** or reply to an existing task to continue a Codex or DSH session in another chat in the same project. This works even for a new chat or a project without a linked folder. The panel shows the current owner, project directory and recent activity. Monitor still checks the project and directory, but no longer prompts you to confirm initial ownership. Before resuming Codex, exit any other CLI using the session, including one waiting at a prompt.

If you continue a task from chat A in chat B, choose **Keep sending to** to leave delivery with A. Choose **Switch to this chat** to send this receipt and future notifications to B. You can switch back later. Queued alerts keep their original recipients.

### See silent DSH results and allow notifications for one turn

Scheduled replies appear in the original task even when DSH sends no alert. This works with both DSH Desktop and the resident SDK. If the original host exits, the other available host can take over `this_session` schedules. Independent targets stay on their original host. Schedule errors now explain which inputs need attention. If creation was interrupted, check **DSH controls → Schedules** before retrying.

For one-time access, request `notify_mode="session"` and choose **This turn** in the dialog. This replaces the old `turn` value. Notifications can wake the chat or just create a record. Long messages include the full text as an attachment. **Revoking notifications leaves schedules running and using quota.** Stop the schedule separately to end the checks.

### Review regular and Goal tasks or delegate specific file changes

DSH asks you by default. In **DSH controls → Approvals**, you can explicitly delegate new reports, file creation, literal edits or whole-file replacements. Limit the folder, extensions, size, uses and duration. Take over, revoke access or review the history at any time. Timeouts and expired grants return to human review. Deletion, commands, network access and full access cannot be delegated.

### Pick a model for one task without replacing your saved model

Passing `codex_model` or `dsh_model` on a task or follow-up enables **Customize** for that executor in the sending chat. The named model applies only to that task. Omit the parameter to use the panel default.

### Installation and upgrades

Pause legacy read-only watches before upgrading. Use **Check for updates** in the panel or download `antigravity-codex-monitor-v2.8.11.zip` for manual installation. Reload Monitor and its event sidecar after upgrading. Restart DSH if you use the desktop bridge. Confirm legacy watches have stopped before approving conversion in the panel.

### Acknowledgments

Thanks to [@Henghada](https://github.com/Henghada) for comparing Desktop and the resident SDK, documenting schedule and notification failures [#98](https://github.com/Lyl101010/antigravity-codex-monitor/issues/98), identifying gaps in Goal and delegated approvals [#99](https://github.com/Lyl101010/antigravity-codex-monitor/issues/99), tracing missing silent results [#101](https://github.com/Lyl101010/antigravity-codex-monitor/issues/101), and showing how cross-chat sessions [#102](https://github.com/Lyl101010/antigravity-codex-monitor/issues/102) and explicit model selection [#103](https://github.com/Lyl101010/antigravity-codex-monitor/issues/103) should work in practice.
