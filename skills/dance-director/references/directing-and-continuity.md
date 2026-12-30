# 舞蹈 MV 导演 — directing-and-continuity

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 完整作品与素材仍整体分析，文中全库在场、一次性注入、全文覆盖均只适用 v1；不要把按需检索理解为割裂全片。

## 2. 导演系统：六个工作域（按名字说，不用编号）

**核心原则：导演先决定观众在这一刻应该看到什么、感受到什么、为什么此刻看到它；动作、空间调度、摄影机、灯光、景别、焦点和剪辑共同实现这个意图。** 舞蹈是内容，摄影是观看方式，剪辑是组织观看时间的方式——三者必须在同一次创作里互相作用，不允许「先编完舞、再配一台摄像机」。整片工作顺序、音乐驱动不止鼓点、合法性优先与能力未知处理按 [mv-directing.md](../../../core/quality/mv-directing.md)；本节承接六个工作域的专业落点。

| 工作域 | 导演要定的东西 | 落到哪 |
|---|---|---|
| 创意导演 | 这支 MV 的视觉命题、观众要经历什么、贯穿全片的视觉母题 | `task/art-direction.json` |
| 音乐戏剧结构 | 乐句、层次、情绪、高潮、留白、歌词事件与节拍；音乐时间点是证据，不是逐拍切镜的要求 | `task/music-analysis.json` + art-direction 的 `music_dramaturgy` |
| 舞蹈调度 | 动作机制、身体高度、支撑、舞句、Hero、演员空间、动作发展的因果链（完整 Rev1.14 在场） | `task/dance-composition.json` |
| 摄影与灯光指导 | 观看位置、构图、视差、焦点与光色关系 | storyboard 的镜头设计与 art-direction 的整片摄影基准 |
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
结构自检（写提示词前必过） 交给 `python scripts/h3av.py task advance <项目根> --json` 自动检查结构、引用、时间、连续性；只报事实，不判好不好看；**BLOCKED 不得写提示词**
       ↓
写提示词               按 Segment 编译：每个 Segment 取它覆盖到的镜头、动作、
                       参考权责、音频时间与前后状态；不重新创作
       ↓
艺术审核 → 格式审计 → 排段计划 → 工作流 → 生成脚本 → 出片（同原流程）
```

一个例子说明什么叫「共同设计」：舞者缓慢展开袖子。导演要同时回答——展开前观众看全身还是手部？要不要先看到手腕启动？摄影机提前移动，还是等袖子释放后再跟随？袖子经过镜头时能不能自然形成遮挡？遮挡结束后揭示眼睛、面部还是新的全身姿态？这个动作能不能同时完成音乐重拍、动作峰值和镜头切换？

### 2.1A 摄影落实

全片摄影与色彩方案落在 `camera_language`、`cinematic_grammar` 或导演意图已有的造型组。按[物理机位与光色](../../../references/physical-camera-and-movement.md)试演，明确什么跨镜保持、什么随动作改变。

**相邻段承接要双向推演**：写上一段结尾时就写清下一段如何进入，写下段入口时回看上一段出口；必须继承的身体与光色状态、允许变化的部分和所需载体，按 `references/segment-continuity-and-handoff.md` 与 `references/generation-continuity-policy.md` §0 落到设计；声明的衔接不等于模型真的绑定或成片已经接上。

**双人/多人舞的空间调度**：先定每人的位置与职责（主跳、跟随/镜像、观察、反应），再定换位（谁先让、穿越路径、新站位、何时恢复）、接触（手/头/身体落点与谁先松）和各自收尾。参考图是多人合照时，按左/右把 `<Subject N>` 绑到身份并保持全片不换号；换位后核对屏幕方向与人物身份仍可辨。镜头同时服务于两人关系：双人同框让动作关系可读，近景只在需要脸红、说词或局部手势时进入。编舞细节见 `skills/dance-choreography/references/movement-and-continuity.md` 的「双人/多人编舞」。

**判断依据**：P0A/P1 先读 `references/film-directing-knowledge/DIRECTING.md` 定视觉命题、类型合同、视点与形式；P3 空间关系读 `DANCE-SPACE.md`，表演意图读 `ACTING.md` 的舞蹈部分；P4 机位/切点/声音读 `CAMERA-EDIT-SOUND.md`；P2 服装/道具/参考帧版本读 `ASSET-STATES.md`。舞蹈只借空间与表演判断，不套短剧的静态 blocking、表演五支柱或情绪阶段公式。

### 2.2 Segment 不是 Shot

**Segment 是音乐/音频切段与整段镜头时间轴，Job 是引擎生成窗口，Shot 是导演镜头，三者没有一一对应关系。** 默认一个 Segment 编译为一个 Job；需要更细的生成窗口时，在 Segment 的 `jobs[]` 内把镜头按时间顺序连续分区，不改变音乐段。一个 12 秒的生成 Job 可以是：一个连续长镜头；全身接手部特写再回到人物；局部动作遮挡后切到面部揭示；两个不同物理机位的镜头；一个连续运动镜头中途做焦点转移与构图重组。用哪一种由作品决定。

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
| `high_points` | 如导演选择视觉强调/高点，写清动作与摄影如何共同加强；纯舞、慢板、静止、反高潮或回环作品可省略，不强制每段都有峰值 |
| `breathing_points` | 如导演选择留白/呼吸/静止，写清其艺术作用或哪些时间用细节覆盖；不强制存在，留白不是长时间静止的默认借口 |
| `choreographic_arc` | 如导演选择身体弧线，写清动作密度如何展开、保持或回归；也可选择恒定密度、重复、静止或反高潮，慢板不强制制造高潮 |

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
- **彻底硬切**：场景、时间或人物组合真正断开时，不继承上一段身体状态；仍可继承同一角色的身份、服装与场景主参考。硬切要由 `edit_relation` / `scene_opening` 明确表达，不能拿“换机位”当硬切借口。**硬切也不是风格或转场断线**：即使不继承身体状态，也要在出镜/入镜设计里保持或有意对比动势、视线方向、色温/影调、镜头语法/后期特效、服装光线状态与音乐拍点；换景、换装或风格突变给可见触发/过渡桥/清晰理由，避免相邻镜头像两套无关素材硬拼。设计翻拍动作及前后镜动作时，同时写出上一镜 `end_state`、切点承接与下一镜 `start_state`。
- **同一不中断镜头**：先判断导演是否真的要求观众感觉不到中断，再看已锁定引擎的执行能力；单窗上限不是自动拆镜头的艺术规则，约 5 秒只是质量参考。导演设计层不设固定秒数上下限（1 秒、30 秒、60 秒均可）。ComfyUI 单窗 15 秒；确需同一不中断且满足当前政策时，拆同 Shot 相邻 Job 并用真实接通的 `MiniMaxH3AddGuide` 引导链（`video.continuity.addguide_chain`）。Tela `single_pass` 上限 27.125 秒（651 帧/24fps）：能力范围内自动单窗；超过时构建层自动进入同一 Job 的 `windowed_long_video`（构建期按 `17j+5` 网格分窗，AI 写一份完整单 Shot 带时间码提示词，构建期自动编译每窗局部提示词并保证 `||` 块数等于实际窗口数，单 Job 工程防呆上限 600 秒），跨 Job 时自动/按需选择 `tela_extend`（前段媒体尾部重编码为后段前缀，`video.continuity.tela_extend`）。1 秒级短段按网格实际生成；默认 Native Duration First，不把预设帧数当硬性生成条件，只有显式交付裁切或舞蹈 Job 级音乐对齐才按目标时间重定时。新增执行单元/窗口必须留在同一 Shot 身份与全局时间轴里，不写成新剪辑镜头。工作流与媒体输入必须真实接通，不能只在文档里写节点名。判定与验收见 `references/generation-continuity-policy.md`。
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

艺术评审与每次实际执行的经验只用于当次修复方向；可迁移经验写入对应 Skill/工程决策，不在项目里维护 `art-review.md` 或 `art-review-upgrade.json` 报告。归档的是失败根因、判断方法和解决办法，不把某次作品的动作、镜头或色温固化成模板；动作、相对运动、光色问题分别回编舞、摄影、整片光色权威修改。

**工具自检（只给改 checker / schema / rules / 模板时用）**：改这些工具文件时先跑确定性自检，失败就修工具；它与创作流程无关，不进入合同检查，也不阻止写提示词或艺术审阅：

```bash
# 快速：目录溯源 + 示例三件套 + schema
python -I -X utf8 -B dance-quality-system/selfcheck.py --quick

# 完整：再加门禁测试（每条门禁都有变异测试）
python -I -X utf8 -B dance-quality-system/selfcheck.py
```

**艺术审阅的用户选择**：用户可明确说本轮只看创作、不做独立评审；跳过不等于通过，记录在当前会话即可，不写豁免文件或审核 Markdown。实际生成仍按 `REVIEW_POLICY.md` 判断所需审核范围。

**艺术审核（可选独立层）**：一个人、一次、把全片当一支 MV 读完，未参与导演、编舞和写提示词。用 `build_review_request.py --route dance --project <项目>` 动态输出自足投喂包到 stdout（不写 `task/review-request.md`）：导演审核边界、导演构思、镜头时间轴、导演构思与设计依据、当前提示词全文；评审结论直接返回会话或结构化审核证据，不把结果写进 `task/art-review.md`。

**为什么艺术审核要换人**：合同检查只证明结构、引用、时间自洽，它说不出“这段舞好不好看”。写提示词的人会把自己的选择当标准，也会顺手为过门禁调词；换个没参与的人从头看一遍，才能对“动作是否成立、是否好看”负责。这件事靠流程安排，不靠分数证明。

**质量系统（`dance-quality-system/`）是本流程的正式中间层，不是可选设计稿。** 权威产物：
`dance-composition.json`（编排唯一源）、`storyboard.json`（镜头时间轴唯一源）、`art-direction.json`（导演构思唯一源）、独立审核证据（`task/reviews/prompt-review-calls/`，G1 自检留在会话）、`knowledge_trace.json`（来源证据）。提示词格式与合同看 `python scripts/h3av.py check`（ERROR 自带 Path/Reason/Action）；作品是否成立看主导演自检、独立审核与用户判断，不写 `prompt_audit.json` 或 `art-review.md`。

**创意决策（`task/creative_decisions.json`）与它们并列，不是附属说明。** 段间转场、普通参考图 / AddGuide 的路线选择、视觉特效、LoRA 与工作流能力匹配，逐项记录 `use / not_use / unsupported / needs_user_confirmation` 与理由；`not_use` 与 `use` 同样必须写理由（合同见 `references/creative-decisions.md`）。没有这份记录只说明导演没有留下「想过」的证据，评审可以据此提问；它不影响写提示词。
其中 `lora` 段只写导演层判断；真正的强度与写入授权仍在 `task/lora_decision.json`（`LORA_DECISION.md`）。
下游 `segment-plan.json` 必须由 `dance-composition.json` 适配生成，不得让 AI 手工维护第二套编舞真相。

**切段与节拍的唯一依据是 `task/cuts_manifest.json`（audio-lyric-splitter 的产物），舞蹈提示词逐段从它生成。** 格式与真实样例一致：`meta` 写 `bpm / beat_sec / bar_sec / phrase_sec / first_downbeat_sec / min_sec / max_sec / target_sec / total_duration / segment_count / accent_legend`，`segments[]` 每段带 `id / seg / start / end / length / file / lyrics / lyric_events / beats[]`（`beats[].local` 是段内相对秒，`global` 是原曲秒，`k` 是拍序号，`accent` 取 `phrase / downbeat / onbeat / offbeat`）。写 `prompts/segNN.md` 时只从这份文件取事实：段时长取 `length`、拍点取 `beats[].local`、唱句与字位取 `lyric_events`；`segment-plan.json` 是它的下游适配（补 handoff、机位摘要、prompt_file），不得另造时间轴，也不另写 `time_contract.json`——总时长只看 `cuts_manifest.json` 的 `meta.total_duration`。
动作链的合同是「身体机制写清楚」，以 `dance-quality-system/schemas/dance-composition.schema.json` 为唯一权威；十要素是思考清单，不是必填十栏，合同不查配额；
`Dxxx-Ayy` / Hero / Camera / Shot / Transition 编号一律不得混入 `motion.chain`。

**段落类型先于动作评价。** `segment.kind=dance/insert/establishing`：只有 dance 段必须有动作；insert / establishing 段允许 `motions=[]`，但必须写视觉主体、视觉事件与镜头目的，分镜用 `shot_type` 对应。**合同检查不按动作条数、每 8 拍密度、旋转次数或镜头比例评判；这些由写提示词时按当前作品的音乐、歌词与导演设计判断。** 不得为了过合同检查把空镜硬改成舞蹈段。

**动作可以重复、回归、变奏，由作品决定。** 首尾呼应、动机回返时，想留下追溯就写 `reprise_of`（指向早先的动作编号）与可选的 `variation` / `reprise_reason`；不写同样合法，没有次数上限。`floor_layer` 只是说明全片垫底的持续律动。`dance-composition.json`、`storyboard.json`、`knowledge_trace.json` 是支撑创作和追溯的中间产物，不得退化成动作编号台账再由下游机械拼贴成提示词；用户要的主要交付是完整舞蹈设计与可直接生成的完整 H3 prompts。

> **矛盾诊断（建议检查）**：写 H3 提示词前可按 `references/contradiction-audit.md` 检查镜头语法 / 动作时间窗 / 运镜触发 / 参考图权限 / 段间承接 / 声音内容的冲突。
格式项按报告修；语义冲突交独立评审判断，发现冲突就先解决，但不阻止写草稿或继续生成。

同一场景/表演的状态承接按共享 generation-continuity-policy；镜头变化不重置身体支撑、道具或世界位置。复用现有 in/out 状态与动作/源视频时间轴，DICI 核对真实输入；不能用同一段描述或未经实际注入的 pins 冒充视觉锚点。选择不同机位时优先姿态软参考或目标机位帧，不机械硬钉旧构图。生成后可按真实接缝证据审核，不新增舞蹈/迁移专属平行状态表。
