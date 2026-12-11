---
name: intent-router
description: Classify user intent into dance / drama / motion_transfer / galgame / image_only before any artifact is generated. Video intents write mode into project.json; galgame uses a standalone galgame.json with a zero-dependency launcher. For video that will actually render, also settle the execution engine (ComfyUI or Tela). Use as the first step of the unified H3 AutoVideo pipeline.
---

# intent-router —— 意图自动判断（统一包第一步）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

AI 在生成任何产物前先读用户输入，判定 `mode`，写进 `project.json`。

> 用户说“连贯 / 不要断 / 跟着走 / 换成我的人”时，先按 `references/user-intent-to-director.md` 把自然语言拆成动作、镜头、剪辑、身份、场景与执行能力，**禁止直接映射到 AddGuide、Ref2VA 或某个工作流**。

## 意图引导（环境门之后的必经环节）

**先判断用户意图是否已经明确**，再决定是直接路由还是引导：

- 用户已给出足够信号（明确说要做舞蹈 / 短剧 / 反推 / 互动小说，或已给出对应素材）→ **直接进入下方判定表**，不要再问"你想做什么"。
- 信号不足或冲突 → **引导式询问**，不猜测、不抛固定问卷、**只问当前真正缺的关键项**。用户已经给过的信息直接采用，不重复索取。

引导时按能力范围给出可选方向（不是必选项）：

| 方向 | 一句话说明 | 最少需要的输入 |
|---|---|---|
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
| 小说/故事文本 + 角色/场景/道具诉求；无音乐 | `drama` | novel-to-assets（资产 + 剧情节段）→ 图工作流出资产 → drama-director（AI 原生导演规划 → `task/drama/drama-plan.json`）→ 逐 Job H3 → 视频工作流逐段出片 → 合成 |
| 图片 + 音乐/歌词 + 舞蹈/卡点/编舞/运镜 | `dance` | music-analysis → dance-director/choreography/camera → 逐段 H3 → 视频工作流 → 合成 |
| **用户提供参考视频 + 要反推/迁移/复刻/换人/只换角色不改动作** | **`motion_transfer`** | **video-reverse（反推七铁律+五通道）→ 全部 N 个源视频逐个反推 → 联合分析（跨视频动作连续关系、入口/出口、统一动作序列）→ 统一迁移方案 →（仅在存在实质歧义时）用户确认 → 一次性生成 N 个迁移提示词 → 批量执行。禁止"反推 Video1→迁移 Video1→反推 Video2"；执行引擎与能力在写迁移提示词前确认：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2` 输入，上游 `VHS_LoadVideo` 把视频解码成 IMAGE 帧序列送入；默认工作流该加载节点是 `mode=4` bypass，必须在派生工作流里启用、接线并通过预检后才算可用，不能把默认状态当成已接通；Tela 用 `ref_video_N` 原生视频槽。两者输入机制不同（帧序列 vs 视频文件），不宣称完全等价；只有证据确认当前路径不可用时，才走关键帧+文字重构的显式降级** |
| 小说改编 + 音乐/歌词 | `drama`，段计划叠加 beats/字位 | 资产照出；卡点进段 prompt；镜头设计同样先走 `drama-director`（不出图像分镜） |
| 只有图片，无音乐无小说 | `drama`（纯资产+短片） | 只做角色/场景/道具与段 |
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

- 无论哪种意图，**都不生成图像分镜**（宫格、关键帧图、视觉分镜图）。唯一的文字镜头设计在 drama：`mode=drama` 走 `skills/drama-director/SKILL.md` 产出 `task/drama/drama-plan.json`（导演命题 / 故事模型 / Scene 权威七轨时间轴，Job 默认一镜、可承载多镜），随后直接进入 H3 提示词；**结构门、独立评审、approved 都不是写作前置**。
- drama 的资产必须落三类：`character` / `scene` / `prop`；每类独立自包含 prompt。
- dance 的歌词可有可无：无歌词不编造，无音乐不编造 BPM。
- **motion_transfer 的反推先完整做完，再判断是否需要用户确认**：源视频动作/时间/不对称结尾理解错会全片错，所以先完成 N 份反推 + 联合分析；**只有存在会实质改变迁移结果的歧义（如身份、动作归属、结尾处理无法从素材判定）时，才向用户确认**，不做固定 150–300 字复述仪式。没有歧义时直接编译迁移提示词。
- motion_transfer 每段 ≤15s、段内时钟从 00:00；参考视频注入按最终工程引擎和实际工作流：Tela 用 `ref_video_N` 原生槽；CF 走 `VHS_LoadVideo → ref_videos` 帧序列，默认工作流该节点 bypass，必须在派生副本启用并验证接线，未验证前不得宣称 guide 迁移可用；只有证据确认不可用时才降级为关键帧 + 文字重构。
- 判断结果必须显式落 `project.json.mode`（Runner 另有素材特征兜底推断，但不能代替 AI 判断）；**galgame 例外：用独立 `galgame.json`，不伪造 project.json**；**creative_os 例外：用共享 Core 的 `creative_project.json`，不伪造 project.json**。
- `creative_os` 与单领域 mode 不互斥：Core 项目里的每个领域任务仍按上表进入对应领域导演；`creative_os` 只接管项目层（合同/路由/审批/状态），不接管领域创作。
- galgame 是「读故事 + 点选分支 + 存档」的体验，不是短剧换 UI：不出视频分镜、不执行 H3 视频工作流、不要求用户接触节点 ID；无小说原文不编造剧情，无 ComfyUI 工作流仍要能纯文本运行。
- galgame 若用户要「先看 UI 效果」，用 `--mock-images` 生成可辨识占位图（标准库 PNG，不开 ComfyUI），菜单会标注模拟模式。

## 执行引擎判定（第二步，仅视频意图且要实际出片时）

意图判定之后、任何素材分析之前，视频任务还要定**由谁执行**。结果写进 `project.json` 的 `"engine"`（具体引擎，不允许留 `auto`），由构建配置的 `engine` 透传。

**先任务能力，后引擎偏好**：从用户话里提取本次必须满足的能力（普通 Ref2VA、源视频动作参考、超过 15 秒真正不中断镜头、多节点后处理等），对照 `compiled-execution-context/v1` 的事实看 Tela / ComfyUI 谁能满足。Tela-first 只是普通生成时的默认偏好，不能覆盖创作需求：真正不中断长镜头当前只有 ComfyUI 的 AddGuide 路径，必须在建工程时显式选 ComfyUI 并派生验证，不能先接受 Tela 再在构建期失败。引擎判断属于 AI 的内部调度，不向用户提问“选 ComfyUI 还是 Tela”。

| 用户信号 / 任务能力 | engine | 后续差别 |
|---|---|---|
| 用户明说「用 Tela / tela」，或配置 `engine_policy.preference=tela` | `tela` | 不索取工作流；选包内模板 `templates/tela/`。**build 时仍要过四道门**：能验证且任一门失败就路由失败，不静默改 ComfyUI；`H3AV_DISABLE_TELA_PROBE=1` 时按“无法验证”放行并留 warning |
| 用户明说「用 ComfyUI」，或给了自己的 API 工作流 | `comfyui` | 走工作流分析与映射（本文件其余各节） |
| 任务要求同一不中断镜头且总时长 >15 秒（真正长镜头），或需要多节点后处理 | `comfyui` | 即使 Tela 四门全过也不能选 Tela；派生续接分支、验证 AddGuide 接线后再生成 |
| 任务只需要普通 Ref2VA / 源视频动作参考，且四道能力门全过 | `tela` | 告知用户「本机能力满足，按 Tela 建」；权限、权重下载确认门不变 |
| 没说，能力门未过（AMD / 无 CUDA / sm_75/80 / 缺权重 / 缺模板），ComfyUI 可用 | `comfyui` | 告知用户没过的门（例如「AMD 显卡不受 Tela 支持」），按 ComfyUI 走 |
| 没说，两种都不可用 | **停下说明限制** | 用通俗语言说明缺什么、可选替代；只有安装下载或创作结果实质取舍才问用户，不要求用户理解引擎 |

- 任务能力判断只决定“谁更适合本次创作”，不重写 P7/P8 的路由合同；`project create --engine comfyui` 可以显式落 CF。
- 不得为了让 Tela 可用而删掉“同一不中断镜头”等创作要求；无法满足时先评估其他实现，再说明损失。

- 路由只发生在建工程时：`project create` 把结论写死成 `engine` + `engine_route`；配置里写 `engine: auto` 表示每次构建重新过能力门，构建后仍然落成具体引擎。已有工程没写 `engine` 时保留 `project.json.engine`（`existing_project`），不重新路由；要换引擎用 `project engine refresh`，默认只报告，`--yes` 确认才改。
- 权重缺失不允许在生成期静默回退 ComfyUI：路由阶段可以选 ComfyUI，引擎定了之后再缺权重就是硬失败。

- 只要提示词 / 设计 / 反推报告、`image_only`、Galgame 纯文本 → **不判引擎、不探测、不启动任何引擎**。
- `galgame` 永远不需要引擎判定（它不调 Runner）；Galgame 的后台生图与 `tools/gen_image.py` 只走 ComfyUI。
- 引擎没定之前不下载、不安装任何东西；定成 Tela 后的权重下载仍要过 `FIXED_PIPELINE.md` P1 的确认门。
- 两种引擎的模板不能混用：`engine=tela` 的任务里出现 ComfyUI 工作流（或反过来）会被构建与 Runner 直接拒绝。

