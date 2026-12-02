# Antigravity Codex Monitor

**简体中文** · [English](./README.en.md)

[![Version](https://img.shields.io/badge/version-2.1.4-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Antigravity](https://img.shields.io/badge/Antigravity-2.x%20MCP%20App-C96442.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Zero Patch](https://img.shields.io/badge/Zero%20CDP%20%2F%20No%20ASAR-2E7D5B.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Antigravity Codex Monitor MCP server](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor/badges/score.svg)](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor)
[![Antigravity Codex Monitor publisher badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dpublisher%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)
[![Antigravity Codex Monitor trust badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dtrust%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)

> **别再盲猜后台 CLI 在干嘛了。**  
> 在 **Google Antigravity** 右侧栏里，把编码、重构、跑测试的活直接派给本机 **Codex CLI** 或 **DeepSeek Harness（DSH）**，像看直播一样盯着它敲命令、改 Diff、跑进度条和算 Token。

任务状态从本机只读获取（0.8 秒同步），**不额外消耗模型额度**；走原生 MCP App 规范，**不改 `.asar`、不搞 CDP 注入**，Antigravity 客户端怎么升级都照样稳。

> 🤖 想让 AI 直接帮你装？看 [`INSTALL_SKILL.md`](./INSTALL_SKILL.md) 或直接跳到下方 [复制一句话一键安装](#方式一让-antigravity-帮你一键装推荐)。

---

## 长什么样？先看一眼

下面录自 v2.0.2 面板示例：先看 **Codex** 的橙金色火花进度条，再看 **DSH** 的蓝色进度条如何在命令刷屏时稳稳吸顶，跑完拉满高亮后直接出总结。

![Codex 和 DSH 从执行、进度条吸顶到显示总结的动态演示](assets/demo.gif?v=2.0.2)

### ☀️ Codex · 暖纸浅色模式
顶部一键切换下一单执行器和 **Codex Fast** 开关，下方实时展示命令状态与橙金色进度条。

![浅色面板中 Codex 的橙金色任务进度条和键盘导航测试命令](assets/preview-light.png?v=2.0.2)

### 🌙 DSH · 深色书卷模式
切到 DeepSeek Harness 后自动换上蓝色主题，实时跟进每一条检查命令。

![深色面板中 DSH 的蓝色任务进度条和焦点顺序检查记录](assets/preview-dark.png?v=2.0.2)

> 💡 **还没装也想先点着玩？** 克隆或下载仓库后，直接用浏览器打开 `plugin/ui/app.html?demo=1`（深色模式加 `&theme=dark`），离线就能体验交互面板。

---

## 2.x 都有哪些好用功能

- **Codex & DSH 双执行器，想用谁就切谁**  
  电脑上只装了 Codex 或只装了 DSH？新对话第一单**不弹窗，直接开跑**。两个都装了？首单挑一次，同一对话后面自动记住，随时也能在面板顶部切下一单交给谁。
- **会自己算节奏的双色进度条**  
  Codex 橙金火花、DSH 蓝色扫光，根据任务描述、同类历史耗时和实时工作量估算节奏。开着「自动跟随」，命令列表滚再长，进度条都会吸顶停在眼前；任务跑完拉满提亮，再放出总结。
- **命令、代码、红绿 Diff 一目了然**  
  随时展开正在跑的命令、PowerShell、代码/Markdown 读取与文件 Diff（自带语法高亮与红绿增删标记）。还能核对派单方与执行方的真实模型、思考强度，以及输入/输出 Token 和缓存命中。
- **Codex 专属 Fast 速度开关**  
  选 Codex 时，顶部能单独给下一笔任务设「Fast」「标准」或「随配置」（开启时带粒子动效）；切去 DSH 会自动收起控件，但帮你留着原来的 Codex 预设。
- **按对话隔离，不串场、能全局搜（v2.1）**  
  面板默认只看当前对话的任务，哪怕多个对话复用了同一条 Codex 会话也不会混在一起。想跨项目翻旧账，或者看终端里单独跑的 Codex，切到「全部历史」就行，宽栏窄栏都能搜，长任务按需往前翻。
- **写任务自动开安全副本，本地未提交改动也带走（v2.1）**  
  Git 项目的写任务会自动建隔离工作副本，**而且第一次建副本时会把你本地没 commit 的修改、删除和未忽略的新文件一并带进去**，不用为了派单先凑一个临时提交（还没做过首次 commit 的仓库需 Git 2.42+）。没选项目时，同一对话的 Codex 和 DSH 共用一个临时工作目录。
  如果 Antigravity 找不到 Git，或 Git 无法读取仓库，写任务会在启动前停下。恢复 Git 后可用同一派单编号重试。普通文件夹和只读任务可以在未安装 Git 的机器上使用。
  所选目录里的 Git 子模块从本机复制，并带上模块里的未提交文件。若插件提示某个子模块尚未就绪，请在原项目初始化提示中的模块，再用原派单编号重试。
- **确认不误触，跑偏了随时「中止本单」（v2.1）**  
  弹窗确认一次只启动眼前这一单，其他待选任务继续排队，重复确认只返原回执。任务跑偏了直接在明细里点「中止本单」叫停，外部强关也会自动收尾更新状态，不再永远卡在“执行中”。

### 按任务难度自动匹配思考强度

内置的 `codex-worker` 调度策略会按任务轻重自动分配思考档位，不用每次手动改全局配置（用户手动指定时优先听你的）：

| 思考档位 | 适合做什么 | 体验效果 |
| :--- | :--- | :--- |
| `low` | 批量重命名、格式化、固定样板 | 最快，最省额度 |
| `medium`（默认） | 日常脚本、补单测、单模块修 Bug | 速度与一次通过率平衡 |
| `high` | 多文件重构、疑难排错、训练/评测流水线 | 少走弯路、少返工 |
| `xhigh` | 核心算法、安全鉴权、复杂并发 | 最高推理深度 |

---

## 快速安装（新用户）

### 装之前确认 3 件事
1. **Google Antigravity 2.x** 桌面端
2. **Python 3.10+**（前端已预编译为单文件，**不需要装 Node.js**）
3. **至少装好一个执行器**：官方 **Codex CLI**（已登录）或 **DeepSeek Harness**（已配置好可运行 `dsh headless`）

> 💡 **Codex 桌面端 & 登录常见疑问**：
> - **Windows 用户**：先运行 `python install.py doctor`。如果没有检测到可用的 Codex（例如只装了桌面端），再安装一份独立 Codex CLI（二选一）：
>   - 免 Node.js 官方脚本：`powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"`
>   - 或用 npm：`npm install -g @openai/codex`
> - **macOS 用户**：官方 `Codex.app` 通常自带内置 CLI，插件会自动扫到。
> - **在哪里登录？** 插件本身**不用登录**，直接复用本机 Codex 登录态（与桌面端共用）。终端跑 `codex login status` 可查状态；未登录时跑 `codex login` 完成登录即可。
> - **自定义路径**：插件会自动扫描 Codex 官方目录、npm 全局目录、Windows 安装记录与最新 PATH、macOS 应用位置和 Linux XDG 启动项；手动解压的便携版见下方「进阶配置」。

### DSH（DeepSeek Harness）凭据与环境配置（按你的使用方式选一种）

- **情况 A：本机已通过系统环境变量或全局配置跑通 `dsh headless`**（不是仅写在被 Git 忽略的项目 `.env` 里）  
  无需任何额外设置，装好插件即可直接派单。

- **情况 B：只在 DSH 桌面端里保存过 API Key**  
  默认不会读取桌面端凭据。先安装插件，再打开 `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`：已有 `env` 就在里面加一行 `"ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"`；没有就在 `monitor` 下新建 `env`（如下方结构），保存后重载 Monitor MCP（或重启 Antigravity）即可：

  ```json
  "monitor": {
    "...": "...",
    "env": {
      "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"
    }
  }
  ```

  > **懒得手动改 JSON？** 直接把下面这句话发给 Antigravity：  
  > `请帮我在 ~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json 的 mcpServers.monitor.env 中添加 "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"（保留其他已有字段），改完告诉我。`

  密钥全程由 DSH 自己的凭据服务读取，无需填进插件里；以后通过面板一键更新或手动覆盖升级，这项设置都会自动保留。

- **情况 C：安装后提示找不到 DSH（便携版 / 非默认路径）**  
  先运行 `python install.py doctor` 查看探测结果。如果是手动解压的便携版，在同一份 `mcp_config.json` 的 `env` 里添加 `"ANTIGRAVITY_MONITOR_DSH_PATH": "你的 dsh 可执行文件绝对路径"`，重载 Monitor MCP 即可。

### 方式一：让 Antigravity 帮你一键装（推荐）

直接把下面这段话复制发给 Antigravity，它会自动完成克隆、环境体检、安装和真实握手验收：

> 请帮我克隆 `https://github.com/Lyl101010/antigravity-codex-monitor.git`，阅读仓库内的 `INSTALL_SKILL.md`，然后依次执行 `python -m pip install -r requirements.txt`、`python install.py doctor --json`、`python install.py install --json` 和 `python install.py verify --json` 完成部署验收。

### 方式二：手动命令行安装

如果 pip 提示 `externally-managed-environment`，先运行 `python3 -m venv ~/.local/share/antigravity-monitor/venv`，再运行 `. ~/.local/share/antigravity-monitor/venv/bin/activate`，然后在同一终端执行安装步骤。保留这个虚拟环境，Monitor 会使用其中的 Python。

你既可以 `git clone` 仓库，也可以去 [Releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest) 下载最新版 `.zip` 解压后，在目录里跑下面几条命令：

```bash
git clone https://github.com/Lyl101010/antigravity-codex-monitor.git
cd antigravity-codex-monitor

# 1. 安装 Python 依赖（MCP SDK 及解析所需库）
python -m pip install -r requirements.txt

# 2. 体检一下 Python 和本机执行器（Codex / DSH）
python install.py doctor

# 3. 安装插件到 ~/.gemini/config/plugins/antigravity-codex-monitor
python install.py install

# 4. 真实 MCP 握手与执行器验收
python install.py verify
```

*(macOS / Linux 如果默认命令是 `python3`，把上面的 `python` 换成 `python3`；只想先验收面板不测执行器，可以把最后一步换成 `python install.py verify --panel-only`。)*

### 在 Antigravity 中重启 Monitor MCP

首次安装、更新插件或修改 MCP 配置后，按下面的步骤让更改生效。

1. 在 Antigravity 主窗口的左侧栏点 **Customizations（自定义）**，再点 **Installed（已安装）**。
2. 向下找到 **MCP Servers**，在列表中找到 `antigravity-codex-monitor_monitor`。
3. 点这一行右侧的 **⋮**，选择 **Restart（重启）**。等服务重新连接，再打开 Monitor 面板。

如果列表里找不到这项服务，完全退出 Antigravity 再打开即可。[Antigravity 官方操作说明](https://antigravity.google/docs/mcp?app=antigravity)

---

## 更新 Monitor

从 v2.1.1 起，打开面板时会自动向本项目的 GitHub Releases 查询最新正式版。面板持续打开时每 6 小时再查一次，短时间内重复打开会合并查询。也可以手动检查，宽屏点顶栏的「检查更新」，窄侧栏点「⋯」里的「检查版本更新」。发现新版后，点「更新到 v…」才会下载安装包。有任务在跑时会等待，关闭面板或点「取消等待」可取消这次等待。安装成功后，按[重启 Monitor MCP 的步骤](#在-antigravity-中重启-monitor-mcp)加载新版。断网时仍可照常查看本机任务。

### 从 v1.x 或 v2.0.0–v2.1.0 首次升级

**从 1.x 升级是一次大版本更新。** 2.x 新增 DeepSeek Harness（DSH），仍然可以继续只用 Codex。装了两个执行器时，可按对话选择执行器。新版安装器会在替换旧版前单独提醒，升级后的面板也会显示这项变化，点「知道了」即可关闭。

旧版用户用下方任一种方式升到 v2.1.1 或更新版本，之后即可在面板中更新。

**放心覆盖升级，不用删旧版：** 你的派单历史、对话记住的执行器、原来配好的 Python 环境、MCP 环境变量和工作区命名都会自动保留。建议等手里正在跑的任务完成后再重启面板。

### 懒人法：直接让 Antigravity 帮你升级
> 请帮我把 `antigravity-codex-monitor` 更新到最新版本（下载最新 Release 或在本地仓库 `git pull`），在目录里依次执行 `python -m pip install -r requirements.txt`、`python install.py install --force` 和 `python install.py verify`，完成后告诉我结果。

### 手动升级（3 条命令）
去 [最新 Release](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest) 下载 zip 并解压（或者在之前 clone 的仓库目录执行 `git pull`），在目录里运行：

```bash
python -m pip install -r requirements.txt
python install.py install --force
python install.py verify
```

验收通过后，按[重启 Monitor MCP 的步骤](#在-antigravity-中重启-monitor-mcp)加载新版。

---

## 进阶玩法与常用配置

### 可选：让 Antigravity 遇到杂活自动派单
想让 Antigravity 碰到写脚本、重构、补单测等任务时自动调起 Codex / DSH 并弹出监控面板？把 [`examples/codex-delegation-rule.md`](./examples/codex-delegation-rule.md) 复制到 `~/.gemini/config/rules/` 即可。

<details>
<summary><strong>🛠️ 环境变量、便携版 CLI 路径与手动中止/归档命令（点击展开）</strong></summary>

可在已安装插件目录 `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json` 的 `mcpServers.monitor.env` 中按需添加以下环境变量（改完重载 Monitor MCP 生效）：

| 环境变量 | 作用 | 默认行为 |
| :--- | :--- | :--- |
| `ANTIGRAVITY_MONITOR_CODEX_PATH` | 手动指定便携版 Codex CLI 的绝对路径 | 自动扫描 PATH 与常见安装目录 |
| `ANTIGRAVITY_MONITOR_DSH_PATH` | 手动指定便携版 DSH CLI 的绝对路径 | 自动扫描 PATH 与常见安装目录 |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL` | 仅为监控派单固定某个 Codex 模型 | 跟随本机 Codex CLI 默认配置 |
| `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1` | 允许复用 DSH Desktop 已保存的登录凭据 | 默认关闭，按需开启 |
| `ANTIGRAVITY_MONITOR_WRITE_SANDBOX=full-access` | 在受控环境中为写任务开放完整文件系统访问 | 默认 `workspace-write`（只读任务始终保持 `read-only`） |

**命令行手动中止 / 归档旧记录**（在插件安装目录执行）：
- 中止运行中的 Codex 派单：`python dispatch_log.py --cancel <派单编号>`（也可直接在面板执行明细里点「中止本单」）
- 归档旧版留下的「旧任务 · 状态待核实」记录：确认对应进程已退出后运行 `python dispatch_log.py --mark-ended <派单编号>`

</details>

### 一键卸载
```bash
python install.py uninstall
```
只删除插件安装目录，绝不碰 `~/.codex/` 里的历史会话或你的任何项目代码。

---

## 背后是怎么跑的？

```mermaid
flowchart LR
  User["你"] --> AG["Antigravity（统筹规划 / 审阅 / 验收）"]
  AG -- "带对话 ID 派单" --> Server["Monitor MCP 服务"]
  Server -- "选 Codex" --> Codex["codex exec"]
  Server -- "选 DSH" --> DSH["DeepSeek Harness headless"]
  Codex -- "本地会话日志" --> Server
  DSH -- "工具调用与结果流" --> Server
  Server -- "每 0.8 秒同步" --> UI["Antigravity 右侧监控面板"]
```

- **Monitor 仅在本机保存监控记录**：派单记录、执行器选择、命令输出与用量统计全部存在本地；启用可选本地网页预览时仅绑定 `127.0.0.1`。执行器按自身设置与模型服务通信。

<details>
<summary><strong>📂 仓库目录结构（点击展开）</strong></summary>

```text
antigravity-codex-monitor/
├── install.py                       # 跨平台安装器 (doctor / install / verify / uninstall)
├── requirements.txt                 # Python 依赖清单
├── INSTALL_SKILL.md                 # AI Agent 一键部署契约
├── plugin/                          # 自包含 Antigravity 原生插件包
│   ├── plugin.json                  # 插件清单与快捷提示
│   ├── server.py                    # MCP 服务端（派单、状态同步、中止与切换）
│   ├── dashboard_server.py          # 本地会话解析、日志流与指纹引擎
│   ├── routing.py                   # 对话级执行器路由与派单去重
│   ├── dispatch_worker.py           # 跨平台派单调度器
│   ├── dispatch_workspace.py        # Git 工作副本与临时工作目录管理
│   ├── dispatch_log.py              # 派单状态维护、中止与归档工具
│   ├── executables.py               # 跨平台 Codex / DSH 路径自动探测
│   ├── ui/app.html                  # 预编译单文件前端（用户安装无需 Node.js）
│   ├── scripts/                     # 启动监督脚本与跨平台封装 (ps1 / sh / py / mjs)
│   └── skills/codex-worker/SKILL.md # 内嵌跨平台派单 Skill
├── ui-src/                          # 前端源码 (TypeScript + esbuild，供二次开发)
├── examples/
│   └── codex-delegation-rule.md     # 可选全局自动委派规则模板
├── assets/                          # 演示动图与深浅色截图
└── tests/                           # 自动化测试套件
```

</details>

---

## 参与贡献与前端二次开发

想自己改面板配色或加新交互？前端源码在 `ui-src/` 下：

```bash
cd ui-src
npm install
npm run build   # 重新打包生成单文件 plugin/ui/app.html
cd ..
python -m unittest discover -s tests -v
```

## License

[MIT](./LICENSE)
