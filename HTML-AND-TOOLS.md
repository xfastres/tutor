# HTML 课件、资源与校验工具（HTML-AND-TOOLS）

生成 HTML 课件、维护 `RESOURCES.md`/`GLOSSARY.md` 或运行校验脚本时读本文件。

## 静态资产与 HTML 模板

- **自包含拷贝**：首次生成 HTML 时，把 skill 的 `assets/lesson.css`、`assets/theme.js`、`assets/practice.js` **完整拷入** `<workspace>/assets/`。**严禁跨目录 `@import`** 引用 skill 路径。
- **布局**：`lesson.css` 用 `:is(body, main) > h1` 与 `:is(body, main) > section`，支持直接写 `<section>` 或包 `<main>`；宽表套 `<div class="table-wrap"><table>...</table></div>`。
- **讲解页**（课前可用，**无答案、无矩阵、无考官题**）：

```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>课程标题</title>
  <script src="../assets/theme.js"></script><link rel="stylesheet" href="../assets/lesson.css">
</head>
<body><main>
  <h1>单一能力标题</h1>
  <p class="meta">L0003 · 对应 S3</p>
  <section class="question">核心问题</section>
  <section class="target">可观察目标 + 环境/版本 + 不教什么</section>
  <section class="explanation">讲解块（场景→机制→案例A→反例B→边界→验证→一句话模型；无计分答案）</section>
</main><script src="../assets/practice.js"></script></body>
</html>
```

- **复习页**（考官后生成）：同头部，主体放 `.model`、`.repair`（真实错误与纠正）、`.practice`（`.cloze`/`.drill`）、`.review`（下一步快照）与 `.export-bar`。

## `practice.js` 交互组件

零依赖、离线 `file://` 可用，持久化至 `localStorage`：
- **Tier 2 `.cloze`（关键行补全，v10 新增）**：

```html
<div class="cloze" data-task="0003-P2">
  <pre>SELECT o.id FROM orders o
<input data-blank="0" data-accept="LEFT JOIN|left join"> items i ON o.id = i.order_id;</pre>
  <button type="button" data-check>检查</button>
  <div class="feedback"></div>
</div>
```

  支持 `|` 多解、默认忽略大小写与空白（可选 `data-case-sensitive`/`data-regex`）；无 `data-accept` 作开放保存，记录 `kind: 'cloze'`。
- **其余组件**：`.predict`（预测按钮）、`.semantic-check`（挂 `window.TeachChecks`，异常捕获且保留草稿）、`.free`（自由作答）、`.drill`（`data-drill` 可变题库）、`details.answer`（揭示追踪不覆盖交互 `kind`）、`[data-export-answers]`（导出 JSON，支持 `file://` `execCommand('copy')` 降级）。

## `RESOURCES.md` 与 `GLOSSARY.md`

- **`RESOURCES.md`**：`Knowledge`（一手/官方文档 + 可信依据 + 适用边界）、`Wisdom`（社区经验/题源，注明非规范事实）、`Gaps`（待补缺口）、`Probes`（实操必填：按配置检查/状态诊断/行为验证三类记用途、副作用、权限、版本、能证/不能证）。
- **`GLOSSARY.md`**：仅收录学习者**已理解**的核心术语（紧凑定义 + `_避免_` 易混词），不提前堆词典。

## 工作区校验脚本

结课落盘后运行只读校验器（零依赖 Python 3.9+；`scripts/check-gates.py` 为兼容转发脚本）：

```bash
python scripts/check-workspace.py [workspace_root] [--strict] [--errors-only] [--format text|json]
python scripts/check-workspace.py --self-test     # 内置回归测试
python scripts/check-workspace.py --check-skill   # 校验 skill 完整性与无泄露
```

发现顺序：命令行参数 → `TUTOR_WORKSPACE` → 向上查 `WORKSPACE.yaml` → 唯一 `learning/*/WORKSPACE.yaml`。退出码：`0` 通过（含 WARN / 旧 v9 非追溯兼容），`1` 存在 `ERROR`，`2` 参数错误或未找到 workspace。
