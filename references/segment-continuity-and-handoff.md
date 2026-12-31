# Segment Continuity and Hand-Off

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../REVIEW_POLICY.md)。

本文档按生成模式分两段：**drama（短剧）** 见下；**dance（舞蹈 MV）** 见末尾。两段的交接对象不同，不要互相套用对方的身体假设。

---

## Drama hand-off state (mode=drama)

拆成长短 Job 不是一串独立镜头。每个 Job 是同一部短剧连续叙事里的一个生成单元，状态必须沿 Job 链承接。

### 权威状态时间线（`blocking.state_timeline`）

多镜/多 Job 的 Scene 以 `drama-plan.json` 中的 `scenes[].blocking.state_timeline` 为世界状态唯一权威：

- 每行是 Scene 时钟上变化后的完整持久快照，至少包含 `state_id`、`at`、`characters`、`props`、`event_refs`；未变化时延续最近状态，不复制冗余快照。
- `characters` 必填 `character_id / position / pose / orientation / support`，可带 `gaze`、`motion`、`appearance_state_asset_ids`、`eye_state`。离画角色仍保留在快照中，不能因不入镜而删除或治愈状态。
- `props` 必填 `asset_id / state`，可带 `holder`、`location`；道具交接、移动、开合变化进入新快照并引用事件。
- 状态变化由 `scene_timeline` 事件触发：`actor_events[].state_after` 必须指向事件结束时刻的快照并列入该快照的 `event_refs`；事件前保持旧状态。
- 只有明确时间/地点跳跃的 Job 起始才写 `discontinuity_reason`；前段出口不采用跳跃后的状态，但持续身份/服装事实仍由静态参考承担。

### Job 交接如何派生

- Job 的 `handoff_in` / `handoff_out` 由 `tools/drama_state.py` 从 `state_timeline` 投影：`projected_handoff` / `project_handoffs` 生成 `state_id / characters / props`，并写入 `build_drama_job_context.py` 的 Job 上下文与 `world_state_intervals`。
- 母稿的 `handoff_in/out` 不手写 `characters`、`props`、`state_id`；这些字段只由 `drama_state.py` 从 Scene 时间线投影生成，导演只填写 `prompt_anchor`、`appearance_transition`、`camera`、`world`、`audio` 等艺术字段。
- `handoff_in/out` 的 `camera`、`world`、`prompt_anchor`、`audio` 仍承载镜头/声音/锚文设计；摄影机交接与音频交接不是世界状态时间线的一部分。
- 连续性模式与锚点必须显式：同镜头续接、同场景换机位、反应镜头和跳转规则由 `drama_state.state_errors` 校验；`text_only` 不能充当延续载体的视觉输入，换机位不能用 `native_start / addguide / tela_extend` 冒充旧机位继承。

### 连续性原则

- **拆镜不重置世界/剧情状态，但不承诺精确姿态继承**：后一个独立 Job 的 `handoff_in` 记录前一个 Job 的剧情、道具归属、信息与外观状态，不回到中立设定、不重新做入场铺垫；这些是导演设计与审阅记录。独立生成 Job 的画面起点仍按标准影视转场自足建立第一帧（或真实一镜到底机制绑定前段媒体），不能要求文字或软参考精确复制上一段支撑脚、重心、手位、衣摆或发丝余势。
- **信息不遗忘**：角色刚获得的信息在下一 Job 仍然成立；不得让角色表现出尚未得知的内容，也不得遗忘已知信息。
- **道具不复位**：已被拿起/移动/交出的道具，下一 Job 必须在对应位置或归属手里。
- **情绪有承接**：转折后的情绪沿角色状态延续，除非节拍明确写出新的情绪触发；情绪/信息承接由导演设计与评审判断，不伪装成脚本可判定字段。
- **交接可追溯**：评审「分段连续性」「动作连续性」必须引用具体 Job 或 Shot id；计划里只记结论，不把调度含义写进提示词正文。

### 与导演计划的对应

- 规划层：`task/drama/drama-plan.json` 记录 `state_timeline`、事件与必要的 `handoff_*` 设计字段；脚本检查时间线、事件引用、投影一致、连续性锚点、实际资源及审计回执，不要求相邻锚文逐字相同。
- 提示词层：AI 根据承接状态编写开场和收尾，允许同义表达；重复必要的人物/场景/持续动作描述完全合法。连续性由 AI 对照母稿与前后段审核，不搜索固定首尾词、锚文原句或用重复率评分。
- 统一架构与参考权责见 [统一连续性架构](../core/quality/consistency-architecture.md) 与 [参考权威](../core/quality/reference-authority.md)。

---

## Dance hand-off state (mode=dance)

### One long dance, multiple generation jobs

Splitting a long work into H3 segments does not create separate independent dances. Each segment is a generation unit within one continuous choreography and music plan. **But “one continuous dance” does not mean “one continuous camera”**: segments may share movement theme, costume and stage while each uses a new angle, shot size or observation side. The edit is designed in `storyboard.json`; the generation hand-off only carries what the next unit truly needs. The full rule is `generation-continuity-policy.md`.

### Segment structure

For each segment, document:
- segment ID and duration;
- source global start/end;
- segment-local timeline;
- exact audio slice (if supplied);
- movement engine and chosen chains;
- first-frame incoming state;
- major peaks and recoveries;
- final outgoing state;
- camera start/path/end;
- next segment linkage or final ending condition.

### Segment boundary: seamless one-take or standard film transition

An independent H3 Job cannot be asked to "inherit" precise body state across a boundary by text or a soft reference image. Support foot, center of mass, hand position, gaze, hair/skirt/sleeve momentum and exact camera position are generation outcomes, not transferable variables; do not write "carry the previous pose/momentum/dress hem into the next segment" as if the model were guaranteed to reproduce them. At every physical segment boundary choose one of two valid designs:

1. **True seamless one-take (no edit):** only when a real engine continuity mechanism is bound and verified — same-Job `windowed_long_video`, Tela `extend_from`, or ComfyUI `AddGuide` with its real video chain. The boundary is not a cut; prompts continue one shot without re-opening or resetting, and actual media overlap is trimmed. Still inspect the rendered seam; binding proves input, not visual success.
2. **Standard film transition (default for independent Jobs):** treat the boundary as a real edit. Each Job is a self-contained shot with its own first frame, action and camera. Do not claim exact pose, clothing hem, hair, skirt, sleeve or momentum inheritance. Name an actual editing transition in the plan and in both neighboring prompts, for example:
   - hard cut with shot-size or angle contrast;
   - opening on a local detail close-up (hand/wrist/neck/hair/prop/eye) then revealing the body;
   - eyeline match or gaze-guided cut (end on a look, open on what is seen or on a matching gaze);
   - match cut on action / motion vector;
   - graphic, composition or colour match;
   - foreground wipe / occlusion reveal (arm, mech, pillar, passerby, hair);
   - whip pan / motion blur;
   - insert shot, cutaway or reaction shot;
   - sound bridge (J-cut / L-cut) or cut on the musical downbeat.
   Use these cinematic terms explicitly; "action relay", "state handoff", "inherit the exit state" without a named transition or real continuity mechanism is not a valid seam design.
3. **Optional soft state reference:** a previous-frame screenshot may be attached as a soft visual anchor only when deliberately designed; it guides approximate appearance and never guarantees exact support, hand placement or fabric motion. It is not a substitute for a named film transition or a real seamless mechanism.

For each segment still record its own duration, audio slice, movement engine, first-frame decision, major peaks, ending state and camera path. Do not return to a neutral stance or add an explanatory restart inside a continuous phrase unless the edit design explicitly calls for it; a standard film transition starts the new shot at the chosen cut point, not at a generic reset pose.

### Hand-off layers

Apply the three layers in `generation-continuity-policy.md` §0 to every hand-off: `boundaries`, `entry_preparation`, `handoff_in/out` and storyboard states are **design declaration**; `reference-resolution.json`, actual input slots, resolved `source_job` `runtime_refs` frames, state assets/keyframes, native frames/pins, AddGuide `video_ref` or `extend_from` are **actual binding**; the rendered clip is **execution observation** (`not_run` until watched or authorized review). `reference_preview` in Job context is planning material, not binding proof — re-check build/run artifacts before claiming a state reference is attached.

Use the [photography baseline](physical-camera-and-movement.md#光色连续性与曝光漂移) for light and colour at a hand-off. State the local change in the shot and verify the resulting transition in the footage.

### Local clocks and music

Each segment's H3 timeline begins at local zero. The source-global position is kept in the segment header/manifest. The audio slice must correspond exactly to the source interval. Segment two and later must use the correct slice, not the full song restarted from the beginning.

### One-take or transition, not pseudo-inheritance

1. **True seamless one-take**: use a real continuity route — Tela `windowed_long_video` within one Job, Tela `extend_from` across Jobs, or ComfyUI `AddGuide` across Jobs. The seam is not an edit; no new establishing gesture or camera reset. Media overlap and audio are handled per the engine contract, and the rendered seam is inspected.
2. **Standard film transition**: when two independent Jobs are joined by an edit, write a real transition grammar on both sides — for example local-detail close-up opening, eyeline match / gaze guide, action match cut, foreground occlusion wipe, whip pan, shot-size contrast hard cut, insert/reaction shot, sound bridge or downbeat cut. The next Job establishes its own first frame from that chosen edit point; it does not inherit the previous Job's exact support foot, hand position, clothing hem, hair or momentum.

翻拍和动作迁移先按源切点与授权决定保留哪些剪辑，再按动作乐句和引擎容量拆 Job。源片内切、独立生成边界和后期剪点分别处理。按段直传的切片从本地首帧起读，原片时间只供追溯；同段声音另核起止。LoRA 的创作意图要对照实际请求中的模型、权重与作用分支，不能从文字说明推定已加载。

写两侧提示词时先确定本段界是“真实一镜到底无缝”还是“标准影视转场”。无缝路线只写真实绑定机制与连续动作；标准转场路线写清具体转场名称及切点两侧各自的第一帧/镜头景别，不写“衣摆、发丝、裙摆余势继承”“上一段重心自动带入下一段”这类独立生成无法保证的伪继承。若改机位或换人，交代匹配的视觉落点（视线、形状、动作相位、遮挡、声音桥）和声音进出。独立生成不自动借上一段尾帧。合片后用 `task.commands.merged_seams` 或 `film-review seam --project P --route motion_transfer --job all --merged`，按实际交付帧截取切点两侧各至多一秒并保留音轨。命令只生成原速证据，不判断接缝是否成立、不签发通过结论；必须由导演原速连看连听并作判断，必要时回查源片和密帧，未看、未听或缺证据的范围留在原有终审记录中；不得用命令成功、退出码为零或预览文件存在代替实际审听审看。

Neither relationship selects a generation technique by itself. A true uninterrupted shot over the engine's single-window limit is a separate exception: ComfyUI uses AddGuide across Jobs; Tela uses `windowed_long_video` within one Job or verified `extend_from` across Jobs. A standard film transition is an edit, not a generation technique.

When the ComfyUI AddGuide route is chosen, the guide is the previous segment's **last 22 frames**, not one tail image: `VHS_LoadVideo` (`skip_first_frames=total-22`, `frame_load_cap=22`) → `GetImageRangeFromBatch` (`start_index=-1`, `num_frames=22`) → `ImageAddNoise` (`seed=567`, `strength=0.5`, tunable 0.2–0.5) → `MiniMaxH3AddGuide.image` (`frame_idx=0`). 22 is the first usable step on the `17k+5` grid; 5 frames re-poses at the seam and a single tail frame is only a soft reference. The noise suppresses the over-clean, oily highlight transition produced by straight frame copying. Those 22 frames are a replay of the previous tail, so they are trimmed from each segment head at the edit/merge stage — never cut on the generation side, which would break audio and frame-count alignment.

### Segment self-containment

Every segment repeats all rules required for independent generation: reference authorities, visual lock, environment/lighting lock, movement engine, H3 audio relation, camera behavior, and local timing. Do not depend on the model remembering previous prompts.

### Native output policy

If H3 output is slightly longer than nominal duration, do not trim it automatically. Preserve native generated audio and follow the agreed concatenation procedure. Any exception must be explicit and documented.
