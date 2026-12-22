# 潮池 Graph Loop（Orca 版）

> 这是公开仓库中的 Orca 实现。两套实现的对照与总览见 [`../README.md`](../README.md)。

一个在 **Orca** 里运行的五角色闭环：你只跟“管水母”说话，它把任务派给四个专职 agent，所有产物、审查、裁决和测试都留痕。

这不是 pip 包。把整个目录拷到别人机器上，打开 Orca，运行 `./gl` 就能用。

---

## 1. 它是什么

- **管水母**：协调者，只做路由、记账、升级；不写方案/代码/审查意见。
- **新喀鸦**：方案者，写方案和可验证验收；不写代码。
- **指猴**：只读审查者，每条发现必须指到证据；不签批、不改东西。
- **鲸头鹳**：唯一闸门，只依据证据签批/打回/升级；不写方案、不写代码。
- **园丁鸟**：唯一实施者，唯一能改代码；不自评通过、不改方案。

用户只跟管水母说话；四个 worker 是 Orca 里的独立 agent 会话。

状态机：

```text
起草方案 → 方案复核 → 方案闸门 → 实施 → 实现审查 → 结果闸门 → 裁决核对 → 完成
```

---

## 2. 环境要求

必须：

1. **Orca App + Orca CLI**（`which orca` 有输出）
   - 当前主要在 **macOS** 上验证；引擎本身是纯 Python，跨平台
   - Windows 用户用 `gl.cmd` / `gl.ps1`；PowerShell 如果拦截脚本，用 `powershell -ExecutionPolicy Bypass -File .\gl.ps1 ...`
   - 如果 Orca 没有 Windows 版，需要把 `graphloop/orca.py` 换成别的 agent 运行时 adapter
2. **Python 3.9+**（只用标准库，不需要 pip 安装）
3. **一个 Orca 支持的 agent**：默认 `opencode`，也可以是 `claude`、`codex` 等
   - opencode 需要安装并登录；换成 Claude Code / Codex 只改 `graphloop/team.json` 的 `agent`
   - 角色 prompt 是通用的；`opencode.json` 只对 opencode 生效
4. **模型 / provider 凭证**：在 agent 自己的配置里配好；`team.json` 的 `model` 可以留空，使用 agent 默认模型

可选：

- `opencode.json`：opencode 的权限配置，减少外部目录/命令确认弹窗
- `AGENTS.md` / `CLAUDE.md` / `.opencode/skills/graphloop`：Agent-first 指令
- `examples/contrast-checker`：一个可直接运行的小例子

> **不是“任何编码工具”都开箱即用。** 前提是 Orca 能启动它，并且它能跑 shell 命令、读写文件。否则你需要写一个新的 backend adapter（当前是 `graphloop/orca.py`）。

---

## 3. 快速开始

### 方式 A：Agent-first（推荐）

1. 在 Orca 里打开这个目录作为 workspace/worktree。
2. 新建一个 **Agent Terminal**（opencode / Claude Code / Codex 等）。
3. 直接说：

   > 启动 GraphLoop，目标是……，验收是……

Agent 会读取 `AGENTS.md` / `.opencode/skills/graphloop`，自己运行 `./gl whoami`、`./gl boot`，创建团队并开始推进；你不需要敲命令。

管水母第一次会先问清目标和验收，然后回一句类似：

> 我是管水母。团队已创建：新喀鸦、指猴、鲸头鹳、园丁鸟 已就绪，开始起草方案。

之后你只需要说“现在怎么样 / 批准 / 打回 / 停”。

### 方式 B：CLI 兜底

如果不用 Agent-first，也可以自己开管水母：

```bash
# 1) 进入本目录（从仓库根目录）
cd orca

# 2) 确保 gl 可执行
chmod +x gl

# 3) 检查环境
./gl doctor

# 4) 在 Orca 里打开这个目录作为 workspace/worktree
#    然后在终端里开管水母：
./gl coordinator
```

`./gl coordinator` 会：

- 在 Orca 里开一个 agent chat（默认 opencode，可在 `team.json` 改）
- 尝试把 chat 改名为“管水母 · GraphLoop”
- **不会**创建 Run，也**不会**启动 worker

然后在这个管水母窗口里直接说：

> 目标是……，验收是……

管水母会运行 `./gl boot`（首次会创建 Orca Run 并启动四个 worker）。

之后你只需要跟管水母说话：

- “现在怎么样？”
- “批准”
- “打回，因为……”
- “停”

不要再手动运行 `gl up` / `gl tick` 去抢窗口；Run 绑定在管水母窗口上。

---

## 4. 常用命令

| 命令 | 用途 |
|---|---|
| `./gl doctor` | 检查 graph/team/Orca 环境 |
| `./gl coordinator` | 开一个新的管水母 chat |
| `./gl coordinator --surface terminal` | 开成 agent terminal 而不是 chat |
| `./gl coordinator --print-prompt` | 只打印可粘贴的 prompt |
| `./gl coordinator --resume` | 旧管水母窗口关闭后，恢复已有 Run |
| `./gl whoami` | 检查当前窗口是否绑定管水母 Run |
| `./gl up --goal "..." --accept "..."` | 首次开环；通常由管水母执行 |
| `./gl boot --goal "..." --accept "..."` | Agent 友好：无闭环则 up，已绑定则 tick |
| `./gl new --goal "..." --accept "..."` | DONE/ABORTED 后开新 Run；不抢旧绑定 |
| `./gl tick` | 协调者收消息/推进状态；通常由管水母执行 |
| `./gl status` | 看阶段、负责、下一步、需要你 |
| `./gl log` | 看状态转移和派工流水 |
| `./gl artifacts` | 看产物清单 |
| `./gl decide --option approve/revise/change/abort --note "..."` | 用户裁决 |
| `./gl abort` | 终止闭环并停止 worker |
| `./gl selftest` | 不依赖 Orca 的引擎自检 |
| `./gl graph --mermaid` | 打印状态图 |

`report` / `snapshot` 是 worker 用的命令，普通用户不需要手动执行。

### 关闭旧管水母窗口后

```bash
./gl coordinator --resume
# 或
orca orchestration run-use --id <run_id>
./gl tick
```

不要在没有确认旧窗口关闭时把 Run 抢到新窗口。

---

## 5. 灵活配置

### 5.1 `graphloop/team.json`：角色 / agent / 模型

这是最常改的文件。

每个角色包含：

- `name` / `mission`：显示名和职责
- `agent`：`opencode`、`claude`、`codex` 等 Orca 支持的 agent
- `model`：provider model id；留空用 agent 默认模型
- `effort`：部分 agent 支持的推理强度
- `spec`：角色 prompt 文件
- `write_allow`：允许写产物的路径前缀
- `code_writer`：是否允许改代码
- `output_prefixes`：允许产出文件名的前缀

例子：

```json
{
  "planner": {
    "name": "新喀鸦",
    "agent": "opencode",
    "model": null,
    "effort": null,
    "spec": "graphloop/roles/planner.md",
    "write_allow": ["artifacts/"],
    "code_writer": false,
    "output_prefixes": ["plan-"]
  }
}
```

注意：

- `model` 留空时，worker 使用该 agent 的默认模型。
- 想换模型/供应商，只改这里；不需要改代码。
- 换 agent：把 `"agent"` 改成 `"claude"` / `"codex"` / `"opencode"` 等 Orca 支持的 agent；角色 prompt 是通用的。只有 opencode 使用项目根目录的 `opencode.json` 权限配置。
- 协调者 chat 的模型由 Orca 的 agent 设置决定；`team.json` 的 coordinator `model` 主要影响新开的 coordinator。
- 当前引擎固定支持 `planner`/`auditor`/`gatekeeper`/`builder` 四个 worker；改它们的 prompt/模型很容易，**新增第五个 worker 需要改引擎代码**。

### 5.2 `graphloop/graph.json`：状态机 / caps

可以改：

- `start`：起始状态
- `caps`：`plan`/`review`/`fix`/`verdict`/`user` 的轮次上限
- `states`：阶段名、owner、提示文案
- `transitions`：什么事件走哪条边

改图会影响运行中的闭环；新开 Run 最安全。`gl` 会检查 `graph_hash`，运行中改图需要 `gl tick --allow-graph-change`（不推荐）。

### 5.3 `graphloop/roles/*.md`：角色 prompt

- 改角色职责、输出格式、边界。
- 保持“谁能写、谁只能读、谁签批”的边界；这是这套系统最重要的部分。
- 改 prompt 后，新启动的 worker 会读取新内容；运行中的 worker 不会自动重载。

### 5.4 `graphloop/schemas/*.json`：产物契约

- 定义 plan/findings/impl/verdict 的字段。
- 引擎里的解析器会校验这些结构；改 schema 时同步改 `engine.py`，否则产物会被拒绝。

### 5.5 `opencode.json`：权限

项目根目录的 `opencode.json` 会作用于 opencode worker。

最小示例（只放行外部目录，解决 `/tmp` 等确认弹窗）：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "permission": {
    "external_directory": "allow"
  }
}
```

复制 `opencode.example.json` 为 `opencode.json` 即可。

注意：

- `external_directory: allow` 会放行所有外部目录，范围很大；只在你信任的机器/工作区使用。
- `bash` / `edit` / `webfetch` 默认已经是 allow；`.env` 读取仍会询问。
- 如果不需要外部目录访问，不要加这个文件，或改成 `ask`。
- worker 能改代码；建议在独立 worktree/沙箱里跑，并在运行前审查它会碰到的仓库。

### 5.6 运行目录 / `--root`

- `./gl` 默认把 **`gl` 所在目录** 当作项目根。
- 包目录（`graphloop/`）里自带 `graph.json`、`team.json`、`roles/`、`schemas/`。
- 如果要从别的 cwd 操作某个工作区：

```bash
./gl --root /path/to/workspace status
```

- 不要把这个目录 `pip install` 成包：当前 `Context.default()` 依赖源码树布局；直接运行 `./gl` 是最稳的方式。

### 5.7 任意项目

`gl` 的 Python 引擎/角色资产来自本套件，运行态写到目标项目：

```bash
# 先把目标文件夹注册进 Orca（普通目录用 --kind folder）
orca repo add --path /path/to/project --kind git
orca worktree ps --json   # 找该 path 的 worktreeId

# 再开新 Run；worker 在目标 worktree 启动
./gl --root /path/to/project new --goal "..." --accept "..." --worktree id:<worktreeId>

# 目标项目已有 Run
./gl --root /path/to/project boot

# 查看
./gl --root /path/to/project status
```

- `--root` 决定 `.graphloop/` 和 `artifacts/` 写到哪里。
- `--worktree` 传给 Orca 的 worker-start；已注册的工作区用 `id:<worktreeId>` 最稳；`path:<path>` 只在路径能被 Orca 匹配时使用。
- 目标项目不需要拷贝 `graphloop/`；当前套件就是资产库。需要分发时再把本目录 `orca/` 拷过去。
- 不要把别的窗口的 Run 用 `run-use` 抢过来；新任务用 `new`。

### 5.8 Orca BOT

Orca 规定：**第一个 BOT 只能由 owner 在 Orca 的 Bots UI 里创建**；CLI 的 `orca bot create --offer` 只能从已有 bot 的 chat 提案。

创建「管水母 · GraphLoop」BOT 的完整配置见：

- `BOT.md`：Orca UI 创建步骤
- `BOT-SOUL.md`：Purpose / Watches / Does / Reports，可直接粘贴

BOT 的 home worktree 选 `orca/` 所在的工作区；它用本套件的 `gl` 和 `--root` / `--worktree` 支持任意项目。

### 5.9 Agent-first 指令与平台启动器

- `AGENTS.md`：OpenCode / Codex 等读取的项目指令；让任意 Agent 在用户说“启动 GraphLoop”时自动成为管水母。
- `CLAUDE.md`：Claude Code 的入口，指向 `AGENTS.md`。
- `.opencode/skills/graphloop/SKILL.md`：OpenCode skill；用户说“GraphLoop / 管水母 / 开环”时加载。
- `gl.cmd` / `gl.ps1`：Windows 启动器；`gl` 是 macOS/Linux/Git Bash/WSL 的 shell 启动器。
- `gl boot`：Agent 只需要记一个命令——无闭环则 `up`，已绑定则 `tick`，DONE 且有 goal 则 `new`，非绑定则提示恢复。
- `gl new`：DONE/ABORTED 后新建 Run，不碰旧 Run 的绑定。

---

## 6. 工作机制

1. `./gl coordinator` 开管水母 chat。
2. 你在 chat 里给目标和验收。
3. 管水母运行 `./gl up`：
   - `orca orchestration run-create` 创建 Run；
   - `orca orchestration worker-start` 给四个角色各起一个 agent 会话；
   - 把 `task_id` / `dispatch_id` / `terminal` 写进 `.graphloop/state.json`。
4. worker 运行 `./gl report` 回报。
5. 管水母运行 `./gl tick`：
   - 收消息；
   - 校验产物、路径、必跑测试、快照范围；
   - 查 `graph.json` 决定下一个状态；
   - 把下一条派工发到对应 worker 终端。
6. 只有鲸头鹳能签批；只有园丁鸟能改代码；指猴只读；管水母只路由。
7. 结束状态是 `DONE`，产物在 `artifacts/<loop-id>/`。

运行态（不要拷贝给别人）：

- `.graphloop/`：状态、journal、baseline、消息批次
- `artifacts/`：本次闭环产物

---

## 7. 示例

### `examples/contrast-checker/`（CLI）

`examples/contrast-checker/` 是一个 WCAG 颜色对比度 CLI 的小例子：

```bash
python3 examples/contrast-checker/contrast.py '#000000' '#ffffff'
python3 examples/contrast-checker/contrast.py '#777777' '#ffffff'
python3 -m unittest discover -s examples/contrast-checker/tests -v
```

它演示了：

- 一个明确的目标和验收；
- 10 个测试；
- 一个“肉眼觉得能读、WCAG 实际失败”的边界（`#777` 灰字白底，4.48 vs 4.5）。

### `examples/color-contrast-page/`（页面）

一个可直接用浏览器打开的 WCAG 颜色对比度页面，包含 `index.html`、`contrast.js`、Node 单元测试和真实 Chrome 浏览器测试：

```bash
open examples/color-contrast-page/index.html
node --test examples/color-contrast-page/tests/contrast.test.cjs
node --test examples/color-contrast-page/tests/browser.test.cjs
```

它带 `AGENT-FIRST.md`，记录了用 Agent-first 方式跑完整闭环的过程和截图。

示例是独立的小项目，不是引擎的一部分；可以删掉，不影响 `gl`。

---

## 8. 已知限制 / 排障

- **Orca 依赖**：适配层使用 Orca CLI（`orca orchestration ...`）。引擎是纯 Python，跨平台；Windows 用 `gl.cmd`/`gl.ps1`。真正的平台限制是 Orca App 本身；如果 Windows 上没有 Orca，需要替换 `graphloop/orca.py`。
- **不是所有 agent 都开箱即用**：必须是 Orca 能启动、并能跑 shell/读写文件的 agent；当前验证过 opencode，Claude Code / Codex 需要你在自己的 Orca 里验证。`opencode.json` 只对 opencode 生效。
- **`gl up` 不是原子的**：启动过程中不要中断；中断后可能留下部分 dispatch/worker，用 `./gl abort` 再 `./gl up --force`。
- **`gl tick --dry-run`**：只做只读预览，不保存、不发消息；正式判断仍以 `status`/`log` 为准。
- **模型配额**：如果 provider 周额度用完，worker 会停在配额提示；换模型或等额度重置。
- **权限弹窗**：opencode worker 可能在外部目录/危险命令上等待人工确认；用 `opencode.json` 或 Orca 终端处理，但不要把权限放得太宽。
- **跨 Run 残留**：旧 Run 的 worker 可能还活着；`./gl abort`/`up --force` 后确认旧终端关闭，不要把旧消息当新 Run 的证据。
- **快照范围**：`snapshot` 只检查方案 allowed_paths；外部并行目录默认会被视为越界。要么把它放进 allowed_paths，要么在独立 worktree 里跑。

排障顺序：

```bash
./gl doctor
./gl whoami
./gl status
./gl log --limit 50
orca orchestration worker-list --json
```

---

## 9. 安全

- 这套系统会让 agent 修改代码；请在**独立 worktree** 或沙箱里运行。
- 不要在仓库里放 API key、token、个人数据；模型凭证放在 agent 自己的配置里。
- `opencode.json` 的 `external_directory: allow` 很宽；只在信任的环境使用。
- 运行前审查 `graphloop/team.json` 的 agent/model，以及 `roles/*.md` 的边界。
- 用户只跟管水母说话，但 worker 的终端仍然可见；不要让不可信的 agent 拿到你的主工作区。

---

## 10. 目录结构

```text
orca/
├── gl
├── gl.cmd
├── gl.ps1
├── AGENTS.md
├── CLAUDE.md
├── BOT.md
├── BOT-SOUL.md
├── README.md
├── opencode.example.json
├── .gitignore
├── .opencode/
│   └── skills/graphloop/SKILL.md
├── graphloop/
│   ├── cli.py
│   ├── engine.py
│   ├── orca.py
│   ├── store.py
│   ├── render.py
│   ├── __init__.py
│   ├── __main__.py
│   ├── graph.json
│   ├── team.json
│   ├── roles/
│   └── schemas/
└── examples/
    ├── contrast-checker/
    │   ├── README.md
    │   ├── contrast.py
    │   └── tests/
    └── color-contrast-page/
        ├── index.html
        ├── contrast.js
        ├── README.md
        ├── AGENT-FIRST.md
        ├── tests/
        ├── screenshots/
        └── notes/
```

---

## 11. 维护检查

改动本目录后，至少运行：

```bash
./gl selftest
python3 -m unittest discover -s examples/contrast-checker/tests -v
node --test examples/color-contrast-page/tests/contrast.test.cjs
```

发布/提交前：

1. `graphloop/team.json` 不保留个人 model、账号或 provider 凭证；默认 `agent: opencode`、`model: null`。
2. 不提交 `.graphloop/`、`artifacts/`、`.venv/`、`opencode.json`、`STATUS.md`。
3. 保持 `AGENTS.md`、`CLAUDE.md`、`BOT.md`、`BOT-SOUL.md`、`.opencode/skills/graphloop` 与 Agent-first 流程一致。
4. 保留 `gl.cmd` / `gl.ps1`，并确认 README 的 Windows/Orca 支持边界没有过期。
5. Orca 集成测试需要真实 Orca 环境；CI 只跑 `selftest`、CLI 和页面单元测试。

---

## 12. 一句话

> 打开一个 Agent Terminal，说“启动 GraphLoop，目标是……，验收是……”；剩下的路由、审查、签批、实施和证据，由这个五角色闭环完成。`./gl coordinator` 只是 CLI 兜底入口。