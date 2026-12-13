---
name: dance-choreography
description: Compose a complete H3 dance from the full motion library, the music, the performers and the references. Use when designing dance segments for an H3 dance MV, before prompt writing; the AI reads the library, chooses and adapts movement, composes one whole dance, and records it in dance-composition.json.
---


> **阶段门禁四问（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 1. **何时检查**：设计产物（composition/storyboard/segment-plan）写完 → `python scripts/h3av.py check --project <项目根> --stage design`；全部 `prompts/segNN.md` 写完 → `--stage prompts`；编译后 → `--stage preflight`（或直接 `h3av run`，自带执行前门禁）。
> 2. **check 什么**：合同层（产物存在/数量/schema/引用/新鲜度/禁用文件）+ 格式层（JSON/字段族/编号/时间码/标签）。
> 3. **失败怎么修**：BLOCKED 按每条 ERROR 的 Path/Reason/Action 修文件，重跑同一命令；`NOT_RUN` 是依赖缺失，不是 PASS。
> 4. **通过后**：PASS 才能宣布本阶段完成并进入下一阶段；格式层单独 PASS 不算阶段完成。
# dance-choreography —— 综合编舞（动作库是完整创作知识，不是白名单或预选菜单）

> 三条边界（2026-12-11 修订）：创作阶段只读知识、自由推演，脚本不参与创意与艺术判断；设计/提示词阶段交付边界必须经唯一公开入口 `python scripts/h3av.py check` 做确定性检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；实际执行另走 `h3av run` 的执行前门禁。评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

## 顶层原则

> **动作库是 AI 的完整创作知识库，不是动作白名单、预选菜单或编舞模板。AI 必须结合本次全部创作物料，在整体舞蹈创作过程中自主理解、调用、改编、组合和创造动作。动作选用与编舞属于同一个迭代过程，不设置独立的预选阶段。动作编号只用于知识溯源，不应成为编舞的组织单位或创作目标。**

## 0. 四个阶段（顺序不可颠倒，阶段之间不设预选环节）

**第一阶段：完整导入 —— 一次完整创作上下文。**
下列资料必须作为同一项完整舞蹈任务的全局共享输入一起在场：本次用户需求、创作授权与明确边界；全部人物、服装、环境、构图及风格参考图；完整音频、歌词、真实拍点、乐句与切片时间（`cuts_manifest.json`）；**动作库完整原文** `../../references/source-library/dance-motion-chain-h3-Rev1.14.md`（636 KB / 638,593 字节 / 5,582 行，含全部章节、条目、案例及其目录）；摄影机位、镜头运动、转场、Hero 结构与成品范例知识；**真人表演与微表情素材库** `../../references/human-performance-expression-library.md`（任务涉及舞者神态、面部特写或情绪表演时在场）；目标 H3 模式、工作流输入槽位、时长与帧数能力。

完整导入是整支舞创作的前置条件。**不得以目录、摘要、关键词搜索结果或少数候选章节替代完整动作库；不得先按章节、动作名称或歌词关键词缩小知识范围，再把局部资料当成全部动作知识。** 上下文装不下 638 KB 时可以分章分批读取、建立索引并按需回查，但 AI 必须拥有对完整原文的访问能力，也必须真正覆盖全库；只读目录或摘要不能宣称完成了全库理解。跨章节发现机制之间的联系、互补与可组合关系，属于 AI 的自主创作工作。

**第二阶段：整体理解与共同创作 —— 全库知识与全部物料交叉分析，动作与镜头在同一次判断里互相推演，直接设计一支完整舞蹈，而不是先建立编号候选清单。**
音乐情绪与乐句、动作机制、人物表达、服装运动特性、空间利用、镜头表现互相影响，在同一次判断里一起分析，不是几张互不关联的分析表。人物表达包含**舞者神态**：音乐情绪是否需要面部回应、舞者带着什么神态完成动作、表情变化与发力/停顿/重拍怎么配合、大幅动作时面部是否自然、哪些乐句要靠眼神或笑意建立人物魅力、哪些时刻要让观众真正看见面部情绪。舞蹈表情由音乐和舞蹈表现目的决定，不套用短剧的情绪阶段公式；表演细节落在 `motions[].description`（动作与面部同时发生）与 `segments[].visual_event`（值得被看见的表演瞬间），不新增字段。**不设独立的预选清单**：动作知识的理解、选用、改编、组合与原创都在创作过程中发生，不先列编号候选表再往段落里拼。直接形成：整支作品的动作母题与身体语言、情绪发展、舞句、动作衔接、音乐对位、能量线，以及与之共用一条时间轴的镜头设计。

**编舞不是先做完再交给摄影。** 每设计一个动作，同时回答导演的问题：展开前观众看全身还是局部？要不要先看到发力前的准备？摄影机提前到位、同步跟随，还是等动作释放后再动？袖、发、身体经过镜头时能不能形成遮挡，遮挡之后揭示什么？这个动作能否同时完成音乐重拍、动作峰值和镜头切换？这些问题的答案会反过来改动作的幅度、朝向、高度和结束姿态——动作与镜头来回推演，直到两边都成立。镜头设计本身按 `skills/h3-camera-director/SKILL.md` 写；本 skill 负责保证身体动作经得起这样的观看（近距离下重心转移、支撑脚、手腕启动、惯性回收都看得见）。

**空间与表演判断**：舞句的空间关系按 `references/film-directing-knowledge/DANCE-SPACE.md` 写进 `storyboard.dancer_space`；表演意图按同目录 `ACTING.md` 的舞蹈部分；服装/道具/参考帧版本按 `ASSET-STATES.md` 判断。舞蹈不套短剧的静态 blocking、表演五支柱或情绪阶段公式。

舞句按歌词句与音乐段落写，不按每拍挂一条编号；整条机制确实借用库条目时才登记来源，其余 `chain: null` 写清身体机制。可以组合、重排、适配、变奏、重复，也可以创造库里没有的动作——不必为溯源强行套某条链。Hero 是承担重要视觉/表演/叙事作用的完整动作链，不等于旋转、跳跃或某个结果姿势；不套固定的"建立—发展—扩展—高潮—呼吸—收尾"。镜头数量、固定机位比例、旋转次数都不是质量指标。

**动作密度与持续可见事件（慢板尤其重要）。** 音乐速度、情绪速度与身体动作密度是三个不同维度；慢板不等于动作稀疏，抒情不等于持续摆姿势。把动作分成三层：

1. **主动作链**：转身、重心转换、身体波浪、步伐、躯干扭转、手臂展开、下沉与起身，决定舞蹈的主体内容。
2. **连续衔接动作**：脚尖切换、肩胯分离、手臂路线变化、腕部翻转、方向变化、动作回收时的二次发力，负责填满主动作之间的空档。
3. **局部节奏动作**：指尖、手腕、眼神、头颈、微表情、裙摆控制、发丝惯性，负责反拍、切分与细节表现。

慢板“每 8 拍 1–2 动”只限制**主动作链**的数量，不限制可见动作事件的数量；每个主动作链内部必须有起势、身体动力传递、主要强调、局部延续、回收与下一动作入口。除导演明确设计的静止段外，不得默认用呼吸、眼神、头发、布料余动填满所有尚未安排动作的时间。普通舞蹈段落中，连续 1–2 拍内应出现一次可辨认的身体状态或动作焦点变化——主动作、衔接动作或反拍局部动作均可——但不要求每拍都产生独立的大动作链。

**节奏合同（硬门，2026-12-13）。** 上面这条不再是正文建议：`dance-composition.json` 的每个 `kind=dance` 段必须写 `tempo_contract`，把动作事件落到拍网格上。`status=final` 缺 `tempo_contract` 直接 `E_TEMPO_MISSING`；事件间隔超过 `max_gap_beats` 且没有 `holds[]` 理由直接 `E_TEMPO_GAP`；事件数少于 `ceil(beats / max_gap_beats)` 直接 `E_TEMPO_EVENTS`。`tempo_contract.events[]` 是提示词时间码的唯一来源；提示词不得自己另写一套时间线。

**静态姿势参考的入场合同。** 姿势参考图可以保留（H3 靠图比靠文字更准），但 `pose_reference.used=true` 时必须写 `entry_motion`（第一帧已经在发生的动作）和 `first_move_at_s <= 0.2`。否则 `E_POSE_ENTRY`：H3 会把参考图当“保持姿势”，前两秒没有动作。参考图只提供姿势，不提供环境；背景、石柱、灯、雨、第二人不得继承。

**第三阶段：形成完整母稿 —— 完整的 `dance-composition.json` + 全片镜头时间轴 + 真实动作溯源。**
`dance-composition.json`（整支舞的动作发展）、`storyboard.json`（Shot Timeline：镜头是导演单位，一个生成段里可以有一个或多个镜头，一个镜头也可以跨过生成边界）、`knowledge_trace.json`（只登记实际声明借用的条目）。它们表达的是"这支完整的舞已经成立"，不是候选清单、不是待拼接素材表。三个文件写齐即为母稿成立；`check_composition.py` 报告只作事实参考，不签发写作许可。

**第四阶段：按生成段编译 H3 提示词 —— 从已经完成的完整作品派生各段提示词，不再逐段选动作、重新编舞、重新设计镜头。**
每段只取它覆盖到的镜头、该段实际发生的动作、身体状态、音乐时间与必要的连续性信息，**不再独立筛选动作库、不再局部重新编舞、不再重设整支舞、不再重新发明摄影方案**。完整动作库只在整舞创作上下文中在场，**不需要也不应该重复粘进每段最终提示词**——这里的"不复制"指的是分段提示词这一层，不是"只读少数条目"；动作库编号清单更不得充当提示词正文。

前置条件只是知识与素材完整在场：`core/quality/whole-work-first.md` 的完整注入要求，以及写编排前按 `FIXED_PIPELINE.md` P0 第 5 问确认私有资料层。LoRA、付费模型、替换权威锚点等仍按 `LORA_DECISION.md` 取得用户明确同意（这是用户授权，不是创作质量门）。**不跑 `gate.py --phase`，不等 `CONTEXT-READY` / `DESIGN-CONTRACT-PASS` / `CONTRACT_PASS`。**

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
- **声明用了库条目，就要尽量真**：`Chain Reference` 记录写在 `chain_references[]`（`library` / `version` / `chain_id` / `chain_name` / `source` 真实行号 + `adaptation.retained / modified / duration_mapping`）。编号、名称、行号与版本不一致时，`final_format.py` 输出 `W_CHAIN_*` 事实报告，**不阻断**；AI 按报告修正或说明。`check_composition.py` 的 `CHAIN-UNKNOWN` / `SOURCE-LINE` / `SOURCE-QUOTE` 同样只报告。不得故意伪造库编号或来源行号。
- **候选比较按实际需要发生**。确有多个合适方案、比较能帮导演决策时，在 `source.candidates` 与 `task/knowledge_trace.json` 记录真实比较；一个最合适的来源可以直接选用，不设数量下限。
- **编号不进提示词正文**：正文出现 `chain C10` 之类标记时，`W_CHAIN_ID_IN_H3_BODY` 报出位置并建议展开为身体描述，**不阻断**。编号留在设计文件与追溯记录里。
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

## 仍然成立的设计合同（报告为事实，不阻断）

- **Hero**：`role=hero` 的动作带 `hero` 块（`hero_id / family / music_peak / visual_purpose / feasibility / lock`），峰值与锁定落在本动作 `range` 内。Hero 不设数量配额。
- **B/C 级 Hero 是待验证假设，不是通行证**：`feasibility` 为 B 或 C 时，必须同时写 `post_render_check`（出片后看哪一处身体关系）和 `fallback`（失败时改成什么可执行动作）。B/C 不允许只标一个字母就进入生成；出片后先核对再决定保留或重跑，失败片段不得因为“已生成”而留在片子里。
- **极端姿态只写一个可读剪影**：倒立、单掌支撑、空中劈叉这类姿态，提示词要给出唯一的支撑点、唯一的轴向和一个清楚的远近关系；同时写“腿不并拢/不竖直”不够，必须写身体哪一侧接触地面、哪条腿伸向哪里。模型出成对称倒立或双腿并拢，属于该项未通过，不是“风格差异”。
- **Continuity Engine（P0）**：Recovery 与 Exit State 应描述同一最终状态；不一致时 `W_RECOVERY_EXIT_CONFLICT` 提醒，交独立评审判断。每段正文声明入口与出口姿态，缺失由 `W_HANDOFF_MISSING` 报告。
- **圈数尽量确定**：有节拍数据时，`two to three turns` 这类模糊表达由 `W_MOTION_COUNT_VAGUE` 提醒；旋转字段、圈数、轴向、时间窗的格式合法性（`ROTATION-FORM`）仍检查。旋转的数量与位置不设上限，不由脚本评价。
- **Capability Registry（执行事实）**：复合高负荷动作标 `W_CAPABILITY_HIGH_LOAD` 并送实际生成验证；`around/about` 时间由 `W_TIME_VAGUE` 提示。这是物理可执行性，不是动作禁令。
- **时间线**：有音频时按实测拍点（manifest beats）落秒；无音频不编 BPM。动作容量参考（0.3–0.6s 一个 crisp accent，0.6–1.2s 一个短链，1.2–2.5s 一个复合乐句）只是经验，不是配额。
- **段落类型**：`segment.kind=dance/insert/establishing`；只有 dance 段必须有动作。

## 规则与执行（每条规则必须有检查器）

| 规则 | 执行检查 |
|---|---|
| 每个 dance 段 final 必须有 `tempo_contract` | `check_composition.py` → `E_TEMPO_MISSING` |
| 每 2 拍至少一个可见身体状态变化 | `check_composition.py` → `E_TEMPO_GAP` / `E_TEMPO_EVENTS` |
| 事件时间必须由拍网格计算 | `check_composition.py` → `E_TEMPO_TIME` |
| 空档只能由显式 `holds[]` 覆盖，且写理由 | `check_composition.py` → `E_TEMPO_HOLD` |
| 静态姿势参考必须声明第一帧动作 | `check_composition.py` → `E_POSE_ENTRY` |
| 提示词时间码只能来自 `tempo_contract.events[]` | 提示词阶段按同一事件表核对；不得另写时间线 |

规则写在正文但没有检查器时，视为未执行；操作者再次纠正同一错误时，先补检查器或测试，再改文档。

## 写完后自检（建议，不是门）

- [ ] 每个动作有身体描述，不是只有编号；Hero 动作是完整链
- [ ] 慢板不是只有 1–2 条主链：主动作链内部有节奏事件，链间有连续衔接或反拍局部动作；静止段有明确作品理由，不是默认填充
- [ ] 声明用库的动作：编号真实、行号与引句尽量与库一致；原创/改编动作标清来源方式
- [ ] 链间 `state.out_id` == 下一条 `state.in_id`（有 id 时）；跨段入口/出口姿态已声明
- [ ] 圈数、轴向、时间窗清楚；无音频时不出现 BPM/歌词/`<Audio N>`
- [ ] 全部写完后跑一次 `python scripts/h3av.py check --project <项目根> --stage prompts`，按每条 ERROR 的 Path/Reason/Action 修改；PASS 才算阶段完成（格式层单独 PASS 不算）

## DICI 能力接口

`creative.dance_choreography` · 输入 `music_analysis` / `director_intent` · 输出 `choreography` · 不拥有镜头设计、资产生成、模型运行时选择。动作链与节拍是创作产物；导演通过能力请求调用，不把动作链写成执行节点或模板参数。

