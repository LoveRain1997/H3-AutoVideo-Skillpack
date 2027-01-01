---
name: h3-multimodal-prompt
description: Write or compile H3 prompts from the complete dance, drama or motion-transfer design; choose the real Job mode and reference slots, preserve the director's intent, and verify the prompt deliverables.
---

# H3 多模态提示词

无工程提示词试排直接按本 Skill 与所选模式技术原文写草稿，不要求 `job.design`、`task` 或工程上下文；已有工程按下列逐 Job 上下文执行。

### 双向创作上下文（Mandatory Creative Context）

编写、修改或重设计任何 Job 的原生提示词前，必须先取当前 Job 的上下文并看 `context_refs`（舞蹈在 `knowledge context --project P --job <JOB>` 顶层；短剧在 `knowledge context --project P --job <JOB>` 或 `task/generation/contexts/<JOB>.json` 顶层）。

1. 默认读取连续上 N 段、下 N 段路径中的创作资料（初始默认 `N=3`）。需要完整对话、连续打斗、长镜头、舞句或情绪发展时，用 `--before/--after` 或 `ordered_jobs` 扩大连续范围；默认窗口不是上限。
2. 已存在的提示词必须按 `prompt_path` 读取完整原文，不得只凭文件名、路径、`shot_id`、摘要、`neighbors`、`handoff` 或截断摘录推测内容。
3. 后续提示词尚未编写是正常状态：读 `design_refs` 指向的导演母稿/计划设计，不报错、不提前创建空提示词或占位文件。已登记文件无法读取时明确报告路径问题。
4. 除连续上下文外，按导演决策主动识别并读取非连续关联段：伏笔、Setup/Payoff、Callback、反转、视觉/动作/音乐母题、人物弧线、空间与声音呼应。它们不受连续窗口限制，用 `ordered_jobs` 定位任意 Job 的提示词路径；`ordered_jobs` 已按作品播放顺序排列。
5. 路径已提供不等于内容已读取。已在当前会话完整掌握且未变化的原文可直接使用；文件已修改则重读。不得为了证明阅读生成摘要、阅读回执、缓存或评分。
6. 综合前序已表达内容、当前任务与后续艺术目标完成导演设计；必要时反向修订受影响的已写提示词，不因前序已写完而牺牲整体作品。
7. 创作上下文只供写词 AI 使用。H3 仍只接收当前 Job 独立、自足的原生提示词及实际绑定的参考素材；不得把前后段提示词或 `context_refs` 拼进 H3 输入。
8. 不新增 `creative-context.json`、艺术关系 JSON、独立审核门禁或上下文缓存；导演母稿本身就是艺术关系权威。

舞蹈逐 Job 先取 `knowledge context --project P --job <JOB>`。对照 `job.design` 的身体动力、镜头和参考槽，按 `performance_audio` 区分原唱与出镜演唱。拆段看 `shot_windows` 的局部时间，延续同一动作；有 `lineart` 时用其原文。未解决的权责冲突回母稿。

短剧逐 Job 先读上下文的 `direction_scope`。按 `world_state_intervals` 与 `visibility_intervals` 的局部时间交集，只写当时可见的服装、伤势、持物和动作限制。离画仍保留世界状态，揭示前不泄露。内心变化落在可观察的动作或已设计的声音上。用自然语言导演母稿的轴线/调度与 `adjacent_frames` 对齐前后镜，same_shot 接续进行中的动作；前后完整提示词按 `context_refs` 路径读取，不以 `adjacent_frames` 的 shot_id 代替。guidance 只用于导演判断，按当前局部时窗把表演、机位和特效因果写成可见结果，不抄技法原文、不把邻镜动作提前演出。设计冲突退回母稿。

**能力决策先于文字整理**　写词前确认导演已做关键能力选择（见 [导演主权 §0.3](../../core/quality/director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate)）：本镜开场是 H3 自主构建、真实首帧、重绘关键帧还是媒体续接；是否需要尾帧/首尾帧、线稿或动作预演；参考素材各控制什么；是否真的调用了专项能力（LoRA/动作/光影/声音）及 Provider 是否支持；提示词用普通描述、秒级时间轴、节拍、高密度动作还是首尾帧联合控制。沿用上级默认路线时直接写，不重复决策或评分；能力不支持时返回冲突，不假装已支持。首尾帧必须配合中间动作发展写，不把“给了起点终点”当作中间过程必然正确；纯静态凝视、慢镜头、留白不强行加动作密度。Python 编译只允许时间码换算、槽位/窗口映射、原文台词注入、Provider 参数转换与按窗口提取，不得自动补人物动作、设计运镜/艺术转场、压缩复杂表演、套模板或注入与真实音色参考竞争的描述。

## 阶段执行卡

先用当前上下文的 `shot_direction` 试读画面（舞蹈在 `job`，短剧在 `direction_scope`）。按[实际输入模式](references/modes-and-references.md)从第一机位可见的状态起笔，已在运动中就接住当时的姿态和动力。普通参考图只负责授权维度。无需增加 STARTING POSE 标题或静止一拍。严格迁移保留引导视频的动作，不重复编舞。

局部细节跟着可见条件走，但先服从参考权威：只有参考图或道具资产确有其物时，才在可见时窗交代它的显现、遮挡与归属；参考没有的配饰/道具不得靠动作语义带出。写动作时先检查动词的宾语是否存在（如“看表/整饰腕饰/扶帽/摸项链”），没有权威就删掉该动作，改成不依赖该物件的身体过程。用户明确增配或全片约束照常保留。

1. 已完成整片导演设计才进入本阶段；先核对母稿、`task.creative_brief` 的约束与授权、当前 Job、参考权责、实际 H3 模式及时间轴。设计交付交给 `task advance` 自动检查 design 边界；独立诊断才用 `check`。缺失设计回上游，不在编译时另造情节、动作或机位，也不因候选导航引入未获授权的音乐、资产或模式。
2. 用 `reading plan --project P --stage prompts` 获得本阶段材料。**正文写作前取下表通用原文及本路线适用原文**；用 `reading page --project P --stage prompts --path PATH --outline` 定位小节，按 --start/--end 与 --cursor 续读。不要把执行卡或目录当完整专业规范。实际取材范围与引用按现有知识协议登记，不另立台账。
3. 主窗口逐 Job 亲自整合写作，禁止子代理 fan-out 代写。舞蹈来自完整编舞、storyboard、音乐及参考；短剧忠实编译 drama-plan/v2 的 Job，用 `task.commands.drama_job` 取当前 Job，按 `shot_visibility` 的 focus 和 line_ids 对照 `direction_scope.questions` 设计该镜的可见表演与听者反应，跨段续句不从头重说；参考视频任务先按 `video-reverse` 判「动作迁移 vs 翻拍」：动作迁移结合全部源视频的反推设计和 §6B 固定模板，翻拍按逐镜创作规范把反推证据转译成详细动作、表演过程（视线/头部/呼吸/停顿/身体动作）、机位与剪辑提示词。创作时不以脚本 PASS 作为写作许可。
4. 输出当前模式的完整 H3 正文，保留实际版本、时长、参考和段间状态。**ENTRY/HERO/EXIT 等内部选帧、未登记草稿、计划 ID 与评审信息不是 H3 官方字段**，不作为新增 H3 结构输出。正式分镜与关键帧另走 IMAGE_GEN.md 的通用资产链路，普通候选图不自动升级为正式资产或首帧。
5. 按[落笔提示](../../core/quality/prompt-self-audit.md)核对实际矛盾。**全部原生提示词写完后执行一次创作闭环自检**（同文件 §0；规则见 [创作访谈协议](../../references/creator-interview-protocol.md) §2A.2）：读全部实际提示词正文，对照用户原话与锁定项、Reframe 认知、Creative Grilling 创作机会与用户选择、导演决策、实绑参考资产与模型能力、相邻段落；发现设计丰富但提示词退化、意图丢失或跨段不一致时直接修正对应设计或提示词，不重开访谈、不重复启动流程，不新增检查器、评分、回执或门禁——这是 AI 的创作责任，不能用编译或格式检查通过代替。完成后交给 `task advance`：CLI 会在 prompts 边界从导演母稿确定性编译机械内容（Subject/Picture 声明、声线原文、逐字 `<d>` 台词、Shot 编号与时间码），AI 专注自然语言表演、摄影与声音正文；格式通过不等于阶段通过或视觉验收，NOT_RUN 不算 PASS。独立艺术评审不靠关键词。

**模式专属知识（Provider 驱动）**　模式由 Job 的 `h3_mode` 决定后再读对应原文，不按参考图数量猜，也不必把全部模式文档读完：Ref2VA 读 [modes-and-references.md](references/modes-and-references.md) 的 `### 2.1 Ref2VA`；T2VA / I2VA / FL2VA / L2VA 读 `### 2.2 非 Ref2VA（T2VA / I2VA / FL2VA / L2VA）` 与 `### 2.3 开场英雄关键帧的输入语义`；设计准备读 [foundations.md](references/foundations.md)；声音落点读 [sound-and-language.md](references/sound-and-language.md) 及 [audio-direction.md](../drama-director/references/audio-direction.md) 的 `## 0. H3 原生音画的三处落点`、`## 0.1 声音能力的执行层边界`。T2VA 当前没有模板与构建路径，硬请求仍按 `capability list --id` 的真实状态阻断，不因字段族存在就声称可用。其他 Provider（ACE-Step、Qwen Image、Tela / ComfyUI）的直达表见 [KNOWLEDGE_INDEX.md](../../references/KNOWLEDGE_INDEX.md)「Provider 技术知识直达」。

## 核心 H3 语法

由 Job 的 h3_mode（模型计划与硬需求共同决定）选择字段族，不按参考图数量猜模式。Ref2VA 六字段按顺序：

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

T2VA / I2VA / FL2VA / L2VA 三字段按顺序：

```text
integrated_multimodal_description:
overall_soundscape:
non_diegetic_music:
```

- 不混用字段族；准确使用 `<Picture 1>`、`<Video 1>`、`<Audio 1>`、`<Subject 1>`，只引用实际绑定槽位。Subject 一人一号，定义用冒号或 is / supplies，不用等号。参考权威以实际 reference-map 及解析为准，身份/服装/场景默认简洁绑定、不擅自修改。**身份特征不重述，面部表演可描写**：有身份参考时，脸的身份只写作引用目标参考图（如 `the face shown in <Picture 1>`），不重述五官形状、脸型/骨相、肤色/肤质等静态身份特征，也不靠妆效或光效改写身份；但眼神方向、眨眼、皱眉、微笑、抿唇、张嘴、下颌紧绷、嘴唇运动与口型、情绪引发的面部变化属于表演，可以按剧情写。人物锚定优先用非五官特征（发型发色、发饰耳饰、服装结构与配色、配饰、体型轮廓、道具/特效）：存在 `<Video N>` 等竞争参考、或特写/鱼眼/剪影/黑底等高风险镜头出现身份竞争时，可对这些非五官特征写简短正向锚点引导模型，不编造图中不可见特征、不把源外观负面词当主要控制、不扩成每段固定模板；若持续串身份，先删除任何脸部描写并核对锚点，再调整参考或镜头策略，而不是无限堆字。
- **人物指代与外观闭合**：优先用计划里的角色名、`<Subject N>` 和可见外观锚点指代人物；同框、画外、身份未定或有身份缺口时，不用孤立的 she/he 让模型猜指代，也不靠固定代词补造性别或新外观。服装可见轮廓（廓形、领口、袖型、开衩、下摆、鞋履等）必须与参考图/`appearance_coverage` 一致并闭合；权威未定的结构先回母稿或资产补齐，不在正文猜，也不把半句、括号、模板占位或规划英文残留在成稿里。
- 普通 Picture 是软参考，原生 first_frame/last_frame 按真实 frame_conditions；不要把普通图写成硬首帧。普通段间图像继承与真实连续生成链分开。
- **Cinematic Storyboard Lineart 的 H3 识别（仅显式绑定后使用；固定写法，不得自由改写）**：默认没有分镜线稿输入。只有 `reference-map.json` 已显式绑定的多格 Cinematic Storyboard Picture 才固定声明为 **`cinematic multi-panel storyboard and camera-blocking reference only`（影视多格分镜与摄影机调度参考）**，不得只写 `CAMERA AND STAGING DIAGRAM`、`planning-only`、`camera_composition reference` 或其它自拟简称。完整固定模板以 `skills/storyboard-lineart/SKILL.md`「H3 输入：显式选择才绑定」为准，每 Job 必须写齐第 1–4 块，冲突时加第 5 块：
  1. `subject_definitions` 固定英文原句（只替换 Picture 号）：`<Picture N> is a cinematic multi-panel storyboard and camera-blocking reference only: use its panels in reading order ONLY for panel-to-panel spatial relationships, shot order and composition changes, camera position and camera movement direction/intent, blocking, and action/position continuity across panels. <Picture N> is not an authority for identity, face, hair, costume, fabric, colors, footwear, scene, materials or lighting. Do not inherit its black-and-white pencil or ink drawing style, paper texture, panel borders, panel numbers, arrows, annotations or annotation colors. Follow the timed shot text for actual shot boundaries, durations, camera execution and actions; never treat the panels as a hard cut list or frame-accurate timeline.`
  2. 映射句：`It maps to [Shot 1] only.`；多格/多镜用 `Read its panels in reading order (left to right, top to bottom); it maps to [Shot 1] and [Shot 2].` 编号必须与实际图片顺序一致。
  3. `retention_analysis` 固定块：`The cinematic multi-panel storyboard and camera-blocking reference is a soft reference for panel-to-panel spatial relationships, shot order and composition changes, camera position, camera movement direction and intent, blocking, and action/position continuity only, never for identity, costume, footwear, props or scene. Do not inherit its black-and-white pencil or ink drawing style, paper texture, panel borders, numbers, arrows, annotations or annotation colors, hair, face, body identity, costume, scene materials or lighting. Do not treat its panels as exact cut points or frame-accurate timecodes; the timed shot text controls actual shot boundaries, timing, camera execution and actions.`
  4. 每个 `[Shot N]` 的时间锚点后、动作句前固定写：`<Picture N> is the cinematic multi-panel storyboard and camera-blocking reference for this shot only: use the relevant panels for shot order, framing, staging, blocking, camera-movement intent and panel-to-panel continuity only, never for shoes, costume or identity.`
  5. 若线稿与身份/服装/鞋履/道具/场景权威冲突，在 `subject_definitions` 写固定覆盖句：`[Dimension] comes exclusively from <Picture X>: [正向权威描述]. Ignore the [线稿中的错误画法] drawn in <Picture N>; never render [错误替代项].` 并在每个受影响的 `[Shot N]` 动作句后重复一次正向权威细节，不能只写一次泛泛的“以图X为准”。
  - 正文仍按 Shot 时间轴描述真实动作过程；读取宫格时只取跨格人物空间关系、镜头顺序与构图变化、摄影机位置/运动方向与意图、人物调度与动作承接；不继承线稿画风、纸张、分格、边框、编号、箭头、文字注释或标注色。实际镜头边界、时间、运镜、动作与切镜由正式 timed text 执行，不宣称 H3 会按宫格精确切镜或按每格时间码逐帧复现。H3 提示词中的运镜、调度与承接必须复用导演 `panels[]`/Shot 时间轴，不另写一套冲突设计；若必须改变，先改导演计划与 Panel 再重画线稿。除非用户明确要求线稿成片，否则声明目标输出为项目指定的最终介质（例如 live-action cinematic footage）。官方依据：[MiniMax H3 Full-Reference Mode Guide](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md) §2.2 允许 Picture 作为 storyboard/shot-planning reference，并要求说明映射的 Shot 与提供的规划信息；§2.3 将 Video 用于源视频剪辑、运镜、节奏和时间结构。**官方文档没有承诺专门的线稿识别保证**，因此线稿可读性和提示词遵循程度仍需用真实 H3 对照实验验证。
- **融合 MV**：逐 Job 消费 [§1A](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化) 的 reference_direction。按目标音乐时钟写出表演变化前、触发与结果，核实原创连接及不继承项。多源素材（动作、运镜、灯光、构图来自不同来源或原创）的创意必须转译成目标人物与目标场景里可直接执行的画面正文，不写“使用视频 A 的动作、视频 B 的运镜、视频 C 的灯光”这类指代未绑定输入的写法；只有实际绑定的 `<Video N>` 切片才可按其权责被引用，analysis_only 不写 Video 标签。
  - 机制示例（非运行时模板）：某 5 秒镜头从 0–0.8s 侧身中景、正常照明，0.8–1.6s 踏步带动肩臂、摄影弧线推进，1.6–2.2s 手臂扫过画面时推进制动并由重音触发主光熄灭，2.2–3.6s 剪影中继续旋转，3.6–5.0s 旋转收束、略拉开并恢复照明。正文只写目标人物在目标场景里发生的动作、机位与光照过程，不写来源归属。
- **翻拍与动作迁移的提示词分工**：翻拍要改动作、表演、分镜、摄影或剪辑时，按本节逐镜创作规范写目标作品——每镜 `At MM:SS.mmm` 下写清动作、表演（不重述静态五官/脸型身份特征；眼神、表情、口型等面部表演可写）、机位、切镜与修改意图，不写「100% 复现原动作、禁止增删」；`<Video N>` 只在对应镜头/Job 实际绑定工程内独立视频切片（单条 ≤10 秒）时出现，并在权责句里说明提供的是动作、节奏、剪辑或机位中的哪些维度、不继承哪些内容；选择提示词重建或关键帧重绘的镜头不写 Video 标签。动作迁移（原动作、镜头、剪辑不改，只换人物、背景或风格）改用 `video-reverse` 的 §6B 固定模板，不要求逐镜重写动作时间轴。翻拍不默认绑定视频。需要继承源机位或姿势时，按 [构图与倾斜保真 §4D](../video-reverse/references/motion-fidelity.md#4d-视频引导翻拍的构图与倾斜保真) 区分图片、视频与改写指令的权责。
- **翻拍多格分镜与源视频分工**：只有被导演显式选中并绑定到 H3 的多格 Cinematic Storyboard 才作为对应镜头的跨格空间关系、镜头顺序、构图变化、摄影机运动方向/意图、调度与承接软参考；只有该镜实际绑定并选择直接视频参考时，源视频才用 `<Video N>` 提供经授权的时间结构、剪辑节奏和摄影运动；需要具体画面锚点时另用原始未线稿化 `<Picture N>`，并准确声明它是首帧/关键帧/尾帧/Opening Hero 真实开场/普通参考。需要重建目标身份下的实际画面时，可用目标人物重绘真实关键帧；它与多格分镜分工不同，按引擎真实能力作为普通 Picture/原生首尾帧等输入，不是自动硬首帧或身份权威，也不强求每镜生成。不可把多格分镜伪装成原始视频，也不可仅凭分镜声称掌握逐格时间、剪辑边界或运镜；H3 提示词的镜头顺序、时间、运镜、动作与切换必须复用导演 `panels[]` 与 Shot 时间轴编译，不得另写一套冲突设计。真实特殊开场画面、复杂动作预演与专业分镜完全独立，不因其中一种需求默认再生成另一种。
- 动作分镜参考（`action_storyboard`，按当前参考映射实际编译出的 `<Picture N>` 写，不写死图号）：写明它是有序动作规划参考——面板从左到右、从上到下读作同一动作链的连续时刻；只用于身体力学、战斗间距、兵器/部件轨迹、接触关系与受击/反作用姿态；重复出现的人物是同一主体在不同时刻，不是新角色；不复制宫格布局、分格、静态姿势或重复兵器；单张关键接触图不是另一把武器或另一个角色；每个动作发生时刻由本段正文时间轴决定。它是软参考，不是硬首帧，也不是身份/服装/场景权威；不要把“已传入动作宫格”写成“模型会逐格复现”。
- 多格专业导演分镜（`storyboard_lineart`，只有显式写入 `reference-map.json` 后按实际编译出的 `<Picture N>` 写，不写死图号）：在 `reference-map.json` 里登记为 `role: camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]` 的普通 Picture 软参考；不得登记为 `pose_structure`、不得作为首尾帧原生输入，也不得冒充 Opening Hero 或动作分解宫格。提示词层必须严格按固定模板声明为 `cinematic multi-panel storyboard and camera-blocking reference only`，写清只取跨格人物空间关系、镜头顺序和构图变化、摄影机位置与运动方向/意图、人物调度与跨格承接；不继承线稿画风、纸张、分格、边框、编号、箭头、标注色，身份/脸部/发型/服装/鞋履/道具/场景/材质/灯光归其它权威。分镜画错鞋服等内容时按固定覆盖句逐镜压权；面板时间码不是 H3 硬时间轴，不宣称按宫格精确切镜或逐格复现，实际镜头顺序、时间、运镜、动作与切镜复用导演 `panels[]` 与 Shot 时间轴编译进正式提示词，不另写冲突设计。未绑定任何线稿时不得凭空写线稿参考；分镜按 `keyframe_id`/`shot_id` 映射实际 Picture 号，不得错配给别的 Shot。
- 武打、特效与特摄正文：`build_drama_job_context` 会把 Scene 的 `combat_events`/`vfx_events` 按 Job 窗口切片成 Job 本地时间；正文按该派生时间轴写清每一镜的攻防接触点、受力反馈、结果，以及特效的来源、层次、附着对象、遮挡与衰减。兵器/关键实体数量与持有手每镜守恒（参考图或动作宫格不授予额外武器）；机甲/机体写清部件与损伤延续。世界规则按导演已声明的执行（轻功/魔导/机甲惯性/特摄爆炸），不套默认物理。武打正文按导演分好的单镜主任务写速度反差与命中停顿：开场已在动作中，接触瞬间写可观察的短暂凝滞与受力，再卸力或借力进入下一拍；不要用 smoothly、calmly、缓缓、慢慢等词抹平爆发，不在动作正文复述服化道，不把多组完整攻防挤成一镜等速过程。丰富度来自每拍写清入态、发力、可见结果和出态，并按镜头任务轮换镜头光学、身体力学、兵器/特效物理、环境、前中后景、表演或声音等纹理细节；普通武打以自然段落和变化句长为主，不把每镜套成同一张槽位表，连续镜头要有快慢简厚变化（见 `COMBAT-CHOREOGRAPHY.md` §2.2）。
- 有演唱任务时按[原唱与镜头时间](../dance-director/references/deliverables.md#原唱与镜头时间)读取 `dance_review.singing.cues`。将所选原词写进起唱镜的 `<d>[语言]原词</d>`，在镜头正文说明段内发声区间和可见表演。镜头切点和歌词起点分别处理，勿改 H3 首镜与后续时间码语法。切镜后延续同一句，不重唱；不把全局禁唱约束写到选唱区间。
- 写词前用 `audit-basis` 的 direction_scope 定位原镜头及获准章节，按 [视觉叙事 §8](../../references/film-directing-knowledge/VISUAL-NARRATIVE.md#8-从全片视觉决定到镜头组) 承接镜头组。核对发现结果中每个 Job 的 picture_budget，缺少工作流实证时标记未知。素材池、未登记候选图和正式输入分开，槽位不足先回导演调整，不静默删图或填满空槽。
- Ref2VA 每个独立 Job 只复述必要 Look。subject_definitions 对齐实际 Picture 次序与权责，summary 给本段弧线，retention_analysis 保留身份、尺度、空间、材质及禁改项，detailed_description 沿原 Shot 时钟写起态、运动机制、摄影轨迹与焦点、局部光效与响应、终态交接。翻拍时 detailed_description 承担逐镜动作、表演、机位与剪辑修改（不重述静态五官/脸型身份特征，但允许眼神、表情、口型等面部表演），不写“100% 复现、禁止增删”；动作迁移按 `video-reverse` §6B 模板写权责、环境来源、保留源动作声明与按需展开的纠偏，严格迁移时保留“100% 复现、禁止增删”的权威措辞。overall_soundscape 管场内声，non_diegetic_music 遵循原音乐政策。按需分小节，保持官方 [Shot N] 与后续 At MM:SS.mmm 语法，不把示例标题或计划时间表直接贴入正文。
- Dance/MV 正文：歌词与音乐只驱动节奏、动作与表演（口型按项目策略，不因有音频就全段对口型），不把歌词里的星空、魔法、黑夜等自动写成视觉变化；确需特效时由导演意图单独授权并定义作用范围、持续时间与恢复状态。同一实体（兵器/道具）全段保持唯一身份 ID，发光轨迹是同一武器的运动不是第二把武器。MV 正文只写当前片段需要的表演发展、空间与摄影触发；整片工作顺序、音乐驱动不止鼓点与合法性优先见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md) §2–§7，不在本段复述全片设计或整首歌词。
- 动作与特效正文必须写物理位置关系（摄影机在哪、看谁、相对距离、画面里先读到什么）；焦距毫米数、角度度数、速度倍率不是可独立执行的信息（H3 对孤立数字不敏感），只能作全局 Look Block 或镜头标题里的风格锚点，并且必须与物理关系同时成立。不用 `deafening` / `blistering` / `explosive` 等夸张形容词替代发声体与物理结果；台词只在时间轴写一次，`overall_soundscape` 只写物理/非语言声音，不重述台词。无参考视频时，精确帧级顿帧/冲击帧/变速不写成正文硬指令，只写导演批准的可见观感；有 `<Video N>` 的 Ref2VA 翻拍/动作迁移可按源时间写继承源视频的剪辑/后期语言（闪切、负片、半色调、故障等），但仍是参考引导非逐帧保证；精确成片后期效果不默认与模型生成叠加，术语与三层边界按需读 `references/film-directing-knowledge/POST-PRODUCTION-VFX.md`（`L2.post_production_vfx`）；技法边界不清时按[知识协议](../../references/agent-knowledge-use-protocol.md)查当前视觉问题，核对原文和适用条件。导演选定的 `post_edit` 精确闪切/反相冲击/定格/倒放/变速曲线/字卡只保留在现有导演设计或交付说明的后期清单中，不写进 H3 正文；提示词只写模型层应参考继承或可见生成的画面，不把后期项伪装成 H3 可保证或重复要求生成。
- 复用具体写法时按效果检索：三联分屏接力用 `post_vfx`，真实逆光无衣人体轮廓或剪影用 `lighting_reveal`，舌钉等微小饰物用 `continuity`。取可见机制，重配本镜主体和音乐；区分实测原句、用户样例与候选改写，不能把局部有效扩称为整片验证。
- 高密度电影级镜头（特摄/机甲/灾难/史诗动作场）：按 `references/blockbuster-density.md` 写，密度与峰值按导演声明的观看策略，不是硬性配额——全局 Look Block 一次声明介质/色彩/画幅卫生/参考清障/声音锁；`subject_definitions` 绑定 `<Picture N>` 并写清状态、体量、战损、装备与数量锁（不重写参考图已给出的外观覆盖图像权威）；`summary` 给时间码镜头计划；`detailed_description` 逐镜写 `Start state → Lens chain → Camera → VFX & impact → Hit / damage → Environment（Carries / New）→ Handoff`；镜内阶段按导演设计写时间点，镜尾交接下一镜；尺度用环境参照物写，同一兵器/实体数量守恒，环境与战损跨镜继承。密度服务于导演声明的观看效果与必要信息，不是字数配额；焦距/角度/距离数字只能作与可独立执行的物理关系一致的辅助锚点；精确帧级仍按上一条边界处理。
- **逐镜拍摄表达**　把导演选定的视角和身体机制写进同一时间轴。同一生成内的多镜段：首镜给观众明确落眼点，后续镜在切点写接住的动作与新构图，过程写速度、空间和可见后果，末态给下一镜可接的动量。独立 H3 Job 之间的段界：按标准影视转场写清下一段自己的第一帧、景别、视线、遮挡或声音桥（或真实一镜到底机制绑定连续状态），不要求精确继承上一段重心、支撑脚、衣摆、发丝或运镜。摄影细节按 [摄影指导](../h3-camera-director/SKILL.md) 取舍。多镜段清掉与切镜冲突的全程一镜、固定景别和通用收势。无视频引导时尤其要写明关键转折，不能指望模型补完。保留有效创作细节，省略重复解说，不设字数目标。

- [Shot 1] 不带切点时间；后续 [Shot N] 用 At MM:SS.mmm，严格递增且在本 Job 时长内。动作、人物站位、表演、摄影机使用同一条局部时间轴；开场与机位起点一致，结尾遵从 handoff。局部特写写清可见动作过程，或导演有意静止/留白的状态。
- **完整 Shot 分窗编译（Tela `windowed_long_video`）**：一份提示词只写一次完整单 Shot 正文，不手写 ` || ` 或 Tela 帧参数。正文用标准 `At MM:SS.mmm` / `From MM:SS.mmm to MM:SS.mmm` 写到目标结束，并按导演声明的节奏写清动作阶段或持续状态，覆盖到末尾 handoff；持续、静止、重复、慢段或长镜头也可以成立，不要求固定每 2–4 秒出现新状态。构建期 `tela_window_plan.compile_window_prompts()` 会按真实窗口自动生成每窗局部提示词：preamble（参考权责、人物/服装、机位设定、声音与音乐约束）每窗共享，窗口重叠区承接上一窗尾部动作，advance 区只推进新动作或有明确设计的状态变化。不得把整段只写成一个时间块或复制整段正文；编译报“没有新增时间码正文段”时回导演/写作补动作阶段，不用 `||` 硬拼。已手工分块的 ` || ` 提示词仍兼容但不作为新流程。
- **跨 Job 续接（Tela Extend / ComfyUI AddGuide）**：每个 Job 仍是本地提示词，但必须从完整 Shot 设计派生：开场写接到的身体/道具/机位状态，中段推进本区间动作，结尾写下一 Job 的 handoff，并保留摄影轨迹、人物状态与音画约束；有共享完整 Shot 正文时可用 `tela_window_plan.compile_prompt_blocks()` 按实际 Job 区间机械切分。Python 不判断语义或替写承接。
- **先把导演设计落成段内时间表，再写正文**：写每个 Job 前，从 storyboard/动作表和真实音乐拍点抄出“段内秒点 → 动作事件/持续状态/切点/摄影响应”的对应表，正文只引用实际数值（`MM:SS.mmm` 或明确的段内秒数）；不把 `at the counted beat`、`on the next beat`、`at the peak` 等占位词留进提示词。表按导演设计列出动作峰值（如有）、切镜、相机启动/落幅/保持的时刻；不要求每段或每个动作都有峰值，也不为填表新增动作、切镜或运镜。**时间码是软控制**：它帮助模型对齐顺序与落点，不保证动作/切点精确落在该帧或逐格执行；真正需要精确帧级切点、定格或冲击帧时交成片后期，生成后按实际帧核对。
- **正文覆盖完整段内时钟，不靠镜头头代替内容**：每个 Job 的正文必须覆盖本段实际时长和每个 Shot 的段内起止，写清开场状态、关键动作/切转/持续状态和结束交接的具体本地时刻（单镜无切点可写连续过程与结束保持，不强制逐秒或每镜峰值），不能只写 `[Shot N] At ...` 头和一句概述。全片/源素材/音乐分析里的全局时间先换算为当前 Job 本地秒再落笔，不把全局时间码直接抄进正文；镜头切点与实测拍点在母带上对齐，若有意错位（让拍、延迟反应、拍后切）写清是哪一种，不把同一事件写成两个漂移的秒点。
- **配乐授权先于落笔**：未获授权的具体曲目或录音只能留在母稿提案/待授权清单，不写进 `non_diegetic_music`、主描述、声轨或交付说明中冒充已授权；正式 H3 正文只使用已授权外部音乐或已确认生成的音乐候选。
- **消费真实音乐事件，不写泛化同步**：提示词里的音乐同步必须落到本 Job 母带实测事件的秒点（强拍、弱起、切分、鼓花、突停、乐句过渡、终击等，见 `skills/music-director/references/media-scoring.md` §2A）；事件来自 `music-analysis` / `cuts_manifest` 或目标母带的实测分析，源曲或参考视频的拍点只作源证据，不直接当目标节奏（时间轴权责见 `core/quality/mv-directing.md` §1C）。导演选择不响应的事件就不写，不逐拍堆动作。
  - 机制示例（非运行时模板，数值与写法一律不照抄）：某 4 秒段的母带实测事件为 00:00.000 强拍、00:01.700 弱起、00:03.400 鼓花、00:04.000 突停；导演选择弱起处身体蓄势与镜头小幅前推、鼓花处切镜或旋转加速、突停处硬切或静止，正文就按这些秒点写出具体身体受力与镜头落幅，而不是写成 “on the beat” 或“跟着重拍”。
- **写可见内容，不把避错留给负面词**：景别和构图按当下必须读到的身体部位正向设计——脚步/跳跃写全身与地面接触线，腰胯动作写清画面下沿切到哪里；多人调度写清每人的通道、前后景和屏幕左右归属；切镜时写清导演选择的新可见信息、匹配/重复关系或有意保持的观看关系；有意静止、留白、长镜头或反高潮也写清其成立的观看状态。画幅声明以已锁定的输出画幅为准，不沿用旧版或模板默认画幅。
- 音频只依据本段实际 audio_file。预切完整音乐用 fully_copy，不再切割、循环或写原曲偏移；无音频槽不虚构 Audio 标签。台词按计划的 speaker / vocal_mode 与逐字 <d> 语法，区分画内对白、旁白、设备声音、环境声与观众配乐。
- 正文默认英文，台词原文与语言标签按实际要求，详细例外见声音和短剧原文。禁止把规划术语、内部选帧类型或质量评价当成官方 H3 字段。
- 按[画面写作指引](../../references/writing-anti-ai-slop.md) §2、§4 写能观察到的变化。检查英文修饰语是否说明速度、材质、光线或情绪。保留必要的同时动作、模型锚点与独立 Job 所需的重复。槽位、时间码、脸部规则、声线和逐字 `<d>` 不参与润色。

## 三种提示词职责与导演母稿对齐

提示词是**创作转译**：把导演母稿已经做出的决定转成模型能执行的身体、空间、镜头与声音描述。避免两个极端——母稿设计细致而正文严重缩水（关键动作与变化无故消失），或在写词阶段擅自重创作（改掉已确认的编舞、剧情、切点或机位）。发现母稿本身时间不够或动作冲突时退回母稿修正，不在提示词里暗改。

**格式自验统一走官方只读 CLI，不自写校验脚本**：无工程草稿用 `python scripts/h3av.py contract validate --draft --file <草稿.md> --mode <Ref2VA|T2VA|I2VA|FL2VA|L2VA> [--duration <秒>]`（直接审纯 H3 正文，不要求 `## H3 BODY` 外壳或 `jobNN` 文件名，零写盘；返回字段族/六段结构与 `[Shot]` 行首时间码审计结果——首镜 `[Shot 1]` 所在行不得出现任何 `MM:SS.mmm` 时间码，行内起止时刻可放下一行正文，后续切镜行首写 `[Shot N] At MM:SS.mmm`）。工程内正式 `prompts/jobNN.md` 用 `contract validate --project <工程> --file <文件>`（无 `--draft`）核对正式外壳、命名与工程契约。

| 提示词类型 | 核心职责 | 与参考输入的关系（不混写） |
|---|---|---|
| 原创视频提示词 | 将完整导演设计转化为模型可执行描述：Shot 时间轴、动作过程、机位起止与触发、表演因果、光色过程与声画同步 | 普通 `<Picture N>` 只按权责提供软参考（身份/服装/场景等）；**不写成硬首帧，除非设计明确声明该图为首帧**（原生首帧走 `frame_conditions`） |
| 翻拍提示词 | 根据源视频拆镜证据落实「保留什么、修改什么」：每镜写清目标动作/表演/机位/剪辑的保留项与修改项 | 仅在实际绑定源视频切片的镜头写 `<Video N>` 并声明继承维度；提示词重建镜头不写 Video 标签；不写「100% 复现」 |
| 动作迁移提示词 | 明确身份、环境和动作参考权责：动作、镜头与剪辑来自源视频，只替换被授权的身份/环境/风格 | **完整保留已验证的 `video-reverse` §6B 固定模板与严格迁移「100% 复现、禁止增删」权威措辞**，不为统一格式强套翻拍的逐镜重写 |

**8 项设计—提示词对齐核对（艺术对齐由 AI 判断，Python 合同只查字段族、时间码语法、逐字 `<d>` 等可确定结构事实，不新增关键词计数门禁）**：

| 导演设计 | 核对实际提示词是否 | 转译提示 |
|---|---|---|
| 镜头运动 | 写清了实际运动的目的、触发时机、相对方向与起止画面，而非只写一个推拉摇移词 | 对照机位 `start`/`end`/trajectory；固定机位写明稳定观察位置与画内运动 |
| 动作时间轴 | 保留了关键动作与先后顺序，没有把三段动作压成一句模糊概述，也没有提前演出下一镜动作 | 用 `At MM:SS.mmm` 对齐原 Shot 时钟；持续/静止段写出保持的身体状态 |
| 音乐重音 | 把设计的重音落实到了具体身体落点/制动、切镜或灯光反应，而不是只写「卡点、有节奏」 | 写重音时刻身体怎么受力/定住，再写镜头或光影的同步变化 |
| 人物互动 | 写清了谁对谁做什么、身体/道具接触点、对方的具体反应（不只写发起方） | 听者反应不抢说话者口型；接触双方的位置与朝向对得上 |
| 道具状态 | 保留了持有手、位置与状态的连续性（哪只手拿着、何时换手/放下） | 切镜只改观察角度；换手必须有写出的动作过程 |
| 灯光变化 | 写清了从什么光变成什么光、由什么触发、经历怎样的过渡过程、照亮了谁/什么材质 | 避免只写「灯光闪烁」；写明触发源（开关/闪电/门开/爆炸）、扩散方向与落点变化，且不违背场景光色基准 |
| 台词 | 逐字完整保留在 `<d>` 中并安排在说得完、留得下听者反应的时间里，不在别处复述 | 切镜不截断台词；跨 Job 续句不重说前半句 |
| 段间转场 | 若为标准影视转场，写清转场名称及本段自足的第一帧/景别/视线/遮挡/声音桥；若为真实一镜到底无缝，开场才写真实机制绑定的连续状态 | 独立段不写“继承衣摆/发丝/裙摆/重心”；软参考只作外观辅助，不当作精确物理承接；`text_only` 不冒充视觉锚点 |

**抽象意图转译为可观察过程（选例，不是每句必套模板）**：

| 导演设计意图 | 提示词该写的可执行内容（不写抽象标签本身） |
|---|---|
| 紧张 | 呼吸变浅急、视线在目标与出口间来回、手指扣紧又松开、迈步前重心迟疑半拍 |
| 突然发力 | 先沉髋收肩蓄力、重心压到支撑腿，再蹬地拧腰把力量送出去，最后靠脚步后撤与身体摆动回收惯性 |
| 角色压迫感 | 低机位贴近前景、对方被迫占在画面下沿或被前景门框挤到边角、遮挡物压缩其退路 |
| 镜头突然推近 | 触发时刻（某句话落地/某个发现瞬间）+ 推进速度由缓到急 + 目标部位 + 落幅停在哪一构图 |
| 音乐重击 | 动作砸向落点与身体急停 + 镜头一次短促震动或干脆切到新角度 + 侧光/轮廓光同步一亮 |
| 情绪崩溃 | 先长时间的压抑克制（强撑的站姿、反复吞咽的喉头动作）→ 一个动作失控（手中物滑落、肩膀垮下）→ 声音与身体反应接续 |
| 多人互动 | 甲伸手扣住乙的手腕 → 乙重心被带偏、另一手撑住桌面才稳住 → 甲停半秒才松手（动作因果链） |
| 标准影视转场开场 | 按所选转场语法自足建立第一帧：局部特写、视线落点、匹配动作相位、前景遮挡让开、硬切新景别等；不写无法保证的衣摆/发丝承接 |

**防止信息过载（按信息价值分配字数）**：
- 参考图已经明确的静态外观（五官、固定服装剪裁、场景陈设）不重复铺开描写，只写本镜相对参考发生的**变化**（状态、位置、光、动作）。
- 动作关键过程写具体（起势→发力→接触/落点→回收），复杂多人交互优先写清谁对谁与空间层次，镜头运动优先写观众实际看到的透视/构图变化。
- 重要时间点必须明确；无法同时执行的动作（例如 1 秒内同时完成倒地翻滚和站起敬礼）先回设计调时间，不靠塞更多修饰词。
- 不把全部导演分析、情绪形容词或整套世界观设定原样倒进 H3 正文；每个分句都应带来新的可见或可闻信息。

**时间、动作与对白协调（写词前算清，不在词里硬塞）**：
1. 估算每个动作的自然物理时长（预备+执行+回收）与台词朗读时长，检查人物是否留得出呼吸、听者反应和道具交接时间。
2. 检查摄影变化是否与动作争抢同一时空——贴身跟拍快速旋转容易丢主体，环绕与大幅度倒地要核对遮挡和轴线；切镜不能截断关键动作落点或一句台词（除非导演有意做匹配剪辑或声音延续）。
3. 连续生成窗口或跨 Job 切分不能破坏原有时间关系：`tela_window_plan.compile_window_prompts` 只按原 Shot 时钟切出与窗口相交的时间码段落并共享 preamble/suffix，不改写动作、不重编时间码；跨 Job 正文各自从完整 Shot 设计按区间切出，局部时间是 Job 时钟但动作相位、音乐拍点与道具状态仍对应原整片时间轴。发现一窗或一 Job 塞不下，优先在导演母稿里调整切点或延长时长，再重新编译提示词。

## 详细原文索引（按实际任务读取）

| 原章节 | 原文路径（相对本 Skill） | 何时读取 |
|---|---|---|
| 前置、六层设计、0、0.5 | [references/foundations.md](references/foundations.md) | 每条视频路线的写作准备 |
| 1–4：字段族、关键帧、标签、保留关系 | [references/modes-and-references.md](references/modes-and-references.md) | 每个模式实际写作和参考绑定 |
| 5：镜头与时间、表演、局部动作 | [references/timeline.md](references/timeline.md) | 每个 Job 的时序与构图 |
| 6：舞蹈动作、机位、段间规则 | [references/dance.md](references/dance.md) | 舞蹈；动作迁移涉及舞蹈时 |
| 阻尼式抵达、姿态停驻与惯性余动（Hero/峰值/收束不突兀） | [DAMPED-KINETIC-CHOREOGRAPHY.md](../../references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md) | 导演选择阻尼式到达、living stillness、分层收势或重音变速时按需读；不固化成每镜/每秒停顿，明确要匀速/静止/机械节奏时不读 |
| 舞蹈主体近距、选择性人体构图与摄影机编舞 | [CHOREOCINEMATOGRAPHY.md](../../references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md) | 舞蹈 MV 镜头很远很平、每镜全身+重复推拉环绕+拍点硬切、像动作记录而非舞蹈影像，或需要物理靠近、局部构图、摄影机围绕舞者运动、动态构图与舞蹈音乐性时按需读；不设景别/运镜配额 |
| 7–8：声画、对白、语言 | [references/sound-and-language.md](references/sound-and-language.md) | 按实际声音、唱词、对白条件 |
| 9–10：短剧 Job、审核、说话人 | [references/drama.md](references/drama.md) | 短剧；动作迁移涉及短剧/台词时 |
| 高密度电影级镜头写法 | [references/blockbuster-density.md](references/blockbuster-density.md) | 特摄/机甲/灾难/史诗动作场，或需要把尺度、受力、接触、光学、环境、声音写到巨神高达语料级别时；参照 `references/source-library/jushen-gaoda-case-index.md` |
| 特效后期剪辑/图形风格术语 | [POST-PRODUCTION-VFX.md](../../references/film-directing-knowledge/POST-PRODUCTION-VFX.md) | 明确需要，或意图/参考视频语义上呈现高密度快剪/闪切/蒙太奇、负片/半色调/故障/VHS/印刷/图形色场/千禧Y2K等后期图形语言，或需说明参考视频后期继承与成片后期边界时；普通写实镜头不读。词面 0 命中先 browse；常见别名见文件 §10 |
| 去 AI 味写作（中文文案 + 英文提示词） | [writing-anti-ai-slop.md](../../references/writing-anti-ai-slop.md) | 写提示词正文、台词/旁白、歌词、交付说明或评审意见前读 §2 生成写法；复改与纯检测式审阅读 §1、§3–§4、§6–§7 |

当前阅读计划把适用原文列为 on_demand，按需读取正文；导演必须读取实际使用的条款，不能以核心卡或来源登记代替实际应用。

短剧由当前 AI 直接读取完整 Job 上下文及通用/短剧规则，亲自编译与语义审查；[短剧创作契约](../../references/drama-creative-contract.md) 的 `tools/drama_session.py` 只供明确授权的外部实验，不是正常工作流。已有宿主独立审查可增强，不寻找其他 AI/CLI；实际成片缺失记 NOT_RUN，不以草稿审核替代成片。

## DICI capability interface

| Item | Value |
|---|---|
| capabilities | `review.h3_prompt` |
| input_contract | `director_plan`, `reference_resolution`, `model_plan` |
| output_contract | `job_prompts`, `prompt_audit` |
| does_not_own | shot design, asset generation, engine switching, model routing |

Write prompts only after `capability-resolution.json` has no hard blocker. A `<Picture N>` slot means a soft reference; a native first frame appears in `frame_conditions`, not as another Picture. Do not turn a resolved soft reference into a claim that the first frame is locked.

## 情绪可读性

**用表演而不是重画脸来制造表情**：根据景别、光线、人物意图与表演强度选择传达方式——姿态变化、头部朝向、视线方向、呼吸与停顿、手部动作、重心与节奏；远景优先用大姿态与动作承接；近景可以写眼神、眨眼、皱眉、微笑、下颌紧绷、嘴唇运动与口型、情绪引发的面部变化，但不重述眉眼鼻唇等静态五官形状、脸型或肤色来重画身份。只有已授权的正式外观状态变化（妆造、受伤、湿/脏等）才按 `reference-authority.md` 的状态资产写变更项，不临时用文字改脸的身份设定。

用诱因、身体反应与掩饰行动表达情绪。例如害羞可以先移开视线、头部微低，再借整理衣袖掩饰，随后抬眼试探对方反应。按人物选用，动作可重叠或省略，避免所有人套同一套动作。成片核对表演是否可读、身份妆造是否漂移。
