---
name: dance-choreography
description: Compose a complete H3 dance from the full motion library, the music, the performers and the references. Use when designing dance segments for an H3 dance MV, before prompt writing; the AI reads the library, chooses and adapts movement, composes one whole dance, and records it in dance-composition.json.
---

# dance-choreography —— 综合编舞（动作库是完整创作知识，不是白名单或预选菜单）

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

## 顶层原则

> **动作库是 AI 的完整创作知识库，不是动作白名单、预选菜单或编舞模板。AI 必须结合本次全部创作物料，在整体舞蹈创作过程中自主理解、调用、改编、组合和创造动作。动作选用与编舞属于同一个迭代过程，不设置独立的预选阶段。动作编号只用于知识溯源，不应成为编舞的组织单位或创作目标。**

## 0. 四个阶段（顺序不可颠倒，阶段之间不设预选环节）

**第一阶段：完整导入 —— 一次完整创作上下文。**
下列资料必须作为同一项完整舞蹈任务的全局共享输入一起在场：本次用户需求、创作授权与明确边界；全部人物、服装、环境、构图及风格参考图；完整音频、歌词、真实拍点、乐句与切片时间（`cuts_manifest.json`）；**动作库完整原文** `references/source-library/dance-motion-chain-h3-Rev1.14.md`（636 KB / 638,593 字节 / 5,582 行，含全部章节、条目、案例及其目录）；摄影机位、镜头运动、转场、Hero 结构与成品范例知识；目标 H3 模式、工作流输入槽位、时长与帧数能力。

完整导入是整支舞创作的前置条件。**不得以目录、摘要、关键词搜索结果或少数候选章节替代完整动作库；不得先按章节、动作名称或歌词关键词缩小知识范围，再把局部资料当成全部动作知识。** 上下文装不下 638 KB 时可以分章分批读取、建立索引并按需回查，但 AI 必须拥有对完整原文的访问能力，也必须真正覆盖全库；只读目录或摘要不能宣称完成了全库理解。跨章节发现机制之间的联系、互补与可组合关系，属于 AI 的自主创作工作。

**第二阶段：整体理解与共同创作 —— 全库知识与全部物料交叉分析，动作与镜头在同一次判断里互相推演，直接设计一支完整舞蹈，而不是先建立编号候选清单。**
音乐情绪与乐句、动作机制、人物表达、服装运动特性、空间利用、镜头表现互相影响，在同一次判断里一起分析，不是几张互不关联的分析表。**不设独立的预选清单**：动作知识的理解、选用、改编、组合与原创都在创作过程中发生，不先列编号候选表再往段落里拼。直接形成：整支作品的动作母题与身体语言、情绪发展、舞句、动作衔接、音乐对位、能量线，以及与之共用一条时间轴的镜头设计。

**编舞不是先做完再交给摄影。** 每设计一个动作，同时回答导演的问题：展开前观众看全身还是局部？要不要先看到发力前的准备？摄影机提前到位、同步跟随，还是等动作释放后再动？袖、发、身体经过镜头时能不能形成遮挡，遮挡之后揭示什么？这个动作能否同时完成音乐重拍、动作峰值和镜头切换？这些问题的答案会反过来改动作的幅度、朝向、高度和结束姿态——动作与镜头来回推演，直到两边都成立。镜头设计本身按 `skills/h3-camera-director/SKILL.md` 写；本 skill 负责保证身体动作经得起这样的观看（近距离下重心转移、支撑脚、手腕启动、惯性回收都看得见）。

舞句按歌词句与音乐段落写，不按每拍挂一条编号；整条机制确实借用库条目时才登记来源，其余 `chain: null` 写清身体机制。可以组合、重排、适配、变奏、重复，也可以创造库里没有的动作——不必为溯源强行套某条链。Hero 是承担重要视觉/表演/叙事作用的完整动作链，不等于旋转、跳跃或某个结果姿势；不套固定的"建立—发展—扩展—高潮—呼吸—收尾"。镜头数量、固定机位比例、旋转次数都不是质量指标。

**第三阶段：形成完整母稿 —— 完整的 `dance-composition.json` + 全片镜头时间轴 + 真实动作溯源。**
`dance-composition.json`（整支舞的动作发展）、`storyboard.json`（Shot Timeline：镜头是导演单位，一个生成段里可以有一个或多个镜头，一个镜头也可以跨过生成边界）、`knowledge_trace.json`（只登记实际声明借用的条目）。它们表达的是"这支完整的舞已经成立"，不是候选清单、不是待拼接素材表。过了 `check_composition.py contract` 的 `CONTRACT_PASS` 才算母稿成立。

**第四阶段：按生成段编译 H3 提示词 —— 从已经完成的完整作品派生各段提示词，不再逐段选动作、重新编舞、重新设计镜头。**
每段只取它覆盖到的镜头、该段实际发生的动作、身体状态、音乐时间与必要的连续性信息，**不再独立筛选动作库、不再局部重新编舞、不再重设整支舞、不再重新发明摄影方案**。完整动作库只在整舞创作上下文中在场，**不需要也不应该重复粘进每段最终提示词**——这里的"不复制"指的是分段提示词这一层，不是"只读少数条目"；动作库编号清单更不得充当提示词正文。

前置门仍是 `core/quality/whole-work-first.md` 的两阶段门（`gate.py --phase context` → `CONTEXT-READY`；整体设计后 `--phase design` → `DESIGN-CONTRACT-PASS`），写编排前按 `FIXED_PIPELINE.md` P0 第 5 问确认私有资料层，LoRA 按 `LORA_DECISION.md` 取得 `task/lora_decision.json` 的 `status=approved`。未经 `check_composition.py contract` 的 `CONTRACT_PASS` 不写提示词。

> **知识完整性声明**：D 系案例报告库仅首批约 30/57 份入库，**不可假定全部报告可检索**；条目缺失时如实告知用户，不得假称完整引用。

## 职责

把"这支舞是什么样"写成 `task/dance-composition.json` 的 `segments[].motions[]`（schema：`dance-quality-system/schemas/dance-composition.schema.json`）。它必须表达**AI 已经完成综合编舞后的真实结果**，不是候选动作列表、不是"每段一个编号"、不是待下游拼接的素材表。

**唯一权威源**：`dance-composition.json`。`choreography.json` 已退役，不写不读。

## 动作来源：三种都可以，只对声明用库的做溯源

| 来源 | 怎么写 | 脚本查什么 |
|---|---|---|
| 沿用库动链 | `chain` 填 motion-catalog 原编号（如 `C8`），`source` 写 `heading_line` + 逐字 `entry_quote` | 编号真实存在、行号与引句与库一致 |
| 改编库动链 | 同上，另加 `adaptations[]`（field / from / to / reason） | 同上 + 改编项格式 |
| 原创或综合编排 | `chain: null`，`source: null`，`description` 写清身体机制；可加 `custom.name` | 身体描述非空 |

- **不是每一段、每个动作或每句 H3 动作短语都要映射到库条目。** 连接动作、动作衔接、变奏、组合与适配是正常编舞工作，不需要额外授权。用户当前的创作要求就是授权依据。
- **`permission.level`（L0/L1/L2）只是来源方式的历史标记**，不决定能不能改编、能不能原创、要不要授权。`authorization` 字段保留作可选追溯。
- **声明用了库条目，就必须是真的**：`Chain Reference 合同`（`tools/final_format.py --design-file task/dance-composition.json`，E_* 阻断）要求选型记录写在 `chain_references[]`（`library` / `version` / `chain_id` / `chain_name` / `source` 真实行号 + `adaptation.retained / modified / duration_mapping`），虚构编号、写错行号都会被拦（`E_CHAIN_NAME_MISMATCH` / `E_CHAIN_SOURCE_LOCATION` / `E_CHAIN_ID_NOT_IN_LIBRARY`）；`check_composition.py` 对 `CHAIN-UNKNOWN` / `SOURCE-LINE` / `SOURCE-QUOTE` 同样阻断。不得伪造库编号或来源行号。
- **候选比较按实际需要发生**。确有多个合适方案、比较能帮导演决策时，在 `source.candidates` 与 `task/knowledge_trace.json` 记录真实比较；一个最合适的来源可以直接选用，不设数量下限。
- **编号不进提示词正文**：正文出现 `chain C10` 之类标记由 `E_CHAIN_ID_IN_H3_BODY` 阻断。编号留在设计文件与追溯记录里。
- 若某风格条目不足，诚实说明并按通用编舞或原创衔接处理，不得假称来自动作库。

## 重复、变奏与回归：由作品决定

主动作链、标志性手势、身体动机可以重复、变奏、回归或保持原样。脚本**不计数、不上限、不要求声明**：
- `reprise_of` / `variation` / `reprise_reason` 是可选追溯字段。写了 `reprise_of`，它必须指向一个真实存在的动作编号（`REPRISE-REF`）；不写也完全合法。
- `floor_layer` 是可选设计层，用来说明全片垫底的持续律动；不是 `role=floor` 的许可名单。
- 重复是否有效，由独立 AI 艺术评审结合音乐与全片语境判断。

## 身体机制清单（思考清单，不是必填十栏）

合同只要求"这个动作被描述清楚"：`description` 非空，或 legacy `expansion` 有 `state.in/out` 且至少两项实质内容。写 `motion.description` 时把下面十项过一遍，按动作需要写：

1. **入口状态**：支撑脚/重心、骨盆躯干朝向、手臂位置、头/视线、道具与地面接触、残余惯性。
2. **身体机制**：从支撑脚→重心→骨盆→躯干→肢体的因果链，可执行、可拍摄。
3. **力的来源**：这一拍的动力从哪来（蹬地/离心/旋转惯性）。
4. **路径**：末端与重心的空间轨迹。
5. **逐拍阶段**：每拍相对位置（跨 BPM 网格可移植）。
6. **峰值**：主 accent 的拍位与物理形态。
7. **惯性**：峰值后的跟随运动（头发/袖/裙）。
8. **回收**：恢复到可衔接状态的动作。
9. **出口状态**：本链的 out_state 是下一条链的 in_state；衔接用结构化 `state.out_id` / `state.in_id` 比对（有 id 时）。跨段如何入段由 `h3-multimodal-prompt` §6.1 的入段模式决定。

写进提示词的动作不能只有结果姿势：准备（重心/支撑脚先发生什么）→ 发力路径 → 恢复（如何进入下一姿态）要能被 H3 执行。这是可执行性要求，由独立 AI 评审判断是否写清，不是脚本按关键词打分。

## 仍然成立的确定性合同

- **Hero**：`role=hero` 的动作带 `hero` 块（`hero_id / family / music_peak / visual_purpose / feasibility / lock`），峰值与锁定落在本动作 `range` 内。Hero 不设数量配额。
- **Continuity Engine（P0）**：Recovery 与 Exit State 必须描述同一最终状态（`E_RECOVERY_EXIT_CONFLICT`）；每段正文声明入口与出口姿态，缺失由 `W_HANDOFF_MISSING` 报告，语义由评审判断。
- **圈数必须是确定值**：有节拍数据时 `two to three turns` 这类模糊表达由 `E_MOTION_COUNT_VAGUE` 阻断；旋转字段、圈数、轴向、时间窗合法（`ROTATION-FORM`）。旋转的数量与位置不设上限，不由脚本评价。
- **Capability Registry（可执行性门）**：复合高负荷动作标 `W_CAPABILITY_HIGH_LOAD` 并送 Capability Registry 与实际生成验证；`around/about` 时间由 `W_TIME_VAGUE` 提示。这是物理可执行性，不是动作禁令。
- **时间线**：有音频时按实测拍点（manifest beats）落秒；无音频不编 BPM。动作容量参考（0.3–0.6s 一个 crisp accent，0.6–1.2s 一个短链，1.2–2.5s 一个复合乐句）只是经验，不是配额。
- **段落类型**：`segment.kind=dance/insert/establishing`；只有 dance 段必须有动作。

## 质量门（自检后再写提示词）

- [ ] 每个动作有身体描述，不是只有编号；Hero 动作是完整链
- [ ] 声明用库的动作：编号真实、行号与引句与库一致；原创/改编动作标清来源方式
- [ ] 链间 `state.out_id` == 下一条 `state.in_id`（有 id 时）；跨段入口/出口姿态已声明
- [ ] 圈数、轴向、时间窗确定；无音频时不出现 BPM/歌词/`<Audio N>`
- [ ] 成稿过 `python tools/final_format.py <项目根> --merged-file <合并稿> --design-file task/dance-composition.json`：Chain Reference 对库核验、正文无编号泄漏、Recovery↔Exit / Hero / 镜头几何 / 圈数 / Audio 绑定全部 E_* 为零
- [ ] 全部写完只运行一次 `python tools/gate.py <项目根>`，按报告修改

