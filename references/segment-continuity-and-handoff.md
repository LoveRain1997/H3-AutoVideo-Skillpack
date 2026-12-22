# Segment Continuity and Hand-Off

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../REVIEW_POLICY.md)。

本文档按生成模式分两段：**drama（短剧）** 见下；**dance（舞蹈 MV）** 见末尾。两段的交接对象不同，不要互相套用对方的身体假设。

---

## Drama hand-off state (mode=drama)

拆成长短 Job 不是一串独立镜头。每个 Job 是同一部短剧连续叙事里的一个生成单元，状态必须沿 Job 链承接。

### 必填交接字段（`handoff_in` / `handoff_out`）

- `character_state`：角色可见身体姿态、站位、视线、与他人的距离；
- `camera_state`：机位高度、景别、构图、前景/后景虚实；
- `movement_direction`：下一 Job 开场的运动方向或静止状态。

### 延伸交接状态（可选；状态语义承接，不要求逐字一致）

- `knowledge_state`：角色此时知道什么、误解什么、尚不知道什么；
- `prop_state`：关键道具的归属、位置、手持还是放置；
- `emotional_state`：开场/收尾情绪，以及情绪由哪一拍触发。

### 连续性原则

- **拆镜不重置**：后一个 Job 的 `handoff_in` 复现前一个 Job 的 `handoff_out`，不得回到中立站姿、不得重新做入场铺垫。
- **信息不遗忘**：角色刚获得的信息在下一 Job 仍然成立；不得让角色表现出尚未得知的内容，也不得遗忘已知信息。
- **道具不复位**：已被拿起/移动/交出的道具，下一 Job 必须在对应位置或归属手里。
- **情绪有承接**：转折后的情绪沿角色状态延续，除非节拍明确写出新的情绪触发。
- **交接可追溯**：评审「分段连续性」「动作连续性」必须引用具体 Job 或 Shot id；计划里只记结论，不把调度含义写进提示词正文。

### 与导演计划的对应

- 规划层：`task/drama/drama-plan.json` 记录每个 Job 的 handoff_in / handoff_out；脚本检查锚文存在、结构化状态引用、实际资源及审计回执，不要求相邻锚文逐字相同。
- 提示词层：AI 根据承接状态编写开场和收尾，允许同义表达；重复必要的人物/场景/持续动作描述完全合法。连续性由 AI 对照母稿与前后段审核，不搜索固定首尾词、锚文原句或用重复率评分。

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

### Physical hand-off state

A usable hand-off describes at minimum:
- supporting foot and center-of-mass direction;
- pelvis/torso orientation and body level;
- arm/hand positions;
- head/gaze direction;
- any prop contact/position;
- remaining body/hair/skirt/sleeve momentum;
- camera's final physical position and composition if the next segment must match it.

The next segment re-establishes the hand-off state as its opening, then continues the movement. In a normal seam this is done through `handoff_in` + real state references carried by the actual model input (declared as the segment's `runtime_refs` with `source_job` and `authority`, a bound cross-asset state keyframe, or native frame / AddGuide / extend from the source unit — not forced to be the immediately previous clip) + camera design; it does **not** require repeating the previous segment's final frame or copying its camera. A seam the design continues is never carried by text alone, whatever its entry method; `transition.type=hard_cut` is only an editing cut, not an automatic state break — only an explicit `continuity_reference: ["none"]` (or an explicit narrative/spatial jump) says the seam carries no previous state. Do not return to a neutral stance, add a fresh introductory pose or restart the phrase unless the musical/directorial plan explicitly calls for it. Only a genuinely uninterrupted shot over the engine's single-window limit uses a real continuity route: ComfyUI uses a wired AddGuide chain; Tela uses `render_strategy=windowed_long_video` inside the same Job.

### Local clocks and music

Each segment's H3 timeline begins at local zero. The source-global position is kept in the segment header/manifest. The audio slice must correspond exactly to the source interval. Segment two and later must use the correct slice, not the full song restarted from the beginning.

### Two editorial relationships (not generation modes)

1. **Body-state hand-off**: the next part re-establishes the same supporting foot, weight, orientation and momentum, then continues. Camera may be redesigned.
2. **Local-detail match**: the previous segment ends on a chosen hand/wrist/face/hair/costume detail in motion; the next begins on that same detail and motion vector, then reveals the body. Use only when explicitly designed; do not confuse it with exact pose continuation.

Neither relationship selects a generation technique by itself. Normal continuity uses ordinary early-frame references. An uninterrupted shot over the engine's single-window limit is a separate exception: ComfyUI uses AddGuide across Jobs; Tela uses `windowed_long_video` within one Job.

When the ComfyUI AddGuide route is chosen, the guide is the previous segment's **last 22 frames**, not one tail image: `VHS_LoadVideo` (`skip_first_frames=total-22`, `frame_load_cap=22`) → `GetImageRangeFromBatch` (`start_index=-1`, `num_frames=22`) → `ImageAddNoise` (`seed=567`, `strength=0.5`, tunable 0.2–0.5) → `MiniMaxH3AddGuide.image` (`frame_idx=0`). 22 is the first usable step on the `17k+5` grid; 5 frames re-poses at the seam and a single tail frame is only a soft reference. The noise suppresses the over-clean, oily highlight transition produced by straight frame copying. Those 22 frames are a replay of the previous tail, so they are trimmed from each segment head at the edit/merge stage — never cut on the generation side, which would break audio and frame-count alignment.

### Segment self-containment

Every segment repeats all rules required for independent generation: reference authorities, visual lock, environment/lighting lock, movement engine, H3 audio relation, camera behavior, and local timing. Do not depend on the model remembering previous prompts.

### Native output policy

If H3 output is slightly longer than nominal duration, do not trim it automatically. Preserve native generated audio and follow the agreed concatenation procedure. Any exception must be explicit and documented.

