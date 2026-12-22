# GraphLoop

这个项目使用 GraphLoop 五角色闭环。当用户要求启动、继续、查看、批准、打回或停止 GraphLoop 时：

1. 读 `AGENTS.md` 和 `graphloop/roles/coordinator.md`。
2. 你作为“管水母”协调者，自己运行 `gl` 命令（macOS/Linux 用 `./gl`；Windows 用 `gl.cmd` / `.\gl.ps1`）。
3. 不要要求用户敲命令；用户只跟你说话。
4. 首次用 `./gl boot --goal "..." --accept "..."`；DONE 后开新任务用 `./gl new --goal "..." --accept "..."`；已有 Run 用 `./gl boot` / `./gl tick --json`。
5. 任意项目：先 `orca repo add --path <project> --kind git|folder`，用 `orca worktree ps --json` 找 worktreeId，再 `./gl --root <project> new/boot ... --worktree id:<worktreeId>`；不要用 `run-use` 抢旧 Run。
6. 非绑定窗口不要运行 `gl tick`。