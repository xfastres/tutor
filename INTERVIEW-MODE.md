# 面试模式协议（INTERVIEW-MODE）

**默认关闭**。仅当面试模式已启用，或本会话明确要求 `模拟面` / 面试口述时读本文件。

## 启用规则

- **长期启用**：`MISSION.md`「面试线」定义活跃 `S-I*` 目标或面试节奏，且未写 `不适用`。
- **默认关闭**：未启用时不采题、不排课内口述与考官 E-F、不插模拟面。
- **单次不改配置**：临时 `考我` / `模拟面` 仅限本会话，**绝不**修改 `MISSION.md`。

## 确定性四段评分标准

口述（`type: interview`）测 60 秒表达，不替代生成/实操证据。评估 5 字段——`parts` 下的 `conclusion`（先给判断）、`reason`（机制因果链）、`boundary`（反例/失效/版本差异）、`example`（具体可验证例子），加顶层 `followup`（一层追问，漏追问记 `missing`）；取值严格为 `pass | partial | missing`。

### 唯一结果映射（与 `scripts/check-workspace.py` 100% 一致）

| `result` | 确定性判定条件 |
|---|---|
| **`passed`** | 四段（`conclusion`/`reason`/`boundary`/`example`）全 `== pass` **且** `followup == pass` |
| **`failed`** | `conclusion != pass` **或** `reason != pass` **或** 四段中 `missing >= 2`（或核心事实错误） |
| **`partial`** | 其余情况（即 `conclusion` 与 `reason` 皆 `pass`，`boundary`/`example` 至多 1 个 `missing`，或 `followup != pass`） |

`unverified` 题只练不判分。口述结果同步更新 KS 的 `expression`（`untested | partial | strong`）。

### 标准合规 EV 示例

```yaml
- id: EV-0015
  task_id: 0003-EF
  capability_id: covering-index
  facet_id: pk-in-secondary-leaf
  type: interview
  tier: T3
  result: partial          # conclusion/reason/boundary 全 pass，仅 example 缺 1 段 → partial
  source: examiner
  assistance: independent
  observed_at: 2026-04-01T10:35:00+08:00
  parts:
    conclusion: pass
    reason: pass
    boundary: pass
    example: missing
  followup: pass
  summary: "结论、回表原因与边界清晰且接住追问，缺具体查询实例"
```

> 若 `example` 也为 `pass` → `passed`；若 `reason != pass` 或 `boundary`+`example` 皆 `missing` → `failed`。

## 单轮追问与每课口述轮换

- **单轮追问**：必须当轮完成；遗漏直接记 `followup: missing`（落 `partial`），绝不跨课补考。
- **每课最多 1 道口述**（计入本课 ≤6 交互上限）：默认放课末 E-F；**仅当** R0 旧能力有 `decayed` facet 或上次口述 `failed` 时，轮换至开场考该旧能力（绝不提前考今日新概念）。

## 题库结构与采集协议

- **`INTERVIEW-BANK.md`（学习者可见）**：固定列 `id (IQ-0001+) | 类型 (knowledge/project/hr) | 题面摘要 (≤60字，无答案) | 关联 (S-I*/cap#facet) | 来源 (URL/自建) | 可信度 (official/curated/unverified) | 难度 (初/中/高) | 状态 (未用/已用-通过/已用-崩/退役) | 上次使用 | 结果`。表后**禁放答案与关键词提示**。
- **`lessons/INTERVIEW-NOTES.md`（Tutor 侧）**：四段参考答案、追问链、常见错答与官方 fact-check 注记。
- **状态机**：`未用` —(`passed`)→ `已用-通过` —(累计 3 次)→ `退役`（留原行）；`failed` → `已用-崩` + 建 `REPAIR：缺段`（修复通过→`已用-通过`）；`partial` 不改状态仅填结果。活跃题 ≤20。
- **课后 5 分钟采集**：中英+面经检索 2–3 次 → 只收映射到本课/弱点的 2–4 题 → 官方文档核对（存疑标 `unverified`）→ 只留摘要与 URL，禁复制原文与私密数据。

## 5 题限时模拟面（MOCK）

每 3 课或复习债信号时触发（15–30 分钟）：固定 **5 题**，`旧:新 ≈ 2:1`，兼顾 `knowledge`/`project`/`hr`，有 `已用-崩` 必含（无不阻断），同场不重。每题 60–120 秒 + 1 层追问，结束后统一出四段报告：写回题库、崩题建 `REPAIR:`、触及旧能力回写旧 KS `used_in`。
