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
| `handoff_in` / `handoff_out` | 交接状态：进入/结束的具体身体状态（部位+朝向+持物） |

## 交接纪律（跨段一致性的锚）

- 上一段 `handoff_out` = 下一段 `handoff_in`（逐字衔接，不许状态跳变）；
- 第一段 `handoff_in` 为空（开场从参考静态/动作起势进入）；
- 交接写**可见身体状态**（"右手保持抬起 45°，掌心朝观众"），不写抽象"延续动量"。

## 产出

`segment-plan.json`（schema：`schemas/segment-plan.schema.json`）→ 交
h3-multimodal-prompt 写每段提示词 → 交 python-script-generator 绑定执行。

**派生来源**：业务母稿是唯一创作源，脚本自动派生 `task/segment-plan.json`，不要求 AI 再手写一份：
- **Dance**：`gen_build_config.py derive_dance_segments()` 从 `task/storyboard.json`（Shot Timeline / start_state / end_state / 镜头摘要）与 `task/dance-composition.json`（visual_event / motions）派生 S01… 段计划；`action_previsualization` 若导演决定需要预演，只在 storyboard 段（或 composition 段）声明一次并自动带入；`cuts_manifest` 只提供存在文件的显式 `audio_file`，不猜音轨。
- **Motion Transfer**：`derive_transfer_segments()` 从 `master/transfer-plan.json` 派生；段内可选 `action_previsualization` 同样自动带入。
- **Drama**：`director_plan`（drama-plan）直接进入构建配置，不另建 segment-plan。
- **Galgame**：不进入 H3 视频构建；`tools/galgame_visual_plan.py` 从 `task/galgame/story-master.json` + `task/galgame/assets.json` + Ren'Py 脚本 `game/script.rpy` 派生只读 `task/galgame/visual-plan.json`，记录 label 可见背景/CG/角色状态、母版变体链与分支连续性，不新增独立创作母稿。
