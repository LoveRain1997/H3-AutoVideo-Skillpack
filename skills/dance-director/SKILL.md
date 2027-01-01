---
name: dance-director
description: Direct a whole dance MV from music, visual references and user intent. Co-design choreography, cinematography, editing and continuity before compiling H3 Jobs.
---

# 舞蹈 MV 导演

由舞蹈导演在同一整舞母稿内统一决定编舞、摄影、灯光和剪辑。音乐时位以实测为准，按需查 music-analysis。舞句、重心与连接查 dance-choreography，轨迹与覆盖查 h3-camera-director。

**整片导演判断**　按[职责与母稿](references/directing-and-continuity.md)分配创作决定，再查编舞和摄影方法。

有对白、画外回应或独白时，先按 L2.performance_sound 设计谁听见、谁停口、下一拍重心为何改变；跟唱沿用唱句时钟。需要判断说话人朝向、听者反应、口型/画外音边界、逐句声线锁定或情绪强度时，按需读短剧声音与表演知识（`skills/drama-director/references/audio-direction.md`、`skills/drama-director/references/short-drama-directing.md` 的对白与反应章节），借方法不套剧情结构/短剧状态机，也不把舞蹈改成短剧路线。按[声音与口型](../h3-multimodal-prompt/references/sound-and-language.md#7-sound-field-separation)分配原声、条件轨和后期层；跨段声音/口型不靠同一条默认音轨硬拼。

**入口检查**　先分创作环境：无工程创作（纯自然语言创作、提示词试排）直接从本 Skill、知识索引与专业原文开始，不要求先调用工程命令或存在 `task.creative_brief`；已有工程才先读 `task.creative_brief`（含 `cross_domain_navigation`，候选导航不是清单）与 `task.commands.capabilities`。有音频先实测分析，没有音频且作品需要原创配乐/配乐设计才加载 `music-director`；缺人物身份或舞台场景锚点才走 `asset-art-director`；只有真正复杂的调度/动作过程才声明多格分镜或动作分解宫格。普通单人舞蹈不因候选列表加载多个专业 Skill，不自动触发生图、音乐或视频生成；需要时把决定写回现有母稿或 `decisions.jsonl`。已有完整设计只补真实专业缺口；进入生成读所选 Provider 的技术知识（见[知识索引](../../references/KNOWLEDGE_INDEX.md)「Provider 技术知识直达」）。

**按创作问题与机会发现专业知识**　体验词先转成专业问题再找入口；没有明显问题、用户只说“随机创作一支优秀的 MV”时，同样从创作机会进入——摄影机能否成为舞蹈表达的一部分、能否建立有辨识度的动作母题、能否用光影/剪辑/表演创造叙事价值；机会发现与问题修复共用这一按需入口，不是第六种路径，也不是必读顺序。问题侧：动作发飘/没力度看重心、支撑与动力连续（[movement-and-continuity](../dance-choreography/references/movement-and-continuity.md)）；慢歌变匀速摆拍或需要发展看 [SLOW-SONG-ACCENTS](../../references/film-directing-knowledge/SLOW-SONG-ACCENTS.md)、[composition-workflow](../dance-choreography/references/composition-workflow.md)；Hero/峰值/段尾突兀、停驻像冻结、动作或运镜匀速到点硬停看[阻尼式节奏编舞](../../references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md)；画面平/缺冲击力看摄影机动机、构图与剪辑（[h3-camera-director](../h3-camera-director/SKILL.md)、[COMPOSITION](../../references/film-directing-knowledge/COMPOSITION.md)、[CAMERA-EDIT-SOUND](../../references/film-directing-knowledge/CAMERA-EDIT-SOUND.md)）；人物关系与舞台空间查 [dance-choreography](../dance-choreography/SKILL.md)；参考身份与状态查 [reference-mapper](../reference-mapper/SKILL.md)。更多体验词转译与 Provider 技术原文见[知识索引](../../references/KNOWLEDGE_INDEX.md)。

已有工程先按 `task advance` 的 `creative_exploration` 试演关键乐句；无工程直接按当前创作稿与已有的音乐/素材事实试演，不要求先建任务。拿掉运镜看身体，再恢复镜头看重音能否读到。若行进只剩赶路、定点只剩摆手，回编舞母稿推演支撑、动力与回收，再决定保留、变奏或换视点。

**编舞与剪辑同排**　先按乐句决定观众跟谁、哪一拍换视点，再把 Shot 放进 Job。想要多变的 MV 时，试演同一段的连续观看与动作匹配剪辑。让人物接力有可辨的发起、传递和接收，例如甲的肩停而腕继续，镜头接过腕速，乙在同向画幅位置制动。双人同框也可用前后景和焦点换主角。比较副歌再现时谁领舞、何时合拍、视角和速度如何变化。仅为保护完整动作、蓄压或观看关系才主动留长镜，不按窗口数分配镜头，也不设切镜配额。

**节奏权威**　融合翻拍或多源素材项目中，最终定稿的音频母带是唯一编舞节奏权威（母带时间轴）；源视频与源曲的拍点、剪辑点、动作相位只作源证据，借用前先按母带重映射（策略与三种时间轴见 `skills/music-director/SKILL.md`「多源翻拍：先定音乐策略与时间轴」）。生成后的 DTW/事件局部校正是对运行时偏差的补救，不替代导演在母带上的舞句与卡点设计（见 `core/quality/mv-directing.md` §1C、§5）。

**编舞前**　先决定原曲、演唱、素材权责及正式视觉资产范围。按音乐证据区分身体动作落点、摄影变化和剪辑切点。可保留重复、停顿或长镜头。先按乐句设计镜头时长，再分配生成窗口；独立生成段之间只采用两类段界：真正一镜到底无缝（真实引擎机制绑定）或标准影视转场（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡揭示、甩镜、拍点硬切、声音桥等），不要求跨段精确继承重心、支撑脚、衣摆、发丝或运镜方向。

写每个 Job 前用 `task.commands.dance_job` 取当前切片，按[落笔自检](../../core/quality/prompt-self-audit.md)落实母稿。

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

整片 MV 的导演工作顺序（音乐事实与解释 → 整片意图 → 能力 → storyboard）、音乐驱动不止鼓点、摄影/剪辑的独立表达、合法性优先与能力未知处理见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md)。跨路线的整片十维思考、`作品内容设计 → Scene → Shot → Generation Unit → Job → 模型参数` 顺序（约 5 秒经验不强制拆镜）、五种连续机制职责区分与 Job 局部上下文 8 项契约，统一遵循 [整片优先与完整上下文](../../core/quality/whole-work-first.md#整片十维全局关系与设计顺序先于任何-job-拆分)。本 Skill 负责舞蹈导演的专业实现，不复制该规则正文。

**关键能力决策门禁**　先按 [导演主权 §0.3](../../core/quality/director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate) 做整片能力路线（镜头组织、连续性与转场、开场默认、首尾帧/正式视觉资产原则、参考权责、专项能力、音乐声音路线、提示词控制），再在乐句/段落细化、只在镜头级处理具体控制；不新增字段、不逐 Job 重复评分。舞蹈作品尤其注意：音乐段落与动作发展决定局部镜头组织，节拍切镜不是自动答案；普通动作让 H3 根据参考与提示词自主构建开场，不滥用关键帧/首尾帧/线稿；复杂剑舞/武术动作才认真比较首尾帧、动作预演与高密度时间轴；多源翻拍先定参考权责与音乐路线；舞蹈中出现对白、口型、内心独白时主动跨领域召回短剧声音与表演知识。Provider 不支持的组合返回能力冲突，不伪造支持，也不让 Python 把长镜头机械拆成多个艺术镜头。


**首帧准备必做**：先定义实际第一帧的身体/表演状态、摄影高度与距离、透视、空间关系、视线及连续状态，再进入后续动作。舞蹈 storyboard.segments[].entry_preparation、短剧 scenes[].jobs[].entry_preparation 为生成起点唯一决策；内部 Shot 仍设计自己的开场状态；图片只按导演确定视觉控制目的生成：只有 `task/storyboard.json` 根级 `lineart_keyframes` 显式选中的多格复杂调度序列才生成正式专业导演分镜，普通 Shot 不生成图片也不产生缺稿。真实关键帧/首尾帧/Opening Hero/动作分解宫格由通用资产请求车道（`task/common/asset-registry.json` 的 `requests[]`，`kind=keyframe|action_storyboard`）按 `temporal_role`/`keyframe_order`/`keyframe_control` 声明，经 `assets needs → produce → fulfill` 生成登记并直接绑定到 H3 原生输入槽；没有预览画布、审批或回执阶段。真实特殊开场画面需要时优先复用合适参考，确需设计真实画面用 Opening Hero Keyframe/真实关键帧，不自动触发线稿；首帧准备 `derived_keyframe` 与多格分镜是不同机制。全片第一段常需特别建立摄影空间；后续每个 Segment 都是独立生成窗口，先选段界方案：① 真正一镜到底无缝——只认真实绑定的同 Job `windowed_long_video`、Tela `extend_from` 或 ComfyUI `AddGuide`；② 标准影视转场（默认）——硬切景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、前景遮挡揭示、甩镜、插入/反应镜头、拍点硬切或声音桥。标准转场按本段设计重建第一帧、景别、视线与动作切点，可重构/派生首帧；不要求精确继承上一段支撑脚、重心、衣摆、发丝或运镜，不把软参考或 handoff 文字冒充物理继承。段界方案写入 creative_decisions.boundaries、storyboard 与 transition；只有真实无缝机制才绑定前段媒体并写连续承接；软参考仅作外观辅助，不保证精确复现。不要为凑字段编造 `continuity_reference`。总则见仓库根 `references/generation-continuity-policy.md` §0。用已有状态、用户描述或实际证据评估原图；未知合法，不强制 AI 识图。四种策略及复杂图生图执行条件见仓库根 `references/entry-preparation.md`。


## 阶段执行卡

1. 先按[音乐执行卡](../music-analysis/SKILL.md#阶段执行卡)合看创意与音乐来源，核对素材授权与事实，区分正向编舞、整曲 MV、逆向重建、无音乐和仅图片分析；不要把仅分析变成生成。无音频不编造 BPM 或 Audio 标签。**先声明导演模式**：按 [MV 导演 §1A](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化) 选择 original、reference_assisted 或 fusion。**有源视频/参考图时先核对实际画幅与内容**：成片目标画幅先按源素材和发布用途确定并锁定，再开始分镜和写词；引擎可选值不匹配时取最近合法值，构图按目标画幅重新设计，不把原画幅简单裁切后沿用旧景别。
2. 用 reference-mapper 建立人物、服装、世界、身体姿态及机位的权责；有音频才执行 music-analysis，以真实拍点和切段清单为证据。映射前主窗口仅在用户明确授权后实看素材内容（人物数量、身份、场景、水印/界面/其他角色）并写清观察；多人作品为每个角色准备独立干净身份卡，源帧只作证据不冒充身份权威。**有参考视频时先抽取证据再设计**：按 §1A 完成逐源审看与取舍，先明确表演如何发展为舞蹈，再落分镜。**多源融合先拆素材粒度再定镜头**：按 [mv-directing §1A](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化) 区分整段、镜头、事件与机制继承，镜头按目标母带乐句和定稿实测时间重排，跨来源组合、连续性策略与按需原创桥接见 `references/directing-and-continuity.md`「2.3A 跨来源镜头组合与原创桥接（多源融合）」，不按输入文件顺序或数量分配镜头。**从设计上降低生成难度**：脚步、跳跃、落地与全身位移优先安排带地面线的全身镜，腰胯以上表演才用中近景；多人队形先给每人移动通道与前后景层，交叉走位优先先后或绕后；镜头切换在景别、角度、主体或空间信息上有可见变化。
   在现有参考权责中区分用户认可的效果、否定的内容和未验证的推断。只认可逆光的测试片只借曝光关系，不能继承其舞步、造型或画风。沿乐句试演重心转移、空间路径、末端延迟与回弹。去掉道具想象和摄影后，动作本身还能读出什么？有原唱时在分镜前先落实[唱句与镜头时间](references/deliverables.md#原唱与镜头时间)。按用户意图确定纯舞、重点句或全唱。分镜和写词使用同一份 `audit-basis` 的 `dance_review.singing`，先核对起唱镜和跨镜，再落笔。
3. 先按 [DIRECTING.md §5A](../../references/film-directing-knowledge/DIRECTING.md) 从人物魅力、乐句/动作动力、观看关系发现艺术机会；浏览完整案例，不仅搜索已想到的动作。关键舞句比较内部调度、切镜重组或混合方案，指出选择保留的发力、被切掉的信息和音乐收益，试演完整代表舞句并回到全片；不能从动作列表或机位模板开始填空。形成整片视觉命题、音乐戏剧结构、空间调度、观看目的、剪辑关系；动作能量弧线如导演选择则写入，否则可只定身体语言与观看命题；全部写入 `task/director-manuscript.md`（唯一艺术权威）。双人/多人舞在同一套空间调度里先定每人的位置、主从/同步/反应关系、换位与各自收尾，不写全体同一句动作；为每人设计可读移动通道与前后景层，初始屏幕左右归属随动作保持，确需换边时设计可见穿越路径。结合 dance-choreography 与 h3-camera-director 同时设计动作和镜头，来回推演，不先编完舞再机械添加运镜。动笔前可先用一句话定下全片身体故事或观看命题；若导演选择叙事/母题发展，按 [mv-directing §2A](../../core/quality/mv-directing.md) 回看可见状态与母题关系。纯舞、母题重复、慢板、静止、长镜头、反高潮与回环结构均可成立，不要求每段有可读峰值、动作链或状态变化。**节奏由导演决定**：每个段落可以有自己的密度、拍点动作链、方向变化与镜头回应，也可以有意保持静止、重复、慢动作或简单动作；中段不因缺少“推进”而被自动判缺陷。参考辅助模式先取参考证据，再按导演意图决定是否重编身体事件与节奏；可以保留参考的构图、母题、视觉语法与节奏，也可以在 `director_intent.reference_inputs` 授权的维度内重排，不把“参考节奏偏弱”当作必须加速的理由。**参考辅助模式成片复核**：逐镜确认参考镜头数、构图和视觉母题是否符合导演采信范围；保留的固定远景、长镜头或静态画面只要服务声明意图即可成立，不强制增加重心弹跳、位移或镜头运动。整片生成后按导演声明的策略与全片/分段实际效果复核；只按导演决定与观看结果重写需要的段落，不按统一活动密度阈值判定。
4. **先保护完整舞句，再切镜。** 按[跨段连排](../dance-choreography/references/composition-workflow.md#跨段连排)先试演相邻乐句，再定分段。 按乐句试演代表身体动机（如导演选择，可按发力→发展→峰值/强调→回收或中断；静止、持续动作或有意不完整舞句也可直接呈现），再比较持续观看、局部切入或有意打断的效果；不要让每镜站定、走位、回脸、复位挤掉编舞。用同一非空 `dance_phrase_id` 标记完整舞句，**优先用一个连续 Job 承载整句**，再根据摄影需要安排 Job 内镜头。确需跨 Job 或跨 Segment 拆分同一舞句时，先明确段界方案：① 真正一镜到底无缝——必须绑定同 Job `windowed_long_video`、Tela `extend_from` 或 ComfyUI `AddGuide` 真实机制；② 标准影视转场——按拍点硬切、动作匹配剪辑、局部特写开场、视线引导、前景遮挡、甩镜或声音桥写清两侧第一帧与切点，由 `entry_preparation` 核对本段起点。独立生成段按本段设计重建第一帧，不要求精确继承上一段支撑脚、动作相位、衣摆或发丝；软参考不能保证首帧对齐。跨 Segment 的舞句仍受音乐段音频窗口限制，优先让舞句/段界落在自然拍点；切换局部特写或展开时按标准转场设计，不假装跨段物理继承。支撑脚或方向冲突先改切点或按影视转场换景别，不把错误沿链传播。若看点是全身瞬变，保留同构图，逐帧复核。用导演母稿与原生提示词把镜头对应到真实身体事件（storyboard v2 仅保留最小执行字段，`motion_refs` 仅在挂接动作库映射时可选填写，不写 `motion_detail`/`visible_action_focus`）；摄影与身体相对运动先推演，跟速只在有观看目的时使用。从库里借动作前，先定观众要看懂的身体变化。用[舞句发展](../dance-choreography/references/composition-workflow.md#从动作发展出舞句)比较与音乐同拍或错拍、双人齐动或接力的效果，给摄影留出看见变化的时间。舞蹈化叙事用身体重心和动力传递情绪，不把移动到道具旁当主舞句。保持身份/服装/世界与安全约束，但不默认直立、小幅或慢速。明确需要特效才按[知识协议](../../references/agent-knowledge-use-protocol.md)按效果问题取用独立专项，按音乐/身体触发和可见效果比较方案，不读取武打或特殊风格；无特效不加载。明确需要，或意图/参考视频语义上呈现高密度快剪、蒙太奇、负片/半色调、故障/VHS/印刷/图形色场、千禧Y2K/Hyperpop等后期图形语言时，按需读[后期与图形语言](../../references/film-directing-knowledge/POST-PRODUCTION-VFX.md)，按参考继承 / 生成观察 / 成片后期分层设计，不默认加载。短切片的收益（单一任务可读性、密度兑现、卡点/接触精度、失败隔离、并行/续跑、后期编辑自由与长段漂移隔离）与代价见该文件 §7.1–7.3；在真实硬切/拍点/插入/图形状态变化处按需拆短，连续舞句不因想写短而拆新镜头。关键帧先服务舞句而非取代舞句：先定完整舞句的起势、发展、峰值与回收，再判断是否存在值得精确约束的起始/结束/中间视觉状态（如惊艳收束、重音定格、摄影落点或循环接点）；只在需要真实视觉约束且能力可达时落实为首帧/尾帧/普通参考，不按固定秒数抽帧，也不为每个动作出图，完整方法见 [关键帧驱动导演](../../references/film-directing-knowledge/KEYFRAME-DIRECTING.md)。
5. 以 `task/director-manuscript.md` 为编舞与全片艺术唯一源，`task/storyboard.json` 记录真实 Shot 最小时间轴；母稿用自然语言写清动作来源（按需）、身体机制、舞句发展与剪辑关系，秒级表演与摄影细节在原生 H3 提示词展开。`task/dance-composition.json` 仅在显式使用动作库 ID 映射或旧工程兼容时按需保留，不是必填权威。仅措辞或表现力度变化直接改提示词并核对相邻接点，意图、时序或绑定变化才同步母稿与 storyboard 时间轴。不另出导演卡或重复艺术时间轴。
6. **按需正式视觉资产（普通镜头不生图，分镜只用于复杂调度）**：按 `IMAGE_GEN.md` 执行。普通镜头与纯文字可表达的镜头直接写导演设计与 H3 提示词，不生成分镜、真实关键帧或动作分解宫格。先分清机制：普通动作/运镜/构图直接写提示词；需要真实特殊开场画面时优先复用已有参考，确需设计真实画面才走 Opening Hero Keyframe/真实首帧，不自动触发线稿；复杂多人或双人交错调度、队形变化、镜头切换与运镜路线、长镜头/追逐、复杂空间与时间变化的静态规划才用 Cinematic Storyboard Lineart；复杂动作过程/关节接触/受力状态变化用 `action_previsualization`。只有确实存在文字与现有参考难以表达的特殊调度难点且生成能明显改善 H3 遵循度时，导演才在 `task/storyboard.json` 根级 `lineart_keyframes` 写入多格分镜序列条目：`id`、锚点 `shot_id`（等于 `panels[0].shot_id`）、`purpose`、`why_text_insufficient`、`subject`、`scene` 与同一 Job 内至少 2 个有序 `panels[]`（每格 `shot_id`/`time_start`/`time_end`/`shot_size`/`camera_position`/`camera_movement`/`characters`/`blocking`/`action`/`continuity`）；缺必要性理由、单格或跨 Job 直接视为设计错误。多格分镜就是最终视觉规划资产，经 `assets needs → produce → fulfill` 用通用图片能力生成并登记绑定，不二次拼版、不设每镜/每段/整片数量或覆盖率，普通镜头不产生缺稿错误，同一问题已有参考或分镜可解决时不重复生成；不得同时为同一开场/调度重复生成真实开场图与白盒分镜。真实关键帧/首尾帧/动作分解宫格按通用资产请求车道（`task/common/asset-registry.json` 的 `requests[]`，`kind=keyframe|action_storyboard`）声明，经 `assets produce → fulfill` 直接绑定 H3 原生输入槽，没有预览审批或回执；不自动调用云端。无显式需求时不产生图片任务、不阻塞 build/generate；存在显式 `lineart_keyframes` / `action_previsualization.required` 却缺正式资产时由通用 `assets needs` 报告缺口。动作状态按 `action_previsualization` 三态记录（`required`/`not_required`/`unresolved`；缺失字段即不需要动作分解宫格，`not_required` 可不写 `reason`），`unresolved` 不得进入编译/生成。只有显式写入 `reference-map.json` 的分镜才进入 H3 参考槽，不自动绑定所有 Shot、不默认占 Picture 槽。禁止为证明视觉规划或补数量生图，禁止宿主云端生图、远程 API、子代理绕过与本地不可用自动回退。AI 对真实候选图做艺术判断选图；用户不查看图片不影响推进；设计修改先改导演母稿再只重做受影响分镜序列。
   多格专业分镜按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md) 执行：只对 `lineart_keyframes` 显式选中的多格序列生成，用已授权的本地引擎；每张为 Cinematic Storyboard 多格专业导演分镜（至少 2 个有序 Panel），人物用中性人体代理，表达人物站位/朝向/遮挡、景别构图、摄影机位置与运镜路径（红色实线/箭头）、人物移动路径（蓝色箭头）、目标站位（绿色）、遮挡/视线关系（虚线）及时间变化与承接，不画服装款式、裙摆/袖口、鞋履设计、发型、面部美术、角色立绘或服装概念图；标注色仅为导演说明，不代表成片色彩。资产按 `LINEART-<keyframe_id>` 登记；分镜不是首帧，不冒充 Opening Hero/首尾帧/动作分解宫格或姿态参考；只有显式写入 `reference-map.json` 的 `camera_composition` 软参考才进入 H3，提示词固定声明 `cinematic multi-panel storyboard and camera-blocking reference only`，仅取跨格人物空间关系、镜头顺序与构图变化、摄影机运动方向/意图、人物调度与跨格承接，并逐镜压权鞋服/身份等冲突，禁止线稿纸面、分格、边框、箭头、编号与标注色进入成片；实际时间轴、镜头边界、运镜与动作复用导演 `panels[]` 与 Shot 时间轴编译进 H3 正式提示词，不另写冲突设计，不宣称按 Panel 时间码精确复现。


7. 在现有任务产物中记录实际采用的知识、重要创意决策及参考权责，按上游母稿派生 segment-plan；不得手改脚本生成的切割清单和 project.json。知识按需检索：只有实际使用某份知识时才登记，不为完成阅读手续而阅读。Segment 管音乐/音频切段与整段镜头时间轴，Job 管引擎生成窗口：默认一段一 Job；需要更细的生成窗口时在 `storyboard.segments[].jobs[]` 按镜头顺序分区（自动派生 Job id、独立提示词与音频切片）。**导演设计不设固定秒数上下限**：1 秒、3 秒、30 秒、60 秒或更长均可按内容/音乐/剪辑设计，执行层普通短片段用单次生成，长镜头统一走窗口化、Extend 或跨 Job 连续拼接，不把整条长镜头单次直出；不把每段固定成一个 H3 长段，也不因秒数机械拆镜头。普通段落之间按标准影视转场设计（局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、硬切景别反差、声音桥等）；只有真正一镜到底无缝才使用真实连续机制。先试演整句可否用一个 Job 完成，若决定持续观看再比较单次、窗口与跨任务续接；原生快切按音乐和信息落点安排。首帧/尾帧、软参考及正式视觉资产分开管理。需要单独诊断时用 `python scripts/h3av.py task reconcile <项目根> [--write]` 构建并写入 `task/director-map.json`，查看 Shot→Job→提示词锚点→生成输出的对账（脚本派生，不手动维护）。复用旧段按 `task/segment-reuse.json` 检查生成时设计指纹与产物字节——完成记录必须带 `design_digest`，旧视频只有在生成时设计指纹与当前设计一致时才可复用，旧段不替代本次视觉审核。
**写词入口 · 双向创作上下文**：逐 Job 写词前取 `knowledge context --project P --job <JOB>`（CLI 直接返回导演母稿全文、当前及相邻已写提示词的完整原文、邻镜设计与真实媒体引用）。N 的大小按上下文复杂度与母题/Callback 跨度决定（`--before/--after` 可调），不机械固定为 3；后续提示词未写时读取 `context_refs` / `ordered_jobs` 指向的母稿段落与 storyboard 设计，不创建空提示词，也不猜测未来提示词正文。除连续窗口外，按动作母题回归、副歌再现、动作/视觉/音乐 Callback 等关系从 `ordered_jobs` 主动定位并读取非连续段落原文；综合前序、当前与后续必要时回改已写提示词。Python 只给完整原文与机械事实，不判断艺术关联；不新增阅读回执、摘要缓存或艺术关系 JSON，创作上下文不得直接拼进 H3 输入（当前镜头的原生提示词正文本身除外）。

8. 用 `task advance` 推进设计与提示词。初稿齐备时按音乐顺序连读，结合创作意图比较相似乐句的身体和画面变化。局部改词只复核改动及受影响的接点，跨段结构变化再扩展范围。直接修正薄弱处，不另写自审报告。自查不计作独立评审。生成成片后，用 `python scripts/h3av.py film-review <成片> --project <项目根> --route dance` 做技术抽帧与导演设计对账（只有显式 `transition_kind: hard_cut` 进入硬切对账，叠化/遮挡/连续运镜/长镜头阶段单独列出，未声明类型计入 unclassified；计划切点/时长/Job 输出对账只作证据，不签发通过），再按最终验收规则实际查看视频与接缝、试听声音完成导演创作自检（独立艺术评审仅在用户要求时执行）。按交付范围结束或进入构建/生成流程。

## 关键交付

- 全片艺术权威：`task/director-manuscript.md`（AI 直接写自然语言）；最小执行时间轴：`task/storyboard.json`（`storyboard/v2`）。`reference-map.json` 在有参考/资产绑定时使用；`creative_context.json`、`art-direction.json`、`dance-composition.json` 仅在明确兼容或特殊工具消费时需要，不默认必填。
- 有音频时保留实测 music-analysis 和脚本生成 cuts_manifest。
- 原生提示词默认写 `prompts/segNN.md`（同一 Segment 拆多个生成 Job 时默认 `prompts/segNN-jMM.md`），也可在 Segment/Job 显式声明 `prompt_file`/`prompt_path` 指定 `prompts/` 下的自定义文件名（自定义路径须在合同与 storyboard 中一致声明）；`segment-plan.json`、`project.json` 等执行产物由脚本派生，不手写。禁止创建 `task/master-prompt.md`（旧统一提示词入口已退役）。
- 同一世界权威跨段不漂移；身份、服装和光线不得在编译时被重设计。用户授权的变化明确记录。按身体支撑、朝向、动作状态与摄影位置设计衔接，不把上一段结尾与下一段开始当两次无关创作。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/whole-work.md](references/whole-work.md) | 全片先行、路线与创意权威（§0–1） |
| [references/directing-and-continuity.md](references/directing-and-continuity.md) | 六工作域、共同设计、镜头节奏、三种转场、四种权威、开场关键帧（§2） |
| [references/deliverables.md](references/deliverables.md) | 全程一致性、交付物、用户选项和任务类型（§3–4） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## 能力交接（DICI）

`task/capability-requests.json` 是**可选的**技术能力查询/校验请求文件：只有当导演需要 CLI 帮忙核对某项 Provider 输入槽或模型路线是否可用、并希望自动编译 `model-plan` 时才写入（只写 `capability_id`、`hard/preferred/optional` 与真实输入需求，不写节点号或工作流文件名）。不写该文件不影响 `task advance` 正常推进与构建。

**编舞、镜头、模型模式和音乐表现由舞蹈导演统筹，直接体现在导演母稿、storyboard 显式执行选择与原生提示词中，不外包给能力决策 JSON。** 只有显式写入请求里的真实硬能力需求（如模型官方不支持某输入槽）被引擎硬阻断时才需导演重选实现；普通偏好回退与未知确认项由导演自主判断，涉及付费/版权授权事项才需用户确认。`task advance` 在需要时会自动读取该可选请求刷新配置，无需手工顺序执行 discover/resolve/sync。

## 共享素材 / 时长 / 审核规则

新建舞台环境按 [资产导演](../asset-art-director/SKILL.md) 生成横屏空间参考，覆盖脚步、群舞队形与摄影路径。原始参考、动作迁移源和成片画幅分别保留。

- 素材身份统一登记 `assets/manifest.json`（`h3av assets add`），参考权责用 `asset_id` 写进 `reference-map.json`；舞蹈的音频/参考图不手写平行路径表，上游变化后运行 `h3av capability sync --project P --generate-config` 自动刷新并使受影响凭证失效。
- 时长以导演节拍目标 `target_seconds` 为设计锚点；H3 实际生成时长是媒体事实，不能用预设帧数硬验收。舞蹈音乐同步在每个 Job 生成后，先用 H3 原生音频与该 Job 的原始音乐切片做带约束的 DTW/事件匹配，得到单调、连续、平滑的时间映射并对视频做局部变速（初始速度范围 0.75–1.15×，超出或低置信度保留原片交导演检查）；全部 Job 校准后再拼接视频并使用原始音乐连续母带。校准记录（状态、匹配事件、置信度、锚点、时间映射、分段速度、哈希）随 Run 保存；最终审片看校准后成片与卡点/动作自然度，跨段参考帧取实际交付尾帧；音乐舞蹈审核看节拍/重音/关键落点，不设统一 ±1s 时间容差。
- 相邻实片可用后，用 `film-review seam --route dance --project P --job 入段ID` 连看交付切点两侧各最多一秒，整片可用 `--job all`。只供原速无声对照，先按图片权限决定谁看。回到带母带的完整乐句，从上一重音看到下一重音，再连看中段和全片。标出失去动势或无意重复的具体时刻，回修对应编舞、机位或两侧提示词。没有实看片段时保留未核验状态。
- 审片先由 `film_review --timeline` 按时间轴抽 1fps 概览、拍点/切点定点与局部 4fps 密帧（单表最多 9 格）。最终回执写 `visual_verification=verified` 前，至少看过全片 1fps 概览，并对每个舞蹈 Job 的高动作密度、手/腕/脸特写、剪影转亮场及接缝补看 4fps 密帧，逐项核对参考图没有却进入画面的配饰、道具和手部畸形；只看每 3 秒概览或只看接缝不能写 verified。不具备视觉识别时明确标记视觉未执行，不自动判通过。

- 正式生成结束后，依据 task/last-run.json 的实际全片交付文件（含最终裁切、超分/字幕版本）审片，用 `review write --artifact <成片> --verdict ... --visual-verification verified|not_run --blocking-count N` 登记成片与 `acceptance`（未覆盖的播放/试听范围按 [审核政策](../../REVIEW_POLICY.md) 用 `--unverified-scope` 与 `--evidence-reviewed` 如实记录）。只有提示词的 receipt、未看片的技术抽帧或未关闭 blocking 都不能冒充完整验收；完整验收与部分核验交付的口径统一见 [审核政策](../../REVIEW_POLICY.md) 与 [最终验收](../../core/quality/final-acceptance.md)。
