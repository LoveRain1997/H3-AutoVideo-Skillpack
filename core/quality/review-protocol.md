# 评审协议（Review Protocol）

> 适用全部路线。产物结构：`core/schemas/review-report.schema.json`（`review-report/v2`）。

## 1. 独立性

评审与创作必须是**不同会话**，且评审在看作品前不得先读创作者的自评（`review_session.saw_self_review: true` 会降级独立性）。

| 字段 | 作用 |
|---|---|
| `reviewer_type` | `self_review` 永远不满足独立评审门；`automated` 只能做合同检查，不能打分 |
| `review_session.creator_session` / `reviewer_session` | 两个 id 相同即自评 |
| `review_session.independence_level` | `separate_context` > `separate_session_same_context` > `limited` > `self_review` |
| `review_session.reviewed_hashes` | 作品改动后旧评审自动失效（哈希不符即 stale） |

评审由 Skill / 编排器**自动启动**（release candidate 时），不向用户要评审人、不要求用户维护第二个会话；用户可显式 waiver。

### 1.1 只审艺术，事实归门禁

结构、引用、时间、哈希、拍点对位这些是 checker 能判的事实，评审不复核、不重测、不重数。评审只回答艺术问题：动作是否成立、机位与剪辑是否读得通、声音与画面是否同拍、这一镜是否值得存在、提示词能否拍出来。产物是判断与设计方向——findings 指向返修点，`art-brief` 指向下一轮怎么设计，而不是把已经确定的事实再列一遍。

艺术审核是人话判断，不是机器报告：**不同业务用不同的校验提示**，按业务场景取用 `core/quality/art-requirements.md`：dance / drama / motion_transfer / galgame 各一节，各不相同、互不套用；舞蹈还配 `DANCE_PROMPT_COMPLIANCE_AUDIT.md` 的合同项，短剧看 beat 是否有可见落点，动作迁移按 `skills/video-reverse/SKILL.md` 的七条铁律，视觉小说看分支与图文分工。评审开局只带本路线那一节，不载入其他路线，**整体审一次**——五问针对整部作品作答，段只是结论的落点，不是评审单位；**五问全成立才进提示词编译**，任何一问不成立就返修设计，切段只用来说明时长容量。

## 2. findings：有证据、有定位、有修复

```json
{
  "finding_id": "F-001",
  "severity": "major",
  "dimension": "continuity",
  "refs": ["SEG03", "SHOT-08"],
  "evidence": "实际发现的问题",
  "reasoning": "为什么影响作品",
  "recommendation": "最小修复建议",
  "certainty": "high"
}
```

- `refs` 必须是**可解析的产物 id**（段 / 镜头 / 动作 / 节点 / 事件），不接受"第 3 段感觉不对"这类自由文本当唯一定位。
- 每条 finding 必须带可定点返修的 `repair_target`：落在已有的 `repair_scope` 字段（review-report schema 是 `additionalProperties:false`，不新增 `repair_target` 字段），格式 `SEGxx-SHyy/字段路径`，例 `SEG17-SH01/camera.position`；只写"全片"不算定位。
- `certainty` 区分"确定是缺陷"与"这是口味差异"；`low` 不得单独构成 BLOCKER。
- 严重度别名（路线检查器旧词 → 统一词）：`BLOCKER→critical`、`MAJOR→major`、`MINOR→minor`、`OPPORTUNITY→observation`。

### 2.1 参考不是法律（reference-not-law）

词表、编号、高度带、运镜类型只作**速记参考**，不是硬规格：违反词表本身不构成 finding。只有当它与分镜或提示词的**物理描述自相矛盾**（高度 / 距离 / 光轴 / 朝向 / 路径讲不通，或两层指向不同权威）时，才记为 finding。手写机位、固定机位、无编号机位合法，与选用编号的机位同权。

### 2.2 返修后只复审受影响段

修复完成后，复审只覆盖 finding 的 `repair_scope` 指向的段 / 镜 / 字段，以及这些改动牵连的相邻交接；**不全文重审**。未受影响的段沿用上次结论，不重复打分。

### 2.3 快速通道：先读摘要包，不读全文

评审会话的读入顺序固定，目的是把"读"从最贵的一步变成最便宜的一步。

1. **先生成摘要包**：`python -B dance-quality-system/build_review_packet.py --composition task/dance-composition.json --storyboard task/storyboard.json --plan task/segment-plan.json --prompts prompts --out task/review-packet.md`。每段八行：接续态、动作与时间、静止、音乐事件、拍点、机位、轨迹、提示词里的机位句；体积约为原始产物的十分之一。
2. **通读摘要包一遍**，按段推进，不回头复读。
3. **只在两种情况下翻原文**：摘要包里某段字段缺失或截断不足以判断；某条 finding 需要用原句作证据。翻原文只取那一段、那一段的相邻交接。
4. **一次说清**：全部待改点在一次审核里列完，由写提示词的一方一次改完；不拆成多轮报问题。
5. **findings 有上限**：critical / major / minor 合计默认不超过 12 条，observation 不超过 5 条；超出的合并同类或降为一条汇总项。评审的价值在定位，不在条数。
6. **一次审完，不拆分**：全部段、全部提示词在同一份报告里一次审完。19 个提示词文件当一份文档读——它们共用一套艺术要求、一个时钟、一条接续链；分批或拆会话会把"整体成不成立"切成互不相看的碎块，反而更慢。

摘要包是读入的起点，不是评分依据：分数仍由评审按 rubric 判断，摘要包只保证评审不必先把上万字重新读一遍。

## 3. 状态由 findings 推导

| 条件 | status |
|---|---|
| 有 `critical` finding | `REVISE` |
| 产物无法读取 / 无法评审 | `BLOCKED` |
| 未评审 | `NOT_RUN` |
| 评了但没打分 | `UNSCORED` |
| 无阻断问题 + 评分达标 | `APPROVE` |
| 用户显式 waiver（附 waiver 记录） | `WAIVED` |

**只有 `APPROVE` 满足评审门。** `WAIVED` 不等于通过；`NOT_RUN` / `UNSCORED` 永远不能被下游读成 PASS。

## 4. 评分

- 路线自己定维度与分值，`score.rubric_version` 必须写明；跨 rubric 版本的分数不可比。
- 交付线放 `core/quality/quality-bar.json`，不硬编码在各路线脚本里。
- 中间迭代允许 `scored: false`；**缺分只能是 UNSCORED，不得伪装成达标**。
- 总分与扣分、证据必须自洽（dance 的 `check` 已按此校验：算术、引用、结论）。

## 5. 评审不得做的事

- 不得用数量、标签、格式完整度当结论（GQ1）。
- 不得替用户决定"要不要这个创作方向"；可以建议，不能代替。
- 不得修改作品；只写 findings 与建议，返修由创作者执行。
- 不得在无 `refs` 的情况下给阻断级结论。
- 不得重新解码、重测音频或重新数拍：拍点/切点/时长是已落盘的事实（`time_contract.json`、`cuts_manifest.json`），评审只做数值对位；只有 manifest 与作品数值直接矛盾时，才定点复核那一秒。
- 不得因为"可以多派几个子评审"就按维度拆分会重复测量同一事实的支线；音频、时长、视觉对位都并入主评审的同一份报告。
