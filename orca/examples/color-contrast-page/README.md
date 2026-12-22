# WCAG 2.1 对比度检查页

一个无需构建、无需本地服务器的静态页面：直接用浏览器打开 `index.html`，即可查看前景色与背景色的 WCAG 2.1 对比度（ratio）以及 AA/AAA 判定。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `index.html` | 页面结构、样式、两个颜色输入、预览卡片、ratio 与四行 AA/AAA 判定，并负责实时更新 |
| `contrast.js` | 本地 WCAG 2.1 计算模块（相对亮度、对比度、判定），通过 `<script src>` 加载，不访问外部网络 |
| `tests/contrast.test.cjs` | Node 内置测试框架的单元与结构测试，共 10 个测试 |
| `tests/browser.test.cjs` | 使用本机 Chrome（无头模式）验证页面默认状态与实时更新的浏览器测试 |
| `README.md` | 本文档：打开方式与验证命令 |

## 打开方式

直接双击 `index.html`，或在文件管理器中执行：

```text
open examples/color-contrast-page/index.html
```

也可以把 `examples/color-contrast-page/index.html` 拖进浏览器窗口。页面以 `file://` 协议工作，无需启动服务器，也不会发起任何网络请求。

## 使用说明

- 默认是黑底白字：背景色 `#000000`，前景色 `#ffffff`。
- 默认显示对比度 `21.00`，AA 普通、AA 大号、AAA 普通、AAA 大号四项全部 PASS。
- 修改任意一个颜色输入，ratio、四项判定与预览卡片都会立即更新（监听 `input` 事件，无防抖与延迟）。
- 例：把前景色改为 `#777777`、背景色改为 `#ffffff`，页面实时显示 `4.48`，此时 AA 普通文本 FAIL、AA 大号文本 PASS。

判定阈值（WCAG 2.1）：AA 普通文本 4.5、AA 大号文本 3、AAA 普通文本 7、AAA 大号文本 4.5；比较使用未舍入的对比度数值，只有显示值保留两位小数。

## 验证方式

运行单元与结构测试（需 Node.js）：

```bash
node --test examples/color-contrast-page/tests/contrast.test.cjs
```

预期结果：退出码 0，10 个测试全部通过（`pass 10`、`fail 0`）。

运行浏览器验收测试（需本机安装 Chrome）：

```bash
node --test examples/color-contrast-page/tests/browser.test.cjs
```

预期结果：退出码 0，1 个测试通过。该测试默认使用 `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`，如果 Chrome 装在别处，可用环境变量 `CHROME_BIN` 指定可执行文件路径：

```bash
CHROME_BIN="/path/to/chrome" node --test examples/color-contrast-page/tests/browser.test.cjs
```

浏览器测试会以无头模式启动 Chrome，通过本机调试端口读取页面文本与计算样式，验证默认状态显示 `21.00` 且四项全 PASS，以及更新为前景 `#777777`、背景 `#ffffff` 后显示 `4.48`、AA 普通 FAIL、AA 大号 PASS；测试结束会关闭浏览器并清理临时目录。