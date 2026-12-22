# Contrast Checker 示例

一个零依赖的 WCAG 2.1 颜色对比度 CLI。它是从一次真实的 Graph Loop 闭环中抽出的示例，用来演示“明确验收 + 边界条件 + 可复跑测试”。

## 运行

```bash
python3 examples/contrast-checker/contrast.py '#000000' '#ffffff'
python3 examples/contrast-checker/contrast.py '#777777' '#ffffff'
python3 -m unittest discover -s examples/contrast-checker/tests -v
```

预期关键结果：

- `#000000` on `#ffffff`：`ratio=21.00`，AA/AAA 全 PASS
- `#777777` on `#ffffff`：`ratio=4.48`，`aa_normal=FAIL`、`aa_large=PASS`
- 非法 hex（如 `#12`、`#GGGGGG`）：退出码 2，stdout 为空，stderr 非空

`#777777` 是很好的演示边界：肉眼觉得能读，但 WCAG AA normal 要求 4.5，实际只有 4.48。

## 它和 Graph Loop 的关系

这个示例的代码/测试是由闭环里的“园丁鸟”交付的；方案、复核、闸门和最终核对产物在完整项目的 `demos/contrast-checker/` 中。本目录只保留可运行代码和测试，方便单独演示。