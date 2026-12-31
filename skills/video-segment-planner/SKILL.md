---
name: video-segment-planner
description: Plan the segment timeline for multi-segment H3 dance videos — durations from music manifest or action capacity, per-segment choreography/camera summary, cross-segment hand-offs, and the segment-plan.json contract consumed by prompt assembly and the runner.
---

# Video Segment Planner（分段计划）

## 输入

- `cuts_manifest.json`（有音乐：audio-lyric-splitter 产出的段边界+节奏点+字位）
- 无音乐：按动作链自然边界设计段落；**导演/规划层不设固定秒数上下限**（1 秒、3 秒、30 秒、60 秒或更长均可按创作需要），不按引擎秒数机械截断。执行层按锁定引擎自动选单窗、窗口化或跨 Job 拼接：ComfyUI 单窗 15 秒，更长走同 Shot 多 Job+真实接通 AddGuide 链或多 Job 拼接；Tela `single_pass` 651 帧（27.125s/24fps），更长自动进入同一 Job 的 `windowed_long_video`（工程防呆上限 600s）或 `tela_extend`。单窗上限只是执行能力，不是艺术拆分规则；约 5 秒只是质量参考，动作链必须做得完。
- `dance-composition.json`（唯一权威编舞源）/ `reference-map.json`

## 段边界规则

1. 有音乐：段边界 = manifest 的合法切点（不切词、落气口贴节拍）；段长即音频实长。
2. 无音乐：按动作链自然边界切（约 8–12s 只是常见节奏参考，不是秒数上限，短至 1 秒或长至 30/60 秒均可按内容成立），边界优先落在动作 recovery 点；超出单窗的部分交给执行层窗口化/拼接。
3. 每段 `seconds` 必须与提示词声明秒数、音频实长三者一致（误差 <0.2s）。

## 每段必填

| 字段 | 内容 |
|---|---|
| `id` / `seconds` / `audio_file` | 合同必填（喂 runner） |
| `beats` / `lyric_events` | 段内节奏点与字位（卡点用；无歌词则空） |
| `choreography_summary` | 本段动作链摘要（能量/重心/主肢体） |
| `camera_summary` | 本段镜头（类型+幅度+速度，一切一个运镜） |
| `handoff_in` / `handoff_out` | 段界设计记录：所选标准影视转场或真实无缝机制、双方第一帧的可见身体/道具状态摘要（不是跨独立 H3 精确物理继承的保证） |

## 段界交接纪律（标准影视转场优先，不作伪继承）

- 独立生成段之间默认选标准影视转场（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、拍点硬切、声音桥等），写清切点两侧各自的第一帧、景别、视线和动作切点；下一段自足建立第一帧，不要求 `handoff_out` 与下一段 `handoff_in` 逐字相同或精确继承支撑脚、重心、手位、衣摆、发丝。
- 只有真正一镜到底无缝（同 Job `windowed_long_video`、已验证 Tela `extend_from`、真实接通的 ComfyUI `AddGuide`）才写连续承接并核对真实媒体绑定；声明的字段不等于模型会复制上一段尾帧。
- 第一段 `handoff_in` 可空（开场从参考静态或设计起势进入）；`handoff_out` 写本段结束时实际可见/设计的姿态、视线、道具与声音状态，供下一段设计转场或选择软参考，不写成无法验证的精确继承合同。

## 产出

`segment-plan.json`（schema：`schemas/segment-plan.schema.json`）→ 交
h3-multimodal-prompt 写每段提示词 → 交 python-script-generator 绑定执行。

**派生来源**：业务母稿是唯一创作源，脚本自动派生 `task/segment-plan.json`，不要求 AI 再手写一份：
- **Dance**：`gen_build_config.py derive_dance_segments()` 从 `task/storyboard.json`（Shot Timeline / start_state / end_state / 镜头摘要）与 `task/dance-composition.json`（visual_event / motions）派生 S01… 段计划；`action_previsualization` 若导演决定需要预演，只在 storyboard 段（或 composition 段）声明一次并自动带入；`cuts_manifest` 只提供存在文件的显式 `audio_file`，不猜音轨。
- **Motion Transfer**：`derive_transfer_segments()` 从 `master/transfer-plan.json` 派生；段内可选 `action_previsualization` 同样自动带入。
- **Drama**：`director_plan`（drama-plan）直接进入构建配置，不另建 segment-plan。
- **Galgame**：不进入 H3 视频构建；`tools/galgame_visual_plan.py` 从 `task/galgame/story-master.json` + `task/galgame/assets.json` + Ren'Py 脚本 `game/script.rpy` 派生只读 `task/galgame/visual-plan.json`，记录 label 可见背景/CG/角色状态、母版变体链与分支连续性，不新增独立创作母稿。
