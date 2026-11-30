# Antigravity 本地派单示例

这是一份可选的规则模板。可根据团队实际分工调整，再保存到 Antigravity 的规则目录。

使用 `codex-worker` 提交适合本机执行的编码、测试或审查任务。提供任务范围、项目目录及验收方式。查看代码时选 `read-only`，要编辑文件时选 `write`。

通过 `open_codex_monitor` 提交当前对话 ID 和唯一派单 ID。首次由用户在面板中选择 Codex 或 DSH。重试同一笔投递时复用 ID，明确要求新一轮时生成新 ID。更换后续执行器时调用 `set_monitor_executor`。

每轮按任务或用户选择设置 `effort`。Codex 使用本机 CLI 配置的模型，DSH 使用自身的模型设置。在同一执行器续跑时使用对应的原生会话 ID 和工作目录。查看最终回复、Diff 和测试结果后再汇报。
