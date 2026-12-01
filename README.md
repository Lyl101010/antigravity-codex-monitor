# Antigravity Codex Monitor

**简体中文** · [English](./README.en.md)

[![Version](https://img.shields.io/badge/version-2.1.0-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Antigravity](https://img.shields.io/badge/Antigravity-2.x%20MCP%20App-C96442.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Zero Patch](https://img.shields.io/badge/Zero%20CDP%20%2F%20No%20ASAR-2E7D5B.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Antigravity Codex Monitor MCP server](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor/badges/score.svg)](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor)
[![Antigravity Codex Monitor publisher badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dpublisher%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)
[![Antigravity Codex Monitor trust badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dtrust%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)

在 Antigravity 右侧面板把任务交给本机的 Codex CLI 或 DeepSeek Harness（DSH），跟踪命令、文件变更和最终回复。同一对话可切换后续任务的执行器，历史记录保留每一轮实际的执行器、模型和思考强度。

## 2.0 的主要变化

- **执行进度。** Codex 用橙金色、DSH 用蓝色显示任务进度。面板根据任务描述、同类任务耗时和已执行的工作量调整节奏。开启自动跟随时，长命令列表的进度条会停在消息区顶部。任务完成后，进度条走满并短暂高亮，再显示结束总结。
- **按对话派单。** 新对话首次派单时，只检测到一个执行器就直接使用它；两个都可用时，在面板里选一次。同一对话后续沿用该选择。任务有固定编号，重复投递同一笔可取回原回执。每次确认只启动眼前这一笔。Git 写任务第一次建工作副本时，会带上所选目录中已修改、删除和新建的非忽略文件。后续派单沿用这份副本。未选项目时，同一对话的两种执行器共用一个临时工作目录。
- **实时查看执行。** 可展开正在运行的命令、工具输出、文件 Diff 和最终回复。PowerShell、代码和 Markdown 文件读取支持语法高亮，Diff 用红绿区分增删。浅色和深色都可使用，DSH 沿用蓝色标识。
- **核对模型和用量。** 分别展示派单方和执行方的实际模型与强度。可用时展开 token 总数、输入、输出和缓存命中。面板注明最近一次调用、本轮合计或会话累计。
- **下一笔 Codex 的速度。** 选择 Codex 时可将下一笔设为 Fast 或标准，或点「随配置」。开启时显示粒子动效，深色主题使用白色滑块和边框。选择 DSH 时收起速度控件，已保存的预设留给下一笔 Codex 任务。

安装契约见 [INSTALL_SKILL.md](./INSTALL_SKILL.md)。

## 界面预览

以下动图录自 v2.0.2 面板，使用示例任务。先看 Codex 的橙金色进度条，再看 DSH 如何在命令列表变长时把蓝色进度条留在顶部。任务完成后，进度条走满并短暂高亮，再显示总结。

![Codex 和 DSH 从执行、进度条吸顶到显示总结的动态演示](assets/demo.gif?v=2.0.2)

**Codex · 浅色模式**　登录表单已补齐焦点样式，正在运行键盘导航测试。

![浅色面板中 Codex 的橙金色任务进度条和键盘导航测试命令](assets/preview-light.png?v=2.0.2)

**DSH · 深色模式**　蓝色进度条下方可以看到焦点顺序检查的命令记录。

![深色面板中 DSH 的蓝色任务进度条和焦点顺序检查记录](assets/preview-dark.png?v=2.0.2)

*(本地也可直接用浏览器打开 `plugin/ui/app.html?demo=1` 或 `?demo=1&theme=dark` 离线体验交互式演示界面。)*

---

## 快速安装

### 环境要求
- **Google Antigravity 2.x** 桌面端
- 至少配置一个执行器。Codex 用户安装官方 Codex CLI 并登录；DSH 用户安装并配置可运行 `dsh headless` 的 DeepSeek Harness。
- **Python 3.10+**。在项目目录运行 `python -m pip install -r requirements.txt`，安装 MCP SDK 和当前 Python 版本读取 Codex 配置及 DSH 压缩历史所需的依赖。

自定义安装目录也可以派单。插件会检查 Codex 官方安装目录和 npm 的用户级全局前缀。Windows 还会读取安装记录及最新登记的 PATH，macOS 会向系统查询应用位置，Linux 会读取 XDG 应用启动项。运行 `python install.py doctor` 可以看到找到的 CLI 路径。对于手动解压、没有安装记录的便携版，可以在 Monitor MCP 的环境设置中把 `ANTIGRAVITY_MONITOR_CODEX_PATH` 或 `ANTIGRAVITY_MONITOR_DSH_PATH` 设为 CLI 文件的绝对路径。

Codex 默认由自己的 CLI 选择模型。如需只为监控派单固定型号，可在该 MCP 服务的环境中设置 `ANTIGRAVITY_MONITOR_CODEX_MODEL`。DSH 使用自己的模型配置。若需要使用 DSH Desktop 已保存的凭据，可自行开启 `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1`。首次安装默认使用工作区写权限，只读任务使用只读沙箱。

面板默认显示当前对话。选择“全部历史”可查其他项目及独立运行的 Codex。宽栏、窄栏都支持搜索旧任务，长任务可以按需展开更早记录。

运行中的 Codex 派单可以在执行明细里点“中止本单”并确认，也可以在插件目录运行 `python dispatch_log.py --cancel 派单编号`。外部取消或强制关闭启动器后，记录会更新为“已中止”。旧版直接启动的任务缺少进程标识，遇到“旧任务 · 状态待核实”时，先确认进程已退出，再用 `python dispatch_log.py --mark-ended 派单编号` 归档该记录。

已有安装可从新版目录运行 `python install.py install --force`，再运行 `python install.py verify`。等当前任务完成后，重新加载 Antigravity 的 Monitor MCP 服务或重启 Antigravity。安装器沿用可用的原 Python 环境、MCP 设置和工作区命名设置。派单历史和每个对话的执行器选择保存在插件目录之外。验收会用实际 MCP 配置检查面板，并确认至少一个执行器能返回版本。只验收面板可用 `python install.py verify --panel-only`。

在尚无首次提交的 Git 仓库里派发写任务需要 Git 2.42 或更高版本。插件把已跟踪的文件和未被 Git 忽略的素材复制到独立工作树。

### 方式一：复制引导词发给你的 AI Agent 一键安装（推荐）

> **复制发给 Antigravity**：  
> 请帮我克隆 `https://github.com/Lyl101010/antigravity-codex-monitor.git`，阅读仓库内的 `INSTALL_SKILL.md`，然后依次执行 `python install.py doctor --json`（如缺少 `mcp` 请提示安装）、`python install.py install --json` 和 `python install.py verify --json` 完成部署验收。

### 方式二：手动命令行安装

```bash
git clone https://github.com/Lyl101010/antigravity-codex-monitor.git
cd antigravity-codex-monitor
python -m pip install -r requirements.txt

# 1. 检查 Python（含 mcp）与 Codex CLI 环境
python install.py doctor

# 2. 安装自包含插件至 ~/.gemini/config/plugins/antigravity-codex-monitor
python install.py install

# 3. 真实 MCP stdio 握手验收
python install.py verify
```

*(macOS / Linux 若默认命令为 `python3`，将上述 `python` 替换为 `python3` 即可。)*

### 可选：让 Antigravity 默认自动委派杂活给 Codex
如果你想让 Antigravity 遇到写脚本、重构、补单测等机械任务时自动调用 Codex 并弹出面板，可以将 [`examples/codex-delegation-rule.md`](./examples/codex-delegation-rule.md) 复制到 `~/.gemini/config/rules/`。

### 一键卸载
```bash
python install.py uninstall
```
仅删除插件安装目录，绝不触碰 `~/.codex/` 中的历史会话或你的项目代码。

---

## 工作原理

```mermaid
flowchart LR
  User["用户"] --> AG["Antigravity (架构规划 / 审阅 / 验收)"]
  AG -- "带对话 ID 提交任务" --> Server["监控面板与派单服务"]
  Server -- "选择 Codex" --> Codex["codex exec"]
  Server -- "选择 DSH" --> DSH["DeepSeek Harness headless"]
  Codex -- "本地会话记录" --> Server
  DSH -- "工具调用与结果事件" --> Server
  Server -- "每 0.8 秒同步" --> UI["Antigravity 右侧栏"]
```

---

## 目录结构

```text
antigravity-codex-monitor/
├── install.py                       # 跨平台生命周期 CLI (doctor / install / verify / uninstall)
├── INSTALL_SKILL.md                 # AI Agent 自动部署契约
├── plugin/                          # 自包含 Antigravity 原生插件包
│   ├── plugin.json                  # 插件清单与快捷提示
│   ├── server.py                    # MCP 服务端 (open_codex_monitor / get_codex_state)
│   ├── dashboard_server.py          # 纯标准库本地会话解析与指纹引擎
│   ├── assets/logo.svg              # 原创 SVG 图标
│   ├── ui/app.html                  # 预编译单文件前端 (安装无需 Node.js)
│   ├── scripts/
│   │   ├── run-codex.ps1            # Windows PowerShell 派单封装
│   │   └── run-codex.sh             # macOS / Linux Bash 派单封装
│   └── skills/
│       └── codex-worker/SKILL.md    # 内嵌跨平台派单 Skill
├── ui-src/                          # 前端源码 (TypeScript + esbuild，供二次开发)
├── examples/
│   └── codex-delegation-rule.md     # 可选全局协作规则模板
├── assets/                          # 脱敏演示截图
└── tests/
    └── test_monitor.py              # 单元测试
```

---

## 本地数据与权限

派单记录、会话选择、命令输出和用量统计存放在用户本机。MCP 面板通过本地服务读取这些记录，启用可选的 HTTP 预览时绑定到 127.0.0.1。执行任务的 CLI 使用用户已经配置的模型提供商和凭据。

默认写任务使用工作区沙箱。需要在受控环境中为写任务开放完整文件访问时，可在监控服务的环境中设置 `ANTIGRAVITY_MONITOR_WRITE_SANDBOX=full-access`。只读派单继续使用只读沙箱。


---

## 贡献与前端二次开发

如果你需要修改前端样式或交互逻辑：

```bash
cd ui-src
npm install
npm run build   # 重新编译生成 plugin/ui/app.html
cd ..
python -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
