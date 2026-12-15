---
name: intent-router
description: Classify user intent into story development / dance / drama / motion_transfer / galgame / image_only before any artifact is generated. A one-line idea, character, world premise, partial plot or novel/screenplay request first enters story-developer; story development is a pre-routing state, not a project mode, and writes no project.json. Video intents write mode into project.json; galgame uses a standalone galgame.json with a zero-dependency launcher. For video that will actually render, also settle the execution engine (ComfyUI or Tela). Use as the first step of the unified H3 AutoVideo pipeline.
---

# intent-router —— 意图自动判断（统一包第一步）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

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

**素材不是故事。** 200 张角色图、角色设定图、场景图只证明视觉资产丰富，不等于故事核心、人物关系、冲突设计或剧情结构已经成立。输入不是小说/剧本原文时，不触发 `novel-to-assets`；没有参考视频时，不触发 `video-reverse`。这两项都不能代替 `story-developer`。

| 用户状态 | 先做什么 | 产出 / 交棒 |
|---|---|---|
| 一句话创意、人物概念、世界观、梦境、情绪、片段 | `story-developer`：创意诊断 → 2–3 个方向 → 一个关键问题 → 故事核心 | 故事方案、人物与因果；不列章节/场景/Job |
| 只有角色图/设定图，没有完整故事 | `story-developer`：先判断素材能支持什么，再建立故事；素材只作视觉约束 | `story/00-package.md` + 人物/关系/世界/信息差；不把设定图当小说原文 |
| 全自动 / 无人值守，且只有一句话或人物素材 | 仍走 `story-developer`；自答高影响问题并记录 `user_confirmation: not_obtained` | 完整故事包；不是“直接建工程出片” |
| 明确“写小说/写剧本/做原创 Galgame 故事”，但无完整文本 | `story-developer`：先故事、后媒介；用户已明确媒介则直接按该媒介写 | 小说稿 / 短剧剧本 / 互动故事方案 |
| 已有完整小说/剧本，只要续写、润色或局部改写 | 对应写作任务，不重造全故事 | 修改稿；不改未授权事实 |
| 已有完整小说/剧本，要转短剧/资产/Galgame | 进入下方 mode 判定 | `novel-to-assets` / `drama-director` / `galgame-director` |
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
| 舞蹈 MV | 单人 / 双人舞蹈、音乐驱动、动作链与电影级运镜 | 人物参考图；音乐可选（无音乐不编造 BPM） |
| 短剧 | 小说/故事转剧本、人物场景锚定、分镜与视频提示词 | 小说原文或剧情梗概 |
| 动作迁移 | 从参考视频提取动作，迁移到指定人物和场景 | 参考视频 + 目标人物图 |
| Galgame | 小说转互动剧情，人物立绘、场景与剧情节点 | 小说原文 |
| 项目化管理（Creative OS） | 跨领域项目统一管理：合同、事实、素材权责、审批与评审闭环 | 项目目标 + 各交付物诉求 |
| 其他 H3 创作 / 先发素材 | 直接描述目标，或先给素材由 AI 判断 | 用户的描述或素材 |

引导话术要点：**说明每项能做什么 + 最少需要什么**，结尾用一句开放问题收口（例如"这次最想完成什么？也可以直接发素材"）。不输出大段能力清单占满回复；用户已说明的素材、舞种、时长、风格等直接沿用，不二次确认。引导后回到判定表。

## 判定表

| 信号 | mode | 后续 |
|---|---|---|
| **只有一句话/人物/世界观/片段，或明确要写小说/剧本/原创互动故事，尚无完整文本** | **`story_seed`（预路由状态，不是 mode）** | **story-developer：创意诊断 → 2–3 个方向 → 一个关键问题 → 故事核心 → 小说/短剧剧本/互动故事方案。不写 project.json、不列 Job、不判引擎；故事成立且用户明确要做视频后再进入下方对应 mode** |
| 小说/故事文本 + 角色/场景/道具诉求；无音乐 | `drama` | novel-to-assets（资产 + 剧情节段）→ 图工作流出资产 → drama-director（AI 原生导演规划 → `task/drama/drama-plan.json`）→ 逐 Job H3 → 视频工作流逐段出片 → 合成 |
| 图片 + 音乐/歌词 + 舞蹈/卡点/编舞/运镜 | `dance` | music-analysis → dance-director/choreography/camera → 逐段 H3 → 视频工作流 → 合成 |
| **用户提供参考视频 + 要反推/迁移/复刻/换人/只换角色不改动作** | **`motion_transfer`** | **video-reverse（反推七铁律+五通道）→ 全部 N 个源视频逐个反推 → 联合分析（跨视频动作连续关系、入口/出口、统一动作序列）→ 统一迁移方案 →（仅在存在实质歧义时）用户确认 → 一次性生成 N 个迁移提示词 → 批量执行。禁止"反推 Video1→迁移 Video1→反推 Video2"；执行引擎与能力在写迁移提示词前确认：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2` 输入，上游 `VHS_LoadVideo` 把视频解码成 IMAGE 帧序列送入；默认工作流该加载节点是 `mode=4` bypass，必须在派生工作流里启用、接线并通过预检后才算可用，不能把默认状态当成已接通；Tela 用 `ref_video_N` 原生视频槽。两者输入机制不同（帧序列 vs 视频文件），不宣称完全等价；只有证据确认当前路径不可用时，才走关键帧+文字重构的显式降级** |
| 小说改编 + 音乐/歌词 | `drama`，段计划叠加 beats/字位 | 资产照出；卡点进段 prompt；镜头设计同样先走 `drama-director`（不出图像分镜） |
| 只有图片，无音乐无小说 | `drama`（纯资产+短片） | 只做角色/场景/道具与段 |
| 只要角色定妆照/场景设定图/道具图，不做视频 | `image_only` | `asset-art-director`：盘点 → 提示词 → 生成（用户同意）→ 三处登记 → `tools/asset_audit.py` |
| **小说/故事文本 + 想要可点击推进、有选择分支和存档的视觉小说/互动阅读** | **`galgame`** | **galgame-director + galgame-runtime：原文事实账本 → 角色/场景设定 → 路线图 → 节点对话/分支 → 资产计划 → `galgame.json` + `galgame_launcher.py`；零依赖本地 UI，可选 ComfyUI 后台预生成。不写 project.json、不调 run_all.py** |
| **想要玩法型游戏（操作/关卡/数值/引擎运行），不是"读故事点选分支"** | **`game`** | **game-director 能力尚未就绪：如实告知并停下确认，禁止误入 galgame 路线（视觉小说 ≠ 玩法游戏）** |
| **跨领域项目 / 项目化管理（同一项目多交付物，或用户明说"项目化/Creative OS/统一管理"）** | **`creative_os`** | **creative-orchestrator 总控：判定 primary + supporting domains → Core 初始化校验（`tools/init_creative_project.py`、`final_format.py`）→ 按其路由表进领域导演。不写 project.json（Core 用 `creative_project.json`），各领域内部流程仍走各自导演 Skill** |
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
- **故事开发不得因自动授权跳过（规则 A）**：只要用户提供的是故事种子、一句话创意、人物素材或不完整剧情，且没有完整故事包，就必须先完成故事开发；交互模式由用户确认，无人值守模式由 AI 自决并记录，两者都必须形成可交接的完整故事包。全自动、无人值守、不要打断、用户暂时无法回答都不是跳过理由。
- **无人值守必须自决并留痕（规则 B）**：仍完成 2–3 个创意方向的生成与比较，自己提出并回答高影响问题，选择最符合用户目标的方向，把关键假设、取舍与未解决风险写入 `story/00-package.md`；`user_confirmation` 必须是 `not_obtained`，不得伪装成已确认。
- **导演不得绕过故事包（规则 C）**：`drama-director` 收到只有一句话和角色素材时，先查 `story/00-package.md` 或完整剧本；缺失就返回 `story-developer`，不得自行补写完整故事后继续出片。
- **检查流程记录，不只看最终文件（规则 D）**：故事阶段在 `story/00-package.md` 记录是否触发、原因、输入素材、上游产物、实际 Skill、输出文件、决策依据与跳过依据；执行工程在 `task/common/decisions.jsonl` 追加重大取舍。产物存在不能证明阶段执行过。
- **故事开发不得越级**：不在故事层列 Scene/Shot/Job、不写 H3 提示词、不探测 ComfyUI/Tela；短剧的 Scene/Shot/Job 归 `drama-director`，Galgame 的 `story-master.json`/`route_graph` 归 `galgame-director`。
- 无论哪种意图，**都不生成图像分镜**（宫格、关键帧图、视觉分镜图）。唯一的文字镜头设计在 drama：`mode=drama` 走 `skills/drama-director/SKILL.md` 产出 `task/drama/drama-plan.json`（导演命题 / 故事模型 / Scene 权威七轨时间轴，Job 默认一镜、可承载多镜），随后直接进入 H3 提示词；**结构门、独立评审、approved 都不是写作前置**。
- drama 的资产必须落三类：`character` / `scene` / `prop`；每类独立自包含 prompt。
- dance 的歌词可有可无：无歌词不编造，无音乐不编造 BPM。
- **motion_transfer 的反推先完整做完，再判断是否需要用户确认**：源视频动作/时间/不对称结尾理解错会全片错，所以先完成 N 份反推 + 联合分析；**只有存在会实质改变迁移结果的歧义（如身份、动作归属、结尾处理无法从素材判定）时，才向用户确认**，不做固定 150–300 字复述仪式。没有歧义时直接编译迁移提示词。
- motion_transfer 的段长由 P1 已锁定的引擎决定：CF 当前工作流每段 ≤15s；Tela single_pass ≤651 帧（约 27.1s），更长走 `windowed_long_video`，窗口提示词按窗口数分块。段内时钟从 00:00；参考视频注入按最终工程引擎和实际工作流：Tela 用 `ref_video_N` 原生槽；CF 走 `VHS_LoadVideo → ref_videos` 帧序列，默认工作流该节点 bypass，必须在派生副本启用并验证接线，未验证前不得宣称 guide 迁移可用；只有证据确认不可用时才降级为关键帧 + 文字重构。
- 判断结果必须显式落 `project.json.mode`（Runner 另有素材特征兜底推断，但不能代替 AI 判断）；**galgame 例外：用独立 `galgame.json`，不伪造 project.json**；**creative_os 例外：用共享 Core 的 `creative_project.json`，不伪造 project.json**。
- `creative_os` 与单领域 mode 不互斥：Core 项目里的每个领域任务仍按上表进入对应领域导演；`creative_os` 只接管项目层（合同/路由/审批/状态），不接管领域创作。
- galgame 是「读故事 + 点选分支 + 存档」的体验，不是短剧换 UI：不出视频分镜、不执行 H3 视频工作流、不要求用户接触节点 ID；无小说原文不编造剧情，无 ComfyUI 工作流仍要能纯文本运行。
- galgame 若用户要「先看 UI 效果」，用 `--mock-images` 生成可辨识占位图（标准库 PNG，不开 ComfyUI），菜单会标注模拟模式。

## 执行引擎判定（第二步，进入可执行 H3 导演设计之前）

纯故事、人物、世界观、小说或剧本写作不进入本节、不判引擎；一旦用户要把它做成可执行的短剧 / 视频工程，**必须在写导演设计、拆 Shot、排 Job 之前完成引擎确认与能力读取**，不能等设计完、构建时才发现引擎不支持。

意图判定之后、任何素材分析之前，视频任务还要定**由谁执行**。结果写进 `task/build-config.json` 的 `"engine"`（具体引擎，不允许留 `auto`），由构建器透传进 `project.json.engine`。

**先任务能力，后引擎偏好**：从用户话里提取本次必须满足的能力（普通 Ref2VA、源视频动作参考、超过 15 秒真正不中断镜头、跨 Job 音画 latent 延续、多节点后处理等），对照 `compiled-execution-context/v1` 的事实看 Tela / ComfyUI 谁能满足。Tela-first 只是普通生成时的默认偏好，不能覆盖创作需求：单一任务内的 >15 秒不中断长镜头可以由 Tela `windowed_long_video` 满足（`window_latent_carry` 限定同一任务内部的窗口携带）；跨 Job 的同步音画 latent 延续或任意多节点后处理仍只有 ComfyUI。引擎判断属于 AI 的内部调度，不向用户提问“选 ComfyUI 还是 Tela”。

| 用户信号 / 任务能力 | engine | 后续差别 |
|---|---|---|
| 用户明说「用 Tela / tela」，或配置 `engine_policy.preference=tela` | `tela` | 不索取工作流；选包内模板 `templates/tela/`。**build 时仍要过四道门**：能验证且任一门失败就路由失败，不静默改 ComfyUI；`H3AV_DISABLE_TELA_PROBE=1` 时按“无法验证”放行并留 warning |
| 用户明说「用 ComfyUI」，或给了自己的 API 工作流 | `comfyui` | 走工作流分析与映射（本文件其余各节） |
| 任务要求单一任务内 >15 秒不中断镜头 | `tela`（普通生成） | 走 `windowed_long_video`，按 `17j+5` 生成段级 window_plan；server 只支持 single_pass，windowed 走 cli |
| 任务要求跨 Job 同步音画 latent 延续，或需要任意多节点后处理 | `comfyui` | 即使 Tela 四门全过也不能选 Tela；派生续接分支、验证 AddGuide 接线后再生成 |
| 任务只需要普通 Ref2VA / 源视频动作参考，且四道能力门全过 | `tela` | 告知用户「本机能力满足，按 Tela 建」；权限、权重下载确认门不变 |
| 没说，能力门未过（AMD / 无 CUDA / sm_75/80 / 缺权重 / 缺模板），ComfyUI 可用 | `comfyui` | 告知用户没过的门（例如「AMD 显卡不受 Tela 支持」），按 ComfyUI 走 |
| 没说，两种都不可用 | **停下说明限制** | 用通俗语言说明缺什么、可选替代；只有安装下载或创作结果实质取舍才问用户，不要求用户理解引擎 |

- 任务能力判断只决定“谁更适合本次创作”，不重写 P7/P8 的路由合同；创建时可用 `project create --engine auto` 做一次能力路由，但落盘必须是具体 `comfyui` / `tela`，并写 `engine_lock`。`auto` 落盘的锁是 `PROVISIONAL`，正式生成前必须由用户显式确认：`python scripts/h3av.py project engine confirm <工程目录>`；无人值守且已获授权时可在创建时直接加 `--accept-route`。
- 不得为了让 Tela 可用而删掉“同一不中断镜头”等创作要求；无法满足时先评估其他实现，再说明损失。

- 路由只发生在建工程、导演设计之前：`project create` 把结论写死成具体 `engine` + `engine_lock`；`auto` 只作为创建时的路由入口，构建/Runner 不再接受。自动路由留下的 `PROVISIONAL` 由 `project engine confirm` 显式推进到 `CONFIRMED`；`project engine refresh --yes` 在重检能力门后同步重建锁。已有工程没写 `engine` 时构建失败，必须回到确认步骤；要换引擎只能新建项目，`project engine refresh/switch` 对已锁定工程不改 active。
- 权重缺失不允许在生成期静默回退 ComfyUI：路由阶段可以选 ComfyUI，引擎定了之后再缺权重就是硬失败。

- 只要提示词 / 设计 / 反推报告、`image_only`、Galgame 纯文本 → **不判引擎、不探测、不启动任何引擎**。
- `galgame` 永远不需要引擎判定（它不调 Runner）；Galgame 的后台生图与 `tools/gen_image.py` 只走 ComfyUI。
- 引擎没定之前不下载、不安装任何东西；定成 Tela 后的权重下载仍要过 `FIXED_PIPELINE.md` P1 的确认门。
- 两种引擎的模板不能混用：`engine=tela` 的任务里出现 ComfyUI 工作流（或反过来）会被构建与 Runner 直接拒绝。

## 模型路线判定（第三步，导演设计完成后、写 H3 提示词之前）

**Engine Lock ≠ Model Lock。** 锁定 ComfyUI / Tela 只决定执行后端，不决定每段用哪条模型路线。导演设计完成、每段的参考需求明确后，AI 按 `references/model-selection-policy.md` 读取
`references/model-profiles/catalog.json`，为每个 Job 写出 `task/model-plan.json`：

- 需要人物 / 服装 / 场景 / 道具多参考 → `h3-ref2va-int8`（或同族 Ref2VA）；
- 需要严格首帧、尾帧或起止姿态 → `h3-fl2va-int8`；
- 参考简单、明确起止、追求高速 → `pih3-1.5-dwd-4step`；但它在 CF / Tela 只有 `documented` 证据，必须在 Job 上写 `allow_unverified=true`，不能冒充已验证；
- 只写 `profile_id` + `reason` + 硬需求；脚本负责检查本机权重、Adapter、显存、引擎是否真的能执行。

硬需求（必须多参考、必须首尾帧、必须同一不中断镜头）不能被“更快 / 更省显存”的偏好静默降级；做不到就明确阻断或让用户选。Engine Lock 之后不允许换后端，但允许在已锁后端内按 Job 切换模型、LoRA、Adapter 与采样。

