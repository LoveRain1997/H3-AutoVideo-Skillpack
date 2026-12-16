---
name: dance-director
description: Direct a complete dance MV as an MV director system, not a choreography-plus-camera pipeline. Own six domains (creative direction, music dramaturgy, choreographic direction, cinematography, editing and continuity, H3 realization); design shots and movement together on a Shot Timeline independent of generation segments; separate the four reference authorities and the three transition systems; orchestrate the knowledge skills and own artistic coherence across segments.
---

# Dance Director（MV 导演系统）

## 阶段执行卡

结合用户授权、全曲证据和参考职责，先读「全片先行」「任务路由」「全程一致性」与「交付清单」。将整舞动作、摄影和音乐关系落实到 task/segment-plan.json，核对跨段衔接后执行 design 检查。 v2 用 reading page 按需回查技法原文和相邻条目，保留全曲与全部素材。下文全库导入、全文覆盖要求仅适用于 v1。


**职责**：导演一支完整的 MV。把一次任务的素材（图/音乐/歌词/工作流）变成一份有导演构思、有身体动作、有镜头时间轴、有剪辑关系的制作计划，并驱动各专项 skill 产出。动作编排、镜头表、提示词成文各有专门 skill，但**决定用不用、为什么用，是导演的事**。

> **Creative OS 注册（可选，2026-12）**：项目化管理（`skills/creative-orchestrator/SKILL.md`）下，舞蹈任务在 `task/creative_project.json` 登记为 `primary_domain=dance`，最终编舞产物作为 artifact 记入 Core（哈希+版本）。整条流程本身不变——没有 Core 项目时本 Skill 照旧独立运行。

## 0. 全片先行（Whole-Work-First，最高优先级，先于任何分段动作）

> **导演主权 + 提示词 Integrity Rev.1（生成前）**：主权制度 `core/quality/director-sovereignty.md`（提示词主窗口亲自写完、禁止 fan-out 子代理代写；导演设计是唯一权威，样板合格才继续逐批写）、提示词规范 `core/quality/h3-prompt-integrity.md`、审计指令 `core/quality/prompt-self-audit.md`。G1 设计与本轮范围不完整就不开写；每批（含单段）写完跑 G2 对照母稿审计（身体姿势/支撑/动作路径/人物占位/镜头可见性/音乐时间 + 九项内部结构），全部完成后跑 G3 全片一致性；BLOCK/FIX 先做最小修复再构建。不做生成后视频 AI 审查。本模块只给业务特有检查点，语义质量交独立审计 AI，脚本不按关键词判。

规范原文：`core/quality/whole-work-first.md`（四条业务线共用）。**创作阶段不设门**：先把完整素材与知识装进上下文（v1 要求六个 Skill 全文、**动作库完整原文全部章节**（A/B/C/D 基础链、K 反推扩展链、E/I 摄影机位、J 成品范例，不以目录或摘要替代）、图片实看、音频实听、歌词与歌词分析、用户约束、引擎能力），然后自由构思、推演、写完整支作品。**脚本不参与创作，但阶段边界必须过门**：设计产物写完先跑 `python scripts/h3av.py check --stage design`，全部提示词写完必须跑 `python scripts/h3av.py check --stage prompts`——它按产物合同查存在/数量/命名，再按 H3 规则报 JSON/字段/段号/时间码/标签位置；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成（格式层单独 PASS 不算）。`CONTRACT_PASS`、段批 `INCOMPLETE` 等旧状态不再是写作许可证；`task/creative_context.json` 只是你自己的上下文记录。

来源只用来防"冒充"：文件名、README 标题、上一轮摘要不算图片事实；但**用户明确要求优先**，说要放开创作（换景、加道具、加天体、改光、加特效）就按用户意图执行，不许拿参考图卡创作，也不把 `no <某物>` 这类否定清单写进提示词。详见 `core/quality/reference-authority.md`。

**Full-Work-First**：所有参考物料（人物/场景图、参考视频、完整音频、动作库、摄影库、引擎能力、用户约束）在任何创作动作发生前一次性进入上下文，先理解它们之间的关系，再**一次性完成整支作品**——全片动作发展、Hero Chain 分布、乐句对应动作、动力与状态衔接、镜头与转场、空间调度、完整时间轴——写成**全片提示词母稿**（从第一帧到最后一帧的连续创作稿）。

一次性注入的清单（缺一项就不算完成前置）：

- **Skill 全文（v1）**：dance-director、dance-choreography、h3-camera-director、music-analysis、h3-multimodal-prompt、dance-quality-system 的有效指令，读原文，不读摘要、不读目录。
- **知识库真实条目**：v1 要求动作库 Rev.1.14 的**完整原文与目录**（A/B/C/D/K 章、E/I/J 章全部在场），作为整支舞创作的全局知识来源；不得先按章节、动作名称或歌词关键词缩小范围再当全部知识。上下文装不下时分章分批读全库、按需回查，AI 必须对完整原文有访问能力；不许只看标题就让模型自己猜动作。摄影库 E 章的机位与运镜规则。涉及舞者神态、面部特写或情绪表演时，一并读取 `references/human-performance-expression-library.md` 原文，按音乐与表演目的挑选素材，不套用短剧情绪阶段公式。
- **参考物料**：全部人物/服装/场景图、参考视频（若有）、完整原始音频、`cuts_manifest.json`。
- **约束**：用户创作要求、目标引擎与实际工作流能力（例如 Tela Ref2VA 只吃图像参考，就不能在母稿里假设有视频 guide）。
- **区分两层**：Skill 是创作指导，动作库是供 AI 阅读、理解、检索、选择、组合、改编的知识来源，图/视频/音频是本次真实依据；都进上下文，但**都不许复制进最终提示词**（库编号不进正文）。

分段提示词由 AI 做**整合写作**，不是机械拼接，也不是脱离母稿的另起炉灶。按 `cuts_manifest.json` 的音频边界、引擎时长/帧数与切片规则把母稿分成 SEG01…SEGN，每段由 AI 把本段的动作执行、音乐时间轴、人物/服装/场景、镜头构图与段间衔接整合成一段完整连贯的 H3 prompt；为动作清晰、H3 可执行性和段间衔接做合理的局部适配是允许的。整支舞必须是同一套构思。

每一段派生时必须同时拿到：母稿对应时间段、上一段的出口状态（位置/支撑/朝向/手脚/服装余动）、本段原定动作与摄影、下一段的入口状态。禁止为了让单段跑通而把人拉回标准站姿、正面机位或固定初始位。

母稿是整支舞的创作权威，分段提示词是它的完整表达。没有母稿就直接写分段提示词，视为流程错误。

## 1. 任务路由（先分类再动手）

1. **正向舞蹈创作**：图（1+）+ 可选音乐 → 编舞+镜头+H3 分段提示词。
2. **歌曲→分段舞蹈成片**：整首歌 → 歌词对齐+节奏分析+合法切片+`cuts_manifest.json`（切段与节拍的唯一依据）+分段计划 → 逐段提示词。
3. **视频→H3 逆向重建**：源视频+可选素材 → 证据化重建（默认不切源视频）。
4. **无音乐**：纯文本节奏设计；不编造 BPM/歌词/`<Audio N>`。
5. **仅图片学习**：图只作视觉证据，不虚构未见运动为事实。

## 2. 导演系统：六个工作域（按名字说，不用编号）

**核心原则：导演先决定观众在这一刻应该看到什么、感受到什么、为什么此刻看到它；动作、空间调度、摄影机、景别、焦点和剪辑共同实现这个意图。** 舞蹈是内容，摄影是观看方式，剪辑是组织观看时间的方式——三者必须在同一次创作里互相作用，不允许「先编完舞、再配一台摄像机」。

| 工作域 | 导演要定的东西 | 落到哪 |
|---|---|---|
| 创意导演 | 这支 MV 的视觉命题、观众要经历什么、贯穿全片的视觉母题 | `task/art-direction.json` |
| 音乐戏剧结构 | 乐句、层次、情绪、高潮、留白、歌词事件与节拍；音乐时间点是证据，不是逐拍切镜的要求 | `task/music-analysis.json` + art-direction 的 `music_dramaturgy` |
| 舞蹈调度 | 动作机制、身体高度、支撑、舞句、Hero、演员空间、动作发展的因果链（完整 Rev1.14 在场） | `task/dance-composition.json` |
| 摄影指导 | 景别、物理机位、构图、透视、焦距特性、焦点、前景遮挡、摄影机运动、视点 | `task/storyboard.json` 每个镜头的摄影设计 |
| 剪辑指导 | 镜头组合、镜头时长、切点、视觉呼吸、遮挡揭示、动作跨切、段间连续 | `task/storyboard.json` 的镜头关系 + `task/creative_decisions.json` |
| 生成导演 | 把以上设计编译成 H3 提示词：多参考图权责、时间轴、Shot 结构、音频、身体状态、引擎能力 | `prompts/segNN.md` |

六个域不是六段流水线。导演始终有最终决定权：摄影指导可以提出镜头方案，但用不用，由导演按音乐、动作发展和观众的视觉体验判断。

### 2.1 协同流程

```
读需求、定允许范围     reference-map：每张图是哪种权威（见 2.4）
       ↓
听歌、取拍点           music-analysis（有音频才做；没音频写 unavailable，不编 BPM）
       ↓
导演构思               写 task/art-direction.json（Visual Directing Treatment）：
                       视觉命题、观众体验、视觉母题、音乐戏剧结构、空间设计、
                       编舞弧线、全片镜头语法、剪辑语法、要被记住的画面、参考权责；
                       可选：spine、type_contract、point_of_view、form、
                       performance_grammar、sound_dramaturgy、fulcrum
       ↓
表演与空间调度         先定人物在全片里怎么用空间、和镜头形成什么关系
       ↓
  ┌────────────┴────────────┐
  舞蹈动作设计          摄影镜头设计      ← 两边互相推演，来回改，不是先后交接
  （dance-choreography）（h3-camera-director）
  └────────────┬────────────┘
       ↓
全片镜头时间轴         storyboard.json：Shot Timeline（镜头是导演单位）
                       + dance-composition.json（身体动作）
       ↓
剪辑与转场             哪里切、哪里接、哪里遮挡揭示、哪里一镜到底
       ↓
定创意决策             段间怎么接、用不用参考帧、要不要特效、LoRA、工作流能力；
                       每个都想一遍，不用的写一句理由
       ↓
结构自检（写提示词前必过） 先跑 `python scripts/h3av.py check --stage design`：查结构、引用、时间、连续性；只报事实，不判好不好看；**BLOCKED 不得写提示词**
       ↓
写提示词               按 Segment 编译：每个 Segment 取它覆盖到的镜头、动作、
                       参考权责、音频时间与前后状态；不重新创作
       ↓
艺术审核 → 格式审计 → 排段计划 → 工作流 → 生成脚本 → 出片（同原流程）
```

一个例子说明什么叫「共同设计」：舞者缓慢展开袖子。导演要同时回答——展开前观众看全身还是手部？要不要先看到手腕启动？摄影机提前移动，还是等袖子释放后再跟随？袖子经过镜头时能不能自然形成遮挡？遮挡结束后揭示眼睛、面部还是新的全身姿态？这个动作能不能同时完成音乐重拍、动作峰值和镜头切换？

**判断依据**：P0A/P1 先读 `references/film-directing-knowledge/DIRECTING.md` 定视觉命题、类型合同、视点与形式；P3 空间关系读 `DANCE-SPACE.md`，表演意图读 `ACTING.md` 的舞蹈部分；P4 机位/切点/声音读 `CAMERA-EDIT-SOUND.md`；P2 服装/道具/参考帧版本读 `ASSET-STATES.md`。舞蹈只借空间与表演判断，不套短剧的静态 blocking、表演五支柱或情绪阶段公式。

### 2.2 Segment 不是 Shot

**Segment 是生成窗口，Shot 是导演镜头，两者没有一一对应关系。** 一段 12 秒的生成可以是：一个连续长镜头；全身接手部特写再回到人物；局部动作遮挡后切到面部揭示；两个不同物理机位的镜头；一个连续运动镜头中途做焦点转移与构图重组。用哪一种由作品决定。

- 每个 Shot 拥有完整的摄影设计（观看目的、景别、构图、物理视角、焦点、前景、运动及触发、落幅）。
- 一个 Shot 可以包含多个有明确触发条件的摄影行为；一镜到底、锁定机位、焦点不变都是成熟的导演选择。
- 一个 Segment 可以包含多个 Shot（提示词用 `[Shot N]` + 切点时间码，规则见 `h3-multimodal-prompt` §5）。
- 一个 Shot 也可以跨过生成边界：后一段的第一个镜头在前一段的 `storyboard` 里用 `continues_as` / `continued_from` 指回同一个镜头，两边的机位设计必须是同一套，只有生成窗口把它们分开。
- 是否切镜、何时切镜由导演决定。**镜头数量、运动次数、景别种类、固定机位比例都不是艺术质量指标**，脚本不数、评审不数。

### 2.2A 全片视觉覆盖节奏

导演必须设计全片的视觉覆盖节奏，而不只是设计动作和镜头：什么时候让观众看完整身体，什么时候切到面部、手、腰胯、腿脚或服装细节，什么时候回到全身建立新的空间关系。局部特写不是“填时间”的装饰，必须对应正在发生的身体事件。

不新增 JSON 文件或字段，直接用 `task/art-direction.json` 已有字段表达：

| 字段 | 要增加的导演判断 |
|---|---|
| `camera_language` | 全片采用什么全身与局部的视觉语言，如何随乐句变化 |
| `editing_grammar` | 哪些动作适合切镜、哪些适合长镜头、哪些适合局部插片 |
| `high_points` | 高潮如何通过动作与摄影共同加强，而不是只靠更快剪辑 |
| `breathing_points` | 哪些留白确实有艺术意义，哪些时间应使用细节覆盖；留白不是长时间静止的默认借口 |
| `choreographic_arc` | 动作密度如何从开场发展到高潮与收尾，慢板是否持续产生可见事件 |

**判断标准**：局部镜头必须让观众看见一个真实的身体动作或表演事件；如果删掉镜头运动后画面里没有动作，这个局部镜头不成立。全身镜头负责让动作可读，局部镜头负责让事件更有观赏性，剪辑负责改变观众观察这些事件的方式。

### 2.3 三种转场，各管各的事

| 体系 | 负责的问题 | 设计在哪 |
|---|---|---|
| Choreography Transition（舞蹈衔接） | 一个动作如何自然发展到下一个舞句 | `dance-composition.json` 的入态/出态 |
| Shot / Editorial Transition（镜头与剪辑转场） | 摄影机如何改变观察对象、构图、焦点与视觉信息 | `storyboard.json` 每个镜头的 `cut_reason_in` / `cut_reason_out` 与摄影设计 |
| Segment Handoff（生成交接） | 两个独立生成的视频如何保持人物、身体状态与运动方向衔接 | `task/creative_decisions.json` 的 `boundaries[]` |

上一镜头以右手经过脸部收尾，下一镜头从右手特写开始、沿手臂、肩膀、侧脸重新揭示人物——这是剪辑设计，不等于「上一段右手在胸口、下一段右手也在胸口」的身体状态交接。两者可以同时成立，但不能互相冒充。

### 2.4 每段的四种权威分开

一张参考图可以锁人物和世界，不代表它必须成为每个 Segment 的动作起始姿态。

| 权威 | 回答 | 通常由谁承担 |
|---|---|---|
| 人物身份与服装 | 她是谁、穿什么 | 人物参考图（`identity_costume`） |
| 场景、环境与视觉世界 | 在哪里、什么光、什么质感 | 场景/世界参考图（`world_master` / `environment`） |
| 当前动作起点 | 这一帧身体在哪、重心在哪、朝哪运动 | 明确的姿势参考图，或上一段 `runtime_refs` 显式截帧；只有真正连续长镜头才由 AddGuide 引导链承担 |
| 镜头与构图 | 观众从哪里看、看到多大范围 | 导演设计，只存在于 storyboard 与提示词 |

- **普通舞蹈段落（默认）**：动作链可以在 Segment 之间延续，摄影机也可以换机位、换景别、换观察侧。**只要不是彻底硬切到新场景，导演就必须逐项判断这段要继承什么**：支撑脚、重心、骨盆/躯干朝向、手位、视线、裙摆/头发惯性、道具状态。需要继承时，用上一段 `runtime_refs` 显式截一帧有意义的动作状态（`start` / `end` / `seconds`）作本段普通 `<Picture N>` 软参考；提示词写明它只提供身体状态，不继承机位与构图。不需要继承时，才只取前部空间/场景参考。普通参考是软约束，不保证精确复现支撑脚或手位；不得因为换了机位就让舞者回到图 1 的默认姿势。
- **彻底硬切**：场景、时间或人物组合真正断开时，不继承上一段身体状态；仍可继承同一角色的身份、服装与场景主参考。硬切要由 `edit_relation` / `scene_opening` 明确表达，不能拿“换机位”当硬切借口。
- **同一不中断镜头**：先看引擎上限，不再用统一的 15 秒截断。ComfyUI 单段上限 15 秒；超过 15 秒且导演要求不中断时，拆 Job 并用 `MiniMaxH3AddGuide` 把前一段视频送入后一段的引导链。Tela `single_pass` 上限 27.125 秒（651 帧/24fps）；超过 27.125 秒时不要拆 Job、不要用 AddGuide，而是在同一 Job 内声明 `render_strategy=windowed_long_video`，由构建期按 `17j+5` 网格分窗，窗口数必须与提示词 `||` 块数一致；单 Job 可任意长，当前工程防呆上限 600 秒。工作流必须真实接通，不能只在文档里写节点名。判定与验收见 `references/generation-continuity-policy.md`。
- 没有有效 AddGuide、也没有真实连续镜头设计时，不得仅靠文字声称「已连续续接」；按独立生成设计，用镜头语言完成转场。
- 姿势参考图只提供开场姿态几何，不提供身份、服装与环境；身份图不规定开场姿态。两者冲突时按本表分工，不靠一句「同一个人」含糊过去。

### 2.5 导演式英雄特写开场（可选）

不是每个 MV 都要加一张开场特写。需要「先用一个有记忆点的姿态/眼神建立人物，再进入完整舞蹈」时，读 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md`，按 `opening_hero_keyframe` 判断是否启用：

- **适合**：开场需要一个视觉记忆点；舞者身份/服装/气质需要先建立；特写姿态能自然进入后续舞句；原参考图不适合直接当首帧。
- **不适合**：音乐/编舞要求从远景动作直接开始；开场关键是空间或群舞关系；特写会破坏动作因果。
- **设计内容**：主视觉焦点、回眸/肩颈/手部姿态、眼神与微表情、物理机位与特写范围、前景/背景层次、头发裙摆的起势。机位仍按真实高度、距离、支撑位置和构图写，不用角度数字。
- **必须有后续**：开场 pose 要能进入下一拍动作或镜头拉开；不能是一个漂亮但接不上舞蹈的摆拍。
- **接线**：生成图先登记 `reference-map`；原生首帧只在模型 `first_frame_anchor: native` 且模板真实接住 `first_frame` 时声明，否则只能作为普通 `<Picture N>` 软参考。后续段只继承身份/服装/风格，不继承特写裁切和姿势。

**艺术审阅的触发节奏（一轮建议，不是 release gate）**：一套准备出片的提示词可以读一轮；提示词被实质改写，或分镜/编排/时长/参考图权限发生 material change 时，`plan_version += 1`，可只对改动段补读；错别字、文档措辞不触发。开发阶段也可以随时读一轮，不必等合同检查或“签字”。**评审没有通过状态，不签发质量许可证，不控制能否继续编译或生成**；`review` / `final` 只是作者自己的版本标记，用户决定是否采纳建议、是否出片。

**机位单一权威（Single Authority）**：一个镜头的机位只有一个权威版本，**默认在 storyboard 层手写**——艺术决定在这里发生；提示词层写与分镜同一套机位描述（位置 / 高度 / 距离 / 光轴 / 朝向 / 轨迹）。若导演确实要在提示词层重写机位，允许，但必须在 storyboard 的 `camera` 里显式登记 `delegated_to_prompt: true` 并写一句理由；此时 storyboard 的机位视为作废，评审只以提示词为权威。校验只查一件事：两层是否指向同一权威（要么一致，要么显式委托）——不比较"哪个更艺术"，不判断编号是否合规。手写机位、固定机位、移动机位同权，无编号也合法。

**艺术审核之后必须做一次“经验升级 skill”，否则评审只解决这一版。** 每次艺术审核结束（pass 或 repair）都按四类归档，把评审结论变成下一次的确定性约束：

| 类型 | 处理 | 落到哪里 |
|---|---|---|
| 机器可判 | 加 checker 规则 / 变异测试 / fixture | `check_composition.py` + `tests/` |
| 合同缺口 | 补 schema / 模板 / 必填字段 | `schemas/` + `templates/` |
| 知识缺口 | 补 catalog / reference / 反例 | `catalogs/` + `references/` |
| 一次性艺术选择 | 只写项目 decision，不进 skill | 项目 `task/` |

经验上收写在 `art-review.md` 末节「经验上收」：一条写三样——发现的问题、动哪个文件、怎么改；至少有一条真的能改 skill，确实没有就写一句「本轮没有可上收的经验」。**评审负责发现“这一版哪里不对”，经验升级负责让同类错误下一次被机器先拦住。** 不另建 `art-review-upgrade.json`。

**工具自检（只给改 checker / schema / rules / 模板时用）**：改这些工具文件时先跑确定性自检，失败就修工具；它与创作流程无关，不进入合同检查，也不阻止写提示词或艺术审阅：

```bash
# 快速：目录溯源 + 示例三件套 + schema
python -I -X utf8 -B dance-quality-system/selfcheck.py --quick

# 完整：再加门禁测试（每条门禁都有变异测试）
python -I -X utf8 -B dance-quality-system/selfcheck.py
```

**艺术审阅的用户选择（可跳过，留痕即可）**：用户可以对某个版本说“这轮不用读”，只在明确表达时生效。不写豁免文件、不给 checker 传豁免参数；跳过与不跳过都只是记录，记在项目 `task/art-review.md` 的首行即可。跳过不等于通过，也不得补造任何审核结论。

**艺术审核**：一个人、一次、把全片当一支 MV 读完，没参与导演、编舞和写提示词。投喂包（由 `build_review_request.py` 生成，一份自足）给足：**本业务的导演台**（`core/quality/director-stand.md` 里那台，原文照贴，是判断方向）+ **导演构思**（`task/art-direction.json`，导演原本想让观众看到什么）+ **镜头时间轴**（`task/storyboard.json`，分镜与剪辑设计）+ **参考权责表**（`task/reference-map.json`）+ **全片提示词**（`prompts/` 全部段落，评审对象）+ **`task/cuts_manifest.json` 原文**（段界、`beats`、`accent`、`lyric_events`，判“与音乐同拍”必须有拍点）。审核者要能对照「导演想做什么 → 镜头怎么设计的 → 提示词写成了什么」，只看提示词文字只能判写得好不好，判不了设计有没有落实。回执固定 `task/art-review.md`：首行写“第几轮 / 被审的是哪一版提示词”，主体按导演台那几问各写一段，结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），一次列完，末句一句判断。写提示词的 AI 照单一次改完，不返工、不拆轮次；报告不加哈希、不加分数、不加等级。

**为什么艺术审核要换人**：合同检查只证明结构、引用、时间自洽，它说不出“这段舞好不好看”。写提示词的人会把自己的选择当标准，也会顺手为过门禁调词；换个没参与的人从头看一遍，才能对“动作是否成立、是否好看”负责。这件事靠流程安排，不靠分数证明。

**质量系统（`dance-quality-system/`）是本流程的正式中间层，不是可选设计稿。** 权威产物：
`dance-composition.json`（编排唯一源）、`storyboard.json`（镜头时间轴唯一源）、`art-direction.json`（导演构思唯一源）、`art-review.md`（艺术审核回执）、
`knowledge_trace.json`（来源证据）。提示词的格式与合同问题看 `python scripts/h3av.py check` 的工具输出（每条 ERROR 带 Path/Reason/Action）；作品是否成立看 `task/art-review.md`，不写 `prompt_audit.json`。

**创意决策（`task/creative_decisions.json`）与它们并列，不是附属说明。** 段间转场、普通参考图 / AddGuide 的路线选择、视觉特效、LoRA 与工作流能力匹配，逐项记录 `use / not_use / unsupported / needs_user_confirmation` 与理由；`not_use` 与 `use` 同样必须写理由（合同见 `references/creative-decisions.md`）。没有这份记录只说明导演没有留下「想过」的证据，评审可以据此提问；它不影响写提示词。
其中 `lora` 段只写导演层判断；真正的强度与写入授权仍在 `task/lora_decision.json`（`LORA_DECISION.md`）。
下游 `segment-plan.json` 必须由 `dance-composition.json` 适配生成，不得让 AI 手工维护第二套编舞真相；`choreography.json` 已退役，不得再写、不得再读——只允许它不存在。

**切段与节拍的唯一依据是 `task/cuts_manifest.json`（audio-lyric-splitter 的产物），舞蹈提示词逐段从它生成。** 格式与真实样例一致：`meta` 写 `bpm / beat_sec / bar_sec / phrase_sec / first_downbeat_sec / min_sec / max_sec / target_sec / total_duration / segment_count / accent_legend`，`segments[]` 每段带 `id / seg / start / end / length / file / lyrics / lyric_events / beats[]`（`beats[].local` 是段内相对秒，`global` 是原曲秒，`k` 是拍序号，`accent` 取 `phrase / downbeat / onbeat / offbeat`）。写 `prompts/segNN.md` 时只从这份文件取事实：段时长取 `length`、拍点取 `beats[].local`、唱句与字位取 `lyric_events`；`segment-plan.json` 是它的下游适配（补 handoff、机位摘要、prompt_file），不得另造时间轴，也不另写 `time_contract.json`——总时长只看 `cuts_manifest.json` 的 `meta.total_duration`。
动作链的合同是「身体机制写清楚」，以 `dance-quality-system/schemas/dance-composition.schema.json` 为唯一权威；十要素是思考清单，不是必填十栏，合同不查配额；
`Dxxx-Ayy` / Hero / Camera / Shot / Transition 编号一律不得混入 `motion.chain`。

**段落类型先于动作评价。** `segment.kind=dance/insert/establishing`：只有 dance 段必须有动作；insert / establishing 段允许 `motions=[]`，但必须写视觉主体、视觉事件与镜头目的，分镜用 `shot_type` 对应。**合同检查不按动作条数、每 8 拍密度、旋转次数或镜头比例评判；这些由写提示词时按当前作品的音乐、歌词与导演设计判断。** 不得为了过合同检查把空镜硬改成舞蹈段。

**动作可以重复、回归、变奏，由作品决定。** 首尾呼应、动机回返时，想留下追溯就写 `reprise_of`（指向早先的动作编号）与可选的 `variation` / `reprise_reason`；不写同样合法，没有次数上限。`floor_layer` 只是说明全片垫底的持续律动。`dance-composition.json`、`storyboard.json`、`knowledge_trace.json` 是支撑创作和追溯的中间产物，不得退化成动作编号台账再由下游机械拼贴成提示词；用户要的主要交付是完整舞蹈设计与可直接生成的完整 H3 prompts。

> **矛盾诊断（建议检查）**：写 H3 提示词前可按 `references/contradiction-audit.md` 检查镜头语法 / 动作时间窗 / 运镜触发 / 参考图权限 / 段间承接 / 声音内容的冲突。
格式项按报告修；语义冲突交独立评审判断，发现冲突就先解决，但不阻止写草稿或继续生成。

## 3. 全程一致性（导演红线）

- **世界观一致**：world_master 图锁定的环境/光线/风格跨段不漂移；段间只有动作
  与镜头变化。
- **能量弧线**：整首歌的 energy curve（起势→推进→高潮→收束）跨段规划，段内
  编舞服从整弧。
- **衔接三件套**：段首承接句/段尾交接句/局部视觉接力（见
  `references/segment-continuity-and-handoff.md`）——交接状态写具体身体部位。
- **诚实边界**：素材没有的信息不编造（无音乐不写 BPM，无歌词不写字位）。

## 4. 交付清单

> **字幕默认关闭**：舞蹈项目不默认烧字幕；没有台词行也不应生成字幕。用户明确要歌词/对白字幕时，才在 `features.subtitles=true` 下提供 `scene.lines`，由 Runner 合并后烧录；不要把歌词 SRT 当作成片字幕自动加上。

你写的只有这些：`task/creative_context.json`、`task/build-config.json`、`task/reference-map.json`、`task/music-analysis.json`（有音频才写）、`task/art-direction.json`（导演构思，全片方向的权威）、`task/dance-composition.json`、`task/storyboard.json`、`task/creative_decisions.json`、`task/knowledge_trace.json`、`task/segment-plan.json`、`task/master-prompt.md`、`prompts/segNN.md`。评审会话写 `task/art-review.md`。
`cuts_manifest.json`、`project.json`、`workflow*.api.json`、`全部提示词合并.md`、`review-request.md`、`task/gate-status.json` 由脚本生成，不手写、不手改。
清单之外不建文件（`prompt_audit.json`、`art-review-upgrade.json`、`time_contract.json`、`compile_status.json`、`h3-segments.json`、`workflow-analysis.json` 都不写）；每项产物谁在读见 `core/quality/deliverables.md`。全部写完后跑一次 `python scripts/h3av.py check --project <项目根> --stage prompts`：合同层查存在/数量/命名，格式层报 JSON/字段/时间码/标签位置；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修完重跑，PASS 才算阶段完成。它不判断作品好坏。

## 用户可见选项（先过 USER_INPUT_GUIDE.md，禁止裸问技术参数）

每次提问按固定文案给出：用途、通俗选项、推荐、默认、选择后果；用户答「按推荐」即全部采用推荐值。

- **创作任务类型**（写 `task_type`）：根据图片原创 / 整首音乐 MV / 参考视频复刻 / 只分析图片；无法确定才问，默认按素材自动识别。
- **参考图角色**：AI 先读图自动建议，再对歧义图确认；选项严格对应 `schemas/reference-map.schema.json` 的 8 个 role（identity_costume / world_master / environment / pose_structure / camera_composition / style / prop / previous_segment_frame）。快捷问法：图1控制完整人物与场景 / 图1只锁人物 / AI 逐图判断后确认。不得把所有图默认同一角色，不得把 WHO+WHERE 图降级为 identity-only。
- **舞种/气质**：宅舞、韩舞、抖舞、古风、爵士现代、角色剧情、视频复刻、自动识别（默认）；气质自动匹配音乐（推荐）。这些是意图标签而非动作库精确分类；风格动作知识未随包交付或不可检索时明确降级为通用编舞，不得假称已用完整动作库。
- **运镜审美**：导演自动设计（推荐）、稳定清楚、近距离细节、低机位纵深、俯拍、视频复刻、少移动。专业机位参数收进高级设置；一律 NO DEGREE LAW（物理位置/距离/高度/路径），不要求用户输入角度数字。
- **对口型/歌词**：纯舞蹈不对口型（默认）/ 全程 / 指定歌词段 / 表演说话；歌词来源 SRT（推荐）/ 原文需校对时间轴 / ASR 草稿须人工校对后实切 / 纯音乐 / 无音乐。BPM、首拍、鼓点由音乐分析工具测量，置信度不足标注「未测得」，不向用户索要。
- **画幅/清晰度/时长**：先问发布用途再推荐画幅；清晰度用「预览/均衡/高清」档（真实候选从工作流读）；舞蹈时长默认整首/全部素材自动切段，切段上限按引擎：ComfyUI 10–15 秒（目标约 12.5 秒），Tela `single_pass` 可用到 27.125 秒，不中断长镜头用 `windowed_long_video`（单 Job 可任意长，当前工程防呆上限 600 秒），用户不手算每段秒数。

## 子任务类型（2026-12-02 审核 D-04，写进 project.json.task_type）

| task_type | 输入 | 产物边界 |
|---|---|---|
| create_from_image | 图(1+) + 可选音乐 | 正向编舞；音乐缺席=纯文本节奏 |
| create_from_full_song | 整曲(±歌词) | 歌词感知切割 manifest + 分段生成 |
| reconstruct_from_video | 源视频+素材 | 证据化重建；默认不切源视频/音频 |
| analyze_image_only | 仅图 | 只分析不生成；不虚构未出现的运动 |
不同 task_type 选择不同工具与产物，不得用单一 mode=dance 兼容所有流程。

## 能力交接（DICI）

导演计划成立后，把需要功能 Skill / 执行层兑现的部分写成 `task/capability-requests.json`：身份锚点、开场特写、参考映射、首帧/软参考、H3 模式、模型路线校验/编译、字幕/合并等。每条只写 `capability_id`、`hard/preferred/optional`、输入资产、标准产物与下游，不写 ComfyUI 节点、Tela 模板、工作流文件名或 `build-config` 字段。

**编舞、镜头设计、音乐分析是导演与对应创作 Skill 的主权判断，不写成 capability request，也不通过 resolve 外包。** 能力请求只承接执行/资产/校验类需求；模型路线由 AI 导演选，请求只要求校验并编译 `model-plan`。

运行 `python scripts/h3av.py capability resolve --request task/capability-requests.json --out task/capability-resolution.json --strict`。`hard_blocked=true` 时不得进入提示词或编译；`blocked/unknown/needs_confirmation` 必须先补能力、换实现或让用户裁决。舞蹈导演保留编舞、镜头、剪辑和表演的创作主权，不替功能 Skill 决定内部实现。
