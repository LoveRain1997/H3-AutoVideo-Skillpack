---
name: dance-director
description: Direct a whole dance MV from music, visual references and user intent. Co-design choreography, cinematography, editing and continuity before compiling H3 Jobs.
---

# 舞蹈 MV 导演

由舞蹈导演在同一整舞母稿内统一决定编舞、摄影、灯光和剪辑。音乐时位以实测为准，按需查 music-analysis。舞句、重心与连接查 dance-choreography，轨迹与覆盖查 h3-camera-director。按 [职责与母稿](references/directing-and-continuity.md) 分配创作决定。

有对白、画外回应或独白时，先按 L2.performance_sound 设计谁听见、谁停口、下一拍重心为何改变；跟唱沿用唱句时钟。需要判断说话人朝向、听者反应、口型/画外音边界、逐句声线锁定或情绪强度时，按需读 `skills/drama-director/references/audio-direction.md`、`short-drama-directing.md` 的对白与反应章节，借方法不套剧情结构/短剧状态机。按 [声音与口型](../h3-multimodal-prompt/references/sound-and-language.md#7-sound-field-separation) 分配原声、条件轨和后期层；跨段声音/口型不靠同一条默认音轨硬拼。

**入口检查**　无工程创作（纯自然语言创作、提示词试排）直接从本 Skill、知识索引与专业原文开始，不要求先调用工程命令或存在 `task.creative_brief`；已有工程才先读 `task.creative_brief`，遇到跨域问题再用 `task.commands.capabilities` 查看 `cross_domain_navigation`，候选导航不是清单。有音频先实测分析，没有音频且作品需要原创配乐/配乐设计才加载 `music-director`；缺人物身份或舞台场景锚点才走 `asset-art-director`；只有真正复杂的调度/动作过程才声明多格分镜或动作分解宫格。普通单人舞蹈不因候选列表加载多个专业 Skill，不自动触发生图、音乐或视频生成。已有完整设计只补真实专业缺口；进入生成读所选 Provider 技术知识（见[知识索引](../../references/KNOWLEDGE_INDEX.md)）。

**按创作问题与机会发现专业知识**　体验词先转成专业问题再找入口；没有明显问题、用户只说“随机创作一支优秀的 MV”时，同样从创作机会进入——摄影机能否成为舞蹈表达的一部分、能否建立有辨识度的动作母题、能否用光影/剪辑/表演创造叙事价值。常用入口：动作发飘/没力度看重心、支撑与动力连续（[movement-and-continuity](../dance-choreography/references/movement-and-continuity.md)）；慢歌匀速摆拍看 [SLOW-SONG-ACCENTS](../../references/film-directing-knowledge/SLOW-SONG-ACCENTS.md)、[composition-workflow](../dance-choreography/references/composition-workflow.md)；古风被做成站姿摆拍或误落古典舞看 [古风宅舞与东方审美融合编舞](../../references/film-directing-knowledge/GUOFENG-WUDAO.md)；Hero/峰值/段尾突兀看[阻尼式节奏编舞](../../references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md)；画面平/缺冲击力看 [h3-camera-director](../h3-camera-director/SKILL.md)、[COMPOSITION](../../references/film-directing-knowledge/COMPOSITION.md)、[CAMERA-EDIT-SOUND](../../references/film-directing-knowledge/CAMERA-EDIT-SOUND.md)；镜头很远很平、重复推拉环绕、像动作记录而非舞蹈影像看 [CHOREOCINEMATOGRAPHY](../../references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md)；人物关系与舞台空间查 [dance-choreography](../dance-choreography/SKILL.md)；参考身份与状态查 [reference-mapper](../reference-mapper/SKILL.md)。更多转译与 Provider 技术原文见[知识索引](../../references/KNOWLEDGE_INDEX.md)。；缺表演性与镜头互动（眼神锁镜头、节拍表情、Killing Part、Ending 收束）、编舞原型或要区分古风宅舞/偶像舞台/抒情/视觉艺术方向时，读本 Skill 的 [directing-and-continuity §2.6](references/directing-and-continuity.md)；想不出方向时读 [生成式导演思维](../../references/film-directing-knowledge/GENERATIVE-DIRECTING.md) §01/§04。

按当前导演稿与实测音乐试演关键乐句，直接读 [舞句发展与跨段连排](../dance-choreography/references/composition-workflow.md#从动作发展出舞句)。无工程可按已知素材试排，音乐未定时只设计动作关系，不虚构拍点。拿掉运镜看身体，再恢复镜头看重音能否读到。若行进只剩赶路、定点只剩摆手，回编舞母稿推演支撑、动力与回收，再决定保留、变奏或换视点。

**编舞与剪辑同排**　先按乐句决定观众跟谁、哪一拍换视点，再把 Shot 放进 Job。每一镜先问它让观众新看见什么，再定物理距离、景别、构图和摄影机运动；不默认全身居中，不用慢推拉或远景替代贴身参与，也不把运镜动词堆成镜头菜单。让人物接力有可辨的发起、传递和接收（例如甲肩停而腕继续、镜头接过腕速、乙在同向画幅位置制动）；双人同框可用前后景和焦点换主角；副歌再现时比较谁领舞、何时合拍、视角和速度变化。仅为保护完整动作、蓄压或观看关系才留长镜，不按窗口数分配镜头，也不设切镜配额。

**节奏权威**　融合翻拍或多源素材项目中，最终定稿的音频母带是唯一编舞节奏权威；源视频与源曲的拍点、剪辑点、动作相位只作源证据，借用前先按母带重映射（见 `skills/music-director/SKILL.md`「多源翻拍：先定音乐策略与时间轴」）。生成后的 DTW/事件校正只补救运行时偏差，不替代导演在母带上的舞句与卡点设计（见 `core/quality/mv-directing.md` §1C、§5）。

**编舞前**　先决定原曲、演唱、素材权责及正式视觉资产范围。按音乐证据区分身体动作落点、摄影变化和剪辑切点；可保留重复、停顿或长镜头。先按乐句设计镜头时长，再分配生成窗口；独立生成段之间只用两类段界：真正一镜到底无缝（真实引擎机制绑定）或标准影视转场，不要求跨段精确继承重心、支撑脚、衣摆、发丝或运镜方向。

写每个 Job 前用 `task.commands.dance_job` 取当前切片，按 [落笔自检](../../core/quality/prompt-self-audit.md) 落实母稿。**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

整片工作顺序（音乐事实与解释 → 舞种与整片意图 → 编舞/镜头/剪辑设计 → 能力与 LoRA 决策 → storyboard）、音乐驱动不止鼓点、摄影/剪辑的独立表达、合法性优先与能力未知处理见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md)。LoRA 决策在完整导演设计之后进行，不改变舞蹈、节奏、摄影、剪辑与提示词的创作职责（见 `LORA_DECISION.md`）。跨路线的整片十维思考、`作品内容设计 → Scene → Shot → Generation Unit → Job → 模型参数` 顺序、五种连续机制职责区分与 Job 局部上下文 8 项契约统一遵循 [整片优先与完整上下文](../../core/quality/whole-work-first.md)。按[导演主权 §0.3](../../core/quality/director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate) 比较能改变效果的做法，选择落实在母稿、提示词和真实绑定中。

首帧先定身体状态、视线与空间关系，说明摄影机从哪里看；先前素材能否支撑起幅按 [入场准备](../../references/entry-preparation.md) 判断；未知就保留未知，遵守图片访问授权。

## 阶段执行卡

1. 按[音乐执行卡](../music-analysis/SKILL.md#阶段执行卡)合看创意与音乐来源，核对素材授权与事实，区分正向编舞、整曲 MV、逆向重建、无音乐和仅图片分析；无音频不编造 BPM 或 Audio 标签。先声明导演模式：按 [MV 导演 §1A](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化) 选 original、reference_assisted 或 fusion。有源视频/参考图时先核对实际画幅与内容：成片目标画幅按源素材和发布用途锁定，再开始分镜和写词；引擎可选值不匹配时取最近合法值，构图按目标画幅重新设计。
2. 用 reference-mapper 建立人物、服装、世界、身体姿态及机位的权责；有音频才执行 music-analysis，以真实拍点和切段清单为证据。映射前仅在用户明确授权后实看素材内容并写清观察；多人作品为每个角色准备独立干净身份卡，源帧只作证据不冒充身份权威。有参考视频时先抽取证据再设计（按 §1A 逐源审看与取舍，先明确表演如何发展为舞蹈，再落分镜）。多源融合先拆素材粒度再定镜头：区分整段、镜头、事件与机制继承，按目标母带乐句和定稿实测时间重排，不按输入文件顺序或数量分配镜头；继承粒度须对齐用户对复刻或借鉴的真实意图（用户点名复刻原镜序时按 §1A 选定保源或母带重映射路线并映射进时间块，避免默认 `analysis_only` 事件借用替代复刻目标）；跨来源组合、连续性策略与原创桥接见 `references/directing-and-continuity.md`。从设计上降低生成难度：脚步、跳跃、落地与全身位移优先安排带地面线的全身镜，腰胯以上表演才用中近景；多人队形先给每人移动通道与前后景层。只认可测试片的效果、否定其未授权内容，不把局部测试扩成整片规则。
3. 用 [整片导演方法](../../core/quality/mv-directing.md) 确定观众为什么持续看这支舞；选一处关键乐句比较持续观看和换视点各保住了什么。多人舞给每个人独立动机、运动通道与回应时差，让主次变化和交叉换位在画内可见；静止、重复或反高潮成立与否取决于音乐和观看意图。有原唱时在分镜前先落实 [唱句与镜头时间](references/deliverables.md#原唱与镜头时间)，按用户意图确定纯舞、重点句或全唱，分镜和写词使用同一份 `audit-basis` 的 `dance_review.singing`。
4. **先保护完整舞句，再切镜**：按 [跨段连排](../dance-choreography/references/composition-workflow.md#跨段连排) 试演相邻乐句；运动中切镜让下一镜接住上一镜正在转移的重心、速度或视觉焦点；把舞者与机位运动分别说清，别在每个生成窗口末尾收势。独立剪辑可换景别、用遮挡或声音桥；物理同镜续接按 [连续性政策](../../references/generation-continuity-policy.md) 绑定实际媒体。生产窗口不制造切点。
5. 以 `task/director-manuscript.md` 为编舞与全片艺术唯一源，`task/storyboard.json` 记录真实 Shot 最小时间轴；母稿用自然语言写清动作来源（按需）、身体机制、舞句发展与剪辑关系，秒级表演与摄影细节在原生 H3 提示词展开。仅措辞或表现力度变化直接改提示词并核对相邻接点；意图、时序或绑定变化才同步母稿与 storyboard 时间轴。不另出导演卡或重复艺术时间轴。
6. 普通镜头靠表演、构图和提示词完成；要精确限定某个状态时按 [关键帧导演](../../references/film-directing-knowledge/KEYFRAME-DIRECTING.md) 比较首尾帧、关键帧和动作分解；确需跨格表现调度时才声明 `lineart_keyframes`，按 [专业分镜](../storyboard-lineart/SKILL.md) 控制空间与机位。按 [生图与绑定](../../IMAGE_GEN.md) 处理授权和实际槽位。
7. 先定镜头与声音切点，再按 [交付规则](references/deliverables.md) 分配 Segment 和 Job；真实时间轴交给编译器派生分段、编号与音频切片。
8. **写词入口**：逐 Job 取 `knowledge context --project P --job <JOB>`，按[整片优先 · 渐进式创作](../../core/quality/whole-work-first.md)读取母稿与相邻提示词原文（母文件 `prompts-master.md` 中已完成块优先于旧切分文件）、当前 `music_facts`、当前有效参考资产与关联成片；参考资产首次查看后，相同且未变化的图继承视觉认知，不强制每个 Job 重复读取，新增/换绑/修改/冲突或上下文中断时按需重看画面；N 用 `--before/--after` 按关联调整，未写后续读设计，非连续伏笔/Callback 从 `ordered_jobs` 查。当前 Job 独立成文并自检后再进入下一 Job；`music_facts` 只帮助理解风格、律动、乐句、演唱与能量反差，完整节奏、动作与时间精度已由导演母稿决定（可逐拍写明，也可乐句级或混合；见 [mv-directing §2B](../../core/quality/mv-directing.md)）。上下文不拼进 H3 输入，不新增回执/摘要缓存/关系 JSON。
9. 用 `task advance` 推进设计与提示词。每个 Job 写完后先按[落笔自检](../../core/quality/prompt-self-audit.md)核对并直接修正，再进入下一 Job；全片完成后按音乐顺序连读，局部改词只复核改动及受影响接点，跨段结构变化再扩展范围，不另写自审报告。成片后用 `python scripts/h3av.py film-review <成片> --project <项目根> --route dance` 做技术抽帧与导演设计对账（只有显式 `transition_kind: hard_cut` 进入硬切对账，其他转场单独列出；对账只作证据，不签发通过），再按最终验收规则实际查看视频与接缝、试听声音完成导演创作自检（独立艺术评审仅在用户要求时执行）。

## 关键交付

- 全片艺术权威：`task/director-manuscript.md`；最小执行时间轴：`task/storyboard.json`（`storyboard/v2`）。`reference-map.json` 在有参考/资产绑定、机器可读创作方向或表演事件时使用；不另建 `art-direction.json`、`dance-composition.json` 或 `creative_decisions.json`。
- 有音频时保留实测 music-analysis 和脚本生成 cuts_manifest。
- 原生提示词默认写 `prompts/segNN.md`（同一 Segment 拆多个 Job 时 `prompts/segNN-jMM.md`），也可显式声明 `prompt_file`/`prompt_path` 指定 `prompts/` 下文件名；逐 Job 渐进创作时可先追加到 `prompts/prompts-master.md`（每 Job 以独占行 `<!-- JOB: <job_id> -->` 分隔），全部完成后用 `python scripts/h3av.py task split-prompts <工程>` 切分。`segment-plan.json`、`project.json` 等执行产物由脚本派生，不手写；禁止创建 `task/master-prompt.md`（它与 `prompts/prompts-master.md` 不是同一文件）。
- 同一世界权威跨段不漂移；身份、服装和光线不得在编译时被重设计。用户授权的变化明确记录。按身体支撑、朝向、动作状态与摄影位置设计衔接。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/whole-work.md](references/whole-work.md) | 全片先行、路线与创意权威（§0–1） |
| [references/directing-and-continuity.md](references/directing-and-continuity.md) | 六工作域、共同设计、镜头节奏、三种转场、四种权威、开场关键帧（§2） |
| [references/deliverables.md](references/deliverables.md) | 全程一致性、交付物、用户选项和任务类型（§3–4） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## 能力交接（DICI）

`task/capability-requests.json` 是**可选的**技术能力查询/校验请求文件：只有当导演需要 CLI 帮忙核对某项 Provider 输入槽或模型路线是否可用、并希望自动编译 `model-plan` 时才写入（只写 `capability_id`、`hard/preferred/optional` 与真实输入需求，不写节点号或工作流文件名）。不写不影响 `task advance` 正常推进与构建。**编舞、镜头、模型模式和音乐表现由舞蹈导演统筹**，直接体现在导演母稿、storyboard 显式执行选择与原生提示词中，不外包给能力决策 JSON。只有显式写入请求里的真实硬能力需求被引擎硬阻断时才需导演重选实现；涉及付费/版权授权才需用户确认。`task advance` 在需要时自动读取该可选请求刷新配置。

## 共享素材 / 时长 / 审核规则

新建舞台环境按 [资产导演](../asset-art-director/SKILL.md) 生成横屏空间参考，覆盖脚步、群舞队形与摄影路径。原始参考、动作迁移源和成片画幅分别保留。

- 素材身份统一登记 `assets/manifest.json`，参考权责用 `asset_id` 写 `reference-map.json`；上游变化后运行 `h3av capability sync --project P --generate-config` 自动刷新并使受影响凭证失效。
- 时长以导演节拍目标 `target_seconds` 为设计锚点；H3 实际生成时长是媒体事实，不能用预设帧数硬验收。舞蹈音乐同步在每个 Job 生成后，先用 H3 原生音频与该 Job 原始音乐切片做带约束的 DTW/事件匹配并对视频做局部变速（初始速度范围 0.75–1.15×，超出或低置信度保留原片交导演检查）；全部 Job 校准后再拼接视频并使用原始音乐连续母带。校准记录随 Run 保存；最终审片看校准后成片与卡点/动作自然度，跨段参考帧取实际交付尾帧。
- 相邻实片可用后，用 `film-review seam --route dance --project P --job 入段ID` 连看交付切点两侧各最多一秒，整片可用 `--job all`。回到带母带完整乐句，从上一重音看到下一重音，再连看中段和全片，标出失去动势或无意重复的具体时刻并回修。没有实看片段时保留未核验状态。
- 审片先由 `film_review --timeline` 按时间轴抽 1fps 概览、拍点/切点定点与局部 4fps 密帧。最终回执写 `visual_verification=verified` 前，至少看过全片 1fps 概览，并对每个舞蹈 Job 的高动作密度、手/腕/脸特写、剪影转亮场及接缝补看 4fps 密帧，核对参考图没有却进入画面的配饰、道具和手部畸形；只看每 3 秒概览或只看接缝不能写 verified。不具备视觉识别时明确标记视觉未执行，不自动判通过。
- 正式生成结束后，依据 `task/last-run.json` 的实际全片交付文件（含最终裁切、超分/字幕版本）审片，用 `review write --artifact <成片> --verdict ... --visual-verification verified|not_run --blocking-count N` 登记成片与 `acceptance`（未覆盖的播放/试听范围按 [审核政策](../../REVIEW_POLICY.md) 用 `--unverified-scope` 与 `--evidence-reviewed` 如实记录）。只有提示词 receipt、未看片技术抽帧或未关闭 blocking 不能冒充完整验收；完整验收与部分核验口径见 [审核政策](../../REVIEW_POLICY.md) 与 [最终验收](../../core/quality/final-acceptance.md)。
