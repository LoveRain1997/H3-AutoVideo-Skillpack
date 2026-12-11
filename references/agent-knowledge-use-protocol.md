# Agent 知识使用协议（把资料变成可追溯决策）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

适用对象：所有阅读本 Skillpack 的 AI Agent。目的：防止「文件存在 ≠ 读过、读过摘要 ≠ 理解、理解原则 ≠ 能应用」三层断裂。

**读本文件的时机**：只有**舞蹈 / 动作迁移 / 短剧**这三条需要引用知识原文的路线要读；`image_only`、Galgame 纯文本、只出提示词不出引用任务的任务不必读。

**动作库的定位**：`source-library/dance-motion-chain-h3-Rev1.14.md` 是供 AI 阅读、理解、检索、选择、组合、改编和创作的**知识来源**，不是动作白名单或许可清单。它提供身体机制知识，不拥有否决用户创作意图的权限：**用户当前的创作要求和明确边界优先于动作库条目**。

## 1. 三层证据模型

| 层 | 含义 | 允许做什么 | 禁止做什么 |
|---|---|---|---|
| L1 索引 | `KNOWLEDGE_SOURCE_INDEX.md`、目录、章节标题 | 决定下一步读哪个文件 | 据此声称"已参考该知识" |
| L2 摘要 | `dance-motion-system.md`、`references/*.md` 摘要 | 定位原文条目编号 | 据此声称"已读过该条目" |
| L3 原文 | `source-library/dance-motion-chain-h3-Rev1.14.md` 里条目的完整「入态/分解/H3/来源」 | 引用、比较、改编 | 只看标题/编号就当读过 |

**L3 证据只适用于声明采用的库条目。** 写了 `chain` 编号的动作必须有 L3 证据。原创连接、动作变奏、综合编排不要求冒充库条目：它们在 `dance-composition.json` 里用 `description` 写清身体机制，来源标 original / adapted 即可。

## 2. 决策链（在哪一步用）

舞蹈路线：完整导入（需求、参考图、音频、**动作库完整原文**全部进入整支舞的创作上下文）→ 整体理解与综合创作（音乐、人物、服装、空间、镜头与动作知识在同一次判断里交叉，直接设计一支完整的舞；**不设独立预选清单阶段**）→ 写分镜 → 合同检查 → 最后分段，由 AI 整合写出完整 H3 提示词（`skills/h3-multimodal-prompt/SKILL.md`）。阶段与产物见 `AGENT_START_HERE.md §一`；短剧路线的对应链见 `skills/drama-director/SKILL.md`。

**动作库是全库在场的创作知识，不是待选清单。** 不得以目录、摘要、关键词搜索结果或少数候选章节替代完整原文；上下文装不下可分章分批读全库并回查，但必须真正覆盖全库，只读目录或摘要不能宣称完成全库理解。

**表演素材库按需调用**：任务涉及人物情绪表演、面部特写、微表情、角色魅力或舞者神态时，导演读取 `references/human-performance-expression-library.md` 整份原文，按动机与情境挑选，不无条件套用全部内容——性感舞蹈不必调用悲伤情绪链，开心角色不套委屈隐忍，离别场景可取情绪递进与强忍委屈，愤怒冲突可选爆发型或克制型。素材进入现有自由文本字段（编舞的 `motions[].description` / `visual_event`，短剧的 `performance_events.visible_behavior` 等），不新增字段、不另立填表流程。

本文件只规定证据要求（§1）与记录字段（§3），不重复流程本身。

## 3. 知识溯源记录（task/knowledge_trace.json）

每声明采用一条库条目，记录：

```json
{
  "source_file": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
  "locator": "### A13 展袖开臂链",
  "source_line": "《宅舞vs抖舞》左屏 10-12s",
  "read_status": "full_entry",
  "candidates_considered": ["A13", "A2"],
  "decision": "A13",
  "reason": "开场需从回眸姿态展开双臂，A13 入态=双臂体前交叉最接近首帧",
  "adaptation": "展袖幅度收小以保留矿洞空间锚定",
  "used_in": "SEG01 b0-b4"
}
```

- `read_status` 只能是 `full_entry` / `summary_only` / `unavailable`。非 `full_entry` 的条目不得作为最终稿依据。
- `candidates_considered` 可选：确有多个合适方案、比较能帮导演决策时才记录真实比较；一个最合适的来源可以直接选用，不设数量下限，也不要求跨章节各选一条。
- `decision` 必须是库里真实存在的原编号，`source_line` 必须逐字出现在库原文中；`tools/final_format.py` 对伪造编号、错行号、假引句阻断。
- 不要求每一段、每个动作都有一条 trace 记录；只有 `dance-composition.json` 里声明了 `chain` 的动作需要对应条目。

## 4. 降级规则（诚实优先）

| 情况 | 处理方式 |
|---|---|
| 原文库缺失 | 输出 `unverified_draft`，禁止标 final；在 trace 标 `unavailable`；原创编排仍可进行 |
| 某舞种动作库未随包 | 明确降级为通用编舞，标 `downgrade`，不得假称来自 Rev.1.14 |
| 只有一个候选适用 | 直接选用，无需解释 |
| 用户当前创作要求与库条目冲突 | 以用户要求为准，按原创或改编处理，在 trace 记录取舍 |

## 5. 诚实信号（出现即退回）

- 说"已参考 Rev.1.14"但声明了 `chain` 的动作在 trace 里没有条目编号与来源曲，或编号、行号、引句与库对不上。
- H3 正文出现库编号（`chain C10` 之类）；编号只留在设计文件与追溯记录里。
- 相机写多个行为堆叠（lateral slide + backward drift + close approach + arc）却各自没有触发与落幅。一个镜头里可以有多个摄影行为，前提是每个都有明确触发；镜头数量本身不是问题。
- 把案例里的 BPM、画幅、镜头、姿势、场景当成当前项目默认值。

以下**不是**问题，不触发退回：原创或综合编排的动作词；同一动作链在多段重复；连续多段都有旋转；固定机位或长停留；用户点名的大跳、一字马、转圈、拉远。这些由独立 AI 艺术评审结合完整作品判断。

