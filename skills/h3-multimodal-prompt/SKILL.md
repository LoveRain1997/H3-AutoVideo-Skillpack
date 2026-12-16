---
name: h3-multimodal-prompt
description: Write a complete H3 Ref2VA prompt from the integrated dance composition, storyboard, music and references, or, for mode=drama, compile one Job of the director plan. Use as the final prompt-writing step; no gate precedes writing, and only output format is checked afterwards.
---


> **阶段门禁四问（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 1. **何时检查**：开写前确认上游设计产物在位 → `python scripts/h3av.py check --project <项目根> --stage design`（缺什么它会点名）；全部提示词写完 → `--stage prompts`。
> 2. **check 什么**：合同层（上游产物存在/数量/schema/引用/新鲜度）+ 格式层（本文件 E_* 编号/时间码/字段族/标签）。
> 3. **失败怎么修**：BLOCKED 按每条 ERROR 的 Path/Reason/Action 修文件，重跑同一命令；`N_*` 是提示不是修复令；`NOT_RUN` 是依赖缺失，不是 PASS。
> 4. **通过后**：PASS 才能宣布提示词阶段完成并交给编译/执行；格式层单独 PASS 不算。
# Skill: H3 Multimodal Prompt Writing (Dance) and Compilation (Drama)

## 阶段执行卡

逐 Job 对照全片设计、参考职责、时长和实际输入槽位。读取通用语法及当前模式的规则，再按目标回查示例。产出完整提示词，核对时间码、参考绑定与跨段状态，执行 prompts 检查和独立审核。


> 四个时点，不要把脚本检查混进创作循环：**设计过程中**不跑脚本干预创作；**设计交付**时过 `python scripts/h3av.py check --project <项目根> --stage design`；**提示词编写**由主窗口创作主体完成，按要求自查，不跑准入脚本；**提示词交付**时过 `--stage prompts` 门禁。格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；实际生成另走 `h3av run` 执行前门禁。评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

> **导演主权 + 提示词 Integrity Rev.1（生成前）**：主权制度 `core/quality/director-sovereignty.md`（提示词主窗口亲自写完、禁止 fan-out 子代理代写；导演设计唯一权威，样板合格才继续逐批写）、提示词规范 `core/quality/h3-prompt-integrity.md`、审计指令 `core/quality/prompt-self-audit.md`。**设计交付时**检查设计与本轮范围完整；**提示词编写时**不跑脚本，主窗口按九项内部结构（Shot Contract / Character State / Visibility / Spatial State / Prop State / Costume Authority / Timeline / Reference Binding / Handoff）自查；每批（含单段）写完后交独立审计 AI 跑 G2 对照母稿审计；全部完成后跑 G3 全片一致性。有 BLOCK/FIX 先做最小修复，不进构建。本模块特有：多模态槽位编号、时间轴、人物引用、图片权威、镜头动作一致性——只在本文件 §3/§5 写规则，语义质量交 G2/G3 的 AI，不靠关键词。运行时参考帧槽位由构建期预留、Runner 按声明截图注入（配置格式见 `skills/python-script-generator/references/build-config.md` 的 `runtime_refs` 段）。

## 短剧 Job 生成与独立审核

按 [短剧创作契约](../../references/drama-creative-contract.md) 准备原文、人物资产、技法依据与验收标准。新短剧每个 Job 用 tools/drama_session.py 调用生成与独立审核，宿主直接写作也要将同一份完整 context 传给两次独立调用。G7 在 Scene 台词事件上标注同步关系，G8 关联人物、摄影和构图，固定机位与有触发的复合路径均可。成片审核只用对应真实音视频，缺片记 NOT_RUN。独立评审保留证据，风格建议不扣结构分。

## Goal
For dance: write each segment as one complete H3 prompt from the integrated choreography, camera, reference and audio design. For `mode=drama`: compile one Job of the director plan. Both use the correct official video-generation mode.

## 0. 写作前置：素材在场，不是门

没有脚本门。开始写之前只需确认三件事在上下文里：本路线 Skill 与知识已读、母稿/设计产物已形成、用户约束与引擎能力已知。缺哪样就去补哪样，**不跑 `gate.py` 换 PASS，也不因 `CONTRACT_PASS` / `CONTEXT-READY` 缺失停笔**。

写之前不跑准入脚本、不等 PASS，但**写完必须过阶段门禁**：`python scripts/h3av.py check --project <项目根> --stage prompts`，它按产物合同查存在/数量/命名，再报段数、段号、时长、版本、字段族、时间码与标签位置。BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成——格式层单独 PASS 不算。母稿与每段应带同一个 `version:`；混版按报告修改，不判定作品失败。

两条路线的写作方式不同：

- **Dance 路线——导演整合写作。** 每段 prompt 由 AI 从整合编舞（`dance-composition.json`）、`storyboard.json`、音乐时间轴与参考图出发写成一段完整连贯的 H3 prompt：本段在全片中的作用与情绪、动作的实际执行过程与姿态传递、重拍与歌词事件、人物/服装/场景与参考图权责、镜头构图与物理机位、运镜触发、剪辑与段间衔接，以及当前 H3 模式要求的字段与多模态标签。动作库机制、音乐、人物、环境与摄影在正文里融合成流畅的舞蹈表达；为动作清晰、H3 可执行性和段间衔接做合理的表达与局部适配是允许的。不是把 chain description 原样拼进 prompt，也不要求正文出现动作库编号。整支舞的构思与母稿一致；不为单段跑通而重置人物、机位或光线。
- **Drama 路线——读计划编译。** `mode=drama` 的提示词依据 `task/drama/drama-plan.json` 编译（§9），不在编译时新增动作、换机位、改光向、添道具；计划不需要 approved 才能读取。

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

Two rules hold across all six layers: identity and looks are delegated to anchors and never restated in words; camera and world relations are written as relations, never as measurements (`h3-camera-director` §1).

A third rule is **no cross-layer redesign**: each layer writes only the change it owns, and must not use style, composition, cloth physics or camera motion to redesign an asset owned by an earlier layer. dance style lives in its own movement-only block and never shares a sentence with the Picture/Subject identity declaration (§6.2); cloth physics describes the depicted garment's motion rather than inventing its structure (§3); `<Picture N>` slots match the assets actually bound and their roles (§3); ENTRY and the first camera interval describe the same framing, and camera movement changes viewpoint rather than replacing the background (§2.3).

## 0. 写作前要确认的事实（不是门）
The prompt body is written from these three facts, so check them before the first sentence:
1. **Private layer**: was it offered in P0? If the user enabled it, were the route's entries loaded (see `PRIVATE_LAYER.md`)?
2. **LoRA decision**: if LoRA/private rules apply, the user must have explicitly agreed (`user_confirmed=true`); this is a purchase/permission decision, not a quality gate. If missing, **ask the user — do not enable the LoRA**. Trigger words or style rules decided after prompts exist force a full rewrite.
3. **Consistency registry & anchors**: prompts reach reference images only through the task's consistency registry — the art bible (visual bible + character/scene/prop visual entries), the slot registry (characters/scenes/props/address table), and the image batch plan the user confirmed (batch 0 = leads + this episode's scenes; tell the user the recommended scale before generating). Every character/scene/prop in the body resolves to a registry slot; identity and looks are delegated to anchors. If no reference images are supplied, generate them first through the image workflow (IMAGE_GEN.md) — this Skill never writes a text-only H3 prompt. Contract: `skills/python-script-generator/references/reference-strategy.md`.
These are facts to establish while writing, not a script gate; the real environment check belongs to the execution step.

## 0.5 导演判断进入六段式（Ref2VA）

导演知识不新增字段，只进入现有六段。按 `references/film-directing-knowledge/` 的判断完成后，这样编译：

| H3 字段 | 吸收什么 | 不吸收什么 |
|---|---|---|
| `subject_definitions` | 人物身份、`<Subject N>` 与参考图的绑定、身份权威 | 服装状态变化不新建 Subject；不重述参考图外观 |
| `summary` | 当前镜头的观看目的、在整场/整支作品里的叙事位置 | 不复述全片故事、不写主题分析 |
| `retention_analysis` | 每张参考图的权责、世界继承、资产状态、不能继承什么 | 不把 `reference-map.json` 整表搬进正文 |
| `detailed_description` | 场面调度、表演拍、动作机制、镜头可见性、物理过程、摄影机路径、时间轴 | 不写术语名（Spine/Fulcrum/Triangle）、不写角度数字、不写硬件档位 |
| `overall_soundscape` | 环境声、听音视角、声画关系、空间声学、声音桥的进出 | 不写观众配乐、不写抽象 mood |
| `non_diegetic_music` | 音乐权威、`<Audio 1>` 的使用、当前段音乐关系 | 不写画内音乐、不重复 `overall_soundscape` 的声音事实 |

**一条纪律**：内部知识可以很复杂，最终提示词只写当前镜头真正需要看到、听到的事实。一个判断如果没有改变画面或声音，就不进正文。

## 1. 先定模式，再选字段族

本 Skill 写两种 H3 字段族，由 Job 的 `h3_mode` 决定，不能混用：

| `h3_mode` | 字段族 | 正文结构 |
|---|---|---|
| `Ref2VA` | 六段式 | `subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music` |
| `T2VA` / `I2VA` / `FL2VA` / `L2VA` | integrated 三字段 | `integrated_multimodal_description` → `overall_soundscape` → `non_diegetic_music`；不得出现 `subject_definitions` / `retention_analysis` |

`h3_mode` 由 `model-plan` 的 `profile_id` 与 Job 硬需求共同决定，不由“手里有几张参考图”倒推；Ref2VA 只是其中一条路线，不是默认值。缺 `h3_mode`、模式未知或两种字段族混写，都是阻断级格式错误。参考图、引导视频、预切音频在两种字段族里都要声明职责；Ref2VA 用 `retention_analysis`，非 Ref2VA 在 `integrated_multimodal_description` 的正文里用一句话声明。

**模型状态按 `references/model-selection-policy.md` 的三态读**：`runtime_verified` 只代表真实跑通、不代表画面已验收；`visual_verified` 才代表看过成片；`documented` 只有上游文档/源码证据。参数存在、目录里有 profile，都不等于该能力已验证；`documented` 只能在 `allow_unverified=true` 的试跑里用，不能写成已验证。

## 2. Required field structures

### 2.1 Ref2VA

Use exactly these six sections, in order:

```text
subject_definitions:
...
summary:
...
retention_analysis:
...
detailed_description:
...
overall_soundscape:
...
non_diegetic_music:
...
```

### 2.2 非 Ref2VA（T2VA / I2VA / FL2VA / L2VA）

Use exactly these three fields, in order:

```text
integrated_multimodal_description:
[Shot 1] ... opening frame, visible action, camera path, timecode ...
[Shot 2] At MM:SS.mmm ... ...

overall_soundscape:
... 1-4 sentences ...

non_diegetic_music:
... 1-3 sentences, or N/A ...
```

`integrated_multimodal_description` 承担 Ref2VA 里 `summary + detailed_description` 的职责：先写起始画面，再按镜头与时间码写动作、表演、摄影机路径和画面结果；参考图的职责用一句 `the woman shown in <Picture 1>` / `the room in <Picture 2>` 说明，不新建 `subject_definitions`，也不写 `retention_analysis`。首帧 / 尾帧模式必须让正文明确从 `first_frame` 的可见状态开始、在 `last_frame` 的可见状态结束；没有对应槽位就不要在正文里声称硬锚定。

**Single audio authority**: `non_diegetic_music` is the only field that states how `<Audio 1>` is used; it must name the tag explicitly. **`<Audio 1>` is the pre-cut, complete soundtrack supplied for THIS segment** — the upstream切割 has already split the source track into SEG01.mp3, SEG02.mp3, … . Use the entire file continuously and unchanged from the first video frame to the last; no added music, no looping, no re-timing. Never write original full-track offsets (`from 147.44s to 161.84s of the source track`) into the prompt: H3 never sees the full track and would be asked to re-cut audio it cannot access. `retention_analysis` and `non_diegetic_music` never maintain two separate descriptions of the same audio fact — the compiler emits both from one `Audio Scope` record. Whether prose contradicts the pre-cut contract is a review question, not a regex gate; field placement is a design matter. Segment-local time facts live in the upstream切割清单, not in the H3 body.

**Reference inputs** — one image, several images, a `<Video 1>` guide, a pre-cut `<Audio 1>` — are carried through the active field family with a stated relationship. Under Ref2VA that means the six sections with `retention_analysis`; under `T2VA` / `I2VA` / `FL2VA` / `L2VA` it means `integrated_multimodal_description` plus the two sound fields, with each reference's job stated in the body. `subject_definitions` maps every label to its role in Ref2VA; no field family re-describes what an image already shows.

### 2.3 开场英雄关键帧的输入语义

导演启用 `opening_hero_keyframe` 时，先按模型实际接住的输入写，不按资产愿望写：

- **原生首帧**：`FL2VA / I2VA / L2VA` 等模板真实接住 `first_frame` 时，正文第一句必须从这张图的可见状态开始（姿态、朝向、表情、构图、光线），后续动作从该状态自然发展；不要在正文里再把它编号成 `<Picture N>`，除非构建映射确实同时送了参考槽。
- **普通软参考**：Ref2VA 或没有 `first_frame` 槽的路线，把开场图写成 `<Picture N>`，用一句说明它提供身份/开场姿态/视觉风格中的哪些维度；可以说“视觉引导”，**不得说“第一帧已锁定”**。
- **同一张图两种角色**：身份/外观按 `Project-level Visual Anchor` 继承；开场姿态/构图只属于该 Job。后续 Job 引用同一张图时，正文不得复制特写裁切、姿势和表情，除非导演明确要求。
- **无参考图建立的身份**：先写清这是新建立的创作身份；正文以锚点图为准，不声称还原不存在的原图。

`keyframe_control: native_keyframe` 才能写成原生关键帧/硬首帧；`reference_images` 只能写普通参考。模型的 `first_frame_anchor` 不是 `native` 时，不写“锁定首帧”。FL2VA / I2VA / L2VA 的首帧槽不能与普通参考图、引导视频或 pins 同用；需要多参考锁身份时，正文不能让读者以为首帧模式同时接了多图。

- **ENTRY 与 CAMERA 起始必须是同一个画面。** 开场文字声明的景别、朝向和可见部位（正脸、后脑、手腕、喉部）必须与 CAMERA 第一个时间区间一致，不能一边写正脸三分之四、一边从后脑颈背起拍。首帧不强制露脸；选择局部开场时，身份由 `<Subject N>` 与身份参考槽承担，并且只有在首帧资产确实支持时才写“两拍内拉到全身”，不把参考图没有的脸部构图声称成 `<Picture N>`。

## 3. Reference-label discipline

Labels are the vocabulary the body uses to point at material. Each one is defined once, given a role, and then kept stable across every field.

- Exact labels with spaces and case: `<Picture 1>`, `<Video 1>`, `<Audio 1>`, `<Subject 1>`.
- **`<Subject N>` 的定义行只有三种合法写法**：`<Subject 1>: ...`（规范写法）、`<Subject 1> is ...`、`<Subject 1> supplies ...`。`=` 不是定义分隔符；`<Subject 1> = ...` 会被 `tools/h3_rules/syntax.py` 判为未定义引用（`E_LABEL_ROLE`），不要用。正面示例：`<Subject 1>: the woman shown in <Picture 1>, owner of the red embroidered coat; <Picture 1> is her identity and costume authority.`
- One role per label, written once at first mention, unchanged afterwards.
- `<Subject N>` is reusable referenced content; `<Picture N>` is a concrete frame or shot-planning anchor; `<Video N>` supplies source motion or temporal structure; `<Audio N>` supplies an audio signal.
- Labels exist for the assets the user actually provided; a role the user did not supply stays in words.
- An identity/costume image carries identity and costume. Environment, lighting, props, camera and starting pose come from whichever reference was assigned those roles.
- When the user designated Picture 1 as WHO+WHERE+world authority, it keeps the full visual world role; identity is one part of it, not its whole scope. Camera movement changes viewpoint, parallax and occlusion, not the location: while retention keeps the same scene, never write that the background changes or instruct a replacement background.
- **The image is the fact; the prompt declares the mapping, not the face.** A Picture assigned identity authority is not re-described in words: name who it anchors and what it preserves (`<Picture 1> is the visual identity authority for LIU. Preserve her depicted appearance as shown. Do not reinterpret or restate her visual features.`), and stop there. No second pass over face shape, hair, skin, body type, age impression or costume details — that text competes with the image and is the usual cause of drift. Describe appearance only when the user explicitly asked to change it, and then only the changed item. Whether the text competes with the image is judged by independent review against the render; the script does not detect appearance words.
- **衣料物理不是服装结构设计。** 动作段只描述参考图可见衣料如何随身体受力、垂坠、摆动与接触；不借物理句规定无法从图中确认的长度、片数、开衩、层次或布料与肢体的特定互动方式。经用户明确批准的外观增减按显式 appearance change 记录（见舞蹈评审 B7），不属于擅自重设计。
- **同一人物只有一个 `<Subject N>`**：新增服饰、妆面、局部特写参考图时，把该图的职责并入已有 Subject 的锚定说明（如 "<Picture 2> supplies only the close costume detail"），**不再新建第二个 Subject**——即使写了 "same identity"，模型仍可能按两个人物实体解析。这条由评审核对（脚本不判）；只有画面里确有第二个人物时才增加 `<Subject N>`，并遵守 §5 的多人锚定。
- **Multi-person `<Picture 1>`**: every person in the image gets a separate `<Subject N>` with independent facial / hair / outfit / body anchors (see `reference-mapper` §5). Subject numbers are identities and stay fixed while screen position changes. State the person count, write each Picture→Subject mapping, and bind identities with their spatial relations in `subject_definitions` + `detailed_description`; this is the Ref2VA six-section family, not the integrated family.
- **Asynchronous duet**: each `<Subject N>` gets its own action paragraph. The non-leading performer has a concrete, renderable still state (folded arms, weight on one leg, head turned toward the partner) rather than a bare "stays still", and the body names the exact second when the observing performer joins. A non-symmetrical ending describes each performer's final pose independently.
- When Video 1 serves as motion/camera reference only, the body states that the target takes its visual world from Picture 1 and that the scene itself comes from Picture 1.
- **A previous segment's frame is a normal reference by default — not boundary-frame control.** As long as the cut is not a true hard cut to a new scene/time, first decide what must be inherited: space/set/light, and separately body state (support foot, weight, pelvis/torso orientation, hands, gaze, cloth/prop momentum). When body state matters, take one meaningful frame from the previous segment via `reference-map.per_segment.runtime_refs` (`capture.mode=start/end/seconds`), send it as an ordinary `<Picture N>`, and declare exactly what it carries. Do not mechanically take 10%/30%, and do not use an automatic tail-frame chain. A normal seam needs no `seam_method`: continuity rests on `handoff_in/out`, `edit_relation` and editorial design. Only when the director explicitly designs **one uninterrupted shot whose total duration exceeds the locked engine's single-pass window** does the engine-specific path apply: ComfyUI splits it into Jobs and wires the previous segment's video into a real `MiniMaxH3AddGuide` chain; Tela keeps it in one Job as `windowed_long_video`, one prompt block per window. The workflow must expose the path, it must not be bypassed, and its output must reach the active guider/sampler. Without that real wiring, a prompt must not claim continuous continuation in words alone. `tail_frame_chain`, `keyframe_reconstruction`, `motion_start_anchor`, `previous_tail_frame` and automatic `chain_last_frame` are legacy fields for new dance/drama projects; see `references/generation-continuity-policy.md`.
- **Cross-segment consistency is image inheritance, not automatic video continuation.** When the same identity/costume/set must hold across Jobs, the same reference pictures are re-declared per segment; the build step inherits them by default from the previous segment (`reference-map.json` → `per_segment`) and produces `reference-resolution.json`. A `runtime_refs` still is only an ordinary picture extracted at runtime; it carries no latent, no camera, and no guarantee of exact pose. Each Job stays independently runnable.
- **`reference_assist` block is script-owned, not yours.** When `build-config.json` sets `reference_assist.enabled: true`, the build step appends one fixed block (subject definitions, per-Picture retention, "references define appearance and environment only"). Do not duplicate it, do not restate the same mapping elsewhere in the body, and never let that block introduce new characters, props, poses or events.

## 4. Ref2VA retention relationships

Use correct relationship labels for each referenced Subject/Audio:
- `fully_preserved`: full scope retained.
- `partially_preserved`: only specified categories retained; describe what changes.
- `transferred`: a specified property moves to a new carrier.
- `weak_reference`: only a quality/style is referenced and may be adapted.

Audio relation:
- `fully_copy`: supplied audio is reused 1:1 as complete soundtrack.
- `partially_copy`: only a part/layer is reused or edited.
- `reference`: audio informs style/timing/timbre/content without direct signal copying.
- `weak_reference`: only a broad class/quality is used.

When audio is only a timing guide, state `partially_copy` and note that it supplies rhythm only.

**Voice-timbre reference** is a distinct use: a supplied voice sample informs one speaker's timbre/delivery without copying its original words or signal. Bind that `<Audio N>` to the target speaker's `(Sx)` in `subject_definitions`, state `reference` in `retention_analysis`, and keep the same `(Sx)` in the body. Never label it `fully_copy` and never emit `<Audio N>` when the workflow has no audio input.

**Audio input contract**: the audio file delivered to a segment is already the complete, pre-cut soundtrack for that segment (`audio_file` → `ref_audio_0`). Use it in full, from the first frame to the last. The relationship word is `fully_copy` for this case. Original-track offsets belong in `cuts_manifest.json`, which records how the full song was split; never repeat that metadata in the H3 body. A segment without its own `audio_file` has no `<Audio 1>` to inject - write the soundscape in words instead.

## 5. Shot and time syntax

**Performance detail must survive compilation.** When the director has chosen a micro-expression or emotional beat (from `references/human-performance-expression-library.md` or the director plan), the H3 body writes the visible facial/bodily process in `detailed_description` — brow, eyelid, pupil, nostril, lip line, jaw, breath, muscle tension changing over the segment clock. Never collapse it into an abstract label (`sad`, `happy`, `emotional`). Face and mouth may carry different emotions at the same time; keep that difference visible. Body mechanics and camera still share the same clock.

A label-only line such as `The woman looks sad and smiles gently` is not a compiled performance. It becomes, for example:

`Her smile gradually fades as her outer eyebrows lower and her gaze drifts away. Her lower eyelids become slightly red and swollen, while moisture gathers across her eyes without falling. She gently draws her lips inward and takes a restrained breath before raising her eyes again. A faint smile returns to her lips, although the sadness remains visible in her gaze.`

Use the director's chosen material to decide which details belong here; the example shows the level of specificity, not a fixed phrase to reuse. Reference-image authority is unchanged: never re-describe the person's face, identity or costume to manufacture an expression.

The segment has one clock. Cuts and camera moves both live on it.

- `[Shot 1]` has no timestamp.
- Later `[Shot N]` entries begin with a strictly increasing cut timestamp inside the Job duration: `[Shot 2] At 00:03.500, the camera cuts to...`.
- **Official cut-time format is `MM:SS.mmm`** (`00:03.500`). New prompts use it everywhere. Older `MM:SS.hh` (`00:03.50`) and `N.NNs` (`3.50s`) bodies still parse, but one prompt batch may not mix families. `tools/final_format.py` reports `E_TIMECODE` / `E_SHOT_SYNTAX`; the rule is about the model being able to place the cut, not style.
- `[Shot 1]` never carries a timestamp, and the shot count must equal the Job's `shot_refs`. A Job is one H3 generation, not necessarily one shot.
- **Local coverage must carry the dance, not replace it.** When a shot cuts to a hand, foot, waist, torso or face, the body states the visible action and its time process — what the wrist/fingers/foot/waist/eyes are actually doing, how it starts, peaks and recovers. Do not write only "the camera cuts to a close-up" or "the camera moves closer" and lose the dance content. A local shot must preserve action direction, speed, support and body state; it cannot let the performer suddenly change position, change hands or restart the movement.
- Local timestamps use the segment's own clock; global source timestamps stay out of the segment body (the exact `<Audio 1>` source window is declared in §4, not in the action timeline).
- The action and its camera response share one timeline and, where the design allows, one Shot description.
- A cut earns its place by adding new visual information (subject, space, state, viewpoint, time); a framing change inside the same setup reads better as camera movement than as a new Shot.
- How a segment enters, and whether its boundary needs a camera change, is designed once in §6.1 and not restated per Shot.

## 6. Dance-specific prompt content

### 6.1 Boundary decisions: intent first, tool second

A boundary is a **director's decision about what the audience should see**, not a signal-processing result. Decide in this order; the tool follows the intent:

1. **Should the image be continuous?** Does the audience need to watch the same body state carry across the cut? Music continuity alone does not answer this — a line may still be singing while the director deliberately cuts to a low-angle close-up of a sleeve crossing the lens, revealing a new pose.
2. **What exactly continues?** Full-body weight/support/momentum, or only a local detail (wrist, sleeve edge, gaze)? State the carried element concretely.
3. **Which technique realizes it?** Default is an independent generation with ordinary early-frame references and an editorial transition. Only a genuinely uninterrupted shot beyond the locked engine's single-pass window uses that engine's real continuation path — ComfyUI **AddGuide** (the workflow's `MiniMaxH3AddGuide` receiving the previous segment's video), Tela **`windowed_long_video`** in the same Job. A local detail → Match Cut. A deliberate change of framing, viewpoint or mood → independent generation.
4. **Is it actually wired?** AddGuide is usable only when the real workflow exposes the guide input, the node is not bypassed, its `CONDITIONING` output reaches the active `BasicGuider`, and `project.json` `video_ref` feeds the previous segment's video into that chain. A prompt saying `continue directly` cannot replace that connection. `tools/final_format.py` blocks the decision/wiring mismatch.

**Music continuity is a reference signal, never a use condition.** A continuing lyric or phrase is material for the *artistic* choice; it does not by itself select AddGuide. **Choreographic theme continuity is not body-state continuity either** — a recurring figure-eight may legitimately return from a fresh setup.

AddGuide is a generation-control technique, not a transition design. Its single authoritative contract is `references/creative-decisions.md` §A/§B and `tools/final_format.py`; this section merely says how the decision reaches the prompt. Do not duplicate that contract here, and do not treat its budget as a quota: consecutive-use limits record a continuity pattern, not a target to fill.

**Workflow capability:** when the supplied workflow has no guide-frame input, every boundary is an independent generation and the opening Shot carries the transition through camera design (new observation side, lateral slide, short arc, level change or occlusion). Record it as `unsupported` in the decision file, not as a wordy prompt workaround.

**Entry mode by decision:**

| AddGuide | Entry mode | Opening Shot camera |
|---|---|---|
| yes | `CONTINUOUS HANDOFF` | hold or drift slightly; the carried pose bridges the boundary |
| yes, with identity/outfit reaffirmation | `VISUAL RE-ANCHOR + BODY HANDOFF` | gentle reposition that supports the re-anchor |
| no, opening segment | `INITIAL REFERENCE` | establish the world and both performers from `<Picture 1>` |
| no, new phrase | `REFERENCE RESET` | deliberate camera change |

**Writing the entry** — the first line of `detailed_description` states the chosen mode plus the concrete body state, before reference authority:

`CONTINUOUS HANDOFF: continue directly inside the same uninterrupted shot carried by S01's AddGuide video — both performers hold hands at chest height and are still leaning toward each other.`

`REFERENCE RESET: both performers start from the composition in <Picture 1>, facing forward in separate lanes.`

### 6.2 Other dance rules

Read the segment as a design, section by section:

- **Authority first**: open with reference authority and the target visual mode.
- **Engine and in-state**: state the persistent dance engine and the segment's in-state.
- **Body before labels**: write the segment's movement as executable, continuous body mechanics — where the weight is, what the hands do, how the spine travels, how one motion hands over to the next — fusing library mechanics, adaptations and original movement into the dance this segment performs. Library chain IDs stay in the composition for traceability; the body never needs one.
- **Identity comes from references; dance style gets its own block.** `<Picture N>` declares the visual source and its role; `<Subject N>` declares the subject and its preservation relation. Tempo, genre, dynamics and gesture character belong in a separate choreography block scoped to movement (`This style governs choreography and movement only.`); camera language stays in the camera block. Do not fuse movement-style labels into the Picture/Subject identity sentence, where they can be read as costume, makeup, hairstyle or era direction. Whether a particular style term is actually leaking into appearance is a render-based review judgment, not a fixed banned-word list: when it does, move it into the movement block or rewrite it as an observable movement quality. The style block sets tendency; the beat-level action chain still carries the executable choreography.

  Canonical separation (place the named blocks inside the active description field — `detailed_description` for Ref2VA, the integrated body otherwise — or use the workflow template's supported block names):

  ```text
  reference_authority:
  <Picture 1> — the sole visual reference for <Subject 1> and the complete scene. It defines the subject's identity, facial features, hairstyle, body proportions, clothing, accessories, and the original environment.

  subject_definitions:
  <Subject 1>
  The exact subject shown in <Picture 1>. Preserve the complete visual identity and appearance established by the reference.

  CHOREOGRAPHY STYLE:
  Real-time, genuinely fast cute K-pop fusion choreography. Use sharp, playful idol-style movements, crisp rhythmic accents, and clean, energetic transitions. This style governs choreography and movement only.
  ```

  Do not make the identity reference the performer clause of a fused style sentence (`<tempo/genre labels> performed by the woman shown in <Picture N>`).
- **One clock**: body movement and camera trajectory share one absolute local timeline, so a camera change lands on the beat that caused it.
- **Peak and recovery**: name the segment's main peak and its recovery explicitly; a window that ends mid-action ends there because that is the intended hand-off state.
- **Outgoing state**: close with the exact outgoing physical state, except for the final segment.
- **Audio use**: when the segment has an `audio_file`, `<Audio 1>` is that complete pre-cut file, bound to `ref_audio_0`, used in full with no re-cut. When no `audio_file` is supplied, no `<Audio 1>` tag is emitted.
- **Vocal performance**: ordinary dance keeps mouth and voice out of the performance; `(S1)` and `<d>[Language]...` appear only for a requested vocal performance with verified lyric timing.
- **Lyrics as structure**: lyrics supply emotion and phrase structure; objects, scenery and props come from the reference authority.
- **Final check**: before a segment prompt is final, run `DANCE_PROMPT_COMPLIANCE_AUDIT.md` (A-group structural checks plus B-group review items). This checklist is not G1/G2/G3: G1 (design readiness), G2 (per-batch independent audit) and G3 (whole-work consistency) remain mandatory and must be written to `task/prompt-audit.md`. Write library chains as concrete visible behavior; keep camera moves on the body's timeline; claim audio/frame alignment only where the H3 17k+5 frame grid supports it. If the Rev.1.14 action library is unavailable in this environment, mark the audit as downgraded rather than claiming library-level choreography.

## 7. Sound field separation

Three fields, three sources:

- Action-synchronous physical sound sits on the main timeline next to the action that makes it. A sound that happens on a visible contact (foot landing, door hinge, glass hitting the floor) is written at that moment, not only in the summary.
- Environmental ambience and physical sound fill `overall_soundscape`, 1–4 English sentences, one paragraph. Use `N/A` only when the user explicitly asked for complete silence.
- Audience-only score fills `non_diegetic_music`, 1–3 sentences, instrumentation + tempo + dynamic development, no abstract mood words. Use `N/A` when there is no audience score.
- Sound a character can hear (phone, speaker, TV, stage playback, radio) stays on the diegetic timeline in the main body. Only the audience hears the score.
- Every sound has a source: a user request, the location, or a contact that physically produces it — which is why the design writes the source, not just the sound.
- Dialogue stays foreground; ambience and score must not bury the line.

**Vocal modes decide the picture.** The director plan's `dialogue_lines[].vocal_mode` is authoritative:

| Mode | Body must say | Picture consequence |
|---|---|---|
| on-screen dialogue | `The woman (S1) says …: <d>[Chinese] …</d>` | face readable, mouth moves with the words |
| off-screen dialogue | `A man (S2) calls from the corridor beyond the door, his voice approaching from outside the frame: …` | speaker not in frame; voice direction stated |
| voiceover | `says in an off-screen voiceover: <d>…</d> while her lips remain completely closed` | the on-screen character's lips stay closed; never write it as lip-sync |
| device playback | `The phone speaker (S1) crackles with a filtered voice: …` | device named; no mouth movement caused by the device |
| singing | speaker ID + `<d>[Language] lyric</d>` + singing delivery | performance and mouth shape agree with the song |
| group vocal | `(S1,S2)` with `simultaneous` or overlapping delivery stated | each mouth has a visible source |

Official wording is fixed for voiceover (`says in an off-screen voiceover`) and for dialogue crossing a cut (`<scenetrans>` plus "continues seamlessly across the cut"); speech truncated by the video end uses `<cutoff>`. A `<scenetrans>` binds one prompt's shots; it never binds two independently generated Jobs.

## 8. Prompt language

H3 prompt body is English by default. The user's language is used for analysis and the Chinese production document. Original lyrics/dialogue keep their original wording inside `<d>` only when requested. The body holds directly executable English description; planning IDs and explanations stay in the production document.

## 9. Drama Job (mode=drama)

**Current path (drama-director-plan/v2)**: a drama prompt is compiled directly from the current `task/drama/drama-plan.json`. A user confirmation record in `task/approval.json` may be read as an authorization/version note, but it is **not** a prerequisite: a missing hash match never stops compilation. An independent review may have run one round and left advice in `task/reviews/…`; that is advice only, not a gate. `python scripts/h3av.py check --stage prompts` enforces the artifact contract (presence, counts, naming, plan schema) and reports format positions; it does not judge art. The generation model receives the per-Job compiled context (`python tools/build_drama_job_context.py <plan> --job <JOB>`); the context carries the user's hard constraints and creative freedom, the directorial thesis, characters/assets in frame, the six-track timeline, handoffs, acceptance criteria and input hashes — "the plan was on disk" is not "the model knew".

**Legacy plans (migration-only)**: the old `task/director_plan.json` (v1–v3) contract and its tools (`validate_drama_plan.py`, `build_drama_generation_context.py`, decision cards, scorecard) were retired on 2026-12-07. A legacy plan should be migrated first — `python tools/migrate_legacy_plans.py migrate <旧计划> --out task/drama/drama-plan.json --report <报告>` — with the input read-only and the migrated status `needs_review` (the old `approve` is NOT carried over). Migration is a format conversion, not a writing gate; there is no finished-film verdict until actual frames are reviewed.

> Before composing the H3 prompt, read the complete generation context, source authority, directing decisions, synchronized performance and camera timeline, and acceptance criteria. The prompt must realize these decisions as visible and executable screen behavior. Fill missing details through concrete blocking and camera position rather than generic cinematic language. Preserve user constraints and source facts above optional creative conventions.

**依据与正文分离**：技法依据、验收标准、审核规则只存在于上下文（模型输入）；H3 正文只保留画面、人物行为、摄影机行为、台词与声音描述。模型可以知道某次运镜来自哪条导演决策与理由，但正文只写当前场景里摄影机的具体运动，不写规则 ID、案例编号或审核解释。

**完整提示词忠实编译原则**（Faithful Compilation Principle）：

1. AI 必须完整理解导演设计，并将其转化为连贯、具体、可执行的 H3 提示词。
2. 不得因为提示词长度、模板或程序转换而省略关键动作、人物关系、空间关系、摄影机设计、声音和结束状态。
3. 不得为了补充细节而擅自改变导演已经决定的动作、人物位置、机位、光线和场景。
4. 如果导演计划缺少生成所必需的信息，应返回上游补充，而不是由编译阶段凭空猜测。
5. 成稿后，AI 自己完整阅读一次提示词，确认正文忠实表达导演设计，并且符合当前 H3 模式的官方写作要求。
6. 代码只负责结构和技术事实（稳定 ID、文件命名、时长、素材引用、结构化配置），不代替 AI 完成提示词创作——翻译表、拼装函数和模板不得重新创作人物行为、摄影和空间描述。

Compile the plan's performance actions and technique decisions into visible, executable description: a Beat's `visible_action` / `opponent_response` become actor behaviour in the body; a Shot's `performance_direction` and visual evidence become picture description. Keep the plan's identity map (character → Subject → reference slot) and prop states authoritative. A technique is expressed only through its `execution_target` Shot, in current-scene terms - never by quoting the source case's blocking, props, light or style. A Shot with empty `technique_refs` is a valid baseline and needs no special treatment.

- Compile **one Job at a time**. A Job is one H3 generation and may carry **one or several real shots** (`shot_refs`): the body writes `[Shot 1] … [Shot 2] At 00:03.500 …` one to one with the plan's list. Use a second shot only when the cut brings new information (reaction, shot/reverse shot, insert, reveal, time jump); a framing change inside one setup is camera movement, not a new shot.
- Open with the Job's `handoff_in` as the visible starting state (character position, gaze, camera position) unless it is the first Job of a scene; close with the exact `handoff_out`.
- Write blocking as positions and framing relations in words (in front / behind the shoulder / close / full body) — never metres. The movement's meaning stays in the plan; the prompt writes the visible blocking only.
- One Job follows one continuous camera trajectory per shot: write the opening position, how it travels with the action, and the end framing; a second behavior arrives on a new trigger. `The camera is absolutely locked off` is one valid trajectory.
- An intentional axis cross happens between Jobs: place the next Job's camera on the other side of the axis and state the flipped screen direction with its motive (`intentional, not an error`).
- The body writes current-scene blocking and camera position; rule ids and decision-card names stay in the context, angles stay out, and style words are replaced by visible picture results.
- A shot longer than the generation limit is split at a dramatic node into consecutive Jobs that share one shot id; the later Job repeats the earlier `handoff_out` as its opening state.
- **Job length follows the content, not the ceiling.** The ceiling is engine-specific and already locked at project creation: the packaged ComfyUI workflow currently allows one Job up to 15s; Tela `single_pass` allows up to 651 frames (about 27.1s), and anything longer runs as `windowed_long_video`. The length is not a target: write what the performance, action, dialogue, camera move and reaction actually need. Do not top every Job up to the ceiling, and do not pad a segment with extra events, lines or empty shots just to fill the time.
- **Sound does not continue across a Job boundary by itself.** The previous Job's generated audio is not inherited by the next one. Keep one complete line inside one Job; split continuous dialogue only at a natural pause; repeat the plan's `handoff_in.audio` state in words so voice, ambience, music and off-screen direction are re-established. `<scenetrans>` is for shots inside one prompt, never for two Jobs.
- **The generation ceiling is a boundary, not an argument to win.** Never quietly exceed the locked engine's per-Job limit, whatever the user asks for ("a 40s uncut take", "one continuous shot of the whole room"). Under ComfyUI, a request longer than 15s is answered by splitting into consecutive Jobs, or by a real, wired `MiniMaxH3AddGuide` only when an uninterrupted shot is explicitly designed. Under Tela, a request longer than 651 frames goes to `windowed_long_video`, with one prompt block per window; it is not one giant single-pass Job. How each seam is joined is the drama director's recorded decision (`skills/drama-director/references/short-drama-directing.md` §6); ordinary seams use the previous segment's early frames as normal references and an editorial transition. A node name in a document is not wiring. `tail_frame_chain` / `keyframe_reconstruction` are no longer default seam methods.
- **Silence is a design, not a defect.** A Job with no `lines[]` still needs something visibly *happening* or *held* on screen - a state change, a prop moving, someone entering or leaving, or an intentional hold whose dramatic value the generation context justifies. Silence length is not a rule: a long wordless confrontation is legitimate when the context's dramatic purpose calls for it; a wordless hold that only fills time is not. Whether the silence is worth it is judged by the independent review, not by a stopwatch.

### 9.1 Drama pre-final audit (run before marking a Job prompt final)

One Job at a time, check against the director plan's `lines[]` and hand-off state. Format failures must be fixed before delivery. Semantic items are review notes: the author may accept them, revise them, or explain the choice; no failed semantic item blocks compilation or generation.

**Format check — structure only.** The blocking checks are only what a file can decide: field family and section order, `[Shot]` syntax/count, filename and numbering, timecode format. Verbatim line text, voice-tag ownership, handoff anchors, style words and sound sentence budgets are `N_*` notes; face readability, voiceover lip closure, off-screen space, device audibility and art realisation are review judgements. Do not add new regex gates for meaning.

**Who runs what:** the file-decidable items below run inside `python scripts/h3av.py check --stage prompts` (unified entry; results return as tool output, no report file is written). `run_all.py` does **not** re-run this artistic audit; it checks execution preconditions only (prompt file, input slots, weights, parameters, hardware/services). Semantics stay with the independent review; a pass here is not an artistic approval.

**Call chain and authority (2026-12-11):** `templates/build.py` does not call `tools/h3_rules/drama.py` directly. It ends with `tools/final_format.py`, which — when `project.json` and a drama plan are both present — runs `drama.py` as the `h3-drama` sub-audit and records OK on exit 0. For humans, `python tools/gate.py <root>` (no `--stage`) is only a compat wrapper around the same `final_format.py`; AI must go through `python scripts/h3av.py check` instead, because a bare format pass never substitutes for the artifact-contract gate. `E_*` codes are file-decidable and gate; `N_*` codes are audit hints that never gate and are **not repair orders** — an author may explain why a note is not adopted. Do not clear notes by mechanically copying handoff anchors or padding art keywords; that costs more than the note. `drama.py` reads the prompt text from `project.json`, so after editing `prompts/jobNN.md` you must rebuild before a manual audit means anything.

0. **Mode & field family**: the Job declares `h3_mode`; Ref2VA prompts carry exactly the six sections in §2 order; every other mode carries `integrated_multimodal_description` and no Ref2VA-only fields. Missing mode or a mixed family is a blocking format error, not a warning. Per-reference retention wording (`fully_preserved` / `partially_preserved` / `transferred` / `weak_reference`) is a `N_*` note, not a blocking check.

1. **Speaker ownership**: every spoken line in the body maps to a `lines[]` entry with the same speaker, language and verbatim text; no invented words, no trimmed lines.
2. **Visible speaker**: a line with `vocal_mode: on_screen_dialogue` shows a readable face and a mouth moving with the words; `off_screen_dialogue` states where the voice comes from and gets no `<Subject N>` unless an asset defines them; `voiceover` keeps the on-screen character's lips closed; `device_playback` names the device. `face_visible` alone does not decide the mode. *Review item: the machine gate only leaves a note.*
3. **Listener does not steal the lip-sync**: the listener's reactions (gaze, breath, small gesture) are written as reaction beats, never over the speaker's mouth; keep the speaker's mouth authoritative during the line.
4. **Reaction shot trio**: a beat that turns on a reaction carries (a) the speaker's line/action, (b) the listener's visible response, (c) the resulting state; do not cut to a reaction without the trigger being on record.
5. **Sound layering follows §7**: dialogue sits on the main timeline; ambience/physical sounds go to `overall_soundscape`; score to `non_diegetic_music`. Dialogue stays foreground; ambience and score must not bury the line.
6. **No unassigned voice**: every `(S1)/(S2)` voice resolves to a plan speaker; no narrator voice appears unless the plan declares `narration`.
7. **Continuity lock**: opening state carries `handoff_in` and closing state carries `handoff_out`; knowledge / prop / emotional state carried in must still hold at the cut. The anchors are the design record, not a quotation test: the machine only checks whether the anchor text appears (`N_HANDOFF_IN/OUT`), and a rewording that keeps the state is legitimate. Do not paste the anchor sentence twice to silence the note.
8. **Planning residue out of the body**: `DR-*` ids, decision-card names, numeric angles and generic style filler stay in the context; intent is realised through blocking and camera position.
9. **Visual art consistency**: lighting direction/softness, warm-cool tone, palette, depth of field and texture follow the Scene's `art_direction`; they hold across Jobs in the same space, and match the reference-asset color/lighting lock. No invented light, filter or color cast not grounded in the reference. Whether the look lands is an independent-review and rendered-output question; the script does not match art-direction keywords against the body.
10. **Lines do the work of speech, not of scenery**: no line exists only to name the place, the hour or the relationship; if the frame can show it, the line does not say it. Short fragmented lines are legitimate dialogue rhythm (interruption, stammering, rapid exchange) when the design calls for them - flag the pattern for review only when the fragments carry no intent.
11. **Shot syntax**: `[Shot 1]` carries no timestamp; every later shot has `At MM:SS.mmm`; cut times strictly increase and stay inside the Job; the number of shots equals `shot_refs`.
12. **Vocal mode realised**: voiceover uses the official phrase and a closed mouth; off-screen dialogue names its direction; device playback names the device; a listener never takes over the speaker's mouth. *Review item: the machine gate only leaves a note.*
13. **Sound budgets**: `overall_soundscape` 1–4 sentences, `non_diegetic_music` 1–3 sentences; `N/A` only for explicit silence / no score; diegetic music stays in the body; every sound event has a visible or stated trigger, and dialogue stays in front of the mix.
14. **Local coverage carries action**: a hand/foot/waist/face close-up names the visible action and its time process, not only the camera move; direction, speed, support and body state survive the cut. *Review item: the machine only checks shot syntax.*

Failures become `review-report/v2` findings (dimension + severity + evidence location): speaker/face issues → `prompt_realization`; reaction/continuity gaps → `continuity`; art-direction drift or inconsistent lighting/color → `reference_authority`; lines doing the work of scenery, or a silent Job whose emptiness the context cannot justify, are reviewed under the independent prompt review, not by a stopwatch in the validator.

## 10. Speaker IDs and ambiguous user constraints

- **Speaker IDs are per Job.** `(S1)` is the first voice that actually sounds inside that Job's own timeline; IDs do not carry across Jobs. In a 13-Job drama the same character may be `(S1)` in S01 and `(S2)` in S05. Do not renumber to keep one character's ID "stable across the film", and state the convention in the delivery notes so the reader is not surprised.
- **Voice identity is not the speaker ID.** The plan's `voice_profiles[].voice_id` (VOICE-001) is the cross-Job character voice; `(S1)` is only this prompt's sounding order. Write the voice description from the profile once, then reuse it, so the same character does not change timbre between Jobs.
- **Fixed voice text is copied, not paraphrased.** At a character's first speech in every independent Job, use the exact `voice_description` from that character's effective Voice Profile, then keep the same `(Sx)` across all Shots in this Job. Emotions and volume go in the delivery clause, never in a rewritten base voice. A Job that starts with the same character still needs the fixed description; the model does not remember the previous Job.
- **`<Audio N>` voice reference is not `fully_copy`.** When an audio input is supplied only for a speaker's timbre/delivery, define it in `subject_definitions` against that speaker's `(Sx)`, label the relation `reference`, and do not reuse its original dialogue or claim signal-level cloning. `fully_copy` is reserved for a pre-cut complete soundtrack. If the workflow/template has no audio slot, do not write `<Audio N>` as if it were injected.
- **A voice from behind a subjective camera**: `the man whose eyes the camera is (S1) says, off-screen, <d>...</d>`. The speaker gets no `<Subject N>` unless a reference asset defines him.
- **Ambiguous constraints are settled by asking the user, not by default.** When a user constraint can be read more than one way (`the man does not appear`: may his hands enter a first-person frame?), write the reading you used into the plan and list it as an explicit question in the delivery summary.

## DICI capability interface

| Item | Value |
|---|---|
| capabilities | `review.h3_prompt` |
| input_contract | `director_plan`, `reference_resolution`, `model_plan` |
| output_contract | `job_prompts`, `prompt_audit` |
| does_not_own | shot design, asset generation, engine switching, model routing |

Write prompts only after `capability-resolution.json` has no hard blocker. A `<Picture N>` slot means a soft reference; a native first frame appears in `frame_conditions`, not as another Picture. Do not turn a resolved soft reference into a claim that the first frame is locked.

