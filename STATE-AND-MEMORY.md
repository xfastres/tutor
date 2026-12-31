# 状态与记忆系统（STATE-AND-MEMORY）

初始化 workspace、课末批量落盘、`REVIEW`/`RETURN` 排期或兼容 v9 旧 workspace 时读本文件。

## 工作区结构与单一事实源

- **初始化必建**：`WORKSPACE.yaml`、`MISSION.md`、`REVIEW-QUEUE.md`、`NOTES.md`、`KNOWLEDGE-STATE/<id>.yaml`。
- **按课建**：`lessons/NNNN-slug.plan.md`（~25 行）、`evidence/LNNNN.yaml`（课末一次写）、`learning-records/NNNN-slug.md`（~10 行）。
- **按需懒建**：`INTERVIEW-BANK.md`、`lessons/INTERVIEW-NOTES.md`、`RESOURCES.md`、`GLOSSARY.md`、`reference/`、`assets/`、`lessons/*.html`。

| 事实类别 | 唯一事实源（他处仅引用） |
|---|---|
| 协议 / `last_ev` / `last_session` | `WORKSPACE.yaml` |
| 使命、`S1..Sn`、真实上下文、环境、面试开关 | `MISSION.md` |
| `status`/`stability`/`facets`/`used_in`/`review_ref` | `KNOWLEDGE-STATE/<id>.yaml` |
| 原始证据与实操 `VER-NNNN` | `evidence/LNNNN.yaml` |
| 到期复测与 `REPAIR:` 日期 | `REVIEW-QUEUE.md`（唯一日期源） |
| 偏好、**未知笔记本**、运维注记 | `NOTES.md` |
| 课中简报 / 课后 10 行记录 | `lessons/*.plan.md` / `learning-records/*.md` |

## 核心文件 Schema

### `WORKSPACE.yaml`
```yaml
protocol: v10.0
timezone: Asia/Shanghai
locale: zh-CN
last_ev: 12               # >= 所有 evidence 最大 EV 号
last_session: 2026-04-01  # 用于检测 >=14 天 RETURN
# legacy_through_lesson: 0  # 可选：升级旧 workspace 历史免审课号
```

### `MISSION.md`
6 节：①目标与动机（Why）②第一性原理子技能 `S1..Sn`（标最高杠杆起点）③真实上下文（可选，如 `~/projects/my-app`、主表/模块，禁密钥）④约束与环境（目标版本、只读边界、沙箱状态）⑤Out of Scope ⑥面试线（默认 `不适用`，启用列 `S-I*` 与节奏）。

### `KNOWLEDGE-STATE/<id>.yaml`（移除 v9 冗余 `dimensions`）
```yaml
id: covering-index
name: 覆盖索引与回表判断
mission_ids: [S3]
status: functional        # exposed|familiar|functional|transferable
stability: unknown        # unknown|fragile|stable
verified_execution: true  # 可选；面试模式另加 expression: untested|partial|strong
facets:
  - id: pk-in-secondary-leaf
    claim: 二级索引叶子带主键，查索引列+主键免回表
    state: ok             # ok|decayed|untested
    last_verified: 2026-04-01
    evidence_ids: [EV-0012]
misconceptions: []
depends_on: [btree-basics]
used_in: [{capability_id: composite-index-order, lesson_id: L0005, evidence_id: EV-0021}]
review_ref: null          # 对应未关闭 RQ-xxxx 或 null（双向一致）
last_examined: 2026-04-01
```

### `evidence/LNNNN.yaml`（课末一次写，`lesson_id` 匹配文件名）
```yaml
lesson_id: L0003
capability_ids: [covering-index]
verifications:  # 仅 type: execute 需要
  - id: VER-0001
    method: deterministic_execution # | reproducible_static | llm_semantic
    status: passed                  # | failed | inconclusive
    environment: read-only-prod     # sandbox | test | read-only-prod | null
    observed_behavior: "EXPLAIN Extra 含 Using index，未回表"
    executed_at: 2026-04-01T10:15:00+08:00
evidence:
  - id: EV-0012
    task_id: 0003-P2
    capability_id: covering-index
    facet_id: pk-in-secondary-leaf
    type: produce        # recall|produce|diagnose|execute|interview
    tier: T2             # 可选：T1|T2|T3
    result: passed       # passed|partial|failed
    source: lesson       # lesson|examiner|review|transfer_reuse|mock
    assistance: independent # independent|hinted|exposed
    observed_at: 2026-04-01T10:10:00+08:00
    summary: "补全主键+索引列并判断免回表"
    # execute+passed 必填 verification_ref；interview 必填 parts/followup
```

### 其余核心文件
- **`REVIEW-QUEUE.md`**：列 `id | knowledge_id | facet | due | action | status`（`scheduled|hibernating|done|failed`，可附注如 `done（EV-0018）`）；`knowledge_id` 须在 KS 存在且与 `review_ref` 双向同步。
- **`lessons/NNNN-slug.plan.md`（~25 行）**：课型/深度/能力/核心问题/主表与探针/进度行（`last_done=... | 待重试=... | 考官=未开始/done`）、`teaching_block` 清单、覆盖矩阵、答案钥匙与过线行、考官计划。
- **`learning-records/NNNN-slug.md`（~10 行）**：日期、课号、`end_reason`（`completed|learner_stop|timebox`）、达成、缺口、状态变化、下一步。
- **`NOTES.md`**：`## 偏好（Preferences）`、`## 未知笔记本（Unknowns）`（正向记录好奇与盲区作 ZPD 燃料，不记 `misconception`）、`## 运维记录`。

## 无悖论判定与稳定性规则

1. **`assistance` 只测本题提示度**：讲解后无本题提示答对未见题 = `independent`；`hinted` 上限 `partial`，`exposed` 仅记纠正，两者禁 `passed`。
2. **`source` 分离流畅度与存储强度**：课内（`lesson`/`examiner`）`independent+passed` → 设 `facet.state: ok`（须 ≥1 独立通过 EV）并推进 `status`，`stability` 留 `unknown`；跨会话（`review`/`transfer_reuse`/`mock`）`independent+passed` 且已测 facet 全 `ok` → 升 `stability: stable`；延迟/复用失败 → `facet.state: decayed`、`stability: fragile`，建 `REPAIR:`。
3. **静默自纠**：记账失误原地修正（可补简短 `corrected:`）并告知一句，不重考学习者。
4. **课末批量写入**：`evidence/` → `KNOWLEDGE-STATE/` → `REVIEW-QUEUE.md` → `WORKSPACE.yaml`（更新 `last_ev`/`last_session`）→ `learning-records/` → 跑 `python scripts/check-workspace.py`。

## 双通道记忆与间隔阶梯

遗忘是提取练习的负重。
- **通道 A（`REVIEW-QUEUE.md`，活跃非冬眠 ≤4）**：仅收 `REVIEW`/`REPAIR:`/`decayed` facet；`ADVANCE` 不入队。基准 **`1d → 3d → 7d → 30d`**：独立通过升档（`stable` 转通道 B）；`partial`/`hinted` 维持或退档；`failed` 换维后重置 `1–2d` `REPAIR:`。超 4 条合并同周项、普通项降通道 B 或延期（`REPAIR:` 不静默丢弃）。
- **通道 B（R0 + 螺旋 `used_in`）**：`ADVANCE` 靠 0–1 条 R0 与 P5 复用保持活跃并回写旧 KS `used_in`。
- **冬眠融冰**：`last_session >= 14d` 时超期项自动 `hibernating`，回归后每课解冻 ≤1 条。

## Legacy v9.x 非追溯兼容

零破坏、非追溯：自动兼容读取 v9 `dimensions`、9 种旧 EV `type`、`light_hint`/`strong_hint`/`answer_exposed`、旧 `EV-NNNN-*.yaml` 及字符串 `used_in`。历史课永不追溯判错；新课按 v10 写入；升级旧 workspace 到 `v10.0` 可在 `WORKSPACE.yaml` 设 `legacy_through_lesson: <N>`。
