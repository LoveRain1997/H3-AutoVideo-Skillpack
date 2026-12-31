---
name: galgame-director
description: Adapt a complete story into a playable Ren'Py visual novel with authoritative canon, route graph, Ren'Py script and continuity-safe asset bindings; Ren'Py is the default native project format, runtime engine and delivery standard.
---

# 视觉小说导演

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


新建 scene_anchor / background 使用 [资产导演](../asset-art-director/SKILL.md) 的横屏场景规格。核对人物层、对话框遮挡、跨节点房间状态和变体光向。已有图与角色立绘分别保留原权责。

## 阶段执行卡

按[互动写作指引](../../references/writing-anti-ai-slop.md) §2 试读相邻节点。角色回话和选项只用当前分支已知的信息，按钮、旁白与内心独白各用适合的口吻。

按 `task.director_decisions` 先决定分支带来的信息、人物与资产变化，汇合时保留仍然生效的差异——尤其是跨分支长期人物状态（关系亲疏与知情范围、未愈伤势、服装换穿与破损、持有道具）和场景持续状态；汇合后每个可达节点的立绘变体、服装参考与台词称呼都从该节点实际继承的状态派生，不因路线合流自动复位到初始默认状态。按 `task.creative_exploration.practice` 指向的路线与节点设计原文推演选择的后果（正文用 `task.commands.read_source` 或 `advance --details` 读取）。写图像提示词前用 `task.commands.scene_context` 按场景 ID 查看人物、地点、分支节点和资产，以资产 ID 对照母稿，不能用场景编号猜资产。

1. 接收完整小说、剧本或互动故事方案；只有种子先走 story-developer。以整个章节/剧情弧为单位，完整理解人物、关系、事件和世界，保留原文事实与改编授权，不把玩家选择当无后果菜单。
2. 建立唯一 Canon 事实账本（已有共享 Core 时复用），在 `task/galgame/story-master.json` 组织 source_canon、adaptation_policy、character_bible、world_scene_bible、route_graph、node_script、visual_asset_plan、image_prompts；这些是同一次反复推演的设计内容，不是相互割裂的审批步骤。导入已有 Ren'Py 先走现有转换入口，不能冒充已完成 Canon。
3. 用玩家目标、选择后果、路线因果、角色状态、节奏和结局反推节点。修改任意分支时同步检查其他受影响设定、伏笔、资产和结局。冻结后只按母稿拆节点，不偷偷改变剧情。
4. 按 [asset-preparation.md](references/asset-preparation.md) 准备身份/场景锚点，视觉权责和已确认素材优先；图片生成需用户同意，不因设计或纯文本交付强制启用。可预生成的图片按实际可达节点、指纹和选中路线去重，不无限生成所有分支。未生成资产如实标 pending。
5. 交付三份互相对应但不重复的文件：`task/galgame/story-master.json`（故事/角色/分支/场景/资产计划的设计母稿）、`task/galgame/assets.json`（资产台账：资产 ID、`file`、`prompt`、母版/变体链与图片生成配置，格式 `galgame-assets/v1`）、Ren'Py 原生工程 `game/*.rpy`（`script.rpy` 等：label/scene/show/menu/voice/jump；`game/characters.rpy` 定义 `Character(...)`）与 `prompts/sceneNN.md`、适用图片工作流与 `game/images/` 资产。**Ren'Py 是默认原生工程格式、运行引擎与最终交付标准**。不另写 task/story-master.md 直译投影；设计只认一份 story-master，禁止再写互相冲突的独立路线图或人物账本。需要核对节点表情/立绘/背景状态与分支连续性时运行 `python tools/galgame_visual_plan.py <project> --write`，它只从 story-master + assets.json + game/script.rpy 派生出只读 `task/galgame/visual-plan.json`，不构成第二份创作母稿。
6. 走 h3av check --stage design / prompts 与既有 Galgame 校验、独立艺术审核。工程自检与运行验证：`h3av galgame check --project P`（.rpy 结构 + 资产台账 + 引用链）、`h3av galgame lint --project P`（Ren'Py SDK `lint --error-code`）、`h3av galgame run --project P`；发行包与 Web 构建为 `h3av galgame build` / `web-build`。未实际 lint/运行不能称可玩或已导出通过。Galgame 不走 H3 build/run，不创建伪 project.json，不使用视频引擎锁。

## 成品边界

Galgame 的原生成品是 Ren'Py 工程（`game/` 目录 + `.rpy` 剧本 + `game/images/` 等资产），由 Ren'Py 引擎负责运行、存档（引擎自带）、UI 与发行包。纯文本任务可在设计/剧本阶段交付，不自动生成图片。**不再提供自研本地 Python 服务、单文件 HTML 播放器或 HTML 模板**；需要 Web 版本时用 `h3av galgame web-build` 调 Ren'Py 官方 `web_build`（产物需 HTTP 托管），不另写 HTML/CSS/JS。模板起点见 `examples/galgame/`，Ren'Py 默认 GUI 脚手架见 `templates/galgame-renpy/`，整体流程见 `GALGAME_MODE.md`。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/story-and-workflow.md](references/story-and-workflow.md) | 上游故事、整弧创作、Ren'Py 转换流程 |
| [references/asset-preparation.md](references/asset-preparation.md) | 锚点、导入 Ren'Py、模板与前置视觉资产 |
| [references/canon-and-routes.md](references/canon-and-routes.md) | 原文事实、改编授权、路线分支与节点节奏 |
| [references/visual-assets-and-delivery.md](references/visual-assets-and-delivery.md) | 视觉资产、预生成、最终交付及质量门 |

已有工程先用 `task advance P --json` 确认范围，按 recovery 和 sources 恢复剧情母稿与当前依据。设计完成后使用 `check --project P --stage prompts` 核对素材提示词。交付可视版本时，`check --project P --stage build` 复核 `task/galgame/assets.json`、`game/*.rpy`、图片完整性与母版引用，运行验证用 `h3av galgame lint/run`。`reading plan --skill galgame-director` 查询清单，`reading page --skill galgame-director --path PATH --outline` 定位并按行续读；无需视频工程。未建工程时可直接打开上表文件。核心卡不是完整专业知识；当前视频路线按需读取适用原文。

## 能力交接（DICI）

Galgame 的路线节点、分支与演出计划仍由本 Skill 负责（设计母稿 story-master → 资产台账 assets.json → Ren'Py 脚本）；需要背景图、角色立绘、场景变体或配音等能力时，写 `task/capability-requests.json` 并走 `python scripts/h3av.py capability resolve`。声音能力按通用 ID 声明而非绑定具体引擎：角色配音用 `audio.voice_generation`（引擎与 provider/model 选项由能力目录与音频适配层解析，角色音色锁定与单句情绪表演分离——先锁角色 base 音色，再按节点写情绪/语速指令），背景音乐用 `audio.music_generation`（已有音乐素材直接登记复用，不重复生成），环境声与事件音效用 `audio.sfx_generation`，裁剪对齐与响度用 `audio.audio_processing`，语音修复用 `audio.speech_restoration`，录音转写与说话人分段用 `audio.transcription`，对白/音乐/音效或歌曲六轨拆分用 `audio.source_separation`，换声与歌声转音色用 `audio.voice_conversion`，音乐扒谱用 `audio.score_transcription`（Galgame 角色配音与 BGM/SFX 的生成、登记、绑定、试听队列规则见 [声音导演 §0.1](../drama-director/references/audio-direction.md)）。角色配音的落地执行统一按 [GALGAME_MODE「角色配音」](../../GALGAME_MODE.md#角色配音voice-语句与官方批处理)：在 Ren'Py 脚本台词前写 `voice "audio/voice/<file>.wav"`（路径相对 `game/`）、配置 `task/galgame/voice-map.json` 并调官方 `h3av audio galgame-voice` 预览/批量合成，产物直接落 `game/` 内对应路径，由 Ren'Py 原生播放，不在项目里自写配音播放包装脚本。视觉小说不因调用 DICI 就强制进入 H3 视频工程，也不把 `project.json`、Tela/CF 节点或模型路线写进 `task/galgame/assets.json`。

共享执行合同：进入图片/配音批处理时，实际素材统一登记 `assets/manifest.json`（`h3av assets add`）并由 `asset_id` 引用；Galgame 不走 H3 视频构建/运行，不套用 `postprocess.trim_to_target`；其图片/配音与交互分支按自身实际素材时长和剧情节点验收。视觉审核按作品类型定重点，不套统一时间容差，未实际看图必须标记视觉未执行，不自动判通过。

局部返修保留分支节点（`.rpy` label）身份，按实际路径检查进入状态和返回状态。共享环境声随场景状态续播，回访节点避免重复触发一次性音效。可借用短剧返修分流记录证据，运行时仍按交互分支验收，不把多结局拼成线性成片。

场景音乐按根目录 references/ace-music.md 选取或制作，在 Ren'Py 脚本里用 `play music "audio/<file>.ogg"` 随场景切换。
