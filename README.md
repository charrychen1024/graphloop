# GraphLoop / 潮池

五角色 AI 研发闭环的两套实现：一套跑在 **Orca** 上，一套来自 **Multica** 的「潮池」团队导出。

> A five-role closed loop for AI coding agents. You talk to one coordinator; it routes work through a planner, a read-only auditor, a single gatekeeper, and a single builder. This repository contains an Orca implementation and a Multica squad export of the same protocol.

---

## 两套实现

| | Orca 版 | Multica 版 |
|---|---|---|
| 目录 | [`orca/`](orca/) | [`multica/`](multica/) |
| 运行时 | Orca App + Orca CLI + `gl` 状态机 | Multica squad / issue / comment / metadata |
| 入口 | [`orca/README.md`](orca/README.md) | [`multica/squad/SQUAD.md`](multica/squad/SQUAD.md) |
| 协调者 | 管水母（Orca chat / BOT） | 管水母（CTRL，squad leader） |
| 状态载体 | `.graphloop/state.json` + `artifacts/` | 工单 metadata `gl_state` + `[GL]` 评论 |
| 默认运行时 | `opencode`，可在 `team.json` 改 | 导出时绑定本地 Codex；导入后需重新绑定 |
| 适合 | 本地项目、独立 worktree、Orca 工作流 | 已有 Multica 工作区、工单驱动协作 |

两套实现共享同一组角色边界和协议思想，但**状态和运行时并不互通**；不要把 Orca 的 `.graphloop/` 直接塞进 Multica，也不要把 Multica 的工单 ID 当成 Orca Run ID。

## 五个角色

| 角色 | 职责 | 硬边界 |
|---|---|---|
| 管水母 | 协调者 / 队长 | 只路由、记账、升级；不写方案、代码、发现或裁决 |
| 新喀鸦 | 方案者 | 只写方案和可验证验收；不写代码 |
| 指猴 | 只读审查者 | 每条发现必须指到证据；不签批、不改东西 |
| 鲸头鹳 | 唯一闸门 | 只依据证据签批、打回或升级 |
| 园丁鸟 | 唯一实施者 | 唯一能改代码；不自评通过、不改方案 |

用户只跟管水母说话。闭环上限沿用 **2/2/3/2**：方案修订 / 复核 / 返工 / 裁决核对。

```text
起草方案 → 方案复核 → 方案闸门 → 实施
        → 实现审查 → 结果闸门 → 裁决核对 → 完成
```

## 快速开始

### Orca 版

```bash
cd orca
chmod +x gl
./gl doctor
./gl selftest
```

然后在 Orca 里把 `orca/` 作为 workspace/worktree 打开，按 [`orca/README.md`](orca/README.md) 的 Agent-first 或 CLI 方式启动。需要 Python 3.9+、Orca App/CLI，以及一个 Orca 能启动的 agent（默认 `opencode`）。

### Multica 版

1. 在 Multica 中导入 [`multica/潮池.squad`](multica/潮池.squad)，或按 [`multica/squad/SQUAD.md`](multica/squad/SQUAD.md) 的五个 agent + 五个 skill 重建小队。
2. 参考 [`multica/config/runtime-bindings.json`](multica/config/runtime-bindings.json) 重新绑定运行时；导出包里的 runtime 是源工作区的本地 Codex。
3. 把任务指派给「潮池」，或从管水母的聊天入口创建工单。
4. 协议、路由表、reducer 和回归测试在 [`multica/graph-loop-source/`](multica/graph-loop-source/)；成员配置和头像在 [`multica/config/`](multica/config/) 与 [`multica/avatars/`](multica/avatars/)。

> Multica 版是一个**配置导出快照**，不是脱离 Multica 就能独立跑的包；工单、成员 UUID 和运行时绑定都需要在目标工作区重建。

## 目录结构

```text
.
├── README.md                 # 本文件：两套实现总览
├── AGENTS.md                 # 给在仓库根打开的 Agent 的导航说明
├── CONTRIBUTING.md
├── SECURITY.md
├── NOTICE.md
├── LICENSE
├── orca/                     # Orca 版：gl CLI + 状态机 + 角色 + 示例
│   ├── README.md
│   ├── gl / gl.cmd / gl.ps1
│   ├── graphloop/
│   ├── examples/
│   └── .opencode/
└── multica/                  # Multica 版：潮池团队导出
    ├── README.md
    ├── 潮池.squad
    ├── squad/
    ├── config/
    ├── graph-loop-source/
    └── avatars/
```

## 验证与状态

- **Orca 版**：`orca/examples/color-contrast-page/AGENT-FIRST.md` 记录了一次完整的 Agent-first 闭环（DONE，11 个测试，含真实 Chrome）；`orca/examples/contrast-checker/` 是一个更小的 CLI 例子。
- Orca 版在整理前跑通过三类场景：git 项目、普通文件夹、DONE 后开新任务且不覆盖旧 Run。
- **Multica 版**：`multica/graph-loop-source/test_graph_loop.py` 覆盖 reducer 的失败修复、陈旧回报、三次重试、冒充作者、方案结构与证据大小等分支。
- 本仓库的 CI/本地检查命令见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

## 来源、隐私与许可

- `orca/` 是本地 GraphLoop 套件的公开整理版；默认不包含个人 model、provider 凭证或运行态。
- `multica/` 是从 Multica 工作区导出的「潮池」配置，导出日期为 2026-12-22。导出说明称不包含环境变量、私有 MCP 配置和 OAuth 凭据；`config/` 中仍保留了源工作区的非机密 UUID，导入时请替换。
- 头像和团队配置属于原团队/原作者的资产；代码和文档的许可见 [`LICENSE`](LICENSE)，第三方素材的说明见 [`NOTICE.md`](NOTICE.md)。
- 这套系统会让 agent 修改代码。请在独立 worktree、容器或沙箱中运行，不要把主工作区和生产凭据交给它。

## English

GraphLoop is a five-role loop for AI coding agents: **coordinator**, **planner**, **read-only auditor**, **single gatekeeper**, and **single builder**. The coordinator is the only interface; the builder is the only role allowed to change code; every decision must be backed by reproducible evidence.

This repository ships two implementations of the same idea: a local Orca version (`orca/`) with a `gl` state machine and `artifacts/`, and a Multica squad export (`multica/`) that uses issues, comments, and `gl_state` metadata. The two variants do not share runtime state.
