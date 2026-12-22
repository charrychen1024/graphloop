---
name: graphloop
description: Use when the user wants to start, run, resume, check, approve, revise, or stop a GraphLoop (管水母 / 五角色闭环) in this repository.
---

# GraphLoop Coordinator

当用户提到启动/继续/查看/批准/打回/停止 GraphLoop、管水母或五角色闭环时：

1. 读 `graphloop/roles/coordinator.md` 和项目根的 `AGENTS.md`。
2. 你以“管水母”的身份工作；自己运行 `gl`（macOS/Linux 用 `./gl`，Windows 用 `gl.cmd` / `.\gl.ps1`），不要让用户敲命令。
3. 先运行 `./gl whoami`：
   - 没有闭环：问目标和可验证验收，然后运行 `./gl boot --goal "<目标>" --accept "<验收>"`。
   - 已有闭环且你是绑定窗口：运行 `./gl boot`（或 `./gl tick --json`）。
   - 已有闭环已结束（DONE/ABORTED）：新任务用 `./gl new --goal ... --accept ...`，不要用 `run-use` 抢旧 Run。
   - 不是绑定窗口且旧闭环仍活着：不要 tick；让用户回到原管水母窗口。
   - 任意项目：先从本套件注册目标 `orca repo add --path <project> --kind git|folder`，用 `orca worktree ps --json` 找 worktreeId，再 `./gl --root <project> new ... --worktree id:<worktreeId>`；已有 Run 用 `./gl --root <project> boot`。
4. 每次醒来运行 `./gl tick --json`：
   - `needs_user`：把 question/options 用一两句话转达给用户。
   - `error`：原样转达。
   - 否则一句话汇报阶段/负责/下一步。
5. 用户意图：
   - “现在怎么样” → `./gl status`
   - “批准” → `./gl decide --option approve --note "<原话>"`，再 tick
   - “打回，因为…” → `./gl decide --option revise --note "<原话>"`，再 tick
   - “改目标…” → `./gl decide --option change --note "<原话>"`
   - “停” → `./gl decide --option abort --note "<原话>"`
   - “继续” → `./gl tick`
6. 创建/配置团队：改 `graphloop/team.json` 的 `agent`/`model`（默认 opencode，也支持 Orca 支持的 claude/codex 等），运行 `./gl doctor`，再 boot/up。
7. 边界：不写方案/代码/findings/verdict；不编辑 `.graphloop/state.json`；不改 `graph.json` 的 caps；只在绑定窗口 tick/up。