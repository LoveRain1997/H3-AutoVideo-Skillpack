---
name: video-segment-planner
description: Map director Shot timeline onto H3 generation Jobs and audio slices — Shot-First time mapping, window/long-shot execution strategies, audio slice alignment, and the derived segment-plan.json contract.
---

# Video Segment Planner（分段计划）

## 输入

- `cuts_manifest.json`（有音乐：audio-lyric-splitter 产出的段边界+节奏点+字位）
- 无音乐：按动作链自然边界设计段落；**导演/规划层不设固定秒数上下限**（1 秒、3 秒、30 秒、60 秒或更长均可按创作需要），不按引擎秒数机械截断。执行层按作用阶段选择：普通单窗内的镜头用单次生成；预先完整规划的连续长镜头优先同 Job `windowed_long_video`（生成过程内部连续；windowed 工程上限 600 秒，支持 Tela Sliding Window 与 ComfyUI `MiniMaxH3ContextWindows`）；需要先出前段实际画面再设计后段的分阶段反馈迭代（同 `shot_id` 无切镜）用跨 Job 媒体条件续接——CF 真实接通 AddGuide 链（不限总时长 >15s），Tela `tela_extend`（含 `latent_extend` 潜空间直传）。单窗上限只是执行能力，不是艺术拆分规则；约 5 秒只是质量参考，动作链必须做得完。
- `task/director-manuscript.md`（唯一艺术权威，含编舞与镜头设计）与 `task/storyboard.json`（Shot 最小执行时间轴）；`reference-map.json` 在有参考绑定按需使用。`dance-composition.json` 仅在动作库映射或旧工程兼容时可选存在，不是必填输入。

## 段边界规则

1. 音乐乐句切分（`cuts_manifest`）首先服务**音乐结构分析与参考音频切片映射**，不等于导演镜头边界：默认镜头组织遵循镜头优先生产（Shot-First），切镜点由导演按观看效果决定；独立摄影镜头各自生成素材再用 `h3av edit` 拼回母带音乐，或同一长镜头用技术窗口/连续续接。音频切片按 Job 实际时间范围映射（切词规避、气口与节拍只作为导演选切点时的音乐参考），不得为了对齐乐句自动拆导演镜头。
2. 无音乐：按动作链与摄影镜头自然边界设计。独立切镜点优先对应独立生成素材段；真实连续动作链保持连续（约 8–12s 只是常见节奏参考，不是秒数上限，短至 1 秒或长至 30/60 秒均可按内容成立），超出单窗的部分交给执行层窗口化/连续续接。
3. 单个生成任务（Job）的 `seconds` 必须与该生成段提示词声明时长、绑定的参考/切片音频时长一致（误差 <0.2s）。生成素材段时长与最终剪辑成片镜头时长允许不同：短镜头可从较长素材经 `edit-plan.json` 选取 `in_frame`/`out_frame` 区间，规则与命令见[生成连续性政策](../../references/generation-continuity-policy.md) §0.5 与 §7.4。

## 每段必填

| 字段 | 内容 |
|---|---|
| `id` / `seconds` / `audio_file` | 合同必填（喂 runner） |
| `beats` / `lyric_events` | 段内节奏点与字位（卡点用；无歌词则空） |
| `prompt_file` / 执行绑定 | 多 Job 段落各自的提示词路径与实际素材/时间区间 |

编舞摘要、镜头语言、段界姿态/视线说明不写入 `segment-plan.json`：它们属于导演母稿与原生 H3 提示词，Python 只派生真实时间、音频、预演与生成绑定。`task/segment-plan.json` 是执行派生文件，不要求 AI 另写一份摘要。

## 段界交接纪律（标准影视转场优先，不作伪继承）

- 独立生成段之间默认选标准影视转场（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、拍点硬切、声音桥等），在导演母稿和原生提示词里写清切点两侧各自的第一帧、景别、视线和动作切点；下一段自足建立第一帧，不要求跨段逐字复制姿态、支撑脚、重心、手位、衣摆、发丝，也不把这些说明写进执行用 `segment-plan.json`。
- 只有真正一镜到底无缝（同 Job `windowed_long_video`、已验证 Tela `extend_from`、真实接通的 ComfyUI `AddGuide`）才写连续承接并核对真实媒体绑定；声明的文字不等于模型会复制上一段尾帧。
- 第一段开场可从参考静态或设计起势进入；结束后下一段如何起势写在导演母稿与提示词中，供选择转场或软参考，不写成无法验证的精确继承合同。

## 产出

`segment-plan.json`（schema：`schemas/segment-plan.schema.json`）→ 交
h3-multimodal-prompt 写每段提示词 → 交 python-script-generator 绑定执行。

**派生来源**：业务母稿是唯一创作源，脚本自动派生 `task/segment-plan.json`，不要求 AI 再手写一份：
- **Dance**：`gen_build_config.py derive_dance_segments()` 从 `task/storyboard.json`（Shot 最小时间轴、显式 `generation_strategy` / Job 分区）派生 S01… 段计划（含真实音频映射与可选预演绑定），不从 `start_state / end_state` 或摘要生成正文；`dance-composition.json` 可选存在（存在也不限制 v2 镜头段映射）；`cuts_manifest` 只提供存在文件的显式 `audio_file`，不猜音轨。
- **Motion Transfer**：`derive_transfer_segments()` 从 `master/transfer-plan.json` 派生；段内可选 `action_previsualization` 同样自动带入。
- **Drama**：`director_plan`（drama-plan）直接进入构建配置，不另建 segment-plan。
- **Galgame**：不进入 H3 视频构建；`tools/galgame_visual_plan.py` 从 `task/galgame/story-master.json` + `task/galgame/assets.json` + Ren'Py 脚本 `game/script.rpy` 派生只读 `task/galgame/visual-plan.json`，记录 label 可见背景/CG/角色状态、母版变体链与分支连续性，不新增独立创作母稿。
