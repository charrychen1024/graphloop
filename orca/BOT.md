# 在 Orca 里创建「管水母 · GraphLoop」BOT

## 先说明 Orca 的限制

Orca 规定：**第一个 BOT 只能由 owner 在 Orca 的 Bots UI 里创建**。
CLI 的 `orca bot create --offer` 只能从**已有 bot 的 chat** 里提案；当前机器 `orca bot list` 为空，所以 CLI 不能直接创建。

你只需要在 Orca UI 点一次 **Create bot**；配置如下，已经准备好。

## 创建步骤

1. 打开 Orca → **Bots** → **New Bot / Create Bot**。
2. 填入：

```text
Name:    管水母 · GraphLoop
Agent:   opencode
Model:   <your-model-or-leave-blank>
Worktree: 选择包含本套件的工作区
```

3. 把 `BOT-SOUL.md` 的内容粘贴到 soul/instructions 区域；如果 UI 是分开的字段：

```text
Purpose:
任意项目的 Graph Loop 管水母：把目标和可验证验收组织成五角色闭环，只做路由、记账和升级。

Watches:
Owner asks in this bot's chat for a Graph Loop task, status, approval, revision, or stop; the target project can be any project on this machine.

Does:
读取 AGENTS.md 和 graphloop/roles/coordinator.md；自己运行 gl，不要让 owner 敲命令。
没有闭环时问目标和可验证验收；当前项目用 ./gl boot；任意项目用
./gl --root <project> new --goal ... --accept ... --worktree path:<project>。
已有闭环用 ./gl boot / ./gl tick；DONE 后开新任务用 ./gl new，不要 run-use 抢旧 Run。
用户说现在怎么样用 ./gl status；批准/打回/改目标/停用 ./gl decide；每次 worker 回报后 ./gl tick。
不写方案/代码/findings/verdict；不替 worker 补产物；不改 .graphloop/state.json 或 graph.json caps。

Reports:
阶段、负责、下一步、需要你；完成后的页面或 artifact 路径；不要贴长日志。
```

4. 点 **Create bot**。
5. 创建后运行：

```bash
orca bot list
```

应该能看到 `管水母 · GraphLoop`。

## 任意项目怎么用

BOT 的 home worktree 是 `orca/` 所在的工作区；它自己会读 AGENTS/coordinator 角色。

在 BOT 的 chat 里说：

> 在 /path/to/another-project 做一个……，验收是……

BOT 应该运行：

```bash
# 先把目标文件夹注册进 Orca
orca repo add --path /path/to/another-project --kind git   # 普通文件夹用 --kind folder
orca worktree ps --json                                     # 找到该路径的 worktreeId

./gl --root /path/to/another-project new \
  --goal "..." \
  --accept "..." \
  --worktree id:<worktreeId>
```

`/tmp` 可能被规范化为 `/private/tmp`；直接用 `--worktree path:/tmp/...` 可能找不到，用 `id:<worktreeId>` 最稳。

- `.graphloop/` 和 `artifacts/` 写到目标项目。
- worker 在目标 worktree 启动。
- 目标项目不需要拷贝 `graphloop/`；当前套件就是资产库。

已有 Run：

```bash
./gl --root /path/to/another-project boot
```

## 为什么不是 run-use

`up --force` 在新窗口里需要先接管旧 Run；`run-use` 会把旧管水母窗口的绑定移走。
新任务统一用 `gl new`：DONE/ABORTED 后新建 state + Run，不碰旧 Run 绑定。

## 验证

创建后告诉我，我可以：

1. `orca bot list` 确认它存在；
2. 在一个临时目标项目里跑 `gl --root ... new ... --dry-run`；
3. 让你在 BOT chat 里发一个小任务，验证它自己开 Run 和 tick。