# Antigravity Codex Monitor

**简体中文** · [English](./README.en.md)

面板首次打开时默认使用简体中文。在窄侧栏点 **⋯ → Language / 语言**，宽面板点主题按钮旁的 **Language / 语言**，即可切换英文。语言选择对本机各对话生效，升级后保留。

[![Version](https://img.shields.io/badge/version-2.6.0-3D6470.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Antigravity](https://img.shields.io/badge/Antigravity-2.x%20MCP%20App-C96442.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-4B5563.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![Zero Patch](https://img.shields.io/badge/Zero%20CDP%20%2F%20No%20ASAR-2E7D5B.svg)](https://github.com/Lyl101010/antigravity-codex-monitor)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Antigravity Codex Monitor MCP server](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor/badges/score.svg)](https://glama.ai/mcp/servers/Lyl101010/antigravity-codex-monitor)
[![Antigravity Codex Monitor publisher badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dpublisher%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)
[![Antigravity Codex Monitor trust badge](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fplugin%3Fslug%3Dlyl101010%252Fantigravity-codex-monitor%26metric%3Dtrust%26style%3Dflat)](https://hol.org/registry/plugins/lyl101010%2Fantigravity-codex-monitor)

> **别再盲猜后台 CLI 在干嘛了。**  
> 在 **Google Antigravity** 右侧栏里，把编码、重构、跑测试的活直接派给本机 **Codex CLI** 或 **DeepSeek Harness（DSH）**，像看直播一样盯着它敲命令、改 Diff、跑进度条和算 Token。

任务状态从本机只读获取（0.8 秒同步），**面板刷新不额外消耗模型额度**；走原生 MCP App 规范，**不改 `.asar`、不搞 CDP 注入**，Antigravity 客户端怎么升级都照样稳。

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
  电脑只装了 Codex 或只装了 DSH？新对话首单**不弹窗，直接开跑**。两个都装了？首单挑一次，同一对话后面自动记住，随时在顶部一键切换下一单用谁。两种执行器默认以完全访问运行写任务，可访问工作区以外的文件。只读派单使用只读权限。
- **会自己算节奏的双色进度条**  
  Codex 橙金火花、DSH 蓝色扫光，结合任务描述、同类历史耗时和实时工作量估算节奏。开着「自动跟随」，命令列表滚再长，进度条都会稳稳吸顶；任务跑完拉满提亮，再放出总结。
- **命令、代码、红绿 Diff 与用量一目了然**  
  随时展开正在跑的命令、PowerShell、代码/Markdown 读取与文件 Diff（自带语法高亮与红绿增删标记），还能核对派单方与执行方的真实模型、思考强度，以及输入/输出 Token 和缓存命中。日志较长时，面板会标出尚未显示的派单内容或答复。点击「查看完整」即可读到末尾。
- **Codex 双模式选模：默认稳走配置，按需解锁自选（v2.2）**  
  默认「**跟随配置**」：走 `ANTIGRAVITY_MONITOR_CODEX_MODEL` 或本机 CLI 默认模型，并由服务端拦住 AI 擅自换模型。在宽栏顶栏「**Codex 模型**」切到「**自定义**」后，可直接从本机 Codex 实时模型列表为当前对话选择默认模型，也支持用户在对话或自定义规则里传 `codex_model` 临时覆盖当单（优先级：`单次参数 > 面板默认模型 > 环境变量 > CLI 默认`）。切换 DSH 保留选择，切回「跟随配置」暂停生效；两种模式下，默认都由 Antigravity 按任务选择 `effort`。点击「确认」后，面板会记住当前对话的模型和思考强度，后续派单和续跑沿用所选设置。首次打开 Monitor 或清空历史后，可在面板顶部点「Codex 模型」或「DSH 模型」，选择「自定义」并确认。未绑定对话时，这里设置的是新对话的默认模型和思考强度，第一笔派单就会使用。已绑定对话时，设置只对当前对话生效。关闭窗口会放弃本次改动。

  首次派单时也可以打开 DSH 设置。之后点击顶栏蓝色的「DSH 模型」，即可从本机 DeepSeek Harness 的模型目录选择模型和思考强度。确认后，DSH 新派单和续跑使用该对话的选择，Codex 单独记住自己的设置。
- **在任务卡里回答 Codex 或 DSH 的问题**
  执行中可以先写草稿。出现「等你回复」时，点击顶部提醒跳到对应问题，点选选项或填写自己的答案。提交后，「我的回复」按题保留实际发出的内容，执行器确认后会显示「已送达」。重新打开面板也能回看。任务结束后，点「回复并继续」可以在原执行器会话和工作目录开始下一轮。
- **随插件启用的默认主动派单规则**
  安装启用插件后，新对话会自动加载内置协作规则：Antigravity 默认专注架构规划、独立验收与总结汇报，遇到功能实现、重构、写脚本、补单测、批处理与可视化等工作会**默认主动派单**给当前执行器（Codex 或 DSH），无需每次手动提醒；1–3 行微小改动与快速只读查询由 Antigravity 直接完成，用户说「你直接改」「先讲方案」或「暂停」时严格遵从。如需深度自定义分工，可复制 `examples/codex-delegation-rule.md` 到全局规则目录覆盖或补充。
- **派单后自动跟进**
  面板顶部直接显示当前派单的「事件通知」或「定时跟进」，每轮派单旁也会标注。默认优先使用事件通知。在 Antigravity App 的标准插件目录安装或升级时，安装器会为 Monitor 启用自己的 followup sidecar，由 App 自动启动。安装和升级都沿用 `monitor` 连接名。从 v2.4.6 升级时，已打开的桌面聊天可以直接派单。即使原连接仍由旧进程处理，新版也会为这笔派单登记事件通知。第一笔派单最多等待 30 秒，让 sidecar 启动。任务完成、失败、手动停止或需要回答时，插件会等原对话空闲后通知它。切换聊天和关闭面板都不影响投递，回复产生的子单会延续跟进。等待期间没有模型查单，也没有 20 次上限。处理回执按宿主常规用量计。[sidecar 配置说明](https://antigravity.google/docs/sidecars/#user-configuration-configjson)

  派单时 sidecar 或当前 App 对话状态不可用，插件会使用定时跟进。该方式需要宿主的 `schedule` 和插件跟进钩子，每单最多检查 20 次，每次唤醒按宿主常规用量计。升级会保留已指定的定时模式和已明确关闭的 sidecar。安装参数 `--followup-mode timer` 可固定使用定时跟进，`--followup-mode auto` 恢复自动选择。

- **Codex 专属 Fast 速度开关**  
  首次派单弹窗里，Fast 关闭时本单使用标准速度，打开后本单使用 Fast。手动切换 Fast 会记住当前对话的速度，后续 Codex 派单和续跑沿用该设置。顶栏的「随配置」可恢复使用项目速度。
- **同一个反重力对话里，让多个 Codex 同时改一个 Git 项目**
  例如说「前端和后端分两单交给 Codex，同时做，分别验收」。每单启动自己的 Codex 会话，已有任务占用工作副本时，新写入单会从原项目另建副本。打开对应任务卡点「回复并继续」，就能接着修改那一单的文件。各单的改动留在自己的副本中，验收后再合并。
- **多个 Codex 也可以同时修改普通文件夹**
  在同一聊天或两个不同聊天里，把同一个普通文件夹选为项目，让每个 Codex 分别负责不同文件。第一单运行时就可以派第二单。例如让 A 改 `frontend/`，让 B 改 `backend/`。两单直接写入原目录，能看到对方保存的改动；同一文件请交给一单修改。
- **先只读看方案、再无缝接着改，Git 安全副本自动护航**  
  同一个 Git 项目里，可以先让 Codex / DSH 只读查代码，拍板后直接无缝转入独立工作副本开写。第一次建副本会自动带走你**本地未提交的修改/删除/新文件**以及**已初始化的 Git 子模块**（还没首次 commit 的仓库需 Git 2.42+）。本机 Git 异常或子模块未就绪时会在启动前安全拦停，修好后用原派单编号就能重试；普通文件夹、只读任务不依赖 Git，未选项目时两种执行器共用一个临时目录。
- **按对话隔离、不误触、随时「中止本单」或「删除对话」**  
  默认只看当前对话的任务，切到「全部历史」就能跨项目搜、看终端里单独跑的 Codex（窄栏也能搜）。确认弹窗一次只启动眼前这一单，支持随时撤销待派单；要叫停某一笔运行中的 Codex 或 DSH 任务，点任务行末的 `⋮` →「立即终止本单」，已结束的派单对话可在行尾 `⋮` 里一键永久删除（确认前清晰列出影响范围）。
- **面板内一键检查更新，告别手动下 zip**  
  打开面板自动检查 GitHub 最新正式版（一直开着每 6 小时再查一次），只有你主动点了「更新到 v…」才会下载安装；正在跑任务会乖乖等你跑完，断网照常看本机历史。

### 按任务难度自动匹配思考强度

内置的 `codex-worker` 调度策略会按任务轻重自动分配思考档位，不用每次手动改全局配置（用户手动指定时优先听你的）：

| 思考档位 | 适合做什么 | 体验效果 |
| :--- | :--- | :--- |
| `low` | 批量重命名、格式化、固定样板 | 最快，最省额度 |
| `medium`（默认） | 日常脚本、补单测、单模块修 Bug | 速度与一次通过率平衡 |
| `high` | 多文件重构、疑难排错、训练/评测流水线 | 少走弯路、少返工 |
| `xhigh` | 核心算法、安全鉴权、复杂并发 | 深入推理 |
| `max`、`ultra` | 需要更高推理强度的任务 | 可用档位取决于模型 |

在面板的「Codex 模型」中可为当前对话选择思考强度。档位来自本机模型目录，选「智能分档」可恢复按任务选择。新建和续跑都可以直接传 `effort`。

任务回复超过 4,000 字符时，回执保留摘要，并在 `final_message_file` 中给出同目录的全文文件名。手动查单也能用 `final_message_offset` 和 `final_message_limit` 分段读取。

---

## 快速安装（新用户）

### 装之前确认 3 件事
1. **Google Antigravity 2.x** 桌面端
2. **Python 3.10+**（前端已预编译为单文件，**不需要装 Node.js**）
3. **至少装好一个执行器**：官方 **Codex CLI**（已登录）或 **DeepSeek Harness**（已配置好可运行 `dsh headless`）

> 💡 **Codex 桌面端 & 登录常见疑问**：
> - **Windows 用户**：先跑 `python install.py doctor`；如果只装了 Codex 桌面端没扫到 CLI，再装一份独立 Codex CLI（二选一）：  
>   免 Node.js 官方脚本：`powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"` ｜ 或 `npm install -g @openai/codex`
> - **macOS 用户**：官方 `Codex.app` 通常自带内置 CLI，插件会自动扫到。
> - **在哪里登录？** 插件本身**不用登录**，直接复用本机 Codex 登录态（与桌面端共用）。终端跑 `codex login status` 可查状态，未登录跑 `codex login` 即可。
> - **为什么桌面端也有派单对话？** Monitor 通过本机 CLI 的 `codex app-server` 创建会话，桌面端可以打开同一段对话。支持归类的 CLI 会把新对话放到派单目录所属的桌面项目；临时目录或尚未加入桌面的项目统一放在「Monitor 派单」。续跑时保留你已有的归类。

<details>
<summary><strong>🔑 使用 DeepSeek Harness（DSH）？点这里看凭据与桌面端登录态配置</strong></summary>

按你本机的使用方式对号入座：

- **情况 A：本机已通过系统环境变量或全局配置跑通 `dsh headless`**（不是仅写在被 `.gitignore` 忽略的项目 `.env` 里）  
  无需额外配置，装好插件直接派单。
- **情况 B：只在 DSH 桌面端里保存过 API Key**  
  默认不会读取桌面端凭据。装完插件后，打开 `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json`，在 `mcpServers` 中找到启动参数含 `${PLUGIN_ROOT}/server.py` 的服务，在它的 `env` 里加上 `"ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"`（没有 `env` 就新建一个），保存后重启 Monitor MCP 即可：
  ```json
  "monitor": {
    "...": "...",
    "env": {
      "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"
    }
  }
  ```
  > **懒得手改 JSON？** 直接发给 Antigravity：  
  > `请帮我在 ~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json 内启动 server.py 的 MCP 服务的 env 中添加 "ANTIGRAVITY_MONITOR_DSH_STORED_AUTH": "1"（保留其他已有字段），改完告诉我。`
  
  密钥全程由 DSH 自己的凭据服务读取，不用填进插件；以后面板更新或手动升级都会自动保留这项设置。
- **情况 C：安装后提示找不到 DSH（便携版 / 非默认路径）**  
  跑 `python install.py doctor` 看探测结果；便携版可在同一份 `mcp_config.json` 的 `env` 中加 `"ANTIGRAVITY_MONITOR_DSH_PATH": "你的 dsh 可执行文件绝对路径"`，重启 Monitor MCP 生效。

</details>

### 方式一：让 Antigravity 帮你一键装（推荐）

把下面这段话直接发给 Antigravity，它会自动完成克隆、环境体检、安装和真实握手验收：

> 请帮我克隆 `https://github.com/Lyl101010/antigravity-codex-monitor.git`，阅读仓库内的 `INSTALL_SKILL.md`，然后依次执行 `python -m pip install -r requirements.txt`、`python install.py doctor --json`、`python install.py install --json` 和 `python install.py verify --json` 完成部署验收。

### 方式二：手动命令行安装

去 [Releases](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest) 下载最新版 `.zip` 解压，或者 `git clone` 仓库后在目录里跑下面几条命令：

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

> **提示**：
> - macOS / Linux 若默认命令为 `python3`，把上面的 `python` 换成 `python3`；只想先验面板不测执行器可加 `--panel-only`。
> - 如果 `pip` 提示 `externally-managed-environment`（系统 Python 禁止直接安装），先在同一终端建并激活虚拟环境再跑上面步骤，**保留该目录不要删**：  
>   `python3 -m venv ~/.local/share/antigravity-monitor/venv && . ~/.local/share/antigravity-monitor/venv/bin/activate`

### 在 Antigravity 中重启 Monitor MCP

首次安装、更新插件或改完 `mcp_config.json` 后，按这 3 步让新版生效：

1. 点 Antigravity 主窗口左侧栏 **Customizations（自定义）** → **Installed（已安装）**。
2. 往下找到 **MCP Servers**，定位到 `antigravity-codex-monitor_monitor`。
3. 点该行右侧 **`⋮`** → 选择 **Restart（重启）**，等服务重连后再打开 Monitor 面板即可。

*(找不到这一项？直接完全退出 Antigravity 再重新打开就行。详见 [Antigravity 官方操作说明](https://antigravity.google/docs/mcp?app=antigravity)。)*

---

## 更新 Monitor

### 已经在 `v2.1.1` 及以上版本：面板里点一下就行
- **自动查新版**：打开面板会自动查一次 GitHub 最新正式版，持续开着则每 6 小时再查一次（短时间重复打开会合并查询；断网照常看本机历史）。
- **手动查入口**：宽屏点顶栏「**检查更新**」，窄侧栏点右上角 **`⋯`** →「**检查版本更新**」。
- 从 v2.1.5 起，发现新版会弹出最多四条更新要点，可点「完整发布说明」查看对应 GitHub Release。点「稍后再更新」或按 Esc 可退出，之后手动检查即可再打开。
- **安全更新**：只有你点了「**更新到 v…**」才会下载安装；有任务在跑时会先等待（可随时点「取消等待」）。装完后按[上方 3 步重启 Monitor MCP](#在-antigravity-中重启-monitor-mcp) 即可。

### 从 `v1.x` 或 `v2.0.0–v2.1.0` 首次升级（最后一次手动升）

- **1.x 老用户放心升**：2.x 新增了可选的 **DeepSeek Harness（DSH）**，**继续只用 Codex 完全不影响**；装完首次打开面板会弹出一次说明，点「知道了」关闭即可。
- **数据全保留，不用删旧版**：派单历史、对话记住的执行器、原 Python 环境、MCP 环境变量和工作区命名全部自动继承。升上来之后，以后新版本就能直接在面板里点按更新了！
- **懒人升级（发给 Antigravity）**：
  > 请帮我把 `antigravity-codex-monitor` 更新到最新版本（下载最新 Release 或在本地仓库 `git pull`），在目录里依次执行 `python -m pip install -r requirements.txt`、`python install.py install --force` 和 `python install.py verify`，完成后告诉我结果。
- **手动升级（3 条命令）**：去 [最新 Release](https://github.com/Lyl101010/antigravity-codex-monitor/releases/latest) 下载 `.zip` 解压（或在原仓库 `git pull`），运行：
  ```bash
  python -m pip install -r requirements.txt
  python install.py install --force
  python install.py verify
  ```
  验收通过后，按[上方 3 步重启 Monitor MCP](#在-antigravity-中重启-monitor-mcp) 切到新版。

---

## 进阶玩法与常用配置

### 可选：深度自定义全局派单规则
插件内置规则已默认引导 Antigravity 将编码实现、重构、脚本、补单测、批处理与方案评审主动派给 Codex / DSH。如果你想按个人或团队习惯进一步细化分工模板，可以把 [`examples/codex-delegation-rule.md`](./examples/codex-delegation-rule.md) 复制到 `~/.gemini/config/rules/` 后自行调整。

<details>
<summary><strong>🛠️ 环境变量、便携版 CLI 路径与手动中止/归档命令（点击展开）</strong></summary>

可在已安装插件目录 `~/.gemini/config/plugins/antigravity-codex-monitor/mcp_config.json` 中启动 `server.py` 的 MCP 服务的 `env` 里按需添加以下环境变量（改完重启 Monitor MCP 生效）：

| 环境变量 | 作用 | 默认行为 |
| :--- | :--- | :--- |
| `ANTIGRAVITY_MONITOR_CODEX_PATH` | 手动指定便携版 Codex CLI 的绝对路径 | 自动扫描 PATH 与常见安装目录 |
| `ANTIGRAVITY_MONITOR_DSH_PATH` | 手动指定便携版 DSH CLI 的绝对路径 | 自动扫描 PATH 与常见安装目录 |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL_POLICY` | 覆盖面板策略：`inherit_only` 或 `allow_override` | 默认跟随配置，面板可切换 |
| `ANTIGRAVITY_MONITOR_CODEX_MODEL` | 仅为监控派单固定某个 Codex 模型 | 跟随本机 Codex CLI 默认配置 |
| `ANTIGRAVITY_MONITOR_DSH_STORED_AUTH=1` | 允许复用 DSH Desktop 已保存的登录凭据 | 默认关闭，按需开启 |
| `ANTIGRAVITY_MONITOR_WRITE_SANDBOX` | Codex 和 DSH 写任务默认完全访问。设为 `workspace-write` 可限制在工作区内，已有设置在升级时保留 | `full-access`（只读派单使用 `read-only`） |

**命令行手动中止 / 归档旧记录**（在插件安装目录执行）：
- 中止运行中的 Codex 派单：`python dispatch_log.py --cancel <派单编号>`（也可直接在面板执行明细里点「中止本单」）
- 归档旧版留下的「旧任务 · 状态待核实」记录：确认对应进程已退出后运行 `python dispatch_log.py --mark-ended <派单编号>`

</details>

### 一键卸载
```bash
python install.py uninstall
```
默认卸载会移除插件安装目录。若将 `CODEX_HOME` 或 `DSH_HOME` 放在插件目录内，升级和卸载都会保留数据所在的子目录与 MCP 配置，列出保留路径；以后可在原位置重新安装。

---

## 背后是怎么跑的？

![Antigravity 主对话通过本机 Monitor MCP 派单给 Codex 或 DeepSeek，监控面板每 0.8 秒同步进度。](assets/architecture-light.svg)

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
│   ├── codex_app_server.py           # Codex 原生轮次、提问与流式输出
│   ├── dispatch_status.py            # 指定派单的状态与结果
│   ├── followup_hook.py              # 定时回执和待答提醒
│   ├── dsh_bridge.py                 # DSH 原生表单与回答确认
│   ├── question_detect.py            # 从最终回复中识别文字提问
│   ├── dispatch_worker.py           # 跨平台派单调度器
│   ├── dispatch_workspace.py        # Git 工作副本、子模块与临时目录管理
│   ├── dispatch_log.py              # 派单状态维护、中止与归档工具
│   ├── executables.py               # 跨平台 Codex / DSH 路径自动探测
│   ├── model_catalog.py             # 本机 Codex 实时模型目录拉取与缓存
│   ├── conversation_delete.py       # 已结束派单对话清理模块
│   ├── updates.py                   # 面板内检查更新与校验安装模块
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
