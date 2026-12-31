# 能力分类

能力目录先分六组，但**分类不是六个新的大 Skill**。一个功能 Skill 可以实现多个能力；一个能力也可以有多个实现。

## 0. 能力发现与语义归属

目录条目的字段分工：`id`/`summary`/`owner_skills`/`produces` 在 `core/abstraction/capability-catalog.json`（`summary` 写一句创作价值与适用问题，不塞十几维元数据）；详细使用条件、不适用条件与组合方式在所属 Owner `SKILL.md`；实际资源消耗与引擎技术局限在能力实现信息与实测记录；执行接口在现有 CLI。

发现路径固定为四层导航，不用自然语言关键词替导演选能力：
1. **领域与问题**：`creative_call`（即 `knowledge browse --brief`）返回精简 `domains` 概览（创作领域 → 可解决问题 `problems`，不带全量 ID 数组）；`stage_opportunities` / `compact_navigation`（`task advance` 工程内）返回带 `capability_ids` 的 `domains`。统一用 `python scripts/h3av.py capability list --domain "<领域名>"` 按需展开某一领域的候选 ID、`summary` 与 `owner_skills`。
   候选分组只由现有元数据推导：`route-units.json` 的路线 Skill 决定本路线专业能力；目录 `category`、`owner_skills`、Skill `type` 区分跨域专业能力（其他导演/功能专家）与执行实现选项；路线专属运行时与 H3 模式只对拥有其 Skill 的路线显示。Python 不再维护能力 ID 白名单。`stage_opportunities` 的分组规则只决定候选在导航中的归类，不判断艺术路线、不替导演排程或分配团队。Provider 选择同样读取能力目录的实现与 adapter 特征（如 `audio_implementation`），新增同类 TTS/音乐/音效实现只需登记目录，不改导演流程或专业 Skill 的艺术规则；新增完全不同的后端仍需对应适配实现与执行能力，目录可选不等于后端可插拔或本机已验证可用。
2. **候选摘要**：按候选 `id` 在能力目录读 `summary`、`produces` 与 `owner_skills`。
3. **专业用法**：打开 `owner_skills` 的 `SKILL.md` 阅读使用与不适用条件、组合方式；`references/KNOWLEDGE_INDEX.md` §0 提供「创作问题 → 专业章节」入口，可用 `knowledge chapter` 直接取原文。
4. **技术核对**：选定能力 ID 后用 `python scripts/h3av.py capability list --id <ID>` 查实现与就绪状态，或传给 `knowledge browse --brief ... --use <ID>` 做存在性、实现可用性、`conflicts_with`、非工程自动派生的 `requires_capabilities`、`fallback_capability` 与音频 provider 技术核对。未给 `--use` 时只给导航；艺术适用性交由 AI 导演判断。

## 1. 创作与导演能力

故事构思、剧本开发、舞蹈动作链、表演与微表情、摄影/镜头/剪辑、音乐节奏、空间调度、参考视频反推、分段规划。

这类能力的产物是**创作计划**，不是执行配置。它们回答“观众看到什么”，不回答“哪个节点接哪张图”。

## 2. 资产与视觉生成能力

资产盘点、人物身份锚点、场景空镜、道具锚点、导演式英雄特写开场、姿态关键帧、图片重绘、图片分析。

这类能力可以产生真实文件，但必须同时登记到 `project.assets[]`、`reference-map` 和段级输入。生成图片是付费动作，执行前要用户明确同意。

## 3. 参考与连续性能力

身份/服装绑定、场景权威、多参考映射、身体姿态交接、硬首尾帧、原生时间码关键帧、视频动作参考、真正连续长镜头。

这类能力决定“参考图控制什么、不控制什么”。普通 `<Picture N>` 只是软参考；只有模型和引擎真正接住 `first_frame`，才能叫硬首帧。

**引擎投影**：`video.condition.*` 是引擎相关能力。解析时必须读工程锁定的引擎与 `continuity_capabilities` 事实：同一能力在 ComfyUI 下可能 `image_keyframe` 不可用，在 Tela 下可用。没有引擎事实或没有连续性事实时返回 `unknown`（`engine_unverified` / `engine_capability_unverified`），不能当成引擎中立的 `satisfied`。

## 4. 模型与生成能力

模型路线选择、Checkpoint 与 Adapter 组合、LoRA 兼容、采样参数、图片/视频/音频条件输入、分段与窗口化生成。

模型 Profile 回答“某个路线能做什么”；`model-plan` 回答“这个 Job 选哪条路线”。**路线由 AI 导演选，脚本只校验并编译 model-plan**，不替导演做选择。DICI 只引用它们，不把模型字段塞进导演请求。Galgame 运行时是交互交付能力，登记为 `execution.galgame_runtime`，不属于视频生成，也不调用 Runner。

## 5. 后期与交付能力

SRT/ASS、字幕烧录、视频合并、超分、音画对齐、交付格式与文件整理。

这些能力在视频生成之后执行，但不能被当成“画面问题”的修复手段。超分不能补回不存在的细节。

能力目录登记回答“有哪些实现、支持哪些条件、验证到哪一级”，不等于某次生成必然按意图执行。确定性媒体执行、真实模型条件、提示词软引导与导演意图的承诺边界见 [core/quality/README.md](../../core/quality/README.md)「实现层级」。

## 6. 审查与修复能力

H3 提示词结构、参考权责、人物一致性、时间轴/动作矛盾、成片质量、失败原因定位与定点修复。

审查能力必须能在失败时指出**缺哪一项能力**，而不是只给一个“失败”。`review.final_film` 只做切点、联系表、字幕行宽/CPS 等技术审查；观众效果是否达到仍由导演/用户看片判断，不能用一个技术审查冒充语义验收。

## 命名规则

能力 ID 使用 `领域.动作` 的小写点分形式：

- `creative.dance_choreography`
- `visual.opening_hero_keyframe`
- `video.condition.first_frame`
- `model.route_selection`
- `post.subtitle`
- `review.asset_chain`

ID 一旦进入目录就稳定；新增实现不改变 ID，新增能力才增加 ID。
