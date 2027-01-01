---
name: h3-multimodal-prompt
description: Write or compile H3 prompts from the complete dance, drama or motion-transfer design; choose the real Job mode and reference slots, preserve the director's intent, and verify the prompt deliverables.
---

# H3 多模态提示词

无工程试排直接按本 Skill 与所选模式技术原文写草稿，不要求 `job.design`、`task` 或工程上下文；已有工程按逐 Job 上下文执行。专业写法在 `references/` 各原文与 [writing-anti-ai-slop.md](../../references/writing-anti-ai-slop.md)，本卡定执行契约与路由。

## 双向创作上下文（Mandatory Creative Context）

写/改/重设计前先取 `knowledge context --project P --job <JOB>`（或 `contexts/<JOB>.json` 顶层 `context_refs`）。默认读连续上/下各 3 段资料；需完整对话、连续动作、长镜头、舞句或情绪发展时用 `--before/--after` 或 `ordered_jobs` 扩大。已存在提示词按 `prompt_path` 读完整原文，不凭摘要/`neighbors` 推测；后续未写读 `design_refs` 指向的母稿/设计，不报错、不建空占位；已登记文件读不到明确报路径问题。主动读取非连续关联段（伏笔、Setup/Payoff、反转、母题、人物弧线、空间与声音呼应）；路径给了不等于已读，文件变了重读；不生成摘要、回执或评分；必要时反向修订已写提示词。创作上下文只供写词 AI，H3 只接收当前 Job 独立自足提示词及实际绑定参考，不拼入前后段或 `context_refs`；不新增 `creative-context.json`、艺术关系 JSON、审核门禁或缓存，导演母稿是艺术关系权威。

舞蹈对照 `job.design` 的身体动力、镜头与参考槽，按 `performance_audio` 区分原唱/出镜演唱，按 `shot_windows` 局部时间延续动作。短剧读 `direction_scope` 的 `world_state_intervals` 与 `visibility_intervals` 局部交集，只写当时可见的服装、伤势、持物与动作限制；离画保留世界状态，揭示前不泄露；same_shot 接续动作；前后提示词按 `context_refs` 读取，不以 `adjacent_frames` 的 shot_id 代替；设计冲突退母稿。

**能力决策先于文字整理**　写词前确认导演已做关键能力选择（[导演主权 §0.3](../../core/quality/director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate)：开场方式、首尾帧/线稿/动作预演、参考权责、专项能力及 Provider 支持）。沿用上级默认直接写，不重复决策/评分；不支持时返回冲突；静态凝视、慢镜头、留白不加动作密度。Python 编译只做时间码、槽位/窗口、原文台词、Provider 参数与窗口提取，不自动补动作、设计运镜或注入与音色参考竞争的描述。

## 阶段执行卡

先用 `shot_direction` 试读画面（舞蹈在 `job`，短剧在 `direction_scope`）。按[实际输入模式](references/modes-and-references.md)从第一机位可见状态起笔；已在运动中接住当时姿态和动力；普通参考图只负责授权维度；严格迁移保留引导视频动作。局部细节先服从参考权威：只有参考图或道具资产确有其物时，才在可见时窗交代显现、遮挡与归属；参考没有的配饰/道具不得靠动作语义带出。写动作前检查动词宾语是否存在（看表/整饰腕饰/扶帽/摸项链），无权威就删改；用户明确增配或全片约束照常保留。

1. 已完成整片设计才进入；核对母稿、`task.creative_brief` 约束与授权、Job、参考权责、实际 `h3_mode` 与时间轴。设计交付由 `task advance` 自动检查，独立诊断才用 `check`；缺设计回上游，不另造情节/动作/机位，不因候选导航引入未获授权的音乐、资产或模式。
2. 用 `reading plan --project P --stage prompts` 取材料；正文前按下方索引读适用原文，用 `reading page --project P --stage prompts --path PATH --outline` 定位并按 `--start/--end`、`--cursor` 续读。执行卡与目录不等于完整规范。
3. 主窗口逐 Job 亲自整合写作，禁止子代理 fan-out 代写，也禁止一口气批量构思全部 Job 再套模板拆分。每次只集中当前 Job：读上下文原文与 `music_facts`、实际查看参考图/关联成片、按当前问题检索专业知识，再独立成文；舞蹈来自完整编舞、storyboard、音乐及参考；短剧忠实编译 drama-plan/v2 的 Job，用 `task.commands.drama_job` 取当前 Job，按 `shot_visibility` 的 focus/line_ids 对照 `direction_scope.questions` 设计可见表演与听者反应，跨段续句不重头说；参考视频先按 `video-reverse` 判动作迁移 vs 翻拍。不以脚本 PASS 作为写作许可。
4. 输出当前模式完整 H3 正文，保留实际版本、时长、参考和段间状态；内部选帧、未登记草稿、计划 ID 与评审信息不是官方字段；普通候选图不自动升级为正式资产或首帧。每完成一个 Job 就保存独立文件，或把本次完整正文追加到 `prompts/prompts-master.md` 的 `<!-- JOB: <job_id> -->` 段；全部完成后用 `python scripts/h3av.py task split-prompts <工程>` 切分。追加前必须完成本 Job 独立创作与自检，不能先生成全部正文再分次写入。
5. 每写完一个 Job 按[落笔提示](../../core/quality/prompt-self-audit.md)立刻做落笔自检并直接修正，再恢复下一 Job 上下文；全写完后做一次创作闭环自检（[创作访谈协议](../../references/creator-interview-protocol.md) §2A.2）：读实际正文，对照用户原话、锁定项、Reframe、Creative Grilling 选择、导演决策、实绑参考与能力、相邻段落；检查是否继承并发展前序优秀设计，是否出现模板化、重复动作/构图/运镜或指令稀释；设计丰富但正文退化、意图丢失或跨段不一致时直接修设计或提示词，不重开访谈、不新增检查器/评分。完成后交 `task advance`：CLI 在 prompts 边界从母稿确定性编译机械内容（Subject/Picture 声明、声线原文、逐字 `<d>` 台词、Shot 编号与时间码），AI 专注自然语言表演、摄影与声音。格式通过不等于视觉验收，NOT_RUN 不算 PASS。
6. 模式由 `h3_mode` 决定后再读对应原文：Ref2VA 读 [modes-and-references.md](references/modes-and-references.md) `### 2.1`；其余读 `### 2.2` 与 `### 2.3`；设计读 [foundations.md](references/foundations.md)；声音读 [sound-and-language.md](references/sound-and-language.md) 与 [audio-direction.md](../drama-director/references/audio-direction.md) `## 0`、`## 0.1`。T2VA 无模板与构建路径，硬请求按 `capability list --id` 阻断。

## 核心 H3 语法与路由

由 `h3_mode` 选字段族。Ref2VA 六字段按顺序：`subject_definitions:`、`summary:`、`retention_analysis:`、`detailed_description:`、`overall_soundscape:`、`non_diegetic_music:`。T2VA/I2VA/FL2VA/L2VA 三字段按顺序：`integrated_multimodal_description:`、`overall_soundscape:`、`non_diegetic_music:`。不混用字段族；准确用 `<Picture 1>`、`<Video 1>`、`<Audio 1>`、`<Subject 1>`，只引用实际绑定槽位；Subject 一人一号，定义用冒号或 is/supplies 不用等号；普通 Picture 是软参考，原生 first/last_frame 按真实 `frame_conditions`。

- **身份与表演**：有身份参考时脸只写引用目标图（如 `the face shown in <Picture 1>`），不重述静态五官形状、脸型/骨相、肤色/肤质，不靠妆效/光效改写身份；眼神、眨眼、皱眉、微笑、抿唇、张嘴、下颌紧绷、口型与情绪面部变化属表演可写。锚定优先非五官特征（发型发色、发饰耳饰、服装结构配色、配饰、体型轮廓、道具/特效）；竞争参考或高风险镜头可写简短正向锚点，不编造不可见特征，不把源外观负面词当主要控制。指代优先角色名、`<Subject N>` 与可见锚点，身份未定/画外不用孤立 she/he。服装可见轮廓与参考/`appearance_coverage` 一致闭合；权威未定回母稿或资产，不留半句、括号、占位或规划英文。
- **分镜与动作参考**：默认无线稿输入；只有 `reference-map.json` 显式绑定的多格 Cinematic Storyboard 才按 [storyboard-lineart](../storyboard-lineart/SKILL.md) 固定声明写齐，禁止自拟简称；只取跨格空间关系、镜头顺序/构图、机位方向与意图、调度、承接，不继承画风/分格/编号/注释，不把面板当硬切点；身份/服装/鞋履/道具/场景/灯光归其它权威，冲突按固定覆盖句逐镜压权。`action_storyboard` 按实际 `<Picture N>` 写为有序动作规划软参考，只取力学、间距、轨迹、接触与反作用，不把重复人物当新角色、不复制宫格或姿势。
- **翻拍 vs 动作迁移**：翻拍要改动作/表演/分镜/摄影/剪辑时逐镜创作，写目标动作、表演、机位、切镜与修改意图，不写“100% 复现、禁止增删”；`<Video N>` 只在对应镜头/Job 绑定工程内独立视频切片（单条 ≤10 秒）时出现并声明继承维度；提示词重建/关键帧重绘镜头不写 Video 标签。动作迁移用 `video-reverse` §6B 固定模板，严格迁移保留“100% 复现、禁止增删”；继承源机位/姿势时按 [构图与倾斜保真](../video-reverse/references/motion-fidelity.md#4d-视频引导翻拍的构图与倾斜保真) 区分权责。
- **MV/舞蹈/武打/高密度**：融合 MV 按 [§1A](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化) reference_direction，按目标音乐时钟写变化前/触发/结果；多源创意转译成目标人物与场景可直接执行的画面，不写“视频 A 的动作、B 的运镜”；歌词只驱动节奏、动作与表演（口型按策略），不把歌词意象自动写成视觉变化。武打按 `combat_events`/`vfx_events` 派生到 Job 本地时间写接触、受力、结果及特效来源/层次/附着/遮挡/衰减；兵器数量与持有手每镜守恒；按单镜主任务写速度反差与命中停顿，不用 smoothly/缓缓抹平爆发，不套槽位表。高密度特摄/机甲/灾难按 [blockbuster-density.md](references/blockbuster-density.md)，尺度用环境参照物、环境与战损跨镜继承。
- **时间轴与分窗**：`[Shot 1]` 不带切点时间；后续 `[Shot N]` 用 `At MM:SS.mmm`，严格递增且在 Job 时长内；动作、站位、表演、摄影共用局部时间轴，开场与机位起点一致，结尾从 handoff。Tela `windowed_long_video` 只写一次完整单 Shot 正文，不手写 ` || ` 或帧参数，写清动作阶段/持续状态直到 handoff；构建期 `compile_window_prompts()` 生成每窗局部提示词。跨 Job 续接从完整 Shot 按实际区间派生，写清接住的身体/道具/机位与下一 Job handoff；有共享正文用 `compile_prompt_blocks()` 机械切分。写前抄“段内秒点→动作/状态/切点/摄影响应”表，不留 `on the beat` 占位；时间码是软控制，精确帧级切点/定格/冲击帧交后期。正文覆盖完整段内时钟，全片时间换算为 Job 本地秒。
- **音乐与声音**：配乐授权先于落笔，未授权曲目不进 `non_diegetic_music` 或正文；消费真实音乐事件（强拍、弱起、切分、鼓花、突停、乐句过渡、终击）的实测秒点，不写泛化同步/逐拍堆动作。音频只依据实际 `audio_file`；预切完整音乐用 fully_copy；无音频槽不虚构 Audio 标签；台词按 speaker/vocal_mode 与逐字 `<d>` 语法，区分对白、旁白、设备声、环境声与观众配乐；台词只写一次，`overall_soundscape` 只写物理/非语言声音。
- **可见写作与去 AI 味**：景别构图按必须读到的身体部位正向设计（脚步/跳跃写全身与地面接触线，腰胯动作写清画面下沿）；多人调度写清通道、前后景与屏幕左右；切镜写清新可见信息、匹配关系或有意保持的观看关系。正文默认英文，台词原文与语言标签按要求；不写规划术语/内部选帧/质量评价。按 [writing-anti-ai-slop.md](../../references/writing-anti-ai-slop.md) §2、§4 写可观察变化；槽位、时间码、脸部规则、声线和 `<d>` 不润色。

**创作转译与对齐**：把母稿决定转成模型可执行描述；避免正文缩水，也不擅自改编舞、剧情、切点或机位，冲突退回母稿。原创只在设计声明首帧时走 `frame_conditions`；翻拍按拆镜证据落实保留/修改；动作迁移保留 `video-reverse` §6B 模板与权威措辞。写前 8 项自检（艺术由 AI 判断，Python 只查字段族、时间码、逐字 `<d>` 等确定事实）：运镜目的/触发/方向/起止；动作顺序未提前下一镜；重音落到身体/切镜/灯光；互动有接触点与反应；持物有持有手/换手/放下过程；灯光有触发源与过渡；台词逐字且时间够；转场有自足第一帧或真实连续机制。抽象意图写成可见过程（紧张=呼吸浅急、视线往返、手指扣紧又松开；发力=沉髋蓄力、蹬地拧腰、后撤回收；突推=触发+速度变化+目标+落幅；重击=砸落急停+震动/切镜+侧光）。参考图静态外观不重复铺开，只写变化。

**格式自验走只读 CLI**：无工程草稿 `python scripts/h3av.py contract validate --draft --file <草稿.md> --mode <Ref2VA|T2VA|I2VA|FL2VA|L2VA> [--duration <秒>]`（审纯 H3 正文，不要求 `## H3 BODY` 或 `jobNN`，零写盘；首镜 `[Shot 1]` 行不得出现 `MM:SS.mmm`，后续切镜行首 `[Shot N] At MM:SS.mmm`）；正式 `prompts/jobNN.md` 用 `contract validate --project <工程> --file <文件>` 核对外壳、命名与工程契约。

## 详细原文索引（按需读取）

| 原文（相对本 Skill） | 何时读 |
|---|---|
| [foundations.md](references/foundations.md) | 写作准备、六层设计 |
| [modes-and-references.md](references/modes-and-references.md) | 字段族、关键帧、标签、保留关系 |
| [timeline.md](references/timeline.md) | 镜头时间、表演、局部动作 |
| [dance.md](references/dance.md) | 舞蹈动作、机位、段间 |
| [sound-and-language.md](references/sound-and-language.md) | 声音、唱词、对白条件 |
| [drama.md](references/drama.md) | 短剧 Job、审核、说话人 |
| [blockbuster-density.md](references/blockbuster-density.md) | 高密度特摄/机甲/灾难/史诗动作 |
| [writing-anti-ai-slop.md](../../references/writing-anti-ai-slop.md) | 写正文、台词、旁白、歌词前 |

按需定位：阻尼抵达/停驻 `DAMPED-KINETIC-CHOREOGRAPHY.md`；舞蹈近距/摄影机编舞 `CHOREOCINEMATOGRAPHY.md`；后期图形与参考继承边界 `POST-PRODUCTION-VFX.md`。适用原文列为 on_demand，导演必须读实际使用的条款。短剧由当前 AI 直接读完整 Job 上下文与规则、亲自编译与语义审查；实际成片缺失记 NOT_RUN。

## DICI capability interface

`review.h3_prompt` · 输入 `director_plan`、`reference_resolution`、`model_plan` · 输出 `job_prompts`、`prompt_audit` · 不拥有 shot design、asset generation、engine switching、model routing。Write prompts only after `capability-resolution.json` has no hard blocker. A `<Picture N>` slot means a soft reference; a native first frame appears in `frame_conditions`.

## 情绪可读性

**用表演而不是重画脸制造表情**：按景别、光线、意图与强度选择——姿态变化、头部朝向、视线、呼吸停顿、手部动作、重心与节奏；远景优先大姿态与动作承接；近景写眼神、眨眼、皱眉、微笑、下颌紧绷、口型、情绪面部变化，但不重述眉眼鼻唇等静态五官形状、脸型或肤色重画身份。只有已授权的正式外观状态变化（妆造、受伤、湿/脏）才按 `reference-authority.md` 状态资产写变更。用诱因、身体反应与掩饰行动表达（如害羞先移开视线、低头，借整理衣袖掩饰，再抬眼试探）；按人物选用，可重叠或省略，避免套同一套动作。成片核对表演可读与身份妆造漂移。
