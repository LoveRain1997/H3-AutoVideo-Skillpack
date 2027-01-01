# H3 prompt reference — foundations

> 原文按原章节号保留；跨章节引用查 [核心入口的章节表](../SKILL.md)。未加链接的仓库相对路径以 Skillpack 根目录为准。


> **阶段推进（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 日常用 `python scripts/h3av.py task advance <项目根> --json` 推进。
> 检查含合同层（上游产物存在/数量/schema/引用/新鲜度）与格式层（E_* 编号/时间码/字段族/标签）。BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，`N_*` 是提示不是修复令，`NOT_RUN` 是依赖缺失；PASS 才能宣布阶段完成，格式层单独 PASS 不算。
# Skill: H3 Multimodal Prompt Writing (Dance & Drama)

## 阶段执行卡

逐 Job 对照设计、参考职责、时长和实际输入槽位。按需查阅当前模式的规则与示例。


> 四个时点，不要把脚本检查混进创作循环：**设计过程中**不跑脚本干预创作；**设计交付**交给 `task advance` 自动检查；**提示词编写**由主窗口创作主体完成，按要求自查，不跑准入脚本；**提示词交付**再交给 `task advance` 检查 prompts 合同与格式。格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；实际生成另走 `h3av run` 执行前门禁。评审按仓库根 `REVIEW_POLICY.md` 与 `core/quality/review-protocol.md`：独立艺术总监评审只有 `BLOCKER`/达阻断标准的 `MAJOR` 阻断，其余为建议。

> 写作问题见[落笔提示](../../../core/quality/prompt-self-audit.md)。独立文字评审按需调用。

## 短剧 Job 生成与独立审核

按 [短剧创作契约](../../../references/drama-creative-contract.md) 准备原文、人物资产、技法依据与验收标准。新短剧由当前 AI 直接读取完整 Job 上下文并写作，按需交宿主原生独立子代理/独立会话审核；`tools/drama_session.py` 仅保留为明确授权的外部实验，不是正常工作流（见本 Skill 入口）。G7 在 Scene 台词事件上标注同步关系，G8 关联人物、摄影和构图，固定机位与有触发的复合路径均可。成片审核只用对应真实音视频，缺片记 NOT_RUN。独立评审保留证据，风格建议不扣结构分。

## Goal
Write each segment as one complete H3 prompt from the integrated choreography, camera, reference and audio design. For `mode=drama`, write each Job's prompt from the director manuscript and the minimal execution plan. Both use the correct official video-generation mode.

## 0. 写作前置：素材在场，不是门

没有脚本门。开始写之前只需确认三件事在上下文里：本路线 Skill 与知识已读、母稿/设计产物已形成、用户约束与引擎能力已知。缺哪样就去补哪样，**不跑 `gate.py` 换 PASS**。

写之前不跑准入脚本、不等 PASS，但**写完必须交给推进入口检查**：`python scripts/h3av.py task advance <项目根> --json`。它自动按产物合同查存在/数量/命名，再报段数、段号、时长、版本、字段族、时间码与标签位置；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成——格式层单独 PASS 不算。母稿与每段应带同一个 `version:`；混版按报告修改，不判定作品失败。

两条路线的写作方式不同：

- **Dance 路线——导演整合写作。** 每段 prompt 由 AI 从导演母稿（`task/director-manuscript.md`，整支舞的整合编舞与镜头设计）、`storyboard.json`（最小执行时间轴）、音乐时间轴与参考图出发写成一段完整连贯的 H3 prompt：本段在全片中的作用与情绪、动作的实际执行过程与姿态传递、重拍与歌词事件、人物/服装/场景与参考图权责、镜头构图与物理机位、运镜触发、剪辑与段间衔接，以及当前 H3 模式要求的字段与多模态标签。动作库机制、音乐、人物、环境与摄影在正文里融合成流畅的舞蹈表达；为动作清晰、H3 可执行性和段间衔接做合理的表达与局部适配是允许的。不是把 chain description 原样拼进 prompt，也不要求正文出现动作库编号。整支舞的构思与母稿一致；不为单段跑通而重置人物、机位或光线。
- **Drama 路线——依据母稿与最小执行合同直接写作。** `mode=drama` 的提示词依据 `task/director-manuscript.md`、`task/drama/drama-plan.json` 最小执行字段与当前 Job 上下文由 AI 直接写成（§9），写作时不得新增动作、换机位、改光向、添道具；计划不需要 approved 才能读取。

## Design model — six layers, one document

An H3 prompt is a design document a model has to read, not a form to fill in. It answers six questions in a fixed order, and each answer has one authority source:

| Layer | Question | Where it lands | Authority |
|---|---|---|---|
| Identity | who is on screen | `subject_definitions` / integrated description | anchors: registry slots, `<Picture N>` assigned that role |
| World | where this happens | reference-authority line + description | Picture 1's world, the scene's art direction |
| Clock | when each thing happens | local cut timestamps, `[Shot N]` | the segment plan and its beats |
| Body | what she physically does | `detailed_description` | the integrated choreography (library mechanics, adaptations and original movement), written as one continuous dance |
| Camera | how it is seen | one trajectory carried through the Shots | the storyboard camera block, compiled verbatim |
| Sound | what is heard | `overall_soundscape` / `non_diegetic_music` / timeline events | §7 sound field |

Design order is identity → world → clock → body → camera → sound; compiling order follows the same sequence, because each later layer has to be readable inside the earlier ones. The document is written once in that order, so nothing is "filled in afterwards".

Two rules hold across all six layers: identity and looks are delegated to anchors and not mechanically restated; when a competing video reference or high-risk shot needs it, a short positive anchor of non-facial features already visible in the authoritative target reference (hairstyle/hair color, hair ornaments/earrings, costume structure and palette, accessories, build/silhouette, props/VFX) may direct the model to use that anchor correctly (§3). The face itself is never described in words — no facial features, face shape/bone structure, skin tone or texture, brows/eyes/lashes/nose/lips/cheekbones/jawline, and no expression or light effect placed on those parts; reference it only, e.g. `the face shown in <Picture 1>`. Camera and world relations are written as independently executable physical relations, with focal/angle/distance numbers only as auxiliary anchors consistent with those relations (`h3-camera-director` §1).

A third rule is **no cross-layer redesign**: each layer writes only the change it owns, and must not use style, composition, cloth physics or camera motion to redesign an asset owned by an earlier layer. dance style lives in its own movement-only block and never shares a sentence with the Picture/Subject identity declaration (§6.2); cloth physics describes the depicted garment's motion rather than inventing its structure (§3); `<Picture N>` slots match the assets actually bound and their roles (§3); ENTRY and the first camera interval describe the same framing, and camera movement changes viewpoint rather than replacing the background (§2.3).

## 0. 写作前要确认的事实（不是门）
The prompt body is written from these three facts, so check them before the first sentence:
1. **Private layer**: was it offered in P0? If the user enabled it, were the route's entries loaded (see `PRIVATE_LAYER.md`)?
2. **LoRA decision**: LoRA is a generation-stage auxiliary capability, chosen only after the complete director manuscript and design are finished through existing capability decision. The author needs only decide whether a LoRA is useful, which one, its scope and whether the recommended strength needs adjustment; Python handles candidate discovery, metadata parsing, compatibility, writing and engine loading. If the selected LoRA needs trigger words or prompt-format adaptation, add only that necessary adaptation while writing the prompt; it never takes over rhythm, choreography, camera or editing design. If no LoRA is selected, add nothing. Project decisions are recorded in `task/lora_decision.json`.
3. **Consistency registry & anchors**: prompts reach reference images through the task's consistency registry — the art bible (visual bible + character/scene/prop visual entries), the slot registry (characters/scenes/props/address table), and the image batch plan the user confirmed (batch 0 = leads + this episode's scenes; tell the user the recommended scale before generating). Every character/scene/prop in the body resolves to a registry slot; identity and looks are delegated to anchors. When the project intends an anchor-based route and no reference images are supplied, generate them first through the image workflow (IMAGE_GEN.md); a text-only T2VA prompt is also valid when the project/user explicitly chooses that mode. Contract: `skills/python-script-generator/references/reference-strategy.md`.
These are facts to establish while writing, not a script gate; the real environment check belongs to the execution step.

## 0.5 导演判断进入六段式（Ref2VA）

导演知识不新增字段，只进入现有六段。按 `references/film-directing-knowledge/` 的判断完成后，这样编译：

| H3 字段 | 吸收什么 | 不吸收什么 |
|---|---|---|
| `subject_definitions` | 人物身份、`<Subject N>` 与参考图的绑定、身份权威 | 服装状态变化不新建 Subject；默认不重述参考图静态身份特征（五官形状、脸型/骨相、肤色）；身份由目标参考图承担，但眼神方向、眨眼、皱眉/微笑、下颌紧绷、嘴唇与口型、情绪引发的面部表演可以写。仅在高风险/竞争参考需要时补目标图已可见的非五官特征（发型发色/发饰服装/配饰/体型轮廓/道具）短正向锚点 |
| `summary` | 当前镜头的观看目的、在整场/整支作品里的叙事位置 | 不复述全片故事、不写主题分析 |
| `retention_analysis` | 每张参考图的权责、世界继承、资产状态、不能继承什么 | 不把 `reference-map.json` 整表搬进正文 |
| `detailed_description` | 场面调度、表演拍、动作机制、镜头可见性、物理过程、摄影机路径、时间轴 | 不写术语名（Spine/Fulcrum/Triangle）、不写孤立角度/焦距/距离数字（作为与物理关系一致的辅助锚点时可保留）、不写硬件档位 |
| `overall_soundscape` | 环境声、听音视角、声画关系、空间声学、声音桥的进出 | 不写观众配乐、不写抽象 mood |
| `non_diegetic_music` | 音乐权威、`<Audio 1>` 的使用、当前段音乐关系 | 不写画内音乐、不重复 `overall_soundscape` 的声音事实 |

**一条纪律**：内部知识可以很复杂，最终提示词只写当前镜头真正需要看到、听到的事实。一个判断如果没有改变画面或声音，就不进正文。

