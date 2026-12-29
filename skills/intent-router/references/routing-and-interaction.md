# 意图路由 — routing-and-interaction

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。


# intent-router —— 意图自动判断（统一包第一步）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

AI 在生成任何产物前先读用户输入，判定 `mode`，写进 `project.json`。**故事开发例外**：只有创意/人物/世界观/片段时先走下方预路由，不写 `project.json`。

> 用户说“连贯 / 不要断 / 跟着走 / 换成我的人”时，先按 `references/user-intent-to-director.md` 把自然语言拆成动作、镜头、剪辑、身份、场景与执行能力，**禁止直接映射到 AddGuide、Ref2VA 或某个工作流**。

## 故事开发预路由（先于 mode）

**只有一句话、人物、世界观、片段或参考素材，还没有完整故事时，不进入 mode 判定。** 先走 `skills/story-developer/SKILL.md`，把故事写成立；`story_seed` 是预路由状态，不是 `project.json.mode`，不建 H3 工程、不判引擎、不写提示词。

### 授权与阶段正交（强制）

**“全自动 / 无人值守 / 不要打断 / 直接出片”只改变交互，不改变阶段必要性。** 用户授权 AI 不再逐步等待回答，不等于授权 AI 删除故事开发、导演设计或其他上游阶段。

| 维度 | 全自动授权会改变什么 | 不会改变什么 |
|---|---|---|
| 流程阶段 | 不减少任何必要阶段 | 故事种子仍必须完成 `story-developer` |
| 用户交互 | 不等待回答，由 AI 自问自答高影响问题 | 不得把未获回答写成“用户已确认” |
| 决策责任 | AI 必须选择方向并记录假设、取舍、风险 | 不得用“素材很多”替代故事方向、人物关系、冲突与结构 |

**素材不是故事。** 200 张角色图、角色设定图、场景图只证明视觉资产丰富，不等于故事核心、人物关系、冲突设计或剧情结构已经成立。输入不是小说/剧本原文时，不触发 `novel-to-assets`；没有参考视频时，不触发 `video-reverse`。这两项都不能代替 `story-developer`。但已有完整小说/剧本、用户只要求把现成角色图库标记并选角提取时，仍按 `drama` → `novel-to-assets` P0 处理：先建图库索引与选角映射，图库设定卡不直接当身份参考。

| 用户状态 | 先做什么 | 产出 / 交棒 |
|---|---|---|
| 一句话创意、人物概念、世界观、梦境、情绪、片段 | `story-developer`：创意诊断 → 2–3 个方向 → 当前前沿关键问题（默认 ≤3） → 故事核心 | 故事方案、人物与因果；不列章节/场景/Job |
| 只有角色图/设定图，没有完整故事 | `story-developer`：先判断素材能支持什么，再建立故事；素材只作视觉约束 | `story/00-package.md` + 人物/关系/世界/信息差；不把设定图当小说原文 |
| 全自动 / 无人值守，且只有一句话或人物素材 | 仍走 `story-developer`；自答高影响问题并记录 `user_confirmation: not_obtained` | 完整故事包；不是“直接建工程出片” |
| 明确“写小说/写剧本/做原创 Galgame 故事”，但无完整文本 | `story-developer`：先故事、后媒介；用户已明确媒介则直接按该媒介写 | 小说稿 / 短剧剧本 / 互动故事方案 |
| 已有完整小说/剧本，只要续写、润色或局部改写 | 对应写作任务，不重造全故事 | 修改稿；不改未授权事实 |
| 小说仅改编为剧本 | story_seed → story-developer | 交付剧本正文后停止 |
| 已有完整小说/剧本，要转短剧视频/资产/Galgame | 进入下方 mode 判定 | `novel-to-assets` / `drama-director` / `galgame-director` |
| 只有素材，没有故事目标 | 先说明素材能支持什么，再问一个方向问题 | 不凭素材编造完整身世当事实 |

故事开发完成、用户明确要继续做视频/互动项目后，才回到下方判定表进入 `drama` / `galgame`；用户只要小说成稿时，停在故事工作区，不创建 `project.json`，也不探测引擎。**交棒必须带 `story/00-package.md`：故事包索引、路由记录、决策状态、未解决风险；没有它，下游导演不得把一句话或角色图当成完整故事。** 完整交互规则见 `references/creator-interview-protocol.md`。

## 意图引导（环境门之后的必经环节）

**先判断用户意图是否已经明确**，再决定是直接路由还是引导：

- 用户已给出足够信号（明确说要做舞蹈 / 短剧 / 反推 / 互动小说，或已给出对应素材）→ **直接进入下方判定表**，不要再问"你想做什么"。
- 用户只有一句话创意、人物、世界观或片段，还没说媒介 → **先进入故事开发预路由**，不按功能清单逼用户选“舞蹈/短剧/Galgame”。
- 信号不足或冲突 → **引导式询问**，不猜测、不抛固定问卷、**只问当前真正缺的关键项**。用户已经给过的信息直接采用，不重复索取。
- 用户要求压力测试、反驳、找漏洞、检查方案可执行性 → **进入 Pressure**：先识别被审查对象和范围，加载目标 Skill 与实际引用依赖，再核对能力、工作流、脚本和验收证据。协议见 `references/creator-interview-protocol.md` §2.1 + 对应业务 Skill / DICI / Execution 文件。

触发顺序：用户明确要 Guidance → 现有创作访谈引导；明确要 Pressure → §2.1；任务清楚且只是执行 → 不强制 Grilling；用户只说“按你的判断” → 现有 collaborative 模式，不擅自认定为 Pressure 或 Autonomous。

引导时按能力范围给出可选方向（不是必选项）：

| 方向 | 一句话说明 | 最少需要的输入 |
|---|---|---|
| 故事开发 | 一句话/人物/世界观 → 小说、短剧剧本或互动故事；先故事后媒介 | 一句创意或人物概念；已有素材可选 |
| 音乐创作 | 作词、原曲填词、原创歌曲、纯音乐、配乐/BGM 与平台提示词（music-director）；只要词/设计/提示词时不启动模型 | 主题、用途或素材；歌词/旋律/画面可选 |
| 舞蹈 MV | 单人 / 双人舞蹈、音乐驱动、动作链与电影级运镜 | 人物参考图；音乐可选（无音乐不编造 BPM） |
| 短剧 | 小说/故事转剧本、人物场景锚定、分镜与视频提示词 | 小说原文或剧情梗概 |
| 动作迁移 | 从参考视频提取动作，迁移到指定人物和场景，原动作/分镜/剪辑不改 | 参考视频 + 目标人物图 |
| 翻拍/重制 | 参考原视频重拍一版，可改动作、表情、分镜或剪辑 | 参考视频 + 目标人物/场景或目标成片要求 |
| Galgame | 小说转互动剧情，人物立绘、场景与剧情节点 | 小说原文 |
| 项目化管理（Creative OS） | 跨领域项目统一管理：合同、事实、素材权责、审批与评审闭环 | 项目目标 + 各交付物诉求 |
| 其他 H3 创作 / 先发素材 | 直接描述目标，或先给素材由 AI 判断 | 用户的描述或素材 |

引导话术要点：**说明每项能做什么 + 最少需要什么**，结尾用一句开放问题收口（例如"这次最想完成什么？也可以直接发素材"）。不输出大段能力清单占满回复；用户已说明的素材、舞种、时长、风格等直接沿用，不二次确认。引导后回到判定表。

## 判定表

| 信号 | mode | 后续 |
|---|---|---|
| **只有一句话/人物/世界观/片段，或明确要写小说/剧本/原创互动故事，尚无完整文本** | **`story_seed`（预路由状态，不是 mode）** | **story-developer：创意诊断 → 2–3 个方向 → 当前前沿关键问题（默认 ≤3） → 故事核心 → 小说/短剧剧本/互动故事方案。不写 project.json、不列 Job、不判引擎；故事成立且用户明确要做视频后再进入下方对应 mode** |
| 小说或原剧本要拍短剧 | `drama` | drama-director 决定改编、表演和分镜；需要原文事实、选角或清单才查 novel-to-assets。|
| 只写歌词、原曲填词、原创歌曲、纯音乐、短剧配乐、游戏循环音乐、看图写歌 | 音乐制作（**music-director**，独立业务路线） | 先读 `skills/music-director/SKILL.md`，按交付分流停在歌词、音乐设计、平台提示词或已授权的音乐候选；不写 project.json、不建视频工程。纯词/纯设计/纯提示词不启动模型；生成走适配层（ACE 适配证据见 `references/ace-music.md`） |
| 已有音乐要分析 BPM/节拍/歌词时间轴 | 音乐分析（**music-analysis**） | 只调用分析能力取证，不重新生成；结果交舞蹈/短剧/音乐导演消费 |
| 已有母带要交接给舞蹈 / 短剧 / Galgame | 已有母带交接（**不重新生成**） | 登记后按目标交接：舞蹈走实测分析 → 编舞；短剧绑 audio_asset_id；Galgame 用 bgm_file/sfx_file |
| 图片 + 音乐/歌词 + 舞蹈/卡点/编舞/运镜 | `dance` | 音乐实测 → dance-director 统一编舞与摄影 → 逐段 H3 → 视频工作流 → 合成 |
| **用户提供参考视频 + 只换角色/背景/风格，原动作/分镜/剪辑不改** | **`motion_transfer`** | **video-reverse：反推七铁律+五通道 → 全部 N 个源视频逐个反推 → 联合分析 → 严格动作迁移方案 → §6B 固定模板（普通迁移不复述完整动作时间轴）→ 批量执行。禁止"反推 Video1→迁移 Video1→反推 Video2"；执行引擎与能力在写迁移提示词前确认：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2` 输入，上游 `VHS_LoadVideo` 把视频解码成 IMAGE 帧序列送入；默认工作流该加载节点是 `mode=4` bypass，必须在派生工作流里启用、接线并通过预检后才算可用，不能把默认状态当成已接通；Tela 用 `ref_video_N` 原生视频槽。两者输入机制不同（帧序列 vs 视频文件），不宣称完全等价；只有证据确认当前路径不可用时，才走关键帧+文字重构的显式降级** |
| **以目标音乐重新组织参考与原创舞蹈** | **`dance`** | 先按 [融合模式](../../../core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化) 取证和强化，再编舞。此项优先于泛称翻拍。 |
| **用户提供参考视频 + 要翻拍/重制，改动作、表情、分镜、摄影或剪辑** | **`motion_transfer`**（源视频不进工程时可按交付类型走 `dance` / `drama`） | **video-reverse 先完成源视频反推取得证据，再按 `h3-multimodal-prompt` 逐镜创作规范写详细提示词：每镜时间码、目标动作、表情、机位、切镜与修改；源视频只作证据或个别镜头参考，不默认 `<Video N>`，不套 §6B 的“100% 复现、禁止增删”语义** |
| 小说改编 + 音乐/歌词 | `drama`，段计划叠加 beats/字位 | drama-director 统一决定音乐落点与分镜，图片按交付范围执行 |
| 只有图片，明确要角色短片 | `drama`（纯资产+短片） | drama-director 统筹短片故事、表演与分镜 |
| 只要角色定妆照/场景设定图/道具图，不做视频 | `image_only` | `asset-art-director`：盘点 → 提示词 → 生成（用户同意）→ 三处登记 → `tools/asset_audit.py` |
| **小说/故事文本 + 想要可点击推进、有选择分支和存档的视觉小说/互动阅读** | **`galgame`** | **galgame-director + galgame-runtime：原文事实账本 → 角色/场景设定 → 路线图 → 节点对话/分支 → 资产计划 → `galgame.json` + `galgame_launcher.py`；零依赖本地 UI，可选 ComfyUI 后台预生成。不写 project.json、不调 run_all.py** |
| **想要玩法型游戏（操作/关卡/数值/引擎运行），不是"读故事点选分支"** | **`game`** | **game-director 能力尚未就绪：如实告知并停下确认，禁止误入 galgame 路线（视觉小说 ≠ 玩法游戏）** |
| **跨领域项目 / 项目化管理（同一项目多交付物，或用户明说"项目化/Creative OS/统一管理"）** | **`creative_os`** | **creative-orchestrator 总控：判定 primary + supporting domains → Core 初始化校验（`tools/init_creative_project.py`、`final_format.py`）→ 按其路由表进领域导演。不写 project.json（Core 用 `creative_project.json`），各领域内部流程仍走各自导演 Skill** |
| 仅要图片或特效物料 | image_only | 资产导演按授权交付图片，不进入视频路线 |
| 只有图片，只要分析/学习 | `image_only` | 属分析任务——不转短剧、不虚构运动事实；写 `"task_type": "image_only"` 并跳过生成阶段 |
| 信号冲突或全无 | **进入「意图引导」** | 只问缺口，禁止猜测或套固定问卷 |

## 跨路线知识层（不是新 mode）

判定 `mode` 之后，所有创作路线共享同一层导演判断：`references/film-directing-knowledge/README.md`。它不改变 `mode`，也不新增阶段；只决定“这一路线该先想什么”。

| 当前阶段 | 先读 | 产出到哪 |
|---|---|---|
| P0A 主题/结构 | `DIRECTING.md` + `GLOSSARY.md` | 短剧 `directorial_thesis` / `story_model`；舞蹈 `art-direction.visual_thesis` |
| P1 风格/类型/视点 | `DIRECTING.md` + `CAMERA-EDIT-SOUND.md` | 短剧 `directorial_thesis` / 镜头家族；舞蹈 `art-direction` |
| P2 资产 | `ASSET-STATES.md` + `reference-mapper` | `reference-map.json`；不新建资产系统 |
| P3 空间 | 短剧 `BLOCKING.md`；舞蹈 `DANCE-SPACE.md` | 短剧 `blocking`；舞蹈 `storyboard.dancer_space` |
| P4 分镜/表演 | `ACTING.md` + `CAMERA-EDIT-SOUND.md` | `beats` / `shots` / `edit_relation` |
| P5 提示词 | 各卡片的 H3 落点 | 现有 H3 六段式或舞蹈字段 |

**纪律**：`image_only`、纯技术测试、素材整理不需要读全套；但只要进入导演设计，先判断再落 Schema，最后写提示词。知识层不产出 JSON，不替代 `drama-director` / `dance-director`。

## 硬规则

- **`story_seed` 不是 mode**：只有一句话/人物/世界观/片段或原创写作请求时，先走 `story-developer`，不写 `project.json`、不创建空壳执行工程、不判引擎。故事方案成立且用户明确要做视频/Galgame 后，才进入对应 mode。
- **音乐是独立业务路线**：写歌/作词/配乐不写 `project.json`、不判视频引擎、不建视频工程；需要落导演意图时写 `music-plan.json`（视频/Galgame 工程内为 `task/music/music-plan.json`，契约 `director-intent/v1`，配乐时用 `serves` 声明继承的上游路线）。纯歌词/纯设计/纯提示词止步于交付，不启动模型或音频服务。
- **故事开发不得因自动授权跳过（规则 A）**：只要用户提供的是故事种子、一句话创意、人物素材或不完整剧情，且没有完整故事包，就必须先完成故事开发；交互模式由用户确认，无人值守模式由 AI 自决并记录，两者都必须形成可交接的完整故事包。全自动、无人值守、不要打断、用户暂时无法回答都不是跳过理由。
- **无人值守必须自决并留痕（规则 B）**：仍完成 2–3 个创意方向的生成与比较，自己提出并回答高影响问题，选择最符合用户目标的方向，把关键假设、取舍与未解决风险写入 `story/00-package.md`；`user_confirmation` 必须是 `not_obtained`，不得伪装成已确认。
- **导演不得绕过故事包（规则 C）**：`drama-director` 收到只有一句话和角色素材时，先查 `story/00-package.md` 或完整剧本；缺失就返回 `story-developer`，不得自行补写完整故事后继续出片。
- **检查流程记录，不只看最终文件（规则 D）**：故事阶段在 `story/00-package.md` 记录是否触发、原因、输入素材、上游产物、实际 Skill、输出文件、决策依据与跳过依据；执行工程在 `task/common/decisions.jsonl` 追加重大取舍。产物存在不能证明阶段执行过。
- **故事开发不得越级**：不在故事层列 Scene/Shot/Job、不写 H3 提示词、不探测 ComfyUI/Tela；短剧的 Scene/Shot/Job 归 `drama-director`，Galgame 的 `story-master.json`/`route_graph` 归 `galgame-director`。
- 默认不生成图像分镜；用户启用 IMAGE_GEN.md 的可选预演或正式关键帧配方时按其独立授权与权责执行。唯一的文字镜头设计在 drama：`mode=drama` 走 `skills/drama-director/SKILL.md` 产出 `task/drama/drama-plan.json`（导演命题 / 故事模型 / Scene 权威七轨时间轴，Job 默认一镜、可承载多镜），随后直接进入 H3 提示词；**结构门、独立评审、approved 都不是写作前置**。
- drama 的资产必须落三类：`character` / `scene` / `prop`；每类独立自包含 prompt。
- dance 的歌词可有可无：无歌词不编造，无音乐不编造 BPM。
- **motion_transfer 的反推先完整做完，再判断是否需要用户确认**：源视频动作/时间/不对称结尾理解错会全片错，所以先完成 N 份反推 + 联合分析；**只有存在会实质改变迁移结果的歧义（如身份、动作归属、结尾处理无法从素材判定）时，才向用户确认**，不做固定 150–300 字复述仪式。没有歧义时直接编译迁移提示词。
- motion_transfer 的段长由自然镜头/动作边界与创作需要设计，**导演/反推层不设固定秒数上限**（1 秒、30 秒、60 秒或更长均可）；执行层按 P1 已锁定引擎自动派生：ComfyUI 单窗 15 秒，更长走同 Shot 多 Job+真实接通 AddGuide 链或多 Job 拼接；Tela single_pass 651 帧（约 27.1s），更长自动 `windowed_long_video`（工程防呆上限 600 秒）。AI 只写完整 Shot 正文，构建期按实际窗口编译提示词块（§12）。段内时钟从 00:00；**参考视频单条输入硬上限 10 秒（翻拍直传与动作迁移统一）**是输入约束，不是设计时长上限：需要视频参考/引导的每个 Job 先把源片切成工程内独立片段（≤10 秒、24 fps），再绑定 `video_ref`，不把整段原片全局注入、也不静默截断；参考视频注入按最终工程引擎和实际工作流：Tela 用 `ref_video_N` 原生槽；CF 走 `VHS_LoadVideo → ref_videos` 帧序列，默认工作流该节点 bypass，必须在派生副本启用并验证接线，未验证前不得宣称 guide 迁移可用；严格动作迁移在证据确认视频槽不可用时才降级为关键帧 + 文字重构。翻拍按目标可逐镜提示词重建，也可按镜头授权绑定切片作视频参考，不称为降级。
- 判断结果必须显式落 `project.json.mode`（Runner 另有素材特征兜底推断，但不能代替 AI 判断）；**galgame 例外：用独立 `galgame.json`，不伪造 project.json**；**creative_os 例外：用共享 Core 的 `creative_project.json`，不伪造 project.json**。
- `creative_os` 与单领域 mode 不互斥：Core 项目里的每个领域任务仍按上表进入对应领域导演；`creative_os` 只接管项目层（合同/路由/审批/状态），不接管领域创作。
- galgame 是「读故事 + 点选分支 + 存档」的体验，不是短剧换 UI：不出视频分镜、不执行 H3 视频工作流、不要求用户接触节点 ID；无小说原文不编造剧情，无 ComfyUI 工作流仍要能纯文本运行。
- galgame 若用户要「先看 UI 效果」，用 `--mock-images` 生成可辨识占位图（标准库 PNG，不开 ComfyUI），菜单会标注模拟模式。

