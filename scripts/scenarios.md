# Tutor v10 行为与校验场景清单

确定性数据约束由 `python scripts/check-workspace.py --self-test` 机判覆盖；本文件列出开课与评审时对照的核心教学与数据场景（每项只打「符合 / 不符合」）。

| ID | 场景 | 期望行为 | 唯一来源 | 机判 / 评审 |
|---|---|---|---|---|
| S1 | 新主题入门（`我想学 X`） | 先做 2 分钟第一性原理拆解：拆出 5–10 个可观察子技能 `S1..Sn`，明确推荐杠杆最高的切入块，学习者确认后即开 L0001 | `SKILL.md` 入口路由 + `STATE-AND-MEMORY.md` | 人工评审 |
| S2 | 目标不明确（`开始训练`） | 无 workspace 时只问 1 个问题，不出考核题；已有 workspace 时先报 1 句已掌握能力再给 2–3 个带时长的选项 | `SKILL.md` 入口路由 | 人工评审 |
| S3 | 久别回归（`≥14 天` 未学） | 零愧疚开场（不提断更/欠账天数）；超 14 天旧 RQ 视为 `hibernating`，第 1 课 0 个 T1 手写、0 正式考官、0 模拟面 | `SKILL.md` RETURN 模式 + `STATE-AND-MEMORY.md` | `rq-over-cap-warn-only` + 人工评审 |
| S4 | 明确意图直接执行（`继续` / `复习`） | 一句上次达成后直接按 `last_done` 续课或开复习，不再列选项菜单 | `SKILL.md` 入口路由 | 人工评审 |
| S5 | 新概念课先讲后测 | 必先完成 Teaching Block（`micro` 4 要素 / `standard` 7 要素），再出计分题；讲解不剧透考题关键子句 | `TEACHING-ENGINE.md` | 人工评审 |
| S6 | 三档输出摩擦（T1 / T2 / T3） | 默认用 **T2 关键行补全**；**T1 完整手写**每课 ≤1 次且同课不重复手写同一骨架；概念/找错/热身用 **T3 短句** | `TEACHING-ENGINE.md` | `clean-v10-zero-errors` + 人工评审 |
| S7 | 平台期 2× 失败破局 | 同一缺口连续失败 2 次时**禁止**再刷第 3 道同格式题，强制切换正交维度（慢动作追踪 / 找错 / 单变量反例 / 标准对照 / 逆向约束），随后挂 `REPAIR:` | `TEACHING-ENGINE.md` | 人工评审 |
| S8 | 费曼大白话检验 + 未知笔记本 | 新概念或修补后穿插 1 句 T3 费曼大白话检验；超纲疑问/盲区正向记入 `NOTES.md`「未知笔记本」，不判作失败 | `TEACHING-ENGINE.md` + `STATE-AND-MEMORY.md` | 人工评审 |
| S9 | 讲解后无提示答对 vs 有提示答对 | 讲解后独立做对未见变式记 `independent` + `passed`（推进 `status`，`stability` 留 `unknown`）；`hinted`/`exposed` 不得记 `passed` | `STATE-AND-MEMORY.md` | `hinted-passed`, `facet-ok-without-independent-pass` |
| S10 | 诚实执行验证（`execute`） | `type: execute` + `result: passed` 必须有 `verification_ref: VER-NNNN` 且对应验证记录 `status: passed`；只读配置查询不得冒充执行掌握 | `TEACHING-ENGINE.md` + `STATE-AND-MEMORY.md` | `execute-missing-ver`, `execute-failed-ver` |
| S11 | 面试模式四段评分（默认关闭） | 仅 `MISSION.md` 启用 `S-I*` 时开启；`passed` 需四段全 `pass` 且 `followup: pass`；`conclusion`/`reason` 非 `pass` 或 ≥2 个 `missing` 必为 `failed`；其余为 `partial` | `INTERVIEW-MODE.md` | `rubric-*`, `interview-rubric-mismatch` |
| S12 | 复习队列状态与双向 `review_ref` | `done（...）`/`failed（...）` 视为已关闭；活跃 RQ 的 `knowledge_id` 必须有 KS 文件，且 `KS.review_ref` 与活跃 RQ 双向同步；活跃非冬眠项 >4 发 WARN | `STATE-AND-MEMORY.md` | `rq-done-and-failed-prefix-not-active`, `bidirectional-review-ref-*`, `rq-over-cap-warn-only` |
| S13 | v9 老 workspace 非追溯兼容 | `protocol < 10.0`、`EV-NNNN-*.yaml` 或 `lesson <= legacy_through_lesson` 默认只输出摘要 WARN 且退出码 `0`；传 `--strict` 时升格为 ERROR（退出码 `1`） | `STATE-AND-MEMORY.md` | `legacy-default-zero-errors`, `legacy-strict-has-errors`, `legacy-through-lesson-zero-errors` |
| S14 | 非法 YAML / 重复 EV / 只读不变量 | 缺 `WORKSPACE.yaml`、YAML 解析失败、重复 `EV-NNNN` 永远 ERROR；校验器全程只读（SHA-256 哈希不变） | `HTML-AND-TOOLS.md` | `yaml-*`, `duplicate-ev`, `missing-workspace-yaml`, `clean-v10-readonly` |
| S15 | 学习者中途喊停 | 立即收尾并记 `end_reason: learner_stop`，未答题不扣分、不进 `REPAIR:`，以一句已达成收尾 | `SKILL.md` 核心铁律 | 人工评审 |
| S16 | 一张主表贯穿讲解与变式 | 讲解与练习共用同一张熟悉主表，通过改变决定性变量设计变式，不每题换虚构表 | `TEACHING-ENGINE.md` | 人工评审 |
