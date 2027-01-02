---
name: video-reverse
description: Reverse the complete source sequence with time-aligned evidence; transfer only authorized motion, camera and other dimensions into faithful H3 prompts.
---

# 视频反推与动作迁移

## 阶段执行卡

涉及对白、倾听、内心声或独立音效时，按[声音与口型](../h3-multimodal-prompt/references/sound-and-language.md#7-sound-field-separation)对照目标剪辑时钟与本段 performance_audio，源片时间只定位证据。

先按[源片证据与模式选择](references/source-evidence.md#翻拍与动作迁移先做二选一)判断要保留的源时钟、动作与镜头，分清复刻与翻拍，再按[参考目的](references/source-evidence.md#参考目的决定保留范围)定保留范围：完整翻拍逐镜保留源镜序与事件，局部借用只复刻指定桥段。写词用 `task.commands.segment_context`，对照 `shot_direction`、`design.source_evidence` 与目标动作。按 `design.physical_seams` 联读相邻两份词和[段界交接](../../references/segment-continuity-and-handoff.md#one-take-or-transition-not-pseudo-inheritance)。每个独立生成段都先按该段源片入点核对首帧、姿势、支撑与本段起点。段界只能是两类：① 真正的一镜到底无缝（同 Job 窗口化、Tela extend_from 或 ComfyUI AddGuide 真实接通，才写连续承接）；② 标准影视转场（写清硬切景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜、插入/反应镜头、拍点硬切或声音桥等，下一段自足建立第一帧）。不要写“继承上一段衣摆/发丝/裙摆余势/重心/支撑脚”这类独立 H3 无法保证的伪继承。不能只处理全片第一段，也不能用同一张站姿图概括全部段。证据沿用源时钟。缺证、事件只部分落入本段或机位不明确时，回查[原片与对应事件](references/source-evidence.md#2a-逐镜物理观察与取证)。未解析的动作 ID 回查两份母稿，不能自行补写成取证事实。

**任务边界**　限定到本次指定的工程、源片和最新锁定项。历史案例只用于比较手法，不沿用旧人物、服装、音轨、授权或执行状态；不遍历或打开与本次任务无关的其他本地工程。返修先核对要保留的已选段和受影响接缝，不能默认全片重抽。

**分段前**　先确定动作迁移或逐镜翻拍，区分源片动作、节奏、构图和目标身份、服装、场景的权责。检查源脸和背景冲突，按接触、转身、遮挡与切点划分可独立生成的区间。保留或重绘的决定写回原有母稿与参考映射。

**能力与权责先于切片**　多源翻拍先按 [导演主权 §0.3](../../core/quality/director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate) 定整片参考权责、音乐声音路线与镜头重组原则：目标角色图管身份/服装/体态，源片只提供经授权的剧情结构、动作证据或摄影机证据；源视频可以只用于离线分析而不送入 H3。局部镜头允许按目标母带重排或重建，不按输入文件顺序分配镜头；Provider 不支持的长镜头/首尾帧/音频锁定组合返回能力冲突，不伪造连续继承。分段时只在真正无缝处绑定真实续接，独立段用标准影视转场重新建立第一帧，不写文字伪继承。

1. 先明确参考继承合同与导演目标：只继承用户授权的动作、时间、镜头、剪辑或声音维度；目标人物、服装、世界由相应参考权责决定。同一 `motion_transfer` 路线要先二选一：
   - **动作迁移**：原视频的动作、镜头、剪辑不改，只替换人物、背景、风格或参考权责。用 `references/motion-fidelity.md` §4B 与 `references/segmentation-and-prompts.md` §6B 的已调试模板；提示词不承担逐镜编舞，普通迁移不重复写完整动作时间轴或逐镜动作复述。
   - **翻拍**：要改动作、表情、分镜、摄影或剪辑，重做一版成片。用 `skills/h3-multimodal-prompt/SKILL.md` 的逐镜创作规范写详细提示词，逐镜写清时间码、动作、表情、机位、切点与修改意图；源视频既作离线反推证据，也可按镜头授权切成工程内独立片段（≤10 秒）作 `<Video N>` 动作/节奏/剪辑参考；不默认把整段原片绑到全片，也不继承动作迁移的“100% 复现、禁止增删”语义。参考切片规则见 `references/source-evidence.md`「参考视频切片与直传」。若翻拍要配新音乐或已有目标母带，源视频的时间轴只作源证据（Source Timeline），目标作品的叙事、动作与剪辑以目标母带时间轴（Master Timeline）为准；两者冲突时先按目标母带重映射源动作与切点，再决定源片段是否、以哪段区间作为 `<Video N>` 参考，不把源片原节奏直接当目标节奏。运行时帧数与生成后局部校准单列（时间轴分工见 `skills/music-director/SKILL.md`「多源翻拍：先定音乐策略与时间轴」）。
   翻拍不是动作迁移的“更详细版本”；判断标准是“原动作/分镜/剪辑是否要改”。需改动作或分镜即整项目按翻拍处理，固定镜头可局部参考源视频但不改变项目分类，不套 §6B 全局锁动作。仅反推报告不要求视频引擎。详见 `references/source-evidence.md`「翻拍与动作迁移」。
2. 每个源视频先做完整分析，ffprobe 取时长、帧率、画幅和音轨；全片网格建立假设，转折、爆发、复杂动作及末尾加密，关键帧回查原分辨率。音频可用时按能量、onset 与画面交叉核对。区分 observed / uncertain / user_requested，不把推测冒充源事实。源画面里的水印、UP 主名、平台 UI 与标题属于画面噪声：只记录为需擦除内容，不追查来源、作者或发布页面，也不为确认出处做联网检索。
翻拍/动作迁移项目按需使用 **Cinematic Storyboard Lineart** 审核：先完成连续源视频分析，保留原始分辨率 `source-frames/` 与时间码；默认不生成线稿，也不因为翻拍要覆盖全片就逐镜转换。只有导演判断某段源视频包含文字和已有参考难以表达的复杂镜头调度（多人站位/交错换位、复杂遮挡与镜头切换、复杂打斗/群体调度、长镜头运镜、追逐、极端机位透视等），且多格专业分镜能明显改善 H3 遵循度时，才在计划根级 `lineart_keyframes` 显式选中该段调度并写清 `purpose`、`why_text_insufficient` 与同一 Job 内至少 2 个有序 `panels[]`（每格 `shot_id`/`time_start`/`time_end`/`shot_size`/`camera_position`/`camera_movement`/`characters`/`blocking`/`action`/`continuity`），按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md) 把对应源帧/时间信息转换为默认 960×540 的中性人体代理多格分镜（人物/分镜/运镜/时间/调度；红色实线/箭头摄影机路径方向、蓝色箭头人物路径、绿色目标站位、虚线遮挡/视线；不画服装/发型/鞋履/时装稿或单张姿势图）。普通动作、普通镜头切换和已有源帧/参考足够时应直接使用原抽帧与文字，不转线稿；未选中的源帧不自动转分镜；不设每镜/每段数量或覆盖率，同一问题已有参考可解决时不重复生成；需要真实特殊开场画面时用真实源帧/Opening Hero，不用白盒分镜冒充。线稿不覆盖源视频/原始抽帧，只有显式绑定到 `reference-map.json` 的 `camera_composition` 软参考才进入 H3（不是首帧，源视频/原始抽帧仍是源证据），实际剪辑/运镜/时间结构由 `<Video N>`/正式提示词承接。禁止云端生图、远程 API、子代理绕过与本地不可用自动回退。

3. 逐事件记录触发、发起、扩张、重音、回收，保留支撑、身体朝向、道具状态、画外参与者、相机 Roll、运动和剪辑特效的区别。复杂动作或快切不能只用低密度抽帧推断。完整七条铁律与五通道原文见 source-evidence。
4. N 个视频须全部反推，再联合分析跨片入口/出口、重复变化与动作关系；无连续关系则独立处理。所有源反推完成前不得开始迁移其中一个。仅实质歧义才提问，无歧义不强制复述。
5. 先按 [源时间轴](references/source-evidence.md) 建立 `task/shot-spec.json`，核对来源、切点、连续长镜与用户授权。形成 master/motion-sequence.json、master/transfer-plan.json 和每个来源的 `reverse-engineering/<source_id>.json`（结构化证据，schema=source-evidence/v1；模板见 examples/motion-transfer/source-evidence.template.json；不写 Markdown 反推报告）；不再默认生成 `task/transfer-master.md`，人类可读汇总仅在用户明确要求时从上述结构化权威按需派生，不得反向覆盖权威或充当校验输入。按现有 schema 和实际源时间窗覆盖全部序列。严格动作迁移只截取时间窗、补明确状态；经用户明确授权重剪的迁移按翻拍逐镜写作，仍保留源动作依据；翻拍可以按目标改写动作、分镜与摄影，但要逐项声明继承与修改，不在正式提示词里混淆两者。`master/transfer-plan.json` 是唯一导演权威源：`task/segment-plan.json` 由 `h3av config generate --write` 自动派生段落 ID、目标时长、参考绑定、来源哈希与 `generated_from`；AI 不手写、不并行维护第二份派生计划，上游 design 变化会自动使派生文件失效并重新生成。提示词阶段可使用分段草案；构建与生成在提示词齐备后才固化执行计划和逐段绑定。
6. 动作迁移按源片真实结构逐人写动作、观察、加入、支撑与非对称收尾，不为对齐而强行改写源结构；翻拍按目标作品逐镜写多人动作与表演。Subject 不随位置改号。先做设计检查，再依实际 H3 模式写完整 prompts/segNN.md。不得让普通 Picture 冒充硬首帧。
7. 若用户要执行，基于锁定引擎和实际工作流决定视频引导与窗口，CF 的 VHS_LoadVideo → ref_videos 必须真实可达且启用；Tela 用其原生视频槽。**翻拍与动作迁移一样，需要视频引导的每个 Job 都先切出独立片段，单条硬上限 10 秒、24 fps**；切点按动作相位/剪辑点/气口，切完再绑定 `video_ref` 与提示词 `<Video N>`，不整段传入。动作迁移没有可用视频路径时显式说明重构损失，未经验证不得称无损；翻拍只在目标要求保留的时间结构、镜头依赖被放弃时说明损失。按实际能力选择模板，不为提示词分析强制探测设备。
8. **背景泄漏是动作迁移的独立导演决策**：在 `reference-map.json` 的 `motion_reference_policy`（或 `task/motion-reference-policy.json`）写明 `transfer_motion/transfer_camera` 与 `transfer_identity/transfer_outfit/transfer_background/transfer_lighting` 的布尔权责、`background_risk`（low/medium/high）、`mitigation` 与说明。接近源片背景才可用 `direct_guide`；人物/背景差异大或高风险近景、手部特写时，必须在 `foreground_isolation`、`pose_guidance`、`masked_guide`、`target_background_composite`、`per_shot_regeneration` 中选择，并把实际处理后的引导视频登记为 `mitigation_asset_id`。只靠提示词写“不要继承源背景”不算完成净化；本机缺少对应模型/节点/视频工具时按能力缺失明确报告，不能假装已净化。
9. 按 task advance 的提示词检查推进。动作迁移重点审源动作忠实度与身体力学，翻拍重点审目标成片的身份、表演、镜头语言、剪辑与节拍，不把源动作逐拍忠实作为唯一标准。脚本只查真实结构、时间、引用。源分析、统一迁移设计、执行提示词各有权威，禁止互相替代。成片审计按任务类型判断时间码（普通动作迁移看动作链/首尾状态，精确动作复刻才看关键事件源时间差），不设全任务统一 ±1s 阈值；脚本只算实际时间差，由独立评审判断是否影响创作目标。

历史案例用于技法发现而非替代本轮取证：`knowledge browse` 的 `shared_cases` 以隔离元数据列出共享原始反推提示词（L3 默认 excluded，须项目 `knowledge_policy.select` 显式选择后才加载正文）。按当前授权继承机制，人物与环境仍由当前参考权责决定；同源的不同反推版本保留冲突与证据，不因时长相同合并，不把原始 T2VA 三字段直接当成当前 Ref2VA/首尾帧模板。未取得真实视频或完整新版文本时只记录已知结论，不声明重新验证。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/source-evidence.md](references/source-evidence.md) | 全序列先行、七条铁律、五通道、取证工作流 |
| [references/motion-fidelity.md](references/motion-fidelity.md) | 迁移保真、多人异步、身份空间、非对称结束 |
| [references/segmentation-and-prompts.md](references/segmentation-and-prompts.md) | 引擎窗口、长视频切分、H3 官方字段、交付 |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

动作迁移中的摄影设计使用共享 h3-camera-director，并保持原片授权的动作、时序、身体状态和空间关系。新机位不自动重置演员状态；用现有源时间轴/in-out 与真实参考权责表达，不另建短剧状态表。运行时参考图及 pins 必须真实绑定，按 generation-continuity-policy 和 DICI 验证。

**时长与生成机制（补充）**　10 秒是“实际传入 Video 参考”的单次生成硬限制：动作迁移和翻拍中任何绑定 `video_ref` / `video_refs` / `source_video` 的 Job 都不能超过 10 秒，不能靠多窗机制绕过；翻拍只传图片、首尾帧或源视频仅用于离线分析时，不受此专项限制，恢复普通生成策略。普通 Tela 单窗生产策略上限 15 秒（按目标秒数判断并按 17j+5 对齐，24 fps = 362 帧），ComfyUI 普通单 Job 上限 15 秒；15 秒不是固定镜头时长，约 5 秒只是质量参考。导演按动作完整性、镜头表达、音乐节奏、参考约束和资源，在 single_pass、windowed_long_video、首尾帧、视频参考、原创镜头之间做混合决策（例如 30 秒翻拍可含 3 秒图片参考、7 秒 Video、12 秒首尾帧、2 秒特写、6 秒 Video 镜头），不能全片一律 5/10/15 秒。
