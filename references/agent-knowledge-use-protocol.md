# Agent 知识使用协议（把资料变成可追溯决策）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

适用对象：所有阅读本 Skillpack 的 AI Agent。目的：防止「文件存在 ≠ 读过、读过摘要 ≠ 理解、理解原则 ≠ 能应用」三层断裂。

**读本文件的时机**：所有路线先执行 §0 的通用读取协议。§1–§5 的三层证据、`knowledge_trace` 与动作库规则，主要适用于舞蹈 / 动作迁移 / 短剧；其他路线不因这些字段被强制套用动作库流程。

**动作库（仅舞蹈路线）的定位**：`source-library/dance-motion-chain-h3-Rev1.14.md` 是供 AI 阅读、理解、检索、选择、组合、改编和创作的**知识来源**，不是动作白名单或许可清单。它提供身体机制知识，不拥有否决用户创作意图的权限：**用户当前的创作要求和明确边界优先于动作库条目**。

## 0. 通用读取协议（所有路线）

读取策略是工作口径，不是新增 JSON 字段：

| 策略 | 含义 | 允许的结论 |
|---|---|---|
| `FULL_UNIT` | 完整覆盖本次用户指定的创作单元 | 可对该单元作整体判断 |
| `FULL_CORPUS` | 首次导入或知识库版本更新时完整覆盖可复用知识库 | 可声明该版本的全库覆盖已完成 |
| `TARGETED` | 只读与当前具体问题相关的原文范围 | 只能对读到的范围作判断 |
| `SAMPLED` | 按业务明确规定的采样方式覆盖资料 | 必须说明采样方法和未检查范围 |
| `NOT_APPLICABLE` | 本任务不需要该来源 | 不加载、不追问、不建虚假记录 |

**范围判定**：当前创作单元的全部用户物料用 `FULL_UNIT`；v2 的 Skill 取执行卡及适用原文章节，v1 按全文合同；仅明确执行全库导入或版本审计时用 `FULL_CORPUS`；日常创作（含首次使用 v2）按问题 `TARGETED`；案例和探索性比较才允许 `SAMPLED`；与任务无关的资料是 `NOT_APPLICABLE`。不得用“按需读取”把必需物料降成片段，也不得用“完整”把全部业务资料都塞进上下文。

**专业知识定位**：v2 可通过 `knowledge search --library camera/performance/drama/dance/continuity`（实际填写其中一个库名）及 `knowledge search --motion` 查询内置原文。搜索词来自当前导演问题（例如人物看哪里、镜头从何处观看、支撑脚如何回收、上一段眼神状态），不是质量判定词表。命中只提供定位、匹配词和原文行范围；用 reading page 读取适用完整条款，必要时扩展至 section_end_line、其他相关章节或原始案例。使用已有来源/应用位置记录；不得据搜索分数判断动作适用性、创作质量或强制命中数量。未命中先换词或按标题查阅，无依据则明确原创或未知。不要求全库预读；原文需要完整理解时续读。非视频任务直接打开对应原文路径。

**截断续读**：工具返回截断、目录、摘要或搜索片段时，不算读完。从最后一个成功读取的行号、章节或稳定锚点继续；覆盖完成前不得声称完整。只要来源仍可访问，AI 就自行续读，不把未读清单交给用户代办；确实不可访问时才说明缺口并降低结论范围。

**证据链（复用现有文件，不新建台账）**：

- 声明：来源写 `task/creative_context.json` 的 `sources[]`，只用现有 `source_id / kind / path / content_class / declared_coverage / read_ranges / role / notes`；不新增 `knowledge_sources[]`。
- 阶段模式（reading-receipt/v2）用 `reading plan --project P --stage design` 获取范围，`reading page --project P --stage design --path 文件路径` 获取原文，后续页使用返回的 `--cursor`。页面与来源仅用于定位。每阶段用 `reading open --project P --stage 阶段` 固定该阶段来源版本，必要时加 `--content` 返回正文。阶段依次为 intake、design、prompts、capability、build、preflight，按交付目标停止。用 `reading verify --project P --stage 阶段` 核对累计来源。切换旧版时用 `reading open --project P --migrate` 重新获取全文，切入阶段模式用 `reading open --project P --stage intake --migrate`。切换重建回执，旧证据不继承。
- v1 兼容模式。必读 Skill/知识库：舞蹈 / 短剧 / 动作迁移在进入 design/prompts 门禁前跑 `python scripts/h3av.py reading open --project <工程> --route <路线>`，由 `core/quality/route-reading-contract.json` 定义必读清单，`task/reading-receipt.json` 记录每个文件的归一化 SHA256、总行数和 `1-N` 全文覆盖；`h3av check` 会重算当前文件，缺失、过期、片段登记都阻断。它证明文件被机器完整打开，不证明 AI 的理解；理解仍由 G1/G2/G3 与独立评审负责。
- 可核对事实：项目有 v2 上下文并走 `h3av check` 时，`tools/creative_context_resolver.py` 读取真实文件，把 `source_sha256 / byte_length / total_lines / verified_coverage` 写入 `computed.source_integrity`；`gate_status` 输出这些事实。
- 采用库条目：舞蹈路线按 §3 写 `task/knowledge_trace.json`；动作迁移、短剧按各自 Skill 的现有追溯字段，不另建平行表。
- 边界：`declared_coverage` 仍只用 `full / partial / none / unknown`；`verified_coverage` 是脚本核对结果。两者都只证明范围与文件事实，不证明 AI 已理解或创作正确。

## 1. 三层证据模型

| 层 | 含义 | 允许做什么 | 禁止做什么 |
|---|---|---|---|
| L1 索引 | `KNOWLEDGE_SOURCE_INDEX.md`、目录、章节标题 | 决定下一步读哪个文件 | 据此声称"已参考该知识" |
| L2 摘要 | `dance-motion-system.md`、`references/*.md` 摘要 | 定位原文条目编号 | 据此声称"已读过该条目" |
| L3 原文 | `source-library/dance-motion-chain-h3-Rev1.14.md` 里条目的完整「入态/分解/H3/来源」 | 引用、比较、改编 | 只看标题/编号就当读过 |

**L3 证据只适用于声明采用的库条目。** 写了 `chain` 编号的动作必须有 L3 证据。原创连接、动作变奏、综合编排不要求冒充库条目：它们在 `dance-composition.json` 里用 `description` 写清身体机制，来源标 original / adapted 即可。

## 2. 决策链（在哪一步用）

舞蹈路线：完整导入需求、参考图、音频与适用动作原文（按下述版本规则）→ 整体理解与综合创作（音乐、人物、服装、空间、镜头与动作知识在同一次判断里交叉，直接设计一支完整的舞；**不设独立预选清单阶段**）→ 写分镜 → 合同检查 → 最后分段，由 AI 整合写出完整 H3 提示词（`skills/h3-multimodal-prompt/SKILL.md`）。阶段见根 `SKILL.md`，详细产物见 `AGENT_ROUTE_GUIDE.md` 对应路线；短剧路线的对应链见 `skills/drama-director/SKILL.md`。

**阶段模式按整支舞的动作、风格和衔接需求查找原文，保留条目、出处与应用位置；目录或摘要只用于定位。以下全库要求仅适用 v1。** 不得以目录、摘要、关键词搜索结果或少数候选章节替代完整原文；上下文装不下可分章分批读全库并回查，但必须真正覆盖全库，只读目录或摘要不能宣称完成全库理解。

**表演素材库按需调用**：任务涉及人物情绪表演、面部特写、微表情、角色魅力或舞者神态时，导演按 performance 库定位 `references/human-performance-expression-library.md` 的完整适用条目（必要时全文），按动机与情境挑选，不无条件套用全部内容——性感舞蹈不必调用悲伤情绪链，开心角色不套委屈隐忍，离别场景可取情绪递进与强忍委屈，愤怒冲突可选爆发型或克制型。素材进入现有自由文本字段（编舞的 `motions[].description` / `visual_event`，短剧的 `performance_events.visible_behavior` 等），不新增字段、不另立填表流程。

本文件规定通用读取（§0）、证据要求（§1）与记录字段（§3），不重复各业务创作流程。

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

## 3.1 Guidance / Pressure 的读取矩阵（不新增读取枚举）

两种 Grilling 模式共用本协议已有的 `FULL_UNIT / FULL_CORPUS / TARGETED / SAMPLED / NOT_APPLICABLE` 与 `h3av reading open` 回执，不另建读取级别或第二套回执。

| 任务模式 | 目标 Skill | 相关知识 | 执行实现 |
|---|---|---|---|
| Guidance 探索 | 目标 Skill 完整核心指令（FULL_UNIT） | 索引和与当前候选方向有关的完整知识单元；确定方向后再扩展 | 尚未进入执行时不加载全部节点/脚本；讨论能力时读能力说明 |
| 正式创作 | 当前路线规定的完整 Skill 与必读物料 | 该路线规定的完整知识范围；舞蹈按当前阅读合同取原文 | 按任务阶段读取实际执行能力 |
| Pressure 局部审计 | 被审查 Skill FULL_UNIT | 方案引用的每个知识单元 FULL_UNIT | 涉及执行的 Schema、目录、代码、Checker 和相关测试 FULL_UNIT |
| Pressure 全库审计 | 被审查 Skill FULL_UNIT | 目标知识库 FULL_CORPUS | 只审与审计目标有关的执行实现 |

v1 的 `reading-receipt.json` 证明指定文件覆盖完整（哈希 + 行数 + 全文范围），**不证明 AI 理解正确或创作正确**；`task/knowledge_trace.json` 记录实际采用的来源，不是完整阅读回执。两者职责不得混用。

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

