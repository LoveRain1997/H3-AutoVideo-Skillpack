---
name: dance-choreography
description: Compose a complete H3 dance from the full motion library, the music, the performers and the references. Use when designing dance segments for an H3 dance MV, before prompt writing; the AI reads the library, chooses and adapts movement, composes one whole dance, and records it in dance-composition.json.
---

# dance-choreography —— 综合编舞（动作库是知识来源，不是许可清单）

## 0. 正确流程：完整导入 → 理解 → 选材 → 综合编舞 → 整合写提示词

1. **完整导入**。设计前让以下内容同时进入上下文：本次用户需求、创作授权与明确边界；全部人物/服装/环境/构图/风格参考图；完整音频、歌词、真实拍点/乐句/切片时间（`cuts_manifest.json`）；目标 H3 模式、工作流输入槽位、时长与帧数能力；**动作库完整原文** `references/source-library/dance-motion-chain-h3-Rev1.14.md`（约 636 KB，随包导入）及其目录；与本次舞种相关的摄影、镜头、转场、Hero 与成品范例知识。动作库要读原文再定位精读适用条目，不读标题猜机制；不是把 636 KB 复制进每段 prompt。
2. **理解后选材**。先读懂这首歌、这位舞者的身体条件、服装的运动特性、空间与艺术目标，再从动作库相关章节选适合的动作机制、舞句、组合范式、Hero 结构或摄影动作关系。读懂条目的入态、发力、路径、重心、峰值、惯性、回收和风格语义。编号只用于溯源，不代表必须逐条照搬，也不要求每个最终动作都对应一个编号。
3. **综合编舞**。把选中的素材转化成一支完整的舞：建立整支作品的动作母题、身体语言与情绪发展；把动作机制融入连续舞句而不是按编号排列；按音乐的真实段落、重拍、歌词与留白决定动作密度与高潮位置；按人物、服装、地面、场景空间与参考姿态适配动作。可以组合、重排、适配、变奏、重复，也可以原创必要的连接与补充动作。Hero 是承担重要视觉/表演/叙事作用的**完整动作链**，不等于旋转、跳跃或某个结果姿势。不要求套固定的"建立—发展—扩展—高潮—呼吸—收尾"顺序。
4. **摄影与编舞共用一条时间轴**。机位、景别、运镜、焦点与剪辑点服务于当下的身体动作、音乐与观众信息。拉远、环绕、俯拍、定机、怼脸、细节插片都按真实动机使用；前后段出现过相似选择不构成禁用理由。
5. **整合写完整 H3 提示词**。见 `skills/h3-multimodal-prompt/SKILL.md` 的 Dance 路线：一次导演整合写作，不是把 chain description 原样拼进 prompt。

前置门仍是 `core/quality/whole-work-first.md` 的两阶段门（`check_creative_context.py --phase context` → `CONTEXT-READY`；整体设计后 `--phase design` → `DESIGN-CONTRACT-PASS`），写编排前按 `FIXED_PIPELINE.md` P0 第 5 问确认私有资料层，LoRA 按 `LORA_DECISION.md` 取得 `task/lora_decision.json` 的 `status=approved`。未经 `check_composition.py contract` 的 `CONTRACT_PASS` 不写提示词。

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
- **声明用了库条目，就必须是真的**：`Chain Reference 合同`（`tools/audit_h3_contracts.py --design-file task/dance-composition.json`，E_* 阻断）要求选型记录写在 `chain_references[]`（`library` / `version` / `chain_id` / `chain_name` / `source` 真实行号 + `adaptation.retained / modified / duration_mapping`），虚构编号、写错行号都会被拦（`E_CHAIN_NAME_MISMATCH` / `E_CHAIN_SOURCE_LOCATION` / `E_CHAIN_ID_NOT_IN_LIBRARY`）；`check_composition.py` 对 `CHAIN-UNKNOWN` / `SOURCE-LINE` / `SOURCE-QUOTE` 同样阻断。不得伪造库编号或来源行号。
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
- [ ] 成稿过 `python tools/audit_h3_contracts.py <项目根> --merged-file <合并稿> --design-file task/dance-composition.json`：Chain Reference 对库核验、正文无编号泄漏、Recovery↔Exit / Hero / 镜头几何 / 圈数 / Audio 绑定全部 E_* 为零
- [ ] 全部写完只运行一次 `python tools/gate.py <项目根>`，按报告修改
