---
name: dance-choreography
description: Design H3 dance motion chains as body mechanics (source, entry, peak, recovery, exit). Use when composing dance segments for an H3 dance MV, before prompt assembly; requires the Rev.1.14 motion library or degrades honestly to generic choreography.
---

# dance-choreography —— 动作链编排（身体机制合同）

## 0. 前置与产物（全片先行）

- 前置：`core/quality/whole-work-first.md` 的两阶段门已过——**设计前** `check_creative_context.py --phase context` 拿到 `CONTEXT-READY`（不要求设计产物），**整体设计后** `--phase design` 拿到 `DESIGN-CONTRACT-PASS`；六个 Skill 全文、动作库 A/B/C/D、E/I 章、图片实看、音频实听、歌词与歌词分析在案。
- **创作先于检索**：先完成 `task/art-direction.json`（`schemas/art-direction-v1.schema.json`）的全片艺术构思——核心情绪、观众要记住的形象、克制到释放的发展、高潮与留白位置、镜头语言的变化点。动作库只提供身体机制知识，不替导演决定作品形态；找不到的动作用原创衔接，标注为原创或改编。
- 动作来源必须做**跨章比较**（A/B/C/D 至少两章各一条候选再定），每条链写真实 `source_id` 与库原文引句，不许只凭标题想象机制。
- 产物是 `dance-composition.json`：每段写入口状态、Hero 或非 Hero 结构、身体机制（发力根→峰值→收势）、空间路径、出口状态；**不设 Hero 配额**，过渡、细节、留白段允许没有 Hero，禁止为填满段数硬造。
- 音乐依据来自真实音频分析，`cuts_manifest.json` 只提供时间事实，不能代替乐句与情绪判断。
- 未经 `check_composition.py contract` 的 `CONTRACT_PASS`，不许写提示词。

> **知识完整性声明（2026-12-04 更正）**：完整动作库
> `references/source-library/dance-motion-chain-h3-Rev1.14.md`（约 636 KB）**已随包导入**。
> 本 skill 提供**使用合同**；具体动作链须从该原文检索真实条目（入态/分解/H3/来源齐全）
> 并写真实 `source_id`（如 `Rev1.14-A3`）。注意：D 系案例报告库仅首批约 30/57 份入库，
> **不可假定全部报告可检索**；条目缺失时如实告知用户，不得假称完整引用。

## 职责

把"选哪些动作链、怎么连"从自由发挥变成可审计的结构化决策，写进
`task/dance-composition.json` 的 `segments[].motions[]`（schema：`dance-quality-system/schemas/dance-composition.schema.json`）。

**唯一权威源**：`dance-composition.json`。`choreography.json` 已退役为只读导出，不再写入、不再作为下游输入；新写的内容一律进 `dance-composition.json`。

**前置门（写编排前必查）**：按 `FIXED_PIPELINE.md` P0 第 5 问确认用户是否启用私有资料层；若启用，按 `PRIVATE_LAYER.md` 加载本方向条目。涉及 LoRA 时，`task/lora_decision.json` 必须 `status=approved` 且各启用项 `user_confirmed=true`（`LORA_DECISION.md`，同名 json 取用途/触发词/强度），**未确认不得把触发词或 LoRA 风格写进编排**。编排写完才发现要换 LoRA 会整批返工。

## 全局动作台账（强制，2026-12-03 用户实锤：跨段重复动作）

1. **主题动作再现是艺术手段**：主动作链、标志性手势、反复出现的身体动机可以在副歌、高潮或结尾自然回归。再现必须写 `reprise_of` + `variation`（变了什么）+ `reprise_reason`（为什么在这里回来），由艺术评审判断变化是否有情绪意义；脚本不因编号重复而报错。避免的是无意义的机械重复，不是重复本身。
2. **主动作链引用库，过渡与变奏允许原创**：承担叙事重量的主动作按下方 Chain Reference 合同溯源；连接动作、局部微动作、为当前段落设计的原创衔接按身体机制写清楚并标 `origin: original` / `adapted`，不要求每个过渡都对应一个完整库条目。库是知识来源和校验依据，不是动作许可清单。
2. **每条链必须来自 `references/source-library/dance-motion-chain-h3-Rev1.14.md` 的完整条目**（编号 + 来源曲 + 分解），禁止用摘要或自创动作词。**提示词审计器 `tools/audit_h3_prompt_craft.py` 会扫全稿：一段没有任何可追溯链编号就报 `W_CHAIN_ID_MISSING`**——这是来源事实检查，不是艺术打分。
   **Chain Reference 合同（`tools/audit_h3_contracts.py --design-file task/dance-composition.json`，E_* 阻断）**：选型记录写在**设计文件** `chain_references[]`，每条含 `library` / `version` / `chain_id` / `chain_name` / `source`（真实条目行号）+ `adaptation.retained / modified / duration_mapping`。审计器逐条对磁盘动作库核验名称与位置——虚构的 `sample-real-chain`、写错的行号、自造编号都会被拦（`E_CHAIN_NAME_MISMATCH` / `E_CHAIN_SOURCE_LOCATION` / `E_CHAIN_ID_NOT_IN_LIBRARY`）。
   **H3 正文纪律（Rev.1.14）**：编号不进提示词正文，必须展开为可执行的身体描述；正文出现 `chain C10` 之类标记由 `E_CHAIN_ID_IN_H3_BODY` 阻断。审计是设计文件对库、正文对纪律两条独立检查，不在正文里塞内部元数据。
3. **Hero 是链的地位，不是动作类别**：Hero = 一段承担核心视觉/表演/叙事作用的**完整动作链**（Preparation → Drive → Peak → Recovery → Exit）；Spin 是动作机制，Peak 是链内重点节点，Final Pose 是结束状态。"hero burst = three fast turns" 把 Hero 降格成旋转别名，由 `E_HERO_SPIN_ALIAS` 阻断。G5 不设 Hero 配额，但凡标为 Hero 的段必须是一条完整链。
4. `floor_layer`（A1 类持续膝弹）是贯穿全片的物理律动，单独声明，不计入动链去重；但不得当作表演动作反复描述。
5. 段间 hand-off 用不同条目 + 局部细节钩子，不用"站好重新跳"。**每段在正文声明入口与出口姿态**（`entry state` / `exit state`），下一段从该出口进入；跨段姿态断裂由审计器 `W_HANDOFF_MISSING` 报告，语义是否合理由独立评审判断。
   **Continuity Engine（P0）**：Recovery 与 Exit State 必须描述同一最终状态——Recovery 若让重心回中、手臂收胸，Exit State 就不能仍保有扭转造型让下一段接续（`E_RECOVERY_EXIT_CONFLICT` 阻断）。Exit State 是"这一段的最终可承接状态"，不是 Recovery 之前的中间画面；要保留造型就只让袖摆/布料自然回落，身体不回中。确定性的是字段一致性，姿态语义由评审判断。
6. 若某风格条目不足，诚实标 `downgrade` 并说明，不得假称来自动作库。
7. **连续两段都以多次旋转为主时是多样性风险信号**（`W_DIVERSITY_ROTATION`）：高潮由不同类型的链组合构成——脚步驱动、躯干波浪、手臂展开、旋转制动、低位地面动作相互衔接；"提高旋转次数"不是高潮设计。机器只统计旋转词频，是否成立交独立评审。

## 身体机制清单（思考清单，不是必填十栏）

写 `motion.description` 时把下面十项过一遍——**不是十个人工填栏**，也不需要每项一句。合同只要求"这个动作被描述清楚"：`description` 非空，或 legacy `expansion` 有 `state.in/out` 且至少两项实质内容。其余交给评审判断是否忠实、是否好看。

**Hero Chain 的最低可编译条件**：写进提示词的动作不能只有结果姿势（"Both arms trace one continuous figure-eight" 只是概念）。正文必须给出可恢复的运动机制——准备（重心/支撑脚先发生什么）→ 发力路径（肘腕如何传递、躯干旋转与肩臂的先后）→ 恢复（如何进入下一姿态）。三条中缺两条时 `tools/audit_h3_prompt_craft.py` 给 `W_HERO_MECHANICS` 供评审核对；机制是否准确由独立 AI 评审判断，不是脚本打分。

1. **入口状态**（in_state）：支撑脚/重心、骨盆躯干朝向、手臂位置、头/视线、
   道具与地面接触、残余惯性（发/袖/裙摆）。
2. **来源与版本**：`source.heading_line` + `source.entry_quote`（逐字引句），或 `custom` + 授权。
3. **身体机制**：从支撑脚→重心→骨盆→躯干→肢体的因果链描述，可执行、可拍摄。
4. **力的来源**：这一拍的动力从哪来（蹬地/离心/转转惯性）。
5. **路径**：末端与重心的空间轨迹。
6. **逐拍阶段**：2–8 拍，每拍相对位置（跨 BPM 网格可移植）。
7. **峰值**：主 accent 的拍位与物理形态。
8. **惯性**：峰值后的跟随运动（头发/袖/裙）。
9. **回收**：恢复到可衔接状态的动作。
10. **出口状态**（out_state）：同一段内，本链的 out_state 必须是下一条链的 in_state；衔接用结构化 `state.out_id` / `state.in_id` 比对（文字差异只作事实记录）。跨段如何入段由 `h3-multimodal-prompt` §6.1 的入段模式决定。

## 编排规则（来自 references/dance-motion-system.md）

> 库开头的“每 8 拍 2–3 / 4–6 / 1–2 条”和“整支舞 ≤2 次转转”是特定古风项目的经验值，不是跨作品 G5 规则。以本 Skill 和项目的 `work.creative_contract` 为准：密度由音乐与导演设计建立，转转不设全片次数配额。

- 三层同写：持续风格层（groove/呼吸）+ 动作链层 + 微表情层（反拍头/眼神/腕指）；
  微表情不得淹没主动作。
- 密度由作品决定：不要套用“宅舞 2–3 链/8 拍、快古典 4–6、慢古典 1–2”这类固定条数；
  按实测 BPM、乐句、歌词情绪、曲风、舞种和人物状态建立本作品自己的动作发展曲线。
  允许静止、停留、凝视、呼吸和长姿态；不得为凑数量制造填充动作。
- 转转按作品需要安排，不设全片次数上限；写清转转的叙事/情绪作用、轴向、支撑与恢复。
  G5 合同只校验转转字段、时间、圈数与轴向是否合法；转转数量与位置由 G6 按这首歌判断。
  区分转转机制（转体/腾空交换/线平衡/地面轴转/揭示），不要只变圈数。
  **圈数必须是确定值**：上游已有 Audio1 节拍数据时，`two to three turns` / `three or four fast flat turns` 这类模糊表达把精确落点重新模糊化，`E_MOTION_COUNT_VAGUE` 阻断。起转、制动、支撑脚、方向、裙摆分层要在机制里写清。
- **Capability Registry（P0 可执行性门）**：复合高负荷动作（多次旋转＋外围运镜、后弯＋抬腿、桥式＋头发触地、双膝落地滑行再起身、地面后弯起身接连续手臂动作）标 `W_CAPABILITY_HIGH_LOAD` 并送 Capability Registry 与实际生成验证，脚本不宣称"不可行"也不放行"文字完整即能执行"。有节拍数据时时间窗用确定秒数，`around/about` 由 `W_TIME_VAGUE` 提示。
- 动作容量：0.3–0.6s=一个 crisp accent；0.6–1.2s=一个短链；1.2–2.5s=复合乐句
  （起手/峰值/回收）；更长=多阶段乐句或 Hero 动作。
- 时间线：有音频时按实测歌时（manifest beats）落秒；无音频时按动作容量定时长，
  不编 BPM。
- 产出进 H3 时**只写自然语言身体机制，不写库 ID**（ID 留在本文件/choreography
  供审计）。

## 质量门（自检后再交 prompt 组装）

- [ ] 每个动作有身体描述（`description` 或实质 legacy `expansion`），不是只有编号
- [ ] Hero Chain 有准备→发力→恢复机制，不只有结果姿势；跨段入口/出口姿态已声明
- [ ] 链间 `state.out_id` == 下一条 `state.in_id`（有 id 时）
- [ ] 转转字段、轴向、时间与恢复写清；没有全片次数配额；连续高潮段不是只靠堆旋转次数
- [ ] 无音频时不出现 BPM/歌词/`<Audio N>`
- [ ] 成稿过 `python tools/audit_h3_prompt_craft.py <项目根>`：E_* 为零，W_* 逐条给出评审结论
- [ ] 成稿过 `python tools/audit_h3_contracts.py <项目根> --merged-file <合并稿> --design-file task/dance-composition.json`：设计文件 Chain Reference 对真实库核验；正文无编号泄漏；Recovery↔Exit / Hero / 镜头几何 / 圈数 / Audio 绑定全部 E_* 为零（P0 合同门，不交 AI 自评）
