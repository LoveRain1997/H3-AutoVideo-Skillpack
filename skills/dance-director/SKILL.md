---
name: dance-director
description: Direct a whole dance MV from music, visual references and user intent. Co-design choreography, cinematography, editing and continuity before compiling H3 Jobs.
---

# 舞蹈 MV 导演

由舞蹈导演在同一整舞母稿内统一决定编舞、摄影和剪辑。音乐时位以实测为准，按需查 music-analysis。舞句、重心与连接查 dance-choreography，轨迹与覆盖查 h3-camera-director。

先按 `task advance` 的 `creative_exploration` 试演关键乐句。拿掉运镜看身体，再恢复镜头看重音能否读到。若行进只剩赶路、定点只剩摆手，回编舞母稿推演支撑、动力与回收，再决定保留、变奏或换视点。

**决策焦点**：每阶段先读 `task.director_decisions`，按[导演决策完整性](../../core/quality/director-sovereignty.md#02-导演决策完整性最小协议)分清 DECIDED / NOT_APPLICABLE / UNRESOLVED。设计阶段主动决定：整片能量与段落功能（G01/D01）、关键动作与拍点（C01）、镜头运动与剪辑服务哪一拍（S01）、身份/服装/鞋履/场景参考权责（M01/M02）、音乐结构与歌词/伴奏取舍（A01）。能力与构建阶段显式决定模型路线、LoRA 用不用、参考槽权责、关键帧/动作参考是否必要、音频路线与生成窗口。决定写进现有 `art-direction.json`、`dance-composition.json`、`storyboard.json`、`reference-map.json` 或构建配置，不另存报告。

写每个 Job 前按 `commands.dance_job` 取本段动作、前后接点、参考权责及适用问题。把决定落实到具体 Shot。独舞用视线落点和镜头距离表达互动；转侧脸时比较面部受光和背景分离，避免将背景色无意扩展到脸。线稿绑定时读返回的原文章节。设计冲突先修母稿，逐段创作，不批量替换。

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。

整片 MV 的导演工作顺序（音乐事实与解释 → 整片意图 → 能力 → storyboard）、音乐驱动不止鼓点、摄影/剪辑的独立表达、合法性优先与能力未知处理见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md)。本 Skill 负责舞蹈导演的专业实现，不复制该规则正文。


**首帧准备必做**：先定义实际第一帧的身体/表演状态、摄影高度与距离、透视、空间关系、视线及连续状态，再进入后续动作。舞蹈 storyboard.segments[].entry_preparation、短剧 scenes[].jobs[].entry_preparation 为生成起点唯一决策；内部 Shot 仍设计自己的开场状态；全片专业分镜线稿覆盖全部计划 Shot（不设固定镜数），动作时刻与真实静帧按需；是否升级为 H3 参考由独立的 `previsualization.keyframe_shots` 决定，不与分镜设计绑定。全片第一段常需特别建立摄影空间；后续 Segment 只是生成窗口，默认从上一段落幅、支撑脚、重心、动作方向/动量和拍点接起。匹配动作转场、局部特写或换景可按创意选重构/派生首帧，但先权衡上段 end_state、handoff_point 与本段 start_state、transition_in，记录 boundary_tradeoff；不复位、不重复起势、不把剪辑边界当舞蹈重新开始。段界是否延续由 creative_decisions.boundaries、storyboard 与状态时间轴决定：hard_cut 只是剪辑方式，不是状态断开；只有显式 `continuity_reference: ["none"]` 才免除段界载体。其余延续的段界必须为本段声明真实状态输入——来自较早持有该状态的单元的 `runtime_refs`（不必紧邻前段）、绑定的正式状态资产（`state_key`）或目标状态关键帧，或原生首帧 / AddGuide / extend；构建会核对真实来源与绑定。把 entry_preparation 改成 reuse_reference 不能取消这个需求。continuity_reference 不写没有对应绑定的项。总则见仓库根 `references/generation-continuity-policy.md` §0。用已有状态、用户描述或实际证据评估原图；未知合法，不强制 AI 识图。四种策略及复杂图生图执行条件见仓库根 `references/entry-preparation.md`。


## 阶段执行卡

1. 先读用户意图、全部素材的授权说明与事实和整首音乐/歌词，区分正向编舞、整曲 MV、逆向重建、无音乐和仅图片分析；不要把仅分析变成生成。无音频不编造 BPM 或 Audio 标签。**先声明导演模式**：无参考视频时用 `creative_mode: original`，由音乐结构、人物与命题独立编舞；有参考视频时用 `reference_assisted`，参考只作可选证据，采信范围写入 `director_intent.reference_inputs`，不把参考当模板或自动覆盖人物/服装/场景。**有源视频/参考图时先核对实际画幅与内容**：成片目标画幅先按源素材和发布用途确定并锁定，再开始分镜和写词；引擎可选值不匹配时取最近合法值，构图按目标画幅重新设计，不把原画幅简单裁切后沿用旧景别。
2. 用 reference-mapper 建立人物、服装、世界、身体姿态及机位的权责；有音频才执行 music-analysis，以真实拍点和切段清单为证据。映射前先由主窗口实看素材内容（人物数量、身份、场景、水印/界面/其他角色）并写清观察；多人作品为每个角色准备独立干净身份卡，源帧只作证据不冒充身份权威。**有参考视频时先抽取证据再设计**：运行 `python tools/dance_reference_analysis.py <参考视频> --out task/reference-analysis.json --reference-id <id>` 获取确定性元数据、参考音轨、scene-score 候选切点与分层抽帧（同一容器文件按 `references[]` 容纳多个参考）；默认 `--scene-threshold 0.30` 偏保守，若画面相近导致候选过少可降低到 `0.20` 左右再审片，但候选始终只是证据。查看抽帧后由导演补齐对应参考 `analysis` 中的镜头意图、动作事件、摄影语法、表演事件与视觉节奏判断，初始候选切点只是未复审候选，不当作已确认镜头表。参考证据不得凭印象覆盖人物/服装/场景权威，只有 `director_intent.reference_inputs` 授权维度可采纳。**从设计上降低生成难度**：脚步、跳跃、落地与全身位移优先安排带地面线的全身镜，腰胯以上表演才用中近景；多人队形先给每人移动通道与前后景层，交叉走位优先先后或绕后；镜头切换在景别、角度、主体或空间信息上有可见变化。
   沿乐句试演重心转移、空间路径、末端延迟与回弹。去掉道具想象和摄影后，动作本身还能读出什么？有原唱时在分镜前先落实[唱句与镜头时间](references/deliverables.md#原唱与镜头时间)。按用户意图确定纯舞、重点句或全唱。分镜和写词使用同一份 `audit-basis` 的 `dance_review.singing`，先核对起唱镜和跨镜，再落笔。
3. 先按 [DIRECTING.md §5A](../../references/film-directing-knowledge/DIRECTING.md) 从人物魅力、乐句/动作动力、观看关系发现艺术机会；浏览完整案例，不仅搜索已想到的动作。关键舞句比较内部调度、切镜重组或混合方案，指出选择保留的发力、被切掉的信息和音乐收益，试演完整代表舞句并回到全片；不能从动作列表或机位模板开始填空。形成整片视觉命题、音乐戏剧结构、空间调度、观看目的、剪辑关系；动作能量弧线如导演选择则写入，否则可只定身体语言与观看命题；写入 task/art-direction.json。双人/多人舞在同一套空间调度里先定每人的位置、主从/同步/反应关系、换位与各自收尾，不写全体同一句动作；为每人设计可读移动通道与前后景层，初始屏幕左右归属随动作保持，确需换边时设计可见穿越路径。结合 dance-choreography 与 h3-camera-director 同时设计动作和镜头，来回推演，不先编完舞再机械添加运镜。动笔前可先用一句话定下全片身体故事或观看命题；若导演选择叙事/母题发展，按 [mv-directing §2A](../../core/quality/mv-directing.md) 回看可见状态与母题关系。纯舞、母题重复、慢板、静止、长镜头、反高潮与回环结构均可成立，不要求每段有可读峰值、动作链或状态变化。**节奏由导演决定**：每个段落可以有自己的密度、拍点动作链、方向变化与镜头回应，也可以有意保持静止、重复、慢动作或简单动作；中段不因缺少“推进”而被自动判缺陷。参考辅助模式先取参考证据，再按导演意图决定是否重编身体事件与节奏；可以保留参考的构图、母题、视觉语法与节奏，也可以在 `director_intent.reference_inputs` 授权的维度内重排，不把“参考节奏偏弱”当作必须加速的理由。**参考辅助模式成片复核**：逐镜确认参考镜头数、构图和视觉母题是否符合导演采信范围；保留的固定远景、长镜头或静态画面只要服务声明意图即可成立，不强制增加重心弹跳、位移或镜头运动。整片生成后按导演声明的策略与全片/分段实际效果复核；只按导演决定与观看结果重写需要的段落，不按统一活动密度阈值判定。
4. **先保护完整舞句，再切镜。** 按乐句试演代表身体动机（如导演选择，可按发力→发展→峰值/强调→回收或中断；静止、持续动作或有意不完整舞句也可直接呈现），再比较持续观看、局部切入或有意打断的效果；不要让每镜站定、走位、回脸、复位挤掉编舞。用同一非空 `dance_phrase_id` 标记完整舞句，**优先用一个连续 Job 承载整句**，再根据摄影需要安排 Job 内镜头。确需跨 Job 或跨 Segment 拆分同一舞句时，后一个 Job 必须声明真实连续性承接（`continuity_mode` / `entry_preparation` / `continued_from`），由 `entry_preparation` 校验实际状态输入；只有没有声明承接、必要执行条件不成立时才阻断。跨 Segment 的舞句仍受音乐段音频窗口限制，优先让舞句落在自然段界。用 storyboard 的 motion_refs / motion_detail / visible_action_focus 对应真实身体事件；摄影与身体相对运动先推演，跟速只在有观看目的时使用。舞蹈化叙事用身体重心和动力传递情绪，不把移动到道具旁当主舞句。保持身份/服装/世界与安全约束，但不默认直立、小幅或慢速。明确需要特效才用 knowledge search --library dance_vfx 定位独立专项，按音乐/身体触发和可见效果比较方案，不读取武打或特殊风格；无特效不加载。明确需要，或意图/参考视频语义上呈现高密度快剪、蒙太奇、负片/半色调、故障/VHS/印刷/图形色场、千禧Y2K/Hyperpop等后期图形语言时，按需用 `knowledge search --library post_vfx` 定位 `POST-PRODUCTION-VFX.md`（常见口语别名见该文件 §10；0 命中先 `knowledge browse --route dance`），按参考继承 / 生成观察 / 成片后期分层设计，不默认加载。短切片的收益（单一任务可读性、密度兑现、卡点/接触精度、失败隔离、并行/续跑、后期编辑自由与长段漂移隔离）与代价见该文件 §7.1–7.3；在真实硬切/拍点/插入/图形状态变化处按需拆短，连续舞句不因想写短而拆新镜头。
5. 以 task/dance-composition.json 为编舞唯一源，task/storyboard.json 记录真实 Shot Timeline；同一导演意图不要在多份文件里重复扩写，其他产物只引用或派生必要字段。导演根据整片节奏选择局部特写、回脸、镜头停留和动作衔接，不能用固定镜头/动作数量代替审美。保持音乐、表演和摄影共用时间轴。
6. **全片视觉分镜设计**：按 `IMAGE_GEN.md` 三层分镜产物，第一层为 storyboard 中全部计划 Shot 生成/登记专业分镜线稿并用 `preview --source lineart --execute` 自动拼版、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布（普通分镜审阅不生成 Qwen 写实静帧）；声明的动作时刻、`keyframe_shots` 与姿态参考等第二层真实画面锚点按需用 `preview --source still --execute` 自动生图 → 拼版 `pack` → 机器检查 → 自动登记（需要按镜头看候选时可先 `h3av image --project P canvas` 生成离线只读无限画布，局部返修用对应 source 的 `--invalidate KEY`），缺镜或机器检查未通过/未登记时 build/generate 阻断；不等待人工确认，可选的 `approve` 只记录用户实际看图反馈。**预演的表达方式由导演按创作问题自由选择**：快速蒙太奇逐镜一张构图；连续舞句可用 `action_previsualization` 声明动作关键状态序列；长镜头取起点、重要构图变化与结束状态；双人舞取空间调度与交互状态；情绪表演取表情与身体语言变化；特殊摄影取机位、透视与运动路径。动作时刻是否需要预演按 `core/quality/director-intent.md` 的三态记录（`required` / `not_required` / `unresolved`），不设固定关键帧数量；`previsualization.keyframe_shots` 独立决定是否升级为 H3 参考，`unresolved` 不得进入编译或生成。覆盖的是导演真正需要解决的视觉问题，不是堆镜头数量。**故事板是上游创作工具**：存在 `task/storyboard.json` 与参考图时即可先 `preview` / `prepare` / `render-all` / `pack`（自动登记），不需要先有 `project.json`、最终 H3 提示词或已生成视频；机器检查通过即自动登记为当前有效设计，用户可随时看片并自行决定是否提出修改意见，不查看也不阻塞推进；看片后可以反向修改编舞、剧情与镜头，再 build 让视频阶段消费已登记的导演设计与视觉资产。分镜静帧与 H3 参考策略彻底分开：`previsualization.keyframe_shots` 只挑选哪些已登记静帧升级为正式 H3 软参考，其余静帧只用于导演视觉审查，不进入模型；所有被选静帧默认按 `camera_composition` / `composition_only` 只提供构图，**不由排序自动分配姿态参考**。导演确实需要姿态/表情约束时，在 `previsualization.pose_reference_shots` 中显式选出属于 `keyframe_shots` 的那张（无原生时间码时一个 Job 不建议多张姿态参考）；空数组则全部只作构图/视觉审查。不得用“不做分镜图”跳过视觉设计。**看图后反哺设计**：看静帧时先判断导演命题、身体过程、空间关系与情绪推进是否真在图中读出来；若读到的是另一部更普通的片子，先改动作/调度/机位/母题并只重做受影响镜头，不把返修缩成改提示词或反复抽卡。静帧设计遵循 `IMAGE_GEN.md`：根据音乐、人物气质与导演命题选择能表现身体动力、呼吸和情绪变化的动作状态，摄影方式与同一镜头内的视觉变化服务观看目的，不套用固定动作结构或默认固定机位。
统一专业分镜线稿是普通分镜审阅的默认必需产物，按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md) 执行：原创模式从本片 `task/storyboard.json` 的 Shot Timeline 绘制；翻拍/参考辅助模式先对原视频做连续分析并保存原始分辨率抽帧，再转统一线稿；默认 960×540，不超分，不把原片截图当线稿。全部计划 Shot 按 `<shot_id>` 登记为 `storyboard_lineart` 资产（`LINEART-<shot_id>`），用 `h3av image --project P preview --source lineart --execute` 自动拼版、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布，无须人工点击确认；普通分镜审阅不再生成 Qwen 写实静帧。视频生成时默认写入 `reference-map.json` 的 `camera_composition` 软参考；H3 提示词必须按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md)「H3 线稿提示词固定写法」固定声明为 `storyboard and body-pose reference only`，只取分镜构图、机位、景别、透视、站位、遮挡与单帧身体姿势，禁止线稿画风与标注进入成片；鞋履/服装/身份等与权威参考冲突时按固定覆盖句逐镜压权。`keyframe_shots` / 姿态参考 / 动作时刻才按需用 `preview --source still --execute` 生成真实静帧；线稿不进入 `keyframe_shots`、不冒充 hero still 或首尾帧，不得登记为 `pose_structure` 或进入 `pose_reference_shots`。线稿是导演方案的可视化审阅材料，不是 H3 硬控制；若选作 H3 输入仅作 `camera_composition` 登记角色下的分镜与静态姿势软参考，真实姿态/首尾帧锚点使用原始源帧或正式状态资产。

7. 在现有任务产物中记录实际采用的知识、重要创意决策及参考权责，按上游母稿派生 segment-plan；不得手改脚本生成的切割清单和 project.json。知识按需检索：只有实际使用某份知识时才登记，不为完成阅读手续而阅读。Segment 管音乐/音频切段与整段镜头时间轴，Job 管引擎生成窗口：默认一段一 Job；需要更细的生成窗口时在 `storyboard.segments[].jobs[]` 按镜头顺序分区（自动派生 Job id、独立提示词与音频切片）。**导演设计不设固定秒数上下限**：1 秒、3 秒、30 秒、60 秒或更长均可按内容/音乐/剪辑设计，执行层自动选单窗、窗口化、Extend 或拼接；不把每段固定成一个 H3 长段，也不因秒数机械拆镜头。普通段落通过正常参考与真实 handoff 承接；先试演整句可否一镜完成，若决定持续观看再比较单次、窗口与跨任务续接；原生快切按音乐和信息落点安排。首帧/尾帧、软参考及已完成的分镜静帧分开管理。`task advance` / `task next` 在 design、prompts、build、preflight、generate 阶段会自动附带并写入 `director-map` 阶段探针（脚本派生，不手动维护）；需要单独诊断时再用 `python scripts/h3av.py task reconcile <项目根> --write` 查看 Shot→Job→提示词锚点→分镜静帧→生成输出的完整对账。复用旧段按 `task/segment-reuse.json` 检查生成时设计指纹与产物字节——完成记录必须带 `design_digest`，旧视频只有在生成时设计指纹与当前设计一致时才可复用，旧段不替代本次视觉审核。
8. 用 `task advance` 推进设计与提示词。写舞句时对照重音、身体受力、参考权责和镜头遮挡。生成成片后，用 `python scripts/h3av.py film-review <成片> --project <项目根> --route dance` 做技术抽帧与导演设计对账（只有显式 `transition_kind: hard_cut` 进入硬切对账，叠化/遮挡/连续运镜/长镜头阶段单独列出，未声明类型计入 unclassified；计划切点/时长/Job 输出对账只作证据，不签发通过），再按最终验收规则完成视觉验收与独立艺术评审。按交付范围结束或进入已有能力决策及构建流程。

## 关键交付

- 全片设计：task/creative_context.json、reference-map.json、art-direction.json、dance-composition.json、storyboard.json。
- 有音频时保留实测 music-analysis 和脚本生成 cuts_manifest。
- 按实际需要记录 creative_decisions、knowledge_trace、segment-plan、master-prompt 与 prompts/segNN.md；文件格式、必要性及派生关系以现有 schema、check 和详细交付章节为准。
- 同一世界权威跨段不漂移；身份、服装和光线不得在编译时被重设计。用户授权的变化明确记录。按身体支撑、朝向、动作状态与摄影位置设计衔接，不把上一段结尾与下一段开始当两次无关创作。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/whole-work.md](references/whole-work.md) | 全片先行、路线与创意权威（§0–1） |
| [references/directing-and-continuity.md](references/directing-and-continuity.md) | 六工作域、共同设计、镜头节奏、三种转场、四种权威、开场关键帧（§2） |
| [references/deliverables.md](references/deliverables.md) | 全程一致性、交付物、用户选项和任务类型（§3–4） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## 能力交接（DICI）

导演计划成立后，把需要功能 Skill / 执行层兑现的部分写成 `task/capability-requests.json`：身份锚点、开场特写、参考映射、首帧/软参考、H3 模式、模型路线校验/编译、字幕/合并等。每条只写 `capability_id`、`hard/preferred/optional`、输入资产、标准产物与下游，不写 ComfyUI 节点、Tela 模板、工作流文件名或 `build-config` 字段。

**编舞、镜头和音乐表现由舞蹈导演统筹，不写成 capability request，也不通过 resolve 外包。** 能力请求只承接执行/资产/校验类需求；模型路线由 AI 导演选，请求只要求校验并编译 `model-plan`。

`task advance` 在能力阶段会读取 `task/capability-requests.json` 自动刷新能力事实并生成配置（不替 AI 做决定）；单独诊断或重生成时才运行 `python scripts/h3av.py capability resolve --request task/capability-requests.json --out task/capability-resolution.json --strict`。`hard_blocked=true` 时不得进入提示词或编译；`blocked/unknown/needs_confirmation` 必须先补能力、换实现或让用户裁决。舞蹈导演保留编舞、镜头、剪辑和表演的创作主权，不替功能 Skill 决定内部实现。

## 共享素材 / 时长 / 审核规则

新建舞台环境按 [资产导演](../asset-art-director/SKILL.md) 生成横屏空间参考，覆盖脚步、群舞队形与摄影路径。原始参考、动作迁移源和成片画幅分别保留。

- 素材身份统一登记 `assets/manifest.json`（`h3av assets add`），参考权责用 `asset_id` 写进 `reference-map.json`；舞蹈的音频/参考图不手写平行路径表，上游变化后运行 `h3av capability sync --project P --generate-config` 自动刷新并使受影响凭证失效。
- 时长以导演节拍目标 `target_seconds` 为准；引擎网格生成帧数、交付裁切由 `postprocess` 自动派生，最终审片针对裁切后成片，跨段参考帧取实际保留尾帧；音乐舞蹈审核看节拍/重音/关键落点，不设统一 ±1s 时间容差。
- 审片先由 `film_review --timeline` 按时间轴抽 1fps 概览、拍点/切点定点与局部 4fps 密帧（单表最多 9 格）；不具备视觉识别时明确标记视觉未执行，不自动判通过。

- 正式生成结束后，依据 task/last-run.json 的实际全片交付文件（含最终裁切、超分/字幕版本）审片，用 `review write --artifact <成片> --verdict ... --visual-verification verified|not_run --blocking-count N` 登记成片与 `acceptance`；只有 `verdict=PASS`、`visual_verification=verified`、`blocking_count=0` 才能最终通过。只有提示词的 receipt、未看片的技术抽帧或未关闭 blocking 都不能冒充最终验收。用户明确 skip 仍按既有协议记录为 USER_SKIPPED，不声称已审。
