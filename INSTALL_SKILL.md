---
name: install-antigravity-codex-monitor
description: Automated deployment, verification, and uninstallation contract for the Antigravity Codex Monitor native MCP App plugin (Windows, macOS, Linux).
---

# Antigravity Codex Monitor — AI Agent 部署契约

本文件面向执行自动安装的 AI Agent（Antigravity / Claude Code / Codex / Cursor 等）。仓库内已预编译单文件前端 `plugin/ui/app.html`，**最终用户安装全程无需 Node.js / npm**，只需 Python 3.10+（含 `mcp` 包）与至少一个可用的本机执行器（Codex CLI 或 DeepSeek Harness）。

[English installation guide](./INSTALL_SKILL.en.md)。安装提示默认使用中文，添加 `--lang en` 可查看英文提示。面板语言可安装后单独切换。

## Step 1：前置环境诊断

在 macOS 或 Linux 遇到 `externally-managed-environment` 时，运行 `python3 -m venv ~/.local/share/antigravity-monitor/venv` 并使用该环境的 `bin/python` 完成依赖安装、体检、安装和验收。保留该解释器供 Monitor 启动。

在仓库根目录执行：

```bash
python3 install.py doctor --json
# Windows 若 python3 不可用，改用 python 或 py -3：
python install.py doctor --json
```

重点检查输出字段：
1. `python`：探测可用的 Python 解释器及 `mcp` 版本，支持 `mcp` 1.x（`FastMCP`）和 2.x（`MCPServer`）。
   - 若为 `null`：引导用户在目标 Python 环境中在仓库目录执行 `python -m pip install -r requirements.txt`（或指定已装好 `mcp` 的解释器路径 `--python "<path>"`），不要强行写入不可用的解释器。
若 `major_upgrade` 有值，单独向用户说明当前版本、目标版本以及 DSH 是 2.x 新增的可选执行器。只使用 Codex 的用户可以照常升级。首次安装和 2.x 内的小更新不显示这个跨版提醒。

2. `codex` 和 `dsh` 分别表示检测到的可执行文件路径。安装并配置要使用的执行器。首次派单会直接使用唯一检测到的执行器，两者都可用时才弹出选择框。
   自定义安装会按系统安装记录和 npm 全局前缀检测。若便携版仍未找到，可在 Monitor MCP 环境中设置对应的 `ANTIGRAVITY_MONITOR_CODEX_PATH` 或 `ANTIGRAVITY_MONITOR_DSH_PATH`，值为 CLI 文件的绝对路径。
   - **Windows 找不到 `codex` 时提醒**：若 `doctor` 未检测到可用 Codex（例如只安装了桌面端），引导安装独立 Codex CLI（`powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"` 或 `npm install -g @openai/codex`）；插件复用本机 Codex 登录态，可用 `codex login status` 检查，未登录时引导运行 `codex login`。
3. `standalone_skill_conflict` 为 `true` 时，安装器会保留已有的独立 `codex-worker` 并跳过同名兼容入口。Monitor 派单统一使用内置的 `monitor-dispatch`。若用户有自定义派单规则引用旧名称，提示更新该引用。

Python 3.10 至 3.13 读取压缩日志需要 `backports.zstd`。在选定的解释器中执行 `python -m pip install -r requirements.txt` 可安装全部依赖。安装器也会检查压缩日志模块，并在缺少时用同一解释器补装。

## Step 2：安装插件

```bash
python install.py install --json
# 如需显式指定 Python 解释器或目标目录：
python install.py install --python "<PYTHON_EXE_PATH>" --json
```

v2.1.1 起可直接在面板点「更新到 v…」。较早的版本用安装器升级一次即可启用。升级已有安装时从新版目录运行 `python install.py install --force`，再运行 `python install.py verify`。验收会加载已安装插件的环境设置并确认至少一个执行器可以启动。只验收面板可用 `python install.py verify --panel-only`。沿用可用的原 Python、MCP 设置和工作区命名设置。在 Antigravity App 标准目录升级时，安装器会启用 Monitor 自己的 followup sidecar，首单会等待服务就绪。此前明确指定定时跟进或关闭 sidecar 的设置会保留。MCP 连接名固定为 `monitor`。升级返回后，可直接在原聊天派第一单。

安装器会：
- 将自包含插件目录 `plugin/` 安装至 `~/.gemini/config/plugins/antigravity-codex-monitor/`；
- 生成指向已验证 Python 绝对路径的 `mcp_config.json`（不写死任何开发者个人路径）；
- 根据解释器和目标目录写入插件自己的 `hooks.json`。默认安装位置检测到 DSH 桌面配置时，会在该配置的 `profiles/desktop/cordis.patch.yml` 登记工作区分组。
- 在 macOS / Linux 下自动为 `scripts/run-codex.sh` 赋予可执行权限。

## Step 3：真实 MCP 握手验收

```bash
python install.py verify --json
```

确认返回：
- `"verified": true`
- `"html_bytes"` > 0 且小于 10 MiB
- `tools` 列出实际握手取得的工具，包括 `open_codex_monitor`、`get_codex_state`、`get_dispatch_status`、`continue_monitor_dispatch`、`steer_monitor_dispatch`、`reply_to_monitor_question`、`cancel_monitor_dispatch`、`list_codex_models`、`list_dsh_models`、`set_monitor_executor`，以及模型配置、历史分页与面板更新工具。

## Step 4：启用与交付指引

- Antigravity 会自动发现 `~/.gemini/config/plugins/antigravity-codex-monitor/`（如果当前运行会话尚未加载新 MCP 工具，引导用户刷新 MCP Servers 或重开一个新对话）。
- 若检测到本机已安装 `dsh`，在交付时顺带提示用户：若本机 `dsh headless` 已可直接运行则无需额外配置；若只在 DSH 桌面端保存过 API Key，可征得用户同意后在 `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json` 中启动 `server.py` 的 MCP 服务的 `env` 里添加 `"ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"`（保留其余字段）并重载 Monitor MCP，密钥仍由 DSH 自行读取。
- 在回复中可附上插件管理链接 `[antigravity-codex-monitor](customization://antigravity-codex-monitor)`。启用插件后默认主动派单规则即生效。需要自定义分工时，可复制 `examples/codex-delegation-rule.md` 到 `~/.gemini/config/rules/` 后编辑。

## 卸载

```bash
python install.py uninstall --json
```

卸载会移除插件文件和 Monitor 在 DSH 桌面配置中登记的分组。配置在插件目录内的执行器数据会保留。
