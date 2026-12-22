# Agent-first 页面测试 · WCAG 颜色对比度页面

## 任务

在 `examples/color-contrast-page/` 做一个可直接用浏览器打开的静态页面：

- 两个颜色输入（前景/背景）
- 预览卡片
- WCAG 对比度 ratio 与 AA/AAA 判定
- 本地 `contrast.js`，无外部 CDN/网络
- Node 测试覆盖 21.00、4.48、同色、非法 hex、页面结构

## Agent-first 过程

这次不是用 CLI 开管水母，而是：

1. 在 Orca 新开一个 opencode **Agent Terminal**；
2. 只对它说“启动 GraphLoop，目标是……，验收是……”；
3. Agent 自己读取项目根 `AGENTS.md` / `graphloop/roles/coordinator.md`；
4. 自己运行 `./gl doctor`、`./gl up --force`，创建新 Run `run_fdc197502b9f`（loop `gl_20261214T225723_077378`）；
5. 四个 worker 就绪后，Agent 自己 `./gl tick`；
6. 方案复核、方案闸门、实施、实现审查、结果闸门、最终核对都由它自己推进；
7. 全程用户没有敲过 `gl` 命令。

闭环结果：**DONE**，完成时间 2026-12-14T23:16:43+08:00。

## 页面与验证

打开页面：

```bash
open examples/color-contrast-page/index.html
```

测试：

```bash
node --test examples/color-contrast-page/tests/contrast.test.cjs
node --test examples/color-contrast-page/tests/browser.test.cjs
```

结果：

- 11 个测试全过（10 个 Node 单元测试 + 1 个真实 Chrome 浏览器测试）
- 默认 `#ffffff` 文字 on `#000000` 背景：`ratio=21.00`，AA/AAA 全 PASS
- 改成 `#777777` on `#ffffff`：`ratio=4.48`，AA normal FAIL、AA large PASS
- snapshot `violations=[]`，只新增 5 个页面文件
- 产物：`artifacts/gl_20261214T225723_077378/SUMMARY.md`

## 截图

| 文件 | 内容 |
|---|---|
| `screenshots/11-agent-first-coordinator.jpg` | 新 Agent Terminal 自己开完 Run、等方案 |
| `screenshots/12-agent-first-review.jpg` | 自动被 plan_done 唤醒，进入方案复核 |
| `screenshots/13-page-preview.jpg` | 实施阶段在浏览器里预览页面 |
| `screenshots/14-page-default.jpg` | 最终页面默认态：21.00，全 PASS |
| `screenshots/15-page-777.jpg` | 最终页面 #777/#fff 边界：4.48，AA normal FAIL |

## 这次暴露的问题

1. **Agent 用 `run-use` 接管了已 DONE 的旧 Run，然后 `up --force`。**
   新任务应该直接开新 Run，而不是先接管旧 Run；这会移动旧管水母窗口的绑定。
   建议加 `gl new` / `gl boot --new`：在 DONE/ABORTED 状态下直接新建 state + Run，不碰旧 Run 绑定。

2. **方案/审查对简单页面偏重。**
   规划器写了约 60KB 方案、10+ 测试、浏览器测试；审计读到 210K tokens，整体约 19 分钟。
   可以给 planner 加“方案深度与任务规模匹配”的提示，或对小任务降低必跑测试数量。

3. **浏览器测试依赖系统 Google Chrome。**
   页面本身是纯静态的；只是 `browser.test.cjs` 默认找 `/Applications/Google Chrome.app`，Windows/其他机器可设 `CHROME_BIN` 或换 Playwright。

## 说明

- 页面代码和测试是园丁鸟交付的；`screenshots/`、`notes/`、`artifacts/` 是闭环完成后归档的演示素材。
- 本文档不参与快照；页面五件套在 `index.html`、`contrast.js`、`README.md`、`tests/*.cjs`。