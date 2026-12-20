# H3 分路线执行细则

**图片权限**　所有生图、重绘和分镜预演只走本机 ComfyUI 或本机 Tela 的已支持路线。禁止在线生图、宿主自带云生图工具、远程 API、代理转发及云端回退。本地不可用就保留提示词和待执行状态，不上传素材。默认由用户查看本地图并反馈；AI 不打开、预览、反推或识别图片，也不委派其他模型看图。仅用户明确要求 AI 查看时，主窗口按指定图片和目的读取。提供路径、授权生成、要求自检或授权一次读图均不代表授权其他读图。脚本本地校验格式、哈希、拼版和授权生成的素材输入照常执行。提示词独立审核始终只读文字。

按路线和问题查阅，不是第二启动入口。共同创作、授权与执行合同适用当前唯一阶段流程；使用根 `SKILL.md` 的阶段流程；阶段来源范围及应用证据以 `references/agent-knowledge-use-protocol.md` 和实际阶段合同为准。

用词以根 `TERMINOLOGY.md` 为准：IR、编译、合同、静态检查、门禁、回执、来源凭证、准入、能力解析、Scene/Shot/Job/Segment。它只约束人读文本与错误信息，不改 schema 字段名、代码标识符或文件名。



> **最高产品原则：用户表达创作目标，AI 承担技术实现。**
> 用户只需要表达希望看到的画面、故事、动作、人物和情绪。AI 必须主动理解创作意图，形成导演方案，根据当前机器环境和真实工作流能力选择执行方式，并自主完成工作流派生、参数映射、参考素材注入、生成调度和验证。
> 用户不需要认识任何引擎、节点、输入槽、工作流格式、配置字段或内部脚本。除非涉及创作结果的实质性歧义、用户明确保留的技术选择、安装下载授权、覆盖删除等需要用户决定的事项，否则不得把技术实现问题推回用户。
> 当某项能力不可用时，AI 必须区分技术限制与创作选择，先评估其他可行实现。只有无法保持用户要求的最终视觉效果时，才用通俗语言解释损失并询问是否接受调整。不得为了让工程通过检查而自行降低用户的创作要求。

> **流程完整性与执行授权是两件事（强制）。** 用户说“全自动 / 无人值守 / 不要打断 / 直接做完”只改变交互方式：AI 不再逐步等确认，必须自己完成高影响决策并把假设写进交接记录；它**不改变阶段必要性**。故事种子、一句话创意、人物素材或不完整剧情仍必须先走 `story-developer`，不得因授权跳过故事开发。**全自动的含义是 AI 把完整流程跑完，不是 AI 自行删除流程。**

> **最高质量原则：H3 提示词审核是交付的一部分，不是可选建议。** 任何 H3 提示词进入 build/run 前必须完成 G1 写作前设计检查、G2 每批语义审计、G3 全片一致性审计，回执写 `task/prompt-audit.md`。状态只使用 `PASS / FIX / BLOCK / REVIEW / NOT_RUN / PARTIAL / UNVERIFIED / WAIVED`，不得写“待审/基本通过”等自然语言；`BLOCK` / `FIX` 必须回主窗口修复并重跑受影响批次，未解决不得声明最终。方法、覆盖与舞蹈/短剧独立复核要求统一见 `core/quality/prompt-self-audit.md`，独立性口径见 `core/quality/review-protocol.md`；`DANCE_PROMPT_COMPLIANCE_AUDIT.md` 的 A/B 组不能替代 G1/G2/G3。

**用户环境（任何宿主，普通 Skill 独立可用）**：首次调用先 `python scripts/h3av.py status || python scripts/h3av.py init`；用户个人知识只读登记（`h3av.py knowledge register/search/verify`）在仓库外的 `~/.h3-autovideo`，官方 Skill 更新绝不覆盖。宿主的生命周期 Hook 只是可选自动化，见 `references/HOST_ADAPTERS.md`。Tela 环境采用非阻塞状态机：设计阶段不因缺模型停工，只在真正生成前阻断（见 `TELA_SETUP_GUIDE.md §9`）。

> **任务分流（强制，先于一切）**：尚未判定路线时**调用 `skills/intent-router/SKILL.md` 判定任务类型**，再按下方「一、任务路线」进入对应路线。**只有一句话/人物/世界观/片段或原创写作请求时，先走 `story-developer`（预路由，不写 project.json）；故事成立且用户明确要做视频/Galgame 后，才进入 mode。** 舞蹈全流程 **只适用于舞蹈创作**（motion_transfer 的设计阶段部分借用），不是所有任务的通用流程。禁止把任意任务塞进舞蹈流程。
>
> **触发条件索引**：下面每条规则都有明确的触发条件。**命中哪条做哪条；没命中的不要读、不要问、不要提前启动任何东西。** 各条规则的完整口径在「读哪里」指向的文件里，本表只给触发条件与入口。

| 命中条件 | 必须做 | 读哪里 |
|---|---|---|
| 任何任务（第一步） | 判定 `mode`；判不出就停下问用户，**不许猜** | `skills/intent-router/SKILL.md` |
| 导演要把创作效果交给功能 Skill / 执行层（开场特写、身份锚点、首帧、参考权责、模型路线、后期等） | 先写 `task/capability-requests.json`（能力 ID、硬/偏好、输入资产、产物、下游），再运行 `python scripts/h3av.py capability resolve`；导演文件只依赖能力接口，不写节点号、工作流文件名或引擎参数 | `core/abstraction/README.md`、`references/capability-abstraction/director-interface.md`、`core/schemas/capability-request.schema.json` |
| 只有一句话创意/人物/世界观/片段，或用户要写小说、剧本、原创互动故事，尚无完整文本 | 先走故事开发，不判视频 mode、不写 `project.json`、不列 Job、不判引擎；先理解创意 → 2–3 个方向 → 一个高影响问题 → 故事核心 → 按媒介写作；交棒必须带 `story/00-package.md`（含路由记录） | `skills/story-developer/SKILL.md`、`references/creator-interview-protocol.md` |
| 用户要求全自动 / 无人值守 / 不要打断 / 直接做完 | **仍按上一条完整走故事开发与后续阶段**；只取消等待，改为 AI 自问自答高影响问题、选择方向并记录假设与风险；不得把“未获用户确认”写成“已确认” | `skills/intent-router/references/routing-and-interaction.md` §故事开发预路由、`references/creator-interview-protocol.md` §3.1 |
| 任务需要导演判断：问“为什么这样拍 / 走位怎么走 / 多人对话怎么不越轴 / 表演怎么落地 / 剪辑和声音为什么在这里” | 先读索引 `references/KNOWLEDGE_INDEX.md`，按层与条件选读判断层文件，作出选择；再把选择写进业务线现有 Schema，**不新建第二套导演 JSON、不新增 Gate** | `references/film-directing-knowledge/README.md` → L1：`DIRECTING.md` / `GLOSSARY.md` / `BLOCKING.md` / `ACTING.md` / `CAMERA-EDIT-SOUND.md` / `DANCE-SPACE.md` / `ASSET-STATES.md`；L2 按镜头需求：`COMPOSITION.md` / `VISUAL-NARRATIVE.md` / `COMBAT-CHOREOGRAPHY.md` / `VFX-DIRECTING.md` / `OPENING-HERO-KEYFRAME.md` 等；L3 风格包 `references/style-packs/` 与案例 `references/source-library/` 默认隔离，须项目 `knowledge_policy.select` 显式选择 |
| 用户明确要求项目化管理 / 跨领域项目（如"小说同时出短剧和互动小说"） | 走 Creative OS 路线：总控判定 primary + supporting domains，初始化共享 Core（合同/Canon/参考权责/资产注册），再按路由表进领域导演；审批门命中时必须显式问用户 | `skills/creative-orchestrator/SKILL.md`、`core/README.md` |
| 任何创作任务，**动手写设计之前** | 先按 `references/agent-knowledge-use-protocol.md` 确定本单元读取范围，完整读本路线 Skill 与本单元必需物料；需要实际执行时再读引擎能力。直接进入构思与写作；**不运行脚本、不等待任何 READY/PASS**。`task/creative_context.json` 只是可选的上下文记录，不是开工许可证 | 本路线导演 Skill、`USER_INPUT_GUIDE.md`、`references/agent-knowledge-use-protocol.md` |
| 任何 H3 视频任务，进入 design/prompts 门禁前 | 用 task next 的 stage_context 获取核心原文，按 cursor 续读，reading plan/page 按需查专业详情；reading open 默认同时输出正文并登记来源，不证明 AI 已理解或应用知识 | `core/quality/route-reading-contract.json`、`tools/reading_receipt.py` |
| 判完意图、**任何素材分析之前** | 走工作区识别/新建/沿用（W0–W3）；`project.manifest.json` 落盘并经用户确认前，禁止分析媒体、生成提示词、写配置或运行脚本；禁止把共享输入目录、ComfyUI input/、下载目录或历史任务目录当成当前项目工作区 | `PROJECT_WORKSPACE.md`、`tools/project_workspace.py` |
| 任务涉及 LoRA（剧本分析阶段，提示词之前） | 调用 `tools/lora_metadata.py` 从实际 `loras/` 下的**同名 json** 读用途/触发词/建议强度（不凭文件名猜，完整案例按返回的 meta_file 读取），出候选清单交用户确认；确认前不得使用任何 LoRA 效果 | `LORA_DECISION.md` |
| 首次私人库引导；当前任务有相关私有知识；用户纠正做法、确认长期偏好、实测或总结可复用经验 | 按 `private status` 的读取/提醒设置执行；首次告知一次，相关时询问读取或直接按已授权范围检索；结束或重要修正时主动给出精炼的保存建议，经用户明确同意后 `private save`。项目专属只留项目，通用缺陷按 Skill 改进流程；不保存原始聊天，不阻断本次创作 | `PRIVATE_LAYER.md` |
| 用户第一次用 / 本机缺 ComfyUI、插件或模型 | 完整安装引导，不得只丢一个下载链接；首次介绍本 skill 时主动提一句这份教程的存在 | `COMFYUI_SETUP_GUIDE.md` |
| 要装或下载任何东西（ComfyUI 或 Tela） | 已有 CF 补节点时先用 `setup_comfyui.py plan --preset plugins --workflow 文件`，按实际 UI 或 API 图列出插件，保留未知来源。先出缺失清单 → 给用户看并明确问「是否安装这些（约 XX GB）？」→ 用户明确同意后才执行；**沉默不算同意，不得自己加 `--confirmed`** | `tools/setup_comfyui.py plan/apply`、`tools/setup_tela.py plan/apply`、`TELA_SETUP_GUIDE.md` |
| 用户没给参考图 | 主动提议用随包 Qwen2.1 工作流补图，先问用户；需要跨镜头一致性、特效参考、成组资产或开场关键帧时读 `skills/asset-art-director/SKILL.md` 做盘点、设计与三处登记；用户给了图则不启用缺图补齐；短剧在提示词复核通过并构建后、视频生成前按 IMAGE_GEN.md 强制执行全部镜头真实图片宫格预演与视觉确认 | `IMAGE_GEN.md`、`skills/asset-art-director/SKILL.md` |
| 用户提供现成角色图库（角色设计卡/设定图），要求标记并提取到当前小说/短剧 | 先走 `novel-to-assets` P0：给整座图库建可复用索引（保留一份在图库根）→ 按同题材池给小说角色选角并输出首选/备选与置信度 → 复制候选图到工程 `charNN/selected`；确认选角前设定卡不写入 reference-map，确认后可按 `character_sheet` 设定板直接登记为身份参考（H3 写清障句） | `skills/novel-to-assets/SKILL.md`、`skills/novel-to-assets/references/character-library-casting.md` |
| 要把故事/创意做成可执行视频、短剧或提交生成 | 在写导演设计、拆 Shot、排 Job **之前**先读创作需求，提取必须满足的画面与生成能力；**任务能力匹配优先于引擎偏好**。先结合本机能力门选择引擎并锁定；引擎锁定不等于模型锁定——再按 `references/model-selection-policy.md` 为每个 Job 写出 `task/model-plan.json`（Ref2VA / FL2VA / Tela 专用 pi-H3、checkpoint、Adapter、LoRA、采样），硬需求不能被速度偏好降级；`profile` 的 `runtime_verified / visual_verified / documented` 三态按该文件读，参数存在不等于已验证。普通生成可走 Tela-first；Tela 的单一任务长镜头走 `windowed_long_video`，跨 Job 同步音画延续或任意多节点后处理等 Tela 不提供的能力才选 ComfyUI 并自主派生工作流。不得把“选 ComfyUI 还是 Tela”作为问题抛给用户；只有安装下载、覆盖删除或创作结果实质取舍才询问 | `references/user-intent-to-director.md`、`references/compiled-execution-context.md`、`references/model-selection-policy.md`、`skills/intent-router/SKILL.md` |
| 只做分析 / 提示词 / 编舞设计 / 反推报告 / Galgame 纯文本 | **一律不碰引擎服务**：不判引擎、不探测、不启动、不索取工作流 | — |
| 用户要求实际提交图片/视频生成 | 才检查/启动引擎服务；停止时按各自的停止约定（ComfyUI：`/interrupt` + 清队列；Tela：删排队任务 + 关启动窗口） | `skills/python-script-generator/references/cf-server-bootstrap.md`、`skills/python-script-generator/references/tela-engine.md` |
| 要实际生成视频且各段用不同 API | 按输入槽位与特殊能力选 API，列出 bool 开关意图与 LoRA 分类（加速类保留、特效类问用户是否关闭）；**只做提示词/编舞/设计、只要反推报告的任务跳过本项**；Tela 路线没有这一步 | `skills/python-script-generator/references/per-segment-api.md` |
| 要实际出片（图片/视频） | 按 P0–P7 推进，每阶段只做该阶段的事、只读列出的文件；**条件门只免工作流这一项**，素材路径、成片意图与结构参数在任何路线都必问 | `FIXED_PIPELINE.md` |
| 进入视频生成执行 | 按规范建任务目录树、`project.json`、一键启动脚本；任何阶段不得发明新文件名/新目录/新日志名；不设单独停止脚本（服务生命周期绑定启动窗口） | `PROJECT_SCAFFOLD.md` |
| 遇错 | 查「现象/根因/对策」；**命令本身没跑起来**（工具报沙箱或文件权限错误，不是脚本报错）属于环境问题：修好环境后原样重跑原命令，不允许因此跳过校验继续 | `TROUBLESHOOTING.md` |

> **开工前必须钉死的结构参数**：视点（客观 / 主观 / 混合）、每张参考图的角色、出场人物及各自是否入画、单段时长上限、是否实际出片。这些任一项改动都意味着导演计划与全部提示词返工，必须在写第一个镜头或第一段提示词前向用户确认；用户给的约束词有歧义时（例如「男主不出现」是否允许第一人称的手入画），把自己的解读列成明确问题。教训：先按「客观视点」写完 13 段提示词，用户改为「全程 POV」后导演计划与全部提示词重做。→ 完整口径见 `USER_INPUT_GUIDE.md §0.7`。
>
> **路线终点告知义务**：任何一条路线交付完（提示词、编舞设计、反推报告、分析报告），末尾必须有一节「进入下一阶段还缺什么」，逐项列出还缺的输入以及它解锁的阶段，并写成明确的问题等用户回答；禁止用「校准点」「待确认」之类的清单代替提问。教训：三集提示词交付后只列了「待确认」，没说出片还缺工作流、参考图路径与 project.json，用户只能反问「为什么没输出启动脚本」；用户四次说「图1 是女主」，没有一次被问「图1 是哪个文件」。→ 完整口径见 `EXPECTED_OUTPUT.md`「路线终点告知义务」。


> **视频执行强制决策门（DICI P0）**：dance/drama/motion_transfer 在整体导演设计后、实际构建前，必须按 [core/abstraction/README.md](core/abstraction/README.md#mandatory-video-decision-loop-dici-p0) 运行 capability discover、resolve、decisions-check，逐 Job 审查工作流、模型、采样、参考、音频、连续性、LoRA、后处理。禁止跳过、凭节点名称推断能力、伪造授权或拿旧解析结果继续执行。build 生成能力执行回执，run 校验回执。纯设计与提示词不要求执行回执。准备真实生成时，在草案能力发现后必须运行 `capability platform --project PROJECT`（CF 可指定 `--base-url`），筛选当前目标环境的可行组合；blocked 修复或重新选择，unknown 不得宣称已可运行。不准因此改变锁定引擎、自动下载或降低硬要求。平台报告不替代最终 Runner 检查。在最终技术选择前读取 `references/generation-strategy-guide.md` 与每 Job 的 `strategy_review`，按 `required_comparisons` 在现有 model/sampling 决策轴填写真实候选 ID 与取舍理由；不把未实测的动态/静态画风、步数或 LoRA 名称当视觉证据。

## 一、任务路线（先分流，再进对应路线）

**环境门通过后不直接汇报"环境就绪"就结束**：按 `skills/intent-router/references/routing-and-interaction.md` §意图引导 先确认用户意图——信号足够就直接分流，不足就引导式询问（只问当前缺的关键项，不抛固定问卷）。固定流程：`环境门检查 → 根 Skill 加载 → 用户意图引导 → 需求分析 → 必要信息补齐 → 工作流路由 → 素材确认 → 执行`。

```
AGENT_START_HERE → intent-router 判定任务类型
   ├─ story_seed     → story-developer（预路由，不是 mode）：一句话/人物/世界观/片段
   │                      → 创意诊断 → 2–3 个方向 → 一个关键问题 → 故事核心
   │                      → 无人值守时自答关键问题、选方向、记录假设与取舍
   │                      → 故事包 story/00-package.md（含路由记录）
   │                      → 小说 / 短剧剧本 / 互动故事方案
   │                      → 用户明确要做视频/Galgame 后，才回落到 drama / galgame
   ├─ dance          → 舞蹈创作全流程（见下方总流程）
   ├─ motion_transfer→ **N 个源视频全部反推 → 联合分析 → 统一迁移方案 →（仅存在实质歧义时）用户确认 → N 个迁移提示词 → 批量执行**（CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2`，由 `VHS_LoadVideo` 解码帧序列；默认工作流该加载节点 bypass，必须派生启用并验证后才算可用。Tela 用原生 `ref_video_N` 槽。源视频动作迁移与 AddGuide 连续镜头是两条线路，禁止互相冒充；禁止逐视频“反推一个就迁移一个”）
   ├─ drama          → novel-to-assets（有角色图库先做图库标记/选角 → 角色/场景/道具 + 剧情节段）→ drama-director（AI 原生导演规划，见下方短剧路线）→ 逐 Job H3
   ├─ image_only     → 图片视觉分析 → 按需调用 reference-mapper；不编舞、不出 H3、不生成
   ├─ galgame        → GALGAME_MODE.md + galgame-director/runtime → galgame.json + launcher
   │                      （不写 project.json、不调 run_all.py、不进舞蹈流程）
   └─ creative_os    → creative-orchestrator 总控：primary + supporting domains 判定
                          → Core 初始化与校验（user-contract / canon / reference / asset registry）
                          → 按路由表进领域导演 → 审批门 → 执行前三查 → 评审闭环
   ↓
DICI 能力交接：领域导演写 task/capability-requests.json
   → h3av capability resolve → task/capability-resolution.json（按锁定引擎投影条件能力）
   → h3av config generate 读取 resolution：hard_blocked / 引擎不一致直接失败，已选实现写入 source trace
   → 功能 Skill / 脚本按已登记实现执行（换实现不改导演文件）
   ↓
共享交付层：工作流分析或 Tela 模板选择（按需）→ 引擎服务启动（按需）→ Runner 执行（按需）→ 成片/交付
```

**每条路线产出后，脚本只查本路线产物的输出格式，不检查计划是否 approved**。故事开发不跑脚本门禁，也不存在故事 Schema；故事是否成立由创作判断与用户确认，交棒后由下游合同检查。**但交棒必须带 `story/00-package.md` 的路由记录与决策状态，不能只交最终文件。** **创作质量、导演判断和作品是否满意交一轮独立评审建议，脚本不判定、不阻断**。**禁止跨路线套用舞蹈流程的产物清单**。

**提示词文件名以 `task/build-config.json` 的 `scenes[].prompt_file` 为准**：dance / motion_transfer 是 `prompts/segNN.md`，drama 是 `prompts/jobNN.md`。`segNN.md` 不是跨路线通用名，短剧入口不得再写 `segNN.md`。

**可选开场英雄特写**：dance / drama 可在 `features.opening_hero_keyframe: true` 时启用导演式开场关键帧，判断与接线见 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md`。有参考图时保留身份、只重设计姿态/表情/构图；无参考图时先建立视觉身份锚点。生成图登记 `reference-map`，`native_keyframe` 由构建期自动写入该 Job 的 `first_frame` 并移出普通参考槽（只有模型 `first_frame_anchor: native` 且模板接住 `first_frame` 才允许），否则只能作为普通参考。后续 Job 不继承特写裁切和姿势。

**跨路线三条通用合同**（写提示词前必须满足）：素材职责表（`skills/reference-mapper/references/authority-and-asset-states.md` §1.5：控制对象/必须保留/禁止继承/生效范围）、案例继承边界（`references/reference-inheritance-contract.md`：只继承声明的维度）、矛盾诊断（`references/contradiction-audit.md`：六类冲突未解不得编译 final）。AI 行为合同在 `tests/cases.json`——它是行为回归合同，不证明生成结果。

**跨路线协作档位（执行 / 共同创作 / 自主策划，舞蹈、短剧、动作迁移通用）**：默认共同创作——AI 主动提案，关键创意、改编授权与源-目标映射由用户确认，专业细节不逐项请示；阶段/任务可临时覆盖且任务结束回收，用户 LOCKED 项只局部重开。档位不改变产物合同、`h3av` 门禁、评审非前置与外观授权轴；授权、缺失素材与生成确认在任何档位都不能省。分支矩阵、提问四态、切换话术与留痕见 `references/creative-collaboration-modes.md`。

### 舞蹈路线总流程（不可跳过、不可乱序）

```
完整导入（需求/参考图/音频/动作库完整原文/镜头知识同时在场）→ 导演构思（整支 MV 的视觉命题与镜头语法）→ 动作与镜头共同设计成一支完整的舞（不设预选清单）→ 全片镜头时间轴 → 剪辑与转场 → 合同检查 → 按生成段编译成 H3 提示词 → 导演审片
```

> **Segment 是生成窗口，Shot 是导演镜头，两者没有一一对应关系。** 一个生成段可以只有一个长镜头，也可以有多个镜头；一个镜头也可以跨过生成边界。是否切镜由导演决定，镜头数量与运动次数不是质量指标。舞蹈路线是 MV 导演系统：先想作品和观众，再想画面和镜头关系，最后才想摄影机怎么动（见 `skills/dance-director/references/directing-and-continuity.md` §2）。

舞蹈路线对应产物（设计阶段全部落盘到 `task/`，缺一不可进入 H3 提示词；G1/G2/G3 回执在提示词写完后补齐）：

> 阶段只按名字说，不用代号。动作库自带的 G0–G5、`HERO-01…08` 是**库的原编号**，跟本流程没关系，别混着用。
| 阶段 | 必读文件 | 必交产物 |
|---|---|---|
| 读需求与授权 | `USER_INPUT_GUIDE.md` §0.5 + §2 | 素材清单、角色/服装/空间约束、创作边界；仅实际生成时才验工作流 API |
| 听歌取拍点 | `skills/music-analysis/SKILL.md` | BPM/置信度/onset/乐句/歌词；无音频标 `music.status=unavailable`，禁止编造 |
| 导演构思 | `skills/dance-director/references/directing-and-continuity.md` §2 + Rev1.14 E/H/I/J 章 + 01 拍摄技巧总纲（按意图取用） | `task/art-direction.json`：视觉命题、观众体验、视觉母题、音乐戏剧结构、空间设计、镜头语法、剪辑语法、参考权责 |
| 导入与共同创作 | v2 按整舞需求回查 Rev.1.14 原文+ 音乐 + 人物/场景/服装 + 镜头知识 | 动作与镜头在同一次判断里互相推演，直接形成一支完整舞蹈的动作发展、舞句与镜头；声明用库的条目记入 `knowledge_trace.json`（**不设预选清单**，编号覆盖率不是质量指标） |
| 综合编舞 | `skills/dance-choreography/SKILL.md` | `task/dance-composition.json`（一支完整舞蹈的真实结果，编排唯一权威源；不是编号清单） |
| 全片镜头时间轴 | `skills/h3-camera-director/SKILL.md` | `task/storyboard.json`（Shot Timeline；每镜有观看目的、摄影设计与切镜理由，可与生成段多对一或跨段延续） |
| 定创意决策 | `references/creative-decisions.md` | `task/creative_decisions.json` |
| 合同自检（写提示词前必过） | `python scripts/h3av.py check --project <项目根> --stage design`（结构门，不判艺术） | 三态报告里 `CONTRACT_PASS` 才写提示词；缺 `dance-composition.json` / `storyboard.json`、storyboard 的 `shots` 为空时直接 BLOCKED；单镜头的艺术选择由导演与独立评审判断。ERROR 交 AI 修正后重跑，不替代创作 |
| 写提示词 | `skills/h3-multimodal-prompt/SKILL.md` | 按 `task/build-config.json` 的 `scenes.prompt_file` 落盘：dance `prompts/segNN.md`、drama `prompts/jobNN.md`（AI 整合写作：动作、音乐、人物、场景、摄影成一段完整表达；编号不进正文） |
| 提示词一致性审计（强制） | `core/quality/prompt-self-audit.md`（G1 由主窗口判定，舞蹈和短剧 G2/G3 必须由独立审查者仅审文字艺术性，无法执行时记 NOT_RUN） | `task/prompt-audit.md`：G1 设计就绪 + 每批 G2 + 全片 G3；回执必须含审计对象、审计依据、G1/G2/G3 结论；BLOCK/FIX 修复后重跑，未解决不得标 FINAL；未执行写 NOT_RUN，不得写 PASS；在 G1/G2/G3 正文记录实际审核对象、应用依据、未审范围与修复；无需步骤台账 |
| 导演审片（一轮建议） | `core/quality/director-stand.md` 的舞蹈导演台 + 导演构思 + 镜头时间轴 + 参考权责 + 全部段落提示词 | `task/art-review.md`：各审层答案 + 一张待改清单；不阻断，用户决定是否采纳。门禁另认 `task/reviews/receipt.json`（或 `skip.json`），prose 不是 receipt |
| 阶段门禁（合同+格式+G1/G2/G3 回执） | `python scripts/h3av.py check --project <项目根> --stage prompts` | 工具输出直接返回（每条 ERROR 带 Path/Reason/Action）；唯一持久化记录 `task/gate-status.json`；不手写 `prompt_audit.json`。`task/prompt-audit.md` 缺失、G1/G2/G3 未完成或仍有未解决 BLOCK/FIX 时不得 PASS |
| 排段出片 | `skills/video-segment-planner/SKILL.md` + `runner/run_all.py` | 段计划、工作流、成片 |

**评分不进流程**：艺术审核只给判断与待改清单，不给分数；旧的打分文档与 schema 已删除，不留历史分数。

**禁止**：跳过 听歌取拍点→艺术审核 直接写 H3 PROMPT；用摘要冒充原文；声明"参考了动作库"却给不出真实条目编号。

### 短剧路线总流程（AI 原生导演，2026-12 重构后）

> 按[节奏与兑现](skills/drama-director/references/short-drama-directing.md#节奏与兑现)落实整集风格。 镜头数由戏剧事件决定，不由剧本字数决定；固定机位、静默、慢节奏是合法的导演方案，不是缺陷。

`skills/drama-director/SKILL.md` 是剧本分析与 H3 提示词之间的独立导演规划层（AI-Native Drama Director）。三个概念分开：戏剧场景（Scene）、镜头（Shot）、生成任务（Job）。**一个 Job 可承载一个或多个真实镜头**；单窗容量由已锁定引擎决定（ComfyUI 当前工作流 15 秒；Tela single_pass 651 帧≈27.125 秒，更长走同一 Job 的 `windowed_long_video`（单 Job 可任意长，当前工程防呆上限 600 秒）），容量不是剪辑指标——装不下就在戏剧节点拆段或推迟次要信息，不加速、不缩短镜头、不加切点。

```
用户合同 → 导演命题 → 故事/观众建模 → 表演/调度/摄影/剪辑协同设计
        → Scene→Shot→Job 编译（Scene 权威七轨时间轴，含 sound_events 声音事件）
        → 一轮独立评审建议（不阻断）→ 逐 Job H3
```

若用户给出角色设计图库，进入导演前先做 `novel-to-assets` P0 选角：全库建可复用索引（图库根留一份）→ 按同题材池给小说角色选首选/备选与置信度 → 复制候选图到工程 `charNN/selected`。确认选角前设定卡只作选角与设计底稿、不写入参考绑定；确认后可按 `character_sheet` 设定板直接登记为身份参考（参考加载用；H3 提示词 Look Block 必须写清障句），需要单一干净视角时再图生图改出无字、无排版条、无分镜格的干净角色图。

四条业务线（舞蹈 / 短剧 / 动作迁移 / galgame）相同：AI 按 Skill 写完全部产物，**写作过程中不调用任何脚本**；但**阶段交付边界必须过统一入口门禁**——设计产物写完跑 `python scripts/h3av.py check --stage design`，提示词全部写完跑 `--stage prompts`，BLOCKED 按每条 ERROR 的 Path/Reason/Action 修复后重跑，**PASS 才算阶段完成**（格式层单独 PASS 不算，它不替代合同检查）。**出片后还要跑 `--stage final`**：没有 `task/reviews/receipt.json`（或用户明确 `skip.json`），文本 PASS 不得当成画面质量证明。环境自检属于执行流程，由 `runner/run_all.py --check` 在提交前执行；编译与执行另有 `h3av build` / `h3av run` 的前置门禁兜底。

### 执行范围与图片预演边界

| 执行范围 | 真实生图预演 | 引擎调用 |
|---|---|---|
| `design_only` / `prompts` | 不强制 | 不启动引擎；用户明确请求图片预览时按授权范围执行图片流程，需已有当前 `project.json`，不得把图片授权升格为视频生成授权 |
| `build` | 仅交付 build 时不强制；工程声明 `delivery_scope=generate` 时，短剧在 build 合同阶段即检查预演回执 | 构建脚本不自动启动引擎 |
| `generate` 短剧 | 构建后、视频生成前强制按 `IMAGE_GEN.md` 完成全部计划镜头真实预演与确认 | 经图片能力注册/适配层调用已选图片引擎 |
| `generate` 舞蹈 / Galgame | 按现有首帧决策 / 场景与立绘需求执行，不额外新增统一强制预演 | 按现有图片能力与授权 |

完整图片用途、尺寸、命令与引擎适配规则见 `IMAGE_GEN.md`；预演合同阻断只针对缺失、失效、过期、占位或未确认等产物事实，不属于作品艺术评审（见 `REVIEW_POLICY.md`）。导演在 Shot 上声明 `action_previsualization` 的复杂动作镜头，预演除镜头级静帧外还必须覆盖每个动作时刻，并在 `pack` 产出 Job 专用动作宫格（`action_montages`）；批准后该宫格须按 `role: action_storyboard` 登记进 reference-map 并进入实际 Picture 输入槽（缺失或未审阅报 `E_ACTION_REF_MISSING` / `E_ACTION_REF_INPUT` / `E_ACTION_REF_UNVERIFIED`）。预演静帧绑定导演内容指纹：只改参考编号/绑定位置时重新 `pack`（复用原渲染）并 `approve` 即可，动作/姿态/状态/场景/机位或身份参考图真的变化才须重渲。（普通文戏不写 `action_previsualization`，不增加额外负担。）动作时刻可声明 `state_ref`/`camera_ref` 与 `depends_on[{moment_id, inherit[]}]` 依赖 DAG（拒绝循环/未来依赖/未知 ID）；Hero 标签不强制动作宫格，安静 Hero 可只见单张。预演运行时承接只认 `entry`/`exit` 静帧，`hero` 或动作时刻静帧须项目显式 `storyboard_preview.allow_approximate_runtime_standin: true` 才可近似并记 `approximate: true`；多候选须 `--select N`，原生首尾帧追加为参考输入并写入收据，细节见 `IMAGE_GEN.md`。动作预演是跨路线共享合同（Dance / Drama / Motion Transfer / Galgame 的 Scene 均可声明 `action_previsualization`，`action`/`combat` 知识库可被四条路线按需选择：`combat` 为 L2 条件技法，`action` 为 L3 案例默认隔离，不进入默认导航；须项目 `knowledge_policy.select` 与镜头 `knowledge_refs` 显式选择），不按 route 名称开关；动作参考绑定按 `(Job, Shot, Moment, control, sha256)` 精确核对并覆盖全部必需动作节点。

> **长剧情的跨镜头连续性与局部返修（2026-12-20）**：预演以单张静帧为生成单位，永久资产（身份、服装、场景）每次重传；导演只在画面连续性确有风险时在 Shot 上声明 `visual_continuity`（上游静帧只按列出的维度被继承，剧情状态由 `blocking.state_timeline` 与状态资产承载，判断表见 `skills/drama-director/SKILL.md`）。每次渲染的提示词末尾由编译器追加不可关闭的参考权责块。**局部返修入口**：`render-all --resume --dry-run` 先看逐节点计划（reuse / rerender / reselect / pending），`render-all --resume` 只重渲变化的静帧及真正依赖它的下游（旧版本移入 `_superseded/`，失败或中断时旧版本与批准原样保留），`pack --per-page N` 重新分页不生图；上游变化后尚未重渲的下游会被 `pack` / `validate_manifest` 拒绝（`E_VISUAL_RENDER_STALE` / `E_VISUAL_DEPENDENCY_STALE`），不会悄悄通过。细节见 `IMAGE_GEN.md`「长剧情的跨镜头连续性」。真机画面效果尚未验证：首次使用前先在代表性段落做授权块开 / 关的同 seed 对照，并由用户看图确认。

> **短剧导演系统（2026-12-09）**：先判作品形态，画幅决定摄影语法（`episode_engine.format`）；多集项目先立系列故事引擎，单集按「开场建立期待 → 行动 → 升级 → 兑现 → 集尾」设计并追踪期待兑现；关键事件按 刺激→意图→策略→可见行为→对手反应→关系变化→观众认知 推导。**剪辑关系写在 Shot 之间（`edit_relation`），Job 边界不等于剪辑边界**——每个 Job 声明 `continuity_mode`，决定从上一 Job 继承什么、允许变什么。**字幕默认策略**：短剧始终交付无字幕母版，不要求 H3 绘制台词。字幕在定剪后显式处理。舞蹈与动作反推默认关闭。方法见 `skills/drama-director/references/short-drama-directing.md`。

| 阶段 | 必读文件 | 必交产物 |
|---|---|---|
| 角色图库选角（可选；用户给现成角色图库时） | `skills/novel-to-assets/references/character-library-casting.md` | 图库索引（图库根 + 工程 `charNN/` 各一份）、`charNN-cast-map.*`、`selected/` 候选副本；确认选角后再产出干净单图并登记权威参考 |
| 事实与权责 | `core/README.md` + `task/common/`（user-contract / canon / reference-registry） | 硬约束、Canon 事实、逐维参考权威 |
| 导演规划 | `skills/drama-director/SKILL.md`（执行卡及适用原文章节）+ `schemas/drama-plan-v2.schema.json` | `task/drama/drama-plan.json`（v2） |
| 独立评审（一轮建议） | `core/schemas/review-report.schema.json` | review-report/v2；只提建议，不写 approved 门，不阻断 |
| H3 编译 | `skills/h3-multimodal-prompt/references/drama.md` §9 | 逐 Job H3 提示词；可自由读取计划与上下文，无批准前置 |
| 提示词一致性审计（强制） | `core/quality/prompt-self-audit.md`（G1 主窗口；舞蹈/短剧 G2/G3 独立复核） | `task/prompt-audit.md`（G1/G2/G3 回执）；请求 `task/prompt-review-request.md`，不要写艺术评审的 `task/review-request.md`；BLOCK/FIX 修复后重跑，未执行/无独立能力见 `NOT_RUN`/`UNVERIFIED` 状态映射，不得写 PASS |
| 生成前真实分镜预演（按 scope） | `IMAGE_GEN.md`、上方 scope 表 | `delivery_scope=generate` 短剧在 `h3av build` 后完成全镜真实预演、纯图宫格、用户看图确认并 `approve` 签发 `task/storyboard-preview.json`；声明 `action_previsualization` 的复杂动作 Shot 还须完成动作时刻静帧、动作宫格登记为 `action_storyboard` 参考并进入模型输入槽；缺失/过期/丢镜/占位/未确认/动作参考未绑定由合同阻断，引擎经已注册图片适配层选择 |
| 阶段门禁（必过） | `python scripts/h3av.py check --project . --stage design`（计划写完）→ `--stage prompts`（提示词+G1/G2/G3 回执写完）→ `h3av build` → 完成真实分镜预演与确认 → `--stage build` | 合同层查产物存在/数量/命名 + JSON/Schema/时间码/标签位置；BLOCKED 修复重跑，PASS 才算阶段完成；`task/prompt-audit.md` 缺失或 G1/G2/G3 非 PASS 不得通过；`delivery_scope=generate` 的短剧 `task/storyboard-preview.json` 缺失/过期/未确认不得通过；N_* 与 NOTE 交 AI 判断 |

短剧只接受当前 `task/drama/drama-plan.json` 及对应 Schema；不再迁移旧计划或继承旧批准。拉片研究原文保留在 `research-archive/drama-lapian-research/`（按需参考，不是流程步骤）。

**禁止**：一个 Job 里重复声明同一真实镜头却当成两个镜头；把「电影感」「专业运镜」当硬性格式要求写进提示词；把规则原文或 `DR-*` 编号写进 H3 正文；对新任务产出 v1–v3 旧格式计划。**不再禁止**：未 approved 的计划写提示词——创作与评审不再互为前置。

## 二、知识使用协议

所有路线都先按 `references/agent-knowledge-use-protocol.md §0.0` 与 `references/KNOWLEDGE_INDEX.md` 确认知识分层与四态：L0/L1 按路线必读、L2 按镜头需求选择、L3 风格与案例默认隔离（`excluded`），明确需要时写入 `task/creative_context.json` 的 `knowledge_policy.select`（`exclude` / `exclude_layers` 可直接排除）；镜头 `knowledge_refs` 只声明该项目已授权的子集，单镜头只接收本镜声明的 L2/L3。优先级：用户要求与禁止项 ＞ 参考图权责与项目锁定 ＞ 当前场景/镜头导演意图 ＞ 已选 L3 风格 ＞ 已选 L2 技法 ＞ 历史案例建议。然后按 §0 决定读取范围：当前路线 Skill 与本单元必需物料完整覆盖；条件资料按需加载；定向回查只对读到的范围下结论；工具截断必须续读，未覆盖不得声称完整。`knowledge browse/search/context/check` 的 `--project` 路径会按策略解析四态并做事实检查（不判断艺术质量，也不能证明外部 AI 未读其他文件）。证据只写现有链路（`creative_context.sources[]`、`computed.source_integrity`、`gate_status`），不新建平行台账。

舞蹈 / 动作迁移 / 短剧另适用下面的三层证据与动作库规则；其他路线不因本节的 `knowledge_trace` 字段被强制套用动作库流程。

1. **完整导入作品素材**：完整音乐时间轴、歌词、人物与参考图、服装、场景、镜头意图、用户约束一起进入整支舞的创作判断。v2 按全片需求检索动作库，回读完整适用条目及相邻机制；目录、摘要只定位，不算使用原文。不把局部读取冒充全库理解。
2. **完整条目**：声明沿用库条目时，不能只看目录、编号、摘要或搜索片段——必须读取该条目的「入态/分解/H3/来源」全文；**只有 L3 原文才算「使用了库知识」**。原创连接、动作变奏与综合编排不需要冒充库条目。
3. **不设预选清单**：动作选用与编舞是同一次迭代创作，不先列候选表再往段落里拼。比较按需要发生；一个最合适的来源可以直接选用。
4. **知识溯源**：声明采用的库条目写入 `task/knowledge_trace.json`（模板见 `templates/knowledge-trace.template.json`）。溯源只核验实际声明引用的条目，编号覆盖率不是创作质量指标。

短剧路线（2026-12 重构后）不再有强制知识检索步骤：拉片原文归档在 `research-archive/drama-lapian-research/`，仅当导演存在明确未知问题时按需读取；采用时在 `technique_refs` 或 Decision 里留痕，规则原文与编号不进 H3 正文。

## 三、动作库是知识来源，创作由导演决定

**动作库（Rev1.14）的定位**：供 AI 阅读、理解、检索、选择、组合、改编和创作的知识来源。它不是动作白名单、固定套路、配额表或禁止清单。Dance MV 的正确工作方式是：按整舞需求定位并阅读完整适用动作原文 → AI 理解动作知识 → 根据本次全部素材选择合适的舞蹈素材 → AI 综合编成一支完整舞蹈 → 融合摄影、分镜、音乐与参考图 → 直接写出完整 H3 分段提示词。

**规则**：

1. **没有动作黑名单、次数上限或必用配方**：转圈、大跳、一字马、地板动作、定格、拉远等任何动作类别都可以用，也都可以不用；开场、副歌、高潮、收尾不强制或禁止某类动作。用户点名要的动作照做。
2. **没有数量预算**：旋转次数、Hero 数量、每段/每乐句动作数量都不设配额；"连续两段出现某类动作就必须换掉"不是规则。经验统计（如每 8 拍条数、转转负荷）只能作非强制参考，不进 PASS/FAIL、WARNING 或默认审美。
3. **动作可以重复、变奏、回归或保持原样**：脚本不要求跨段零重复，也不要求重复必须声明 `reprise_of`。`reprise_of` / `variation` / `reprise_reason` 是可选追溯字段；重复是否有效由独立 AI 艺术评审结合音乐和全片判断。
4. **L0/L1/L2 不是许可门**：它们只描述"沿用 / 改编 / 原创"的来源事实。普通原创衔接、动作变奏与组合是正常编舞，不需要额外授权；用户当前的创作要求和明确边界才是授权依据。
5. **只有声明用库的条目需要真实溯源**：声明 `chain` 的动作，编号、原文行号与引句必须与库一致；来源核对只输出事实报告（`CHAIN-UNKNOWN` / `SOURCE-LINE` / `SOURCE-QUOTE`），**不阻断写作**，由 AI 自行修正。不要求每一段、每个动作或每句 H3 动作短语都映射到库条目；原创与综合编排的动作直接写清身体机制并标 original / adapted。
6. **提示词由 AI 整合写作**：不是把库条目原文机械拼贴。`dance-composition.json`、`storyboard.json`、`knowledge_trace.json` 是支撑创作和追溯的中间产物，不得退化成动作编号台账；主要交付是完整舞蹈设计与可直接生成的完整 H3 prompts。
7. **段间交接**：分清三件事——舞蹈衔接（一个动作如何发展到下一舞句）、镜头与剪辑转场（摄影机如何改变观察对象、构图、焦点与信息）、生成交接（两个独立生成的视频如何保持身体状态与运动方向）。运镜「1:1 同步」指身体与摄影机共用一条时间轴并建立明确因果：摄影机可以提前准备、同步响应、延迟追随或有意锁定，不是「舞者动、摄像机同时动」，也不是逐动作触发相机。
   每段的四种权威分开：人物身份与服装、场景与视觉世界、当前动作起点（上一段真实尾帧或指定姿势图）、镜头与构图（只属于导演设计）。身份图不规定开场姿态，姿势图不规定身份；没有真实尾帧时不得仅凭文字声称已连续续接。
8. **诚实降级**：某风格知识缺失时，按通用编舞或原创衔接处理，在 trace 里标 `downgrade`，不得假称来自动作库。

## 四、缺知识即降级，格式/执行/评审分开

- 原文库不可访问 → 不得输出"已按 Rev.1.14 编舞"的最终稿，只能输出标注 `unverified_draft` 的草案。
- 格式不合法 → 指出文件、字段、时间码或标签位置，由 AI 修正；不评价作品好坏。
- 执行条件不足 → 由 `runner/run_all.py` 在提交前指出缺工作流、文件、模型或硬件；不修改导演创作。
- 创作不满意 → 独立评审只给一轮建议，用户决定是否采纳；不以分数或审核状态阻断生成。
- 成片已出 → 先跑 `python tools/film_review.py <video> --out review`，看 `contact-sheet.jpg` / `subtitle-band.jpg` 后再写成片结论；提示词检查不能代替看片（`references/film-review-policy.md`）。

## 五、脚本核不了的，靠制度

脚本只能核对字段、请求哈希、覆盖与结论枚举，不能证明 G2/G3 真由另一个会话或独立子代理审过：因此 G1 由主窗口判定，舞蹈/短剧 G2/G3 按 `core/quality/prompt-self-audit.md` 交宿主独立子代理/独立会话，无法调用记 `NOT_RUN`，已审但独立性无法验证记 `UNVERIFIED`；脚本只记录 `RECORDED_NOT_ATTESTED` 事实，不宣称独立性已证明。其他路线遵循根 Skill，自审不得冒充独立审计。禁止为此寻找其他 AI、CLI 或凭据。其余“说过=做过”的规则都由门禁与回归测试执行，跳过时工具会直接给出 Path / Reason / Action。

## 五·补、规则-执行对照表（每条规则配它的强制层）

规则写在权威文档里，这里只放「规则 → 谁强制」的索引；某条规则只出现在散文里、没有任何强制层，就是制度缺口。

| 规则（权威出处） | 强制层 |
|---|---|
| summary 的任务类型与规范一致 | G2 语义评审 |
| 开场是否清楚交代本段媒介与画风 | G2 语义评审 |
| detailed_description 信息足够、可执行；350–500 词仅作历史写作参考，短独白/静默镜头可更短 | 独立 AI 语义审查；无固定词数门禁 |
| 台词只能写在 `<d>[语言]...</d>` 内，禁裸引号（ref-en.txt §5.4/§6） | 机检 `E_DIALOGUE_NOT_IN_D` |
| 发声源必须用稳定 `(Sx)` 说话人 ID（ref-en.txt §5.4） | 机检 `E_SPEAKER_ID_MISSING` |
| 排除必要的身份、音色与场景复用后，检查跨 Job 是否机械复制无关内容 | G2 语义评审，不按重复词数判定 |
| 提示词审核：使用已有 G1/G2/G3 的实际审核证据、当前提示词集合哈希和阶段来源；不要求自填 DONE 台账。未执行不得写 PASS（`prompt-self-audit.md` §4.1） | `check_deliverables.py` 与 `reading_receipt.py`。语义判断由实际执行审查的当前 AI 或已有独立审查者完成 |
| 按阶段阅读合同读齐适用范围，用游标续读 | 回执只记录来源，核对实际产物是否应用 |
| 当前 AI 亲自审查，宿主有原生独立能力时按需复核 | 明示实际审核方式及权威来源 |
| 含人物参考图入库前必查画风与人脸完整性；不可作主体来源的降级为分镜板并显式弃用其人物特征（2026-12-14 翻车：白脸污染） | 制度：视觉核查提问清单；画面毒源靠出片验证兜底 |
| 协作档位、任务/阶段覆盖回收、创作锁定与局部重开（舞蹈/短剧/动作迁移，2026-12-14） | 制度：`references/creative-collaboration-modes.md`；无机检，开工复述当前档位与 LOCKED 项，靠 `creative_decisions.json` / `decisions.jsonl` 与各路线阶段产物留痕 |
| **AI Director 执行权限（2026-12-15）**：正式执行前须按当前阅读版本取得目标 Skill、适用依赖与任务知识单元；执行能力用能力目录/参数目录/Schema/工作流/源码判定，不得仅凭文档或节点存在宣称可用 | 制度（本文件 §五·执行权限）+ 机检：`h3av capability check --strict`、`h3av reading open --project P --stage 当前阶段`、`h3av check`；Sigma 以 `tools/sigma_schedule.py` 的实际图与参数绑定为准 |

### 五·执行权限（AI Director Execution Authority，强制）

AI Director 的职责是把用户目标翻译成专业创作与执行计划。做执行决定之前：

1. 完整读取被选中的领域 Skill；
2. 解析并加载全部必读依赖；
3. 加载任务需要的完整知识单元；
4. 检查相关能力契约；
5. 检查真实工作流与脚本支持；
6. 区分 `available` / `available_after_derivation`（本仓库 DICI 四维：`technical/evidence/executable/policy` 的 ready / needs_derivation）/ `unavailable` / `unknown`。

**不得仅凭文档推断执行能力。** 对每个执行请求：

1. 用抽象能力 ID 表达用户意图；
2. 对能力目录解析请求；
3. 映射到受支持的工作流参数；
4. 通过指定脚本生成配置（`h3av config generate`）；
5. 校验生成的配置；
6. 核对最终工作流真含目标改动；
7. 记录证据与执行状态。

**下列情况一律不得宣称能力可用**：工作流里存在某节点；某 Markdown 提到它；模板注释写了推荐值；参数名出现在配置里。能力未知时查实现；不支持时说明限制，不得静默替换成别的行为。

典型案例（2026-12-15）：工作流注释写有高/低动态 Sigma 方案，但真实图中无对应节点值且控制变量 `#161` 同时控制模型/LoRA 路线——只登记为结构证据，`sampling.sigma_schedule` 保持 `needs_derivation`，只覆盖当前路径参数、不切换路径。证据见 `audit/ai-director-capability-audit/`。

## 六、首读检查清单（回答前自检）
- [ ] 我读过本文件了吗？（所有路线都要读 `references/agent-knowledge-use-protocol.md` 的 §0 通用读取规则；舞蹈 / 动作迁移 / 短剧还要读 §1–§5 的三层证据与 trace 部分）
- [ ] 我能列出本次用到的每一条动作链的编号与来源曲吗？
- [ ] 同一 chain 的复用与变奏是否说明，是否误重复登记？
- [ ] 每个镜头都答得出「为什么此刻要看这个」吗？段内切镜各有理由，跨生成边界的同一镜头两边机位一致吗？（**不以「每段一个运镜」为标准**：Segment 是生成窗口，Shot 是导演镜头，一段可以一镜到底也可以多个镜头）
- [ ] 原创与改编动作是否写清身体机制及 original/adapted，声明 chain 时是否核对来源？
- [ ] 短剧：进入 `drama-director` 前，`story/00-package.md` 是否存在，且带路由记录与决策状态？只有一句话/角色图时是不是先退回 `story-developer`？
- [ ] 每个镜头都答得出「删掉它，观众会失去什么」吗？装不下的内容是拆段或推迟了，还是被压缩塞进去了？
- [ ] 这次交付的末尾写清「进入下一阶段还缺什么」了吗？每一项都写成了明确的问题、而不是「待确认」清单吗？
- [ ] 本次协作档位（默认共同创作）和用户 LOCKED 项复述了吗？局部修改是否只重开受影响阶段，而不是重做整支舞、整集戏或整套迁移？
- [ ] 进了执行路线的话：先写 `task/model-plan.json`（每 Job 的模型路线与理由），再写 `task/build-config.json`；没有手改 `task/build.py`、`run_all.py` 或 `project.json`？
- [ ] 要实际出片的话：先按创作需求做过任务能力匹配了吗？引擎是由 AI 根据画面要求与本机能力选定、而不是抛给用户选的吗？引擎是 Tela 时，`python tools/tela_env.py check` 的缺失清单给用户看过并得到明确同意了吗（没同意就不下载）？P4 摘要里写了引擎、Tela 模板名、checkpoint / 量化 / LoRA 文件名与通道吗？
- [ ] 仓库目录里有没有留下临时脚本、补丁、报告，或用户的原始剧本与字幕？它们应在会话工作区；提交前是否逐项核对过 `git status`？
