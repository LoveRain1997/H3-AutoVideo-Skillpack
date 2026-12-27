---
name: video-reverse
description: Reverse the complete source sequence with time-aligned evidence; transfer only authorized motion, camera and other dimensions into faithful H3 prompts.
---

# 视频反推与动作迁移

## 阶段执行卡

先按 `task.creative_exploration.practice` 分清复刻与翻拍。写词用 `task.commands.segment_context`，按段 ID 对照源动作、摄影和接缝。未解析的动作 ID 回查两份母稿，不能自行补写成取证事实。

**决策焦点**：每阶段先读 `task.director_decisions`，按[导演决策完整性](../../core/quality/director-sovereignty.md#02-导演决策完整性最小协议)分清 DECIDED / NOT_APPLICABLE / UNRESOLVED。设计阶段必须主动决定：哪些源事实继承、哪些不继承（G01/D01）；动作迁移还是翻拍及保真程度（D01/C01）；关键动作与切点（C01）；目标人物脸部/鞋履/服装参考权责（M01/M02）；保留源构图运镜还是重设计（S01）；源时长与生成窗口对应（E01）；背景泄漏与净化策略（M03）。能力与构建阶段显式回答模型路线、LoRA、参考槽、视频引导、声音与窗口；决定写回 `transfer-plan.json`、`motion-sequence.json`、`reference-map.json` 或构建配置，不另存报告。

1. 先明确参考继承合同与导演目标：只继承用户授权的动作、时间、镜头、剪辑或声音维度；目标人物、服装、世界由相应参考权责决定。同一 `motion_transfer` 路线要先二选一：
   - **动作迁移**：原视频的动作、镜头、剪辑不改，只替换人物、背景、风格或参考权责。用 `references/motion-fidelity.md` §4B 与 `references/segmentation-and-prompts.md` §6B 的已调试模板；提示词不承担逐镜编舞，普通迁移不重复写完整动作时间轴或逐镜动作复述。
   - **翻拍**：要改动作、表情、分镜、摄影或剪辑，重做一版成片。用 `skills/h3-multimodal-prompt/SKILL.md` 的逐镜创作规范写详细提示词，逐镜写清时间码、动作、表情、机位、切点与修改意图；源视频只作证据或按需作个别镜头的参考，不默认全程绑定 `<Video N>`，也不继承动作迁移的“100% 复现、禁止增删”语义。
   翻拍不是动作迁移的“更详细版本”；判断标准是“原动作/分镜/剪辑是否要改”。需改动作或分镜即整项目按翻拍处理，固定镜头可局部参考源视频但不改变项目分类，不套 §6B 全局锁动作。仅反推报告不要求视频引擎。详见 `references/source-evidence.md`「翻拍与动作迁移」。
2. 每个源视频先做完整分析，ffprobe 取时长、帧率、画幅和音轨；全片网格建立假设，转折、爆发、复杂动作及末尾加密，关键帧回查原分辨率。音频可用时按能量、onset 与画面交叉核对。区分 observed / uncertain / user_requested，不把推测冒充源事实。
翻拍/动作迁移项目需要统一专业分镜线稿审核时，按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md) 执行：先完成连续源视频分析，按切点、动作起始/峰值/结束、运镜变化、人物位置变化和构图变化选择代表性帧，原分辨率存入 `source-frames/`，再转换为默认 960×540 的统一线稿；同一 Shot 可有多张线稿但不能把每张抽帧当新 Shot。不得直接把源视频截图当最终线稿，不得让 AI 重画原片姿态或机位；无法由单帧确认的运镜标记待分析。线稿可作只读审核，并在视频生成时按 Shot 登记为 `storyboard_lineart` 资产、默认绑定为 H3 `camera_composition` 登记角色下的分镜与静态姿势软参考；提示词必须按共享 [storyboard-lineart](../storyboard-lineart/SKILL.md)「H3 线稿提示词固定写法」固定声明为 `storyboard and body-pose reference only`，只取分镜构图、机位、景别、透视、站位、遮挡与单帧身体姿势，禁止线稿画风与标注进入成片，鞋履/服装/身份等冲突项逐镜覆盖；不成为首尾帧或身份权威。

3. 逐事件记录触发、发起、扩张、重音、回收，保留支撑、身体朝向、道具状态、画外参与者、相机 Roll、运动和剪辑特效的区别。复杂动作或快切不能只用低密度抽帧推断。完整七条铁律与五通道原文见 source-evidence。
4. N 个视频须全部反推，再联合分析跨片入口/出口、重复变化与动作关系；无连续关系则独立处理。所有源反推完成前不得开始迁移其中一个。仅实质歧义才提问，无歧义不强制复述。
5. 形成 master/motion-sequence.json、master/transfer-plan.json 和每个来源的 `reverse-engineering/<source_id>.json`（结构化证据，schema=source-evidence/v1；模板见 examples/motion-transfer/source-evidence.template.json；不写 Markdown 反推报告）；不再默认生成 `task/transfer-master.md`，人类可读汇总仅在用户明确要求时从上述结构化权威按需派生，不得反向覆盖权威或充当校验输入。按现有 schema 和实际源时间窗覆盖全部序列。动作迁移的切分只截取时间窗、补明确状态，不发明源片没有的动作或摄影；翻拍可以按目标改写动作、分镜与摄影，但要逐项声明继承与修改，不在正式提示词里混淆两者。`master/transfer-plan.json` 是唯一导演权威源：`task/segment-plan.json` 由 `h3av config generate --write` 自动派生段落 ID、目标时长、参考绑定、来源哈希与 `generated_from`；AI 不手写、不并行维护第二份派生计划，上游 design 变化会自动使派生文件失效并重新生成。`scope=prompts` 不强制生成执行计划，`scope=generate` 才进入执行派生。
6. 动作迁移按源片真实结构逐人写动作、观察、加入、支撑与非对称收尾，不为对齐而强行改写源结构；翻拍按目标作品逐镜写多人动作与表演。Subject 不随位置改号。先做设计检查，再依实际 H3 模式写完整 prompts/segNN.md。不得让普通 Picture 冒充硬首帧。
7. 若用户要执行，基于锁定引擎和实际工作流决定视频引导与窗口，CF 的 VHS_LoadVideo → ref_videos 必须真实可达且启用；Tela 用其原生视频槽。动作迁移没有可用视频路径时显式说明重构损失，未经验证不得称无损；翻拍只在目标要求保留的时间结构、镜头依赖被放弃时说明损失。按实际能力选择模板，不为提示词分析强制探测设备。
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
