---
name: intent-router
description: Identify the user's intended deliverable and select story development, music direction, dance, drama, motion transfer, Galgame, image-only or cross-domain orchestration. Do not infer execution authorization.
---

# 意图路由

## 阶段执行卡

先判断用户要交付什么，而不是先创建工程或安装模型。完整素材不是完整故事；全自动仅改变交互方式，不减少阶段，也不等于用户已确认。

| 用户目的与输入 | 路线及下一步 |
|---|---|
| 一句话创意、角色素材、世界观、不完整故事，或原创小说/剧本 | story_seed 预路由 → story-developer，形成故事包后才决定媒介，不建 project.json |
| 只写歌词 / 改写歌词 / 原曲填词 / 多语填词 / 空耳 | **music-director**（作词·填词交付）：交付歌词即止，不启动模型、不建视频工程 |
| 原创歌曲、纯音乐、编曲设计、Suno 或 ACE 提示词 | **music-director**：先判终点——只要设计或平台提示词时交付即止；要成品音频时用户授权后走适配层（当前 ACE，见 `references/ace-music.md`） |
| 短剧配乐、舞蹈原创曲、Galgame BGM/主题曲/角色歌、看图配乐 | **music-director** 专业实现；总导演确定情绪节奏与业务用途，配乐不擅改上游意图。独立歌曲不建视频工程；只有确需视频/Galgame 交付时才进入对应路线 |
| 已有音乐，要 BPM / 节拍 / 结构 / 歌词时间轴分析 | **music-analysis**（`skills/music-analysis/SKILL.md`）：只调用分析能力，不重新生成 |
| 已有母带，要交接给编舞 / 短剧 / Galgame / 游戏 | **不重新生成**：登记后按目标交接（舞蹈先实测分析；短剧绑 audio_asset_id；Galgame 用 bgm_file/sfx_file）；先作曲再编舞才进 music-director |
| 舞蹈、已有音乐或歌词驱动编舞、卡点或无音乐的正向编舞 | dance → dance-director 依据全曲与素材统一编舞和摄影 |
| 小说只改编剧本 | story-developer 交付完整剧本即停，不进入视频工程 |
| 完整故事/短剧剧本要制作视频或明确的角色短片创作 | drama → drama-director 统一整集设计，原文事实与选角按需查 novel-to-assets |
| 目标音乐主导，允许取舍源镜、重排节奏并原创编舞 | dance → dance-director 的 [fusion](../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化)，video-reverse 辅助取证 |
| 参考视频反推、动作迁移、换人替换，或翻拍/重制 | motion_transfer → video-reverse：先判「动作迁移 vs 翻拍」——原动作/分镜/剪辑不改、只换人换景走 §6B 固定动作迁移模板；要改动作/表情/分镜/剪辑走逐镜翻拍提示词规范。全部源视频逐个分析、联合分析后再编译提示词 |
| 按需多格专业导演分镜 | `storyboard-lineart`：图片默认关闭，只有导演在 `lineart_keyframes` 显式选中的多格序列才生成中性人体代理的 **Cinematic Storyboard Lineart**（同一 Job 至少 2 个有序 Panel，表达人物/分镜/运镜/时间/调度，默认 960×540，不画服装/发型/鞋履/时装稿或单张姿势图）；只有显式绑定到 `reference-map.json` 才作为 `camera_composition` 软参考，普通 Shot 不生成、不自动绑定、不冒充首帧或 Opening Hero。 |
| 仅定妆/场景/道具图片或图片分析 | image_only → asset-art-director 或只分析，按交付目标停止 |
| 视觉小说、可点击分支、互动阅读、存档 | galgame → galgame-director / runtime，独立 galgame.json 与 launcher |
| 多领域交付、明确项目化管理 | creative_os → creative-orchestrator，使用共享 Core |
| 玩法型游戏 | game 能力未就绪，如实说明，不误入 Galgame |

- 若有实质歧义，只确认会改变结果的问题。无人值守可记录假设并自决；故事种子仍须比较方向、形成完整故事包，user_confirmation 不得伪造。
- 音乐是独立业务路线：**不写 `project.json`、不判视频引擎、不建视频工程**；需要落导演意图时写 `music-plan.json`（视频/Galgame 工程内为 `task/music/music-plan.json`）。纯歌词、纯设计、纯提示词不启动任何模型或音频服务。
- 跨路线音乐发现：已进入舞蹈/短剧/Galgame 工程但总导演决定做原创音乐或配乐时，`director_opportunities` 的 `cross_domain` 含 `creative.music_direction`，按需加载 `skills/music-director/SKILL.md`；`knowledge browse` 的 `cross_route_libraries` 与 `knowledge search --library music` 可跨路线检索音乐知识。**路线隔离只是默认加载顺序，不是能力隔离，也不改变当前工程主业务路线。**
- 只有完整小说/剧本原文才触发 novel-to-assets；只有参考视频才触发 video-reverse。故事层不列 Scene/Shot/Job 或写 H3。已有完整小说/剧本、用户只要求把现成角色图库标记并选角提取时，按 drama → novel-to-assets 的 P0 处理；图库本身不是故事，不能代替 story-developer。
- 视频工程按现有项目入口登记 mode 与交付范围 design_only/prompts/build/generate；已有工程先 inspect，不重建或切换引擎。纯设计、提示词、反推报告、图片、Galgame 纯文本不判定视频执行引擎、不探测、不安装。
- 真正视频执行前确定 ComfyUI 或 Tela，并保持工程引擎锁。按实际引擎、模型与 Job 需求决策，不凭自然语言直接推断某个节点、模板或模型。不因权重缺失自动切引擎。模型路线和 LoRA、采样在锁定引擎内按现有 DICI 处理；试跑和真实验收分开。
- 建项前区分连续剧集与互不相关的独立作品。连续剧集用同一 drama 工程，创建时传 `--episodes N`，先确定共享人物造型、场景布局、道具来源和跨集知情状态。每集时长只约束交付，不预设一个生成任务。
- 分镜预演按 `IMAGE_GEN.md` 与 `AGENT_ROUTE_GUIDE.md` 的 scope 边界执行：图片生成默认关闭，只有显式 `lineart_keyframes` / 真实关键帧 / 必需动作预演才触发本地引擎；没有显式需求时不生成图片、不要求 `task/storyboard-preview.json`，用户可随时查看，不等待人工确认。预演图不自动用于视频输入或首帧；`design_only`/`prompts` 不强制且不启动引擎。禁止宿主云端生图、远程 API、子代理绕过与本地不可用自动回退；用户许可图片预演不等于视频生成授权。
- 按需分镜流程：默认只用导演文字设计与 H3 提示词，不生成图片。先分清四种机制：普通动作/运镜直接写提示词；真实特殊开场画面/第一帧优先复用合适参考，确需设计真实画面才走 Opening Hero/真实关键帧，不自动触发线稿；复杂镜头调度才由导演确需视觉锚点时在现有计划根级 `lineart_keyframes` 登记多格序列，按 `storyboard-lineart/SKILL.md` 用中性人体代理生成/登记（`LINEART-<keyframe_id>`，逐格含 Shot/时间/景别/机位/运镜/人物/调度/动作/承接，红色摄影机路径、蓝色人物路径、绿色目标站位、虚线遮挡/视线），`preview --source lineart --execute` 只拼版选中条目并登记回执；复杂动作过程/接触用 `action_previsualization`，真实画面锚点/动作预演仅在显式声明时走 `preview --source still --execute`。分镜不冒充 hero still、首帧或动作宫格；只有显式写入 `reference-map.json` 的分镜才进入 H3，按固定写法声明 `cinematic multi-panel storyboard and camera-blocking reference only` 只取跨格人物空间关系、镜头顺序与构图变化、摄影机运动方向与意图、人物调度与跨格承接，不继承线稿画风、分格、编号、箭头与标注色，不宣称按宫格精确切镜或按每格时间码执行。
- 短剧交接前核对用户原句。按[知识使用协议](../../references/agent-knowledge-use-protocol.md)把用户明确要求拍出的交锋和因果特效归入已有 `user_requirements`，让导演首次设计即收到明确要求与对应技法章节定位（正文用 `task next --section capabilities` 或 `reading page` 按需读取）。不得把导演推测记作用户要求。
- 涉及导演设计时以 `reading plan` / `task next` 的 `knowledge_navigation`（或 `knowledge browse --route R [--project P]`）作为索引入口：按实际路线加载 L1 导演判断，L2 技法按镜头需求选择，L3 风格/案例默认隔离（须项目 `knowledge_policy.select` 显式选择）；不要因为知识存在就默认全读，需要补充说明或按关键词定位时再打开 `references/KNOWLEDGE_INDEX.md`。工作区、私人资料、真实输出与阶段合同使用根 SKILL.md 的流程。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/routing-and-interaction.md](references/routing-and-interaction.md) | 故事预路由、意图引导、判定表、跨路线规则 |
| [references/engine-and-model.md](references/engine-and-model.md) | 执行引擎锁与逐 Job 模型路线 |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

只交付一镜或一场时，沿用短剧路线的局部设计或提示词范围。确认上下文、角色、可见性与进出状态即可，不强建全集或发起生成。明确要求工程构建时再走对应阶段检查。

## 需求强化

所有创作路线在正式导演设计前默认执行 Creative Grilling（创意推敲）：从实际素材和用户目标找到值得改变的地方，先给出有依据的创作主张。已明确或可自决就推进，必要时每轮只问一个最影响方向的选择。完整规则见[创作访谈协议](../../references/creator-interview-protocol.md)的 Creative Grilling 章；它不是新阶段、问卷或审核，结论写回现有权威，不新建文件或门禁。

任何创作或改稿先分开交付范围、用户硬要求、可发挥处和素材权限。只要增强提示词就交付增强稿并停。清理旧视频独立核对产物范围，创作授权不含删除、读图、上传或生成授权。

一句话先发展核心体验，素材多先找互补和冲突，详细来稿只深化未用机会，成熟设计只补真缺口，明确锁定则原样传递并指出不可执行处。结合实测素材和适用专业技法比较可行选择，留下有收益的决定、依据和取舍。例如果剧情动作能接成舞步，就确定谁回应谁、为什么在这处乐句变化，具体步法交给编舞。证据不足标未决，不凭文件名猜事实。

工程内先读 `task.creative_brief`，核对用户合同、已有选择和材料证据。把用户原意留在 user_requirements，创意选择写入本路线母稿的目标、风格、优先级和参考权责（放弃方向与重大取舍一句记入 `task/common/decisions.jsonl`），交给主责导演。没有工程时直接用当前创作稿。无需额外报告。写词前对照原意和实际素材，核实保留项、变化过程及明确舍弃项是否落到对应表演、镜头或声音。
