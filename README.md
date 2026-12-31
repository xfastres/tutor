# Tutor v10.0 — Adaptive Stateful AI Private Tutor

> **以学习证据驱动教学，而非按大纲放课件。**
> *An evidence-driven, zero-dependency stateful tutoring skill for Cursor, Claude Code, Codex CLI, and Antigravity.*

[![Version](https://img.shields.io/badge/version-v10.0.0-1c1917?style=flat-square)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-2f6f4f?style=flat-square)](LICENSE)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-3b6998?style=flat-square)](#工作区校验器)
[![Agents](https://img.shields.io/badge/agents-Cursor%20%C2%B7%20Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Antigravity-6b4c9a?style=flat-square)](#30-秒快速开始)

---

**掌握 = 模式组块（Pattern Chunking）；熟悉 ≠ 掌握，识别 ≠ 提取。**

Tutor 是一个跨 Agent、纯 Markdown + YAML 的有状态自适应教学引擎。它把学习者的每一次作答、误解、实操输出与衰减轨迹沉淀在本地 `learning/<topic>/` 工作区中——**用你的真实学习证据动态改变下一节课**，而不是机械播放大纲。

## 30 秒快速开始

### 1. 一键安装（零依赖软链，一份源码所有 Agent 共用）

```powershell
# Windows (PowerShell)
powershell -ExecutionPolicy Bypass -File scripts/install.ps1 -All
# 常用选项: [-Cursor] [-Antigravity] [-Project <项目路径>] [-Check] [-DryRun] [-Uninstall]
```

```bash
# macOS / Linux
bash scripts/install.sh --all
# 常用选项: [--cursor] [--antigravity] [--project DIR] [--check] [--dry-run] [--uninstall]
```

默认链接至 `~/.agents/skills/tutor`、`~/.claude/skills/tutor`、`~/.codex/skills/tutor`；`--all` 额外覆盖 `~/.cursor/skills/tutor` 与 Antigravity（`~/.gemini/antigravity/skills/tutor`）。卸载仅移除指向本目录的链接，绝不误删源码或其他仓库的链接。

> 不支持斜杠命令的 Agent，直接说：「读 `<skill路径>/SKILL.md`，帮我开始学 X」。workspace 默认落在当前目录 `learning/<topic>/`，也可通过环境变量 `TUTOR_WORKSPACE` 指定。

### 2. 日常调用

| 指令 | 发生什么 |
|---|---|
| `/tutor 我想学 Redis` | 建精简工作区，跑 **2 分钟第一性原理拆解**（5–10 个子技能 `S1..Sn` + 最高杠杆起点），确认后立即开课（面试模式默认关） |
| `/tutor 继续` | 从上次未完成课的 `last_done` 直接续课，或按证据推进下一 ZPD 步 |
| `/tutor 开始训练` | 模糊入口不考你：先赢后债开场，给 2–3 个带分钟数的选项 |
| `/tutor 15 分钟` | 短时新知（`micro` 深度：4 元素讲解块 + 1 次独立 T2/T3 验证，无完整考官） |
| `/tutor 今天只听` | 零负担签到（≤200 字串讲脉络 + 0–1 轻题，来了就算赢） |
| `/tutor 复习` | 不开新课，清到期队列与 `decayed` facet（优先 T2/T3，最多 3 项） |
| `/tutor 考我 L0003` | 单会话考官检验（不改 `MISSION.md`） |
| `/tutor 模拟面` | 单会话 5 题限时模拟面（长期开启面试模式需写入 `MISSION.md`） |
| *(隔 ≥14 天回来)* | **自动触发 `RETURN` 长间隔回归**：零愧疚开场、冻结旧债、10 分钟 T3 轻松热身 |

## 7 步学习飞轮（The Learning Flywheel）

```text
[1. 第一性原理拆解] ──► [2. 讲解组块 + 60–80% 分级练习]
        ▲                                      │
        │                                      ▼
[7. 工匠身份 & 零愧疚回归] ◄── [5. 间隔提取 1→3→7→30] ◄── [3. 快反馈对照 + 4. 费曼大白话 & 未知本]
                                               │ (同缺口连错 2×)
                                               ▼
                                    [6. 换维破局，绝不硬刷]
```

- **先讲后测（Explain-then-Practice）**：新概念先发高质量讲解块（真实场景 → 机制因果 → 案例 A → 单变量对照 B → 边界 → 验证 → 一句话模型），再做独立验证；严禁把教学变成无讲解审讯。
- **3 档作答摩擦校准（T1 / T2 / T3）**：以 **`T2` 关键行补全**为默认（砍掉 ~70% 机械样板打字，保留生成效应），`T1` 完整手写每课硬顶 ≤1 次，`T3` 短句/找错/费曼大白话负责机制与热身。
- **2× 连错换维破局（Plateau Breaker）**：同一缺口失败 2 次禁止刷同形态第 3 题，强制切入 5 个正交维度之一（慢动作推演 / 找错 / 单变量反例 / 标答对照微填空 / 约束反转），随后挂 `REPAIR:` 留给睡眠巩固。
- **流畅度 ≠ 存储强度**：课内独立通过只推进 `status`（`stability: unknown`）；跨会话延迟或迁移复用独立通过才升 `stable`，配合 `1d → 3d → 7d → 30d` 自适应间隔与双通道防复习债机制。

## v9.5 → v10.0 核心进化

| 维度 | v9.5.1 | **v10.0** |
|---|---|---|
| 技能文件体积 | 20 个 Markdown，~196 KB（单课加载 ~67 KB） | **5 个精简文件，~26 KB（单课仅读 1–2 个，省 ~85% Token）** |
| 规则一致性 | 存在 4 处跨文件冲突（提示死锁、四段映射等） | **零冲突单一事实源**：`assistance` 与 `source` 解耦，四段映射确定化 |
| 作答疲劳控制 | 动辄连续多段完整手写，易触发倦怠与弃坑 | **3 档作答系统**（T1 ≤1/课、T2 补全默认、T3 轻检）+ 60%–80% 甜蜜区 |
| 长期断学回归 | 积压逾期队列形成愧疚墙 | **自动 `RETURN` 模式**（≥14 天）：零愧疚开场、旧债冬眠融冰、首课护栏 |
| 教学互动前端 | 卡片重阴影、宽表易截断、无填空组件 | **Tufte 静雅排版**、响应式 `.table-wrap`、全新离线 **`.cloze` T2 填空组件** |
| 工作区校验器 | 规则硬编码、旧工作区追溯报错 | **零依赖 `check-workspace.py`**（Semver 协议、纯 Python 完整 YAML 解析、v9 非追溯兼容） |

## 架构总览

### 5 个按需加载的 Agent 文件

| 文件 | 唯一职责 | 何时加载 |
|---|---|---|
| [`SKILL.md`](SKILL.md) | 入口路由、长间隔回归、课型与深度、十条核心铁律、加载索引 | 每次 `/tutor` 调用 |
| [`TEACHING-ENGINE.md`](TEACHING-ENGINE.md) | 讲解块与防泄题、3 档作答系统、快反馈与费曼检验、2× 换维破局、只读安全与诊断 | 新概念 / 练习课或卡壳时 |
| [`STATE-AND-MEMORY.md`](STATE-AND-MEMORY.md) | 工作区结构、精简 Schema、无悖论判定、双通道记忆与间隔阶梯、v9 兼容 | 结课写状态、`REVIEW`/`RETURN` 或初始化 |
| [`INTERVIEW-MODE.md`](INTERVIEW-MODE.md) | 显式面试开关、确定性四段评分标准、题库与采集协议、5 题 `MOCK` | 仅面试模式启用或明确要求模拟面时 |
| [`HTML-AND-TOOLS.md`](HTML-AND-TOOLS.md) | 自包含静态资产、讲解页/复习页模板、`.cloze` 组件、`RESOURCES`/`GLOSSARY`、校验器 | 生成 HTML、配置探针或运行校验时 |

### 学习工作区结构（按需懒创建）

```text
learning/<topic>/
├── WORKSPACE.yaml             # protocol: v10.0, last_ev, last_session
├── MISSION.md                 # Why + 第一性原理 S1..Sn + 真实上下文 + 环境 + 面试开关
├── REVIEW-QUEUE.md            # 通道 A 到期队列（活跃项 ≤4，超期自动 hibernating）
├── NOTES.md                   # 学习偏好 + 未知笔记本（Unknowns）
├── KNOWLEDGE-STATE/<id>.yaml  # status / stability / facets[] / used_in[] / review_ref
├── lessons/NNNN-slug.plan.md  # ~25 行课中简报（Agent 侧）
├── evidence/LNNNN.yaml        # 课末一次批量写入的原始证据与 VER-NNNN 实操记录
├── learning-records/          # ~10 行课后成长摘要
└── assets/ & lessons/*.html   # （可选）自包含 Tufte 风格讲解页与复习页
```

## 工作区校验器

提供零依赖 Python 3.9+ 只读校验脚本（保留 `scripts/check-gates.py` 作为兼容转发入口）：

```bash
python scripts/check-workspace.py [workspace_root]     # 校验指定或自动发现的 workspace
python scripts/check-workspace.py --self-test          # 运行全量内置回归测试
python scripts/check-workspace.py --check-skill        # 校验 skill 自身文档链接与完整性
python scripts/check-workspace.py --format json        # JSON 输出，便于脚本/CI 集成
```

现有 v9.x 工作区**无需破坏性迁移**：校验器按 Semver 自动识别旧协议并启用非追溯兼容模式，零误报退出 `0`。

## 理念与致谢

- **Matt Pocock**：持久学习工作区、使命驱动、ZPD、可信一手来源与速查沉淀。
- **YJango**：例子驱动建模、单变量强对照、及时诚实反馈、分解与迁移。
- **认知科学与刻意练习**：模式组块（Pattern Chunking）、提取练习（Retrieval Practice）、合意困难（Desirable Difficulties）、提取流畅度 vs 存储强度（Bjork）、费曼输出与换维破局。

完整演进历史见 [`CHANGELOG.md`](CHANGELOG.md)，开源许可见 [`LICENSE`](LICENSE)（MIT）。
