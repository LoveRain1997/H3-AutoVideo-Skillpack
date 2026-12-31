# H3 prompt reference — modes-and-references

> 原文按原章节号保留；跨章节引用查 [核心入口的章节表](../SKILL.md)。未加链接的仓库相对路径以 Skillpack 根目录为准。
## 1. 先定模式，再选字段族

本 Skill 写两种 H3 字段族，由 Job 的 `h3_mode` 决定，不能混用：

| `h3_mode` | 字段族 | 正文结构 |
|---|---|---|
| `Ref2VA` | 六段式 | `subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music` |
| `T2VA` / `I2VA` / `FL2VA` / `L2VA` | integrated 三字段 | `integrated_multimodal_description` → `overall_soundscape` → `non_diegetic_music`；不得出现 `subject_definitions` / `retention_analysis` |

**构建可达性边界（先于模式承诺核对）**：当前 `drama-plan-v2` 的 `job.h3_mode` 枚举与 `templates/build.py` 实际接入 `Ref2VA / I2VA / L2VA / FL2VA`；`T2VA` 的 integrated 三字段语法只用于纯文本草稿表达与外部支持 T2VA 的工作流，本仓库模板构建链尚未接入 T2VA（`video.h3.t2va` 实现状态为 `needs_derivation`，`capability list --id video.h3.t2va` 可查最新状态）。给可执行方案选模式时，无参考图的场景优先明确参考图来源（用户给图路径，或经用户授权本地补齐身份/场景锚点图后走 I2VA/Ref2VA），或明确标注交付物仅为提示词草稿；不把未接入构建的 T2VA 写成可直接出片的默认方案。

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

**Single audio authority (delivery soundtrack only)**: when `<Audio 1>` is a supplied complete soundtrack, `non_diegetic_music` is the field that states how it is used and must name the tag explicitly. The delivered track is pre-cut for THIS segment and used continuously and unchanged from first frame to last; no added music, looping or re-timing. Never write original full-track offsets (`from 147.44s to 161.84s of the source track`) into the prompt. This contract does not apply to a voice-identity reference (`<Audio N>` bound to a speaker), which is documented below and in `audio-direction.md`; voice reference is never a soundtrack and must not be copied 1:1.

**Reference inputs** — one image, several images, a `<Video 1>` guide, a pre-cut `<Audio 1>` — are carried through the active field family with a stated relationship. Under Ref2VA that means the six sections with `retention_analysis`; under `T2VA` / `I2VA` / `FL2VA` / `L2VA` it means `integrated_multimodal_description` plus the two sound fields, with each reference's job stated in the body. `subject_definitions` maps every label to its role in Ref2VA; no field family re-describes what an image already shows.

### 2.3 开场英雄关键帧的输入语义

导演启用 `opening_hero_keyframe` 时，先按模型实际接住的输入写，不按资产愿望写：

- **原生首帧**：`FL2VA / I2VA / L2VA` 等模板真实接住 `first_frame` 时，正文第一句必须从这张图的可见状态开始（姿态、朝向、表情、构图、光线），后续动作从该状态自然发展；不要在正文里再把它编号成 `<Picture N>`，除非构建映射确实同时送了参考槽。
- **普通软参考**：Ref2VA 或没有 `first_frame` 槽的路线，把开场图写成 `<Picture N>`，用一句说明它提供身份/开场姿态/视觉风格中的哪些维度；可以说“视觉引导”，**不得说“第一帧已锁定”**。
- **同一张图两种角色**：身份/外观按 `Project-level Visual Anchor` 继承；开场姿态/构图只属于该 Job。后续 Job 引用同一张图时，正文不得复制特写裁切、姿势和表情，除非导演明确要求。
- **无参考图建立的身份**：先写清这是新建立的创作身份；正文以锚点图为准，不声称还原不存在的原图。

`keyframe_control: native_keyframe` 才能写成原生关键帧/硬首帧；`reference_images` 只能写普通参考。模型的 `first_frame_anchor` 不是 `native` 时，不写“锁定首帧”。FL2VA / I2VA / L2VA 的首帧槽能否与普通参考图、引导视频或 pins 同用，以当前引擎版本、模板槽位与预检为准；未验证的组合不能写成已同时生效，正文只引用实际绑定的输入。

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
- **The image is the visual fact; text directs how the model uses that fact.** By default name who the Picture anchors and what it preserves (`<Picture 1> is the visual identity authority for LIU. Preserve her depicted appearance as shown.`), without mechanically restating every detail. When another visual condition competes with the identity reference — especially a `<Video N>` containing a different performer, a close-up/fisheye/silhouette/black-background shot, or a known identity leak — the director may add a short positive anchor of non-facial features already visible in the authoritative target reference (hairstyle/hair color, hair ornaments/earrings, accessories, costume structure and palette, build/silhouette, props/VFX) to reinforce the target identity. Do not restate static identity features already carried by an identity reference — no rewriting facial feature shapes, face shape/bone structure, or skin tone/texture as if redesigning the face; identity stays anchored by referring to the target reference, e.g. `the face shown in <Picture 1>`. Facial performance is allowed: gaze direction, blinks, frowning, smiling, tightened jaw, lip movement and speech mouth shapes, and emotion-driven visible facial changes describe what the character is doing, not a new identity design. Targeted identity anchoring still prefers non-facial features already visible in the authoritative target reference (hairstyle/hair color, hair ornaments/earrings, accessories, costume structure and palette, build/silhouette, props/VFX). This is targeted guidance, not a second design: never invent features the reference does not show, never rely on negative lists of the source performer's appearance as the main control, and do not turn it into a fixed template for every shot. If identity still drifts after targeted anchors, change the reference strategy or split the high-risk shot instead of endlessly stacking text. Whether text helps or competes is judged by independent review against the render; the script does not detect appearance words. **非身份 Picture（机甲、画风、纹理、道具、环境）实际画面必须无脸且无第二完整人物**：若图里仍残留同一角色的人脸、眼睛或皮肤，先回 `reference-mapper` 裁净并换新资产，不要把它称作“仅风格/机甲参考”再用否定句压住。
- **衣料物理不是服装结构设计。** 动作段只描述参考图可见衣料如何随身体受力、垂坠、摆动与接触；不借物理句规定无法从图中确认的长度、片数、开衩、层次或布料与肢体的特定互动方式。经用户明确批准的外观增减按显式 appearance change 记录（见舞蹈评审 B7），不属于擅自重设计。
- **同一人物只有一个 `<Subject N>`**：新增服饰、妆面、局部特写参考图时，把该图的职责并入已有 Subject 的锚定说明（如 "<Picture 2> supplies only the close costume detail"），**不再新建第二个 Subject**——即使写了 "same identity"，模型仍可能按两个人物实体解析。这条由评审核对（脚本不判）；只有画面里确有第二个人物时才增加 `<Subject N>`，并遵守 §5 的多人锚定。
- **Multi-person `<Picture 1>`**: every person in the image gets a separate `<Subject N>` with independent non-facial anchors (hairstyle/hair color, outfit, accessories, build/silhouette), each bound to that person's face as shown in the Picture; never describe facial features in words (see `reference-mapper` §5). Subject numbers are identities and stay fixed while screen position changes. State the person count, write each Picture→Subject mapping, and bind identities with their spatial relations in `subject_definitions` + `detailed_description`; this is the Ref2VA six-section family, not the integrated family.
- **Asynchronous duet**: each `<Subject N>` gets its own action paragraph. The non-leading performer has a concrete, renderable state or an explicitly designed continuous state (for example folded arms, weight on one leg, head turned toward the partner, sustained groove, or a declared still hold) rather than a bare unexplained "stays still"; if the design has an observing performer join at a specific second, name that second, but do not invent a join second or micro-action when the director chose continuous support, stillness or delayed participation. A non-symmetrical ending describes each performer's final state independently.
- When Video 1 serves as motion/camera reference only, the body states that the target takes its visual world from Picture 1 and that the scene itself comes from Picture 1.
- **Segment boundaries: true seamless one-take or standard film transition.** Independent H3 Jobs cannot be asked to inherit exact support foot, weight, hands, gaze, clothing hem, sleeve or skirt momentum, or camera position via text or a soft image. Default for independent Jobs is a standard film transition with a named grammar: hard cut with shot-size/angle contrast, opening on a local detail close-up (hand/wrist/neck/hair/prop) then revealing the body, eyeline match/gaze-guided cut, match cut on action/motion vector, graphic/composition/colour match, foreground wipe/occlusion reveal, whip pan, insert/cutaway/reaction shot, downbeat cut, or sound bridge (J-cut/L-cut). Write the transition in both prompts; the next Job establishes its own first frame at the cut point. A previous segment's frame may be attached as a normal `<Picture N>` soft visual anchor via `reference-map.per_segment.runtime_refs` (`capture.mode` start/end/seconds/timeline_grid; 1–9 meaningful points, not mechanical 10%/30%), but it only guides approximate appearance/pose; it does not guarantee exact pose, support or fabric motion and does not lock camera, framing or cast. Do not load the grid into AI context or require image recognition. Only when the director explicitly designs a true uninterrupted one-take does the engine continuation path apply: ComfyUI splits it into Jobs and wires the previous segment's video into a real `MiniMaxH3AddGuide` chain; Tela keeps it in one Job as `windowed_long_video` or verified `extend_from`; at build time `tela_window_plan.compile_window_prompts()` mechanically compiles one prompt block per window from the single full-shot prompt (`generation-continuity-policy.md` §12). The workflow must expose the path, it must not be bypassed, and its output must reach the active guider/sampler. Without that real wiring, a prompt must not claim continuous continuation or fabric-momentum inheritance in words alone.
- **Cross-segment consistency is image inheritance, not automatic video continuation.** When the same identity/costume/set must hold across Jobs, the same reference pictures are re-declared per segment; the build step inherits them by default from the previous segment (`reference-map.json` → `per_segment`) and produces `reference-resolution.json`. A `runtime_refs` still is only an ordinary picture extracted at runtime; it carries no latent, no camera, and no guarantee of exact pose. Only explicitly declared runtime source dependencies require a completed source Job; other Jobs remain independently runnable.
- **`reference_assist` 仅保留兼容与参考解析，不是固定创作正文注入。** 现行规则见 `core/quality/director-sovereignty.md` 创作权限：Build/Runner 禁止因该开关自动追加参考说明、关键帧描述、一镜到底或其他固定创作正文。参考映射与正文由主窗口读取计划及真实 `reference-resolution` 后写出；若特定兼容路径仍附带参考说明，不得重复同一映射，也不得让该说明引入新角色、道具、姿态或事件。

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

**Voice-timbre reference** is a distinct use: a supplied voice sample informs one speaker's acoustic identity (timbre, register, resonance, accent) **without** copying its original words, timing, signal or emotional performance. The current line's emotion, subtext, pauses, breathing and intensity come from the director's performance direction and are performed natively by H3. Bind that `<Audio N>` to the target speaker's `(Sx)` in `subject_definitions`, state `reference` in `retention_analysis`, and keep the same `(Sx)` in the body. Never label it `fully_copy`, never describe it as a soundtrack, and never emit `<Audio N>` when the workflow has no verified audio reference input. Do not bake `always calm/gentle` into the fixed voice identity; keep the identity description acoustic only.

**Audio input contract — two distinct paths**:
1. **Delivery soundtrack** (`audio_file` → `audio_input` / mux track): the file is already the complete, pre-cut soundtrack for that segment. Use it in full from first frame to last; the relationship word is `fully_copy`. Original-track offsets belong in `cuts_manifest.json` and never repeat in the H3 body.
2. **Voice identity reference** (`voice_references` → independent voice-reference slot): the sample is never the soundtrack and never muxed. Tela uses `--ref voice.wav` plus explicit `--audio generate`; ComfyUI wires a separate `LoadAudio` to H3 `ref_audios.ref_audio_N`. The two paths are mutually exclusive within one Job; a segment with a voice reference generates its dialogue natively, not from the sample. A segment with neither has no `<Audio N>` and writes its soundscape in words instead.

