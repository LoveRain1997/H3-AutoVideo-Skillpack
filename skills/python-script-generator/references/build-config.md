# build-config —— 构建配置合同

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

> 构建器是 Skillpack 共享的 `templates/build.py`，由 `h3av build --project <工程>` 或 `python templates/build.py --project-root <工程>` 直接执行，不复制进任务目录，禁止手改。
> `task/build-config.json` 由 `python scripts/h3av.py config generate <工程> --write` 从工程事实生成；
> 默认只检查，`--write` 才落盘，并写 `task/build-config.source.json` 记录字段来源。
> 正式 `h3av build` 在调用 `task/build.py` 前会自动刷新派生字段（段时长、显式裁切项目的 `postprocess.trim_frames`、音频切片与提示词路径），确保消费当前 storyboard/cuts_manifest 权威快照；不要手改这些派生预算来绕过刷新，刷新失败会以 `E_BUILD_CONFIG_REFRESH` 阻断构建。
> 生成后运行 `python task/build.py`，得到 `workflow*.api.json`、`project.json`、`execution-policy.json`、
> 以及 `variants` 声明的试片工程文件；不再生成合并提示词 Markdown。
> Schema（`schemas/build-config.schema.json`）是程序校验合同，不是供 AI 复制的模板。
> 生成器会把 `segment-plan` 的逐段 `ref_files` / `audio_file` 写成 `scenes.overrides`：`build.py`
> 不会自动合并非 `list` 来源的段字段，不写这一层，参考图和音轨会在构建后静默丢失。
> Tela 的 `workflows` / `video_map` / `capabilities` 由生成器从包内能力定义与模板生成；
> ComfyUI 的节点映射必须来自真实工作流分析并显式写入。

## 自动派生与时长分离（现行）

- **动作迁移**：`master/transfer-plan.json` 是唯一导演权威源。`config generate` 自动派生 `task/segment-plan.json`（段落 ID、目标时长、源时间窗、prompt_file、sequence_ids、handoff_in/out、`generated_from.sha256` 与参考绑定），不再让 AI 手写第二份执行计划；上游 transfer-plan 改动后自动替换派生文件并备份旧版。`video_ref` 从统一素材清单/政策派生（优先 `motion_reference_policy.mitigation_asset_id`，其次 manifest 唯一源视频/`video_ref.asset_id`）；段级显式 override 优先。
- **统一素材**：`assets/manifest.json` 校验 asset_id 唯一、路径在工程内、文件存在、sha256 与当前字节一致；`reference-map.json` 存在 manifest 时每条 `assets[]` 必须带已登记 `asset_id`，`source` 与 manifest 路径一致。素材修改会立即可见为哈希失效。
- **Native Duration First（设计时间 / 生成事实 / 交付时间分离）**：`target_seconds` 是导演设计目标；`generation_frames / generation_fps / generation_seconds / grid_headroom_seconds` 是请求网格估算，不是 H3 必须精确交付的帧数合同。默认 `trim_to_target=false`，不生成 `trim_frames`/`delivered_seconds` 交付裁切预算；Runner 探测实际生成文件后按真实时长合成、分集并写入 `run.json` 的媒体事实（实际秒数、帧数、帧率、音轨、起止 PTS、哈希）。只有项目显式 `postprocess.trim_to_target=true` 才启用旧交付裁切预算，`trim_frames` 仍按累计时间边界取整分配并在对应段写 `delivered_seconds`；是否显式裁切由业务需要决定，不把预设帧数用于硬验收。舞蹈音乐同步不用全片帧预算纠偏：每个 Job 生成后以原生音频对齐对应原始音乐切片，局部重定时并保存校准记录，全部校准后再用原始音乐母带合成；不可靠时不强行变速。
- **背景风险决策**：`motion_transfer` 的 `motion_reference_policy` 在 `reference-map.json` 根字段或 `task/motion-reference-policy.json` 校验；高风险无可用缓解资产时按 `E_MOTION_BACKGROUND_RISK` / `E_MOTION_MITIGATION_CAPABILITY_MISSING` 阻止编译，不靠提示词声明蒙混。

教训：在此之前每个任务都由 AI 现写一份 `task/build.py`，写对它要靠读 Runner 源码；仓库里没有样例，
它的职责在六处文档里说法不一。启动脚本早先也是 AI 现写，出过事才改成模板。

## 职责边界

| 这件事 | 谁做 |
|---|---|
| 从段清单、提示词、音频、参考图、能力定义生成配置 | `tools/gen_build_config.py`（`h3av config generate`） |
| 分析工作流，确定节点号与映射（ComfyUI） | AI，把真实分析结果显式写成 `video_map` / `image_map` 工作流事实 |
| 加节点、补连线（如续接链）、从界面工作流导出某条链 | AI 直接编辑 API 文件后落盘到任务根目录；配置里只写 `file` 与 `expect_output` |
| 复制源工作流、删纯预览节点、改节点输入值（布尔开关、模型或图片名、新建空的参考图槽） | 配置的 `workflows[]`，模板执行 |
| 每段的 id 与时长 | 来源文件，生成器只读不发明 |
| 每段的参考图、音频、续接、种子 | 来源文件 + 显式配置；生成器缺事实即报错 |
| 提示词正文 | `prompts/segNN.md` 里 `## H3 BODY` 之后；生成器只做存在性与非空检查 |
| 静态校验、Runner 预检的同款规则、调用校验器 | 生成器 + 模板；任何一项不过就不写配置/不写工程 |
| 启动服务、提交生成 | Runner（`python run_all.py`）；模板不碰 |

模板不做的事，一律不是因为做不到，而是因为那属于创作或拓扑决策，必须由 AI 明确写下、可审阅。

## 最小配置

```json
{
  "schema": "build-config/v1",
  "mode": "drama",
  "workflows": [{"file": "workflow_first.api.json", "source": "task/workflow_source.api.json", "expect_output": "92"}],
  "video_workflow": "workflow_first.api.json",
  "video_map": {
    "prompt": {"node": "138", "field": "value"},
    "seconds": {"node": "132", "field": "value", "source": "seconds"},
    "video_output": {"node": "92"}
  },
  "scenes": {"from": "director_plan", "defaults": {"ref_files": ["reference/picture_1.jpg"]}}
}
```

`python task/build.py --dry-run` 只校验并打印将写入的文件，不落盘。

## 参考图槽绑定

`ref_files` 数量决定绑定方式，两种形式都由构建期 `check_map_against_graph` 与 Runner 同一套语义校验：

- **单参考**：`video_map.image_input = {node, field, source: "reference_image"}`，该槽吃 `ref_files[0]`。
- **多参考**：`video_map.image_input_slots = [{node, field, match?}, ...]`，每槽一个独立加载节点
  （CF 里即每槽一个 `LoadImage`，各接到工作流的 `ref_images.ref_image_0/1/...` 链接）。
  槽带 `match` 时按参考图路径的稳定片段（或精确文件名）语义取图，不按 `ref_files` 顺序灌槽——
  段的 `ref_files` 顺序会随镜头变化，按序灌槽会把人物锚点灌进场景槽。
- **段级差异**：同批段参考图数量不同时，在 `scenes.overrides[sid]` 里写 `video_workflow` + 完整 `video_map`
  （覆盖不是合并）：双参考段用带第二槽的工作流，单参考段用单槽工作流。两种段数并存时不要让单槽
  工作流接收多张 `ref_files`——构建期直接判失败。
- 多槽形式对 `_input_slots`（image / video / audio）通用；单槽 `image_input` 加 `placeholder_field`
  的逐位注入形式只在 Tela 单节点模板里使用。
- **COMBO 枚举适配**：映射与输出配置声明的是内部语义码（如 `9:16`、`0.8`）；提交时 Runner 按
  `/object_info` 读取目标字段的 COMBO 选项，把语义码适配成唯一前缀匹配的完整标签
  （`9:16` → `9:16 (Portrait Widescreen)`）。无唯一匹配时提前报错并列出可选项。
  固定不随段变的 COMBO 值（如画幅）也可以直接用 `workflows[].set_inputs` 写完整标签。

## 顶层直通块

`server`、`timeout_s`、`poll_s`、`source_video`、`image_workflow`、`video_workflow`、`image_map`、`video_map`、
`defaults`、`output`、`capabilities`、`user_options`、`assets`、`max_segment_seconds`、`视频产物统一来自工作流的 `SaveVideo` 节点（`videos` 键）；VHS_VideoCombine 的 `gifs` 键不被接受`、`merged_file`
原样进入 `project.json` 的同名键，含义以 `schemas/project.schema.json` 为准。

- `features` 缺省与 Runner 一致：`dance` 模式下 `music_sync`、`dance_choreography` 为真；`drama` 模式下 `subtitles` 为真，`dance` / `motion_transfer` 下 `subtitles` 为假。配置里写了布尔值则覆盖。字幕只从段上的 `lines` 生成，没有台词行不产出。
- `extra_project_keys`：其余需要原样并入顶层的键（如动作迁移的 `reference_authority`、`identity_mapping`）；与模板已生成的键冲突即失败。
- `engine`：`comfyui` / `tela`，**必填、必须具体**。读取优先级：本文件 `engine` → 已有工程 `project.json.engine`（`source=existing_project`，不重新路由）；两边都没有即构建失败。`auto` 只允许出现在 `project create` 的创建参数里，表示创建时过一次能力门并落成具体引擎；构建时保持 `auto` 或缺 engine 都是硬失败。显式 `tela` 在创建/构建时仍要过四道能力门（runtime / hardware / weights / templates），不可用直接失败，不静默改 ComfyUI；只有 `H3AV_DISABLE_TELA_PROBE=1` 时按“无法验证”放行并留 warning。构建成功后写入/继承 `engine_lock`，并在存在 `task/creative_context.json` 时同步 `execution.engine / engine_locked / engine_lock`，三处引擎必须一致。`project engine refresh` 对已锁定工程只报告，不回写引擎；要换引擎只能新建项目。它决定模板按哪套规则校验、缺省策略给哪套值（端口 8188 / 8791）；引擎与工作流类型不符即构建失败（Tela 引擎只接单节点 `TelaVideo` / `TelaImage` 模板，ComfyUI 引擎不接它们）。
- `capabilities` 的取值只能来自工作流事实。模板会检查 `output` 里的画幅、清晰度、帧率是否落在 `capabilities` 声明的范围里。Tela 视图的 `subtitles: supported` 是包级后处理能力（Runner 合并后烧录），不是 `TelaVideo` 节点原生字幕。
- **源视频绑定边界**：`source_video` 只用于真的要把源视频送进 `ref_videos` / guide 的工程；纯参考图翻拍只把源视频当离线证据时，不写顶层 `source_video`、段上不写 `video_ref` / `video_refs` / `guide_video`（`source_start` / `source_end` 只是时间映射，不等于绑定视频）。这种工程即便 `mode=motion_transfer`，ComfyUI 工作流也不要保留接在 `ref_videos` 上的空 `VHS_LoadVideo`：构建不会自动补槽，预检会报 `E_EMPTY_VIDEO_SLOT`。`motion_transfer` 或 `dance` 融合直传需要真实参考视频时，构建按工作流与 Job 分别判断：只有实际使用该工作流且声明了段级 `video_ref` 的 Job 才给对应工作流补 `ref_videos.ref_video_0` 与 `video_map.video_input`，并写到这些段的 `video_map.video_input`；没有外部视频的 Job 保持无视频槽（或手工用 `expand_workflow_ref_slots.py` 补齐）。

## workflows[]

| 键 | 作用 |
|---|---|
| `file` | 任务目录里的目标文件名 |
| `source` | 给出则复制到 `file`；不给则要求 `file` 已由 AI 定制并落盘。写 `skillpack://<仓库相对路径>` 表示直接引用包内文件（如 `skillpack://templates/tela/tela-video-ref2va.json`），配置里因此不带机器路径；解析不到即构建失败 |
| `aliases` | 内容相同的别名文件，如 `workflow.api.json` |
| `remove_nodes` | 删除节点。只适合删纯预览、展示节点；删掉后若还有节点连着它，构建失败 |
| `set_inputs` | `{节点号: {字段: 值}}`，声明式改输入值；字段不存在时会新建并提示（用来建空的参考图槽，或改包内模板的参数） |
| `expect_output` | 落盘输出节点号。给出后校验它是输出节点（`SaveVideo`、`SaveImage` 等落盘输出类；Tela 模板是 `TelaVideo` / `TelaImage` 节点本身），且全图落盘输出唯一 |

对每份工作流，模板都做引用完整性校验：所有 `[节点号, 槽]` 形式的连线必须指向存在的节点。

## scenes

### 段从哪来

| `from` | 缺省文件 | 取什么 |
|---|---|---|
| `director_plan` | `task/drama/drama-plan.json` | 每个 Job 的 `job_id`、`duration_seconds`（短剧；旧 v1-v3 计划的 `id`/`seconds` 仍可读取，但构建会因未迁移而失败） |
| `cuts_manifest` | `task/cuts_manifest.json` | 列表与带 `meta` 的 `{segments: [...]}` 两种历史形态都认；段没有 `id` 时用 `id_format`（缺省 `S{:02d}`），没有 `seconds` 时用 `end - start` |
| `segment_plan` | `task/segment-plan.json` | `segments[]` 的 `id`、`seconds`；行可以是一个 Segment，也可以是 Segment 内 `jobs[]` 派生出的 Job（带逐行 `prompt_file`） |
| `list` | 配置里的 `scenes.list` | 显式列表；段上 Runner 认可的字段原样并入 |

提示词文件缺省 `prompts/seg{nn}.md`，`{nn}` 是段在来源里的两位序号；可用 `prompt_file` 改。`segment_plan` 的某一行带静态 `prompt_file` 时优先使用该行的文件（多 Job 段落为 `prompts/segNN-jMM.md`），没有时回退到全局模板。
模板只取 `## H3 BODY` 标记之后的英文正文，标记之前的中文设计说明不进提示词。

### 段上的字段怎么来

写入顺序，后者覆盖前者：

1. `list` 来源时段上自带的合法字段
2. `scenes.defaults`
3. `scenes.when` 里命中的规则，各自的 `set`
4. `scenes.derive`
5. `scenes.seed_sequence`（仅当此时还没有 `seed`）
6. `scenes.overrides[段 id]`

`id`、`prompt`、`seconds`、`file` 由模板决定，不允许在这些地方改。可写的是 Runner 认可的段字段：
`shots`、`shot_id`、`ref_assets`、`ref_files`、`audio_file`、`lyrics_file`、`lyrics_reviewed`、`lines`、`video_ref`、
`addguide`、`source_start`、`source_range`、`video_workflow`、`video_map`、`seed`。写别的键会失败，
因为 Runner 不会读它。`shot_id` 只在 AddGuide 场景必填：同一个不中断镜头拆出的各 Job 共享一个值，
构建期用它核对「总时长 >15 秒」和「引导段与本段同镜头」。`lines` 是成片字幕的唯一来源：每行写
`text` 和段内相对 `in` / `out`（不是全片时间），可选 `line_id`、`speaker`、`language`、`face_visible`；
`director_plan` 来源会从 drama plan 的 `dialogue_events` + `dialogue_lines` 自动裁进当前 Job，没有台词就不写。

可选高层意图 `continuity_contract`（`shot_type` / `visual_continuity` / `generation_preference`）只供统一生成意图编译器与 `apply_window_plans` 读取，不写进 `project.json`，也不由 AI 手填 Tela 底层帧参数。进入构建前先跑 `python scripts/h3av.py capability compile-plan --project P [--job ID]`（schema `generation-compilation/v1`）：编译结果会按真实引擎能力与工作流接线给出 `single_pass` / `windowed_long_video` / `tela_extend` / `addguide_chain` 候选、自动计算窗口/Extend/AddGuide 参数，并明确不支持原因；Tela 的 `frames` / `overlap` / `blend` / `rope` / `expected_windows` 由 `tools/tela_window_plan.py` 自动计算，AI 只需确认高层策略或按候选的 `requires` 补 `extend_from` / `addguide` / `video_ref`。

几个常被混用的字段各管一件事：

| 字段 | 管什么 | 谁决定 |
|---|---|---|
| `shot_id` / `continuity_mode` | 镜头身份与跨 Job 的连续性关系（同镜承接、独立镜、有切点） | 导演的镜头设计 |
| `continuity_contract` | 这一段的连续性意图（`shot_type` / `visual_continuity` / `generation_preference`） | 导演 |
| `render_strategy` | 本段实际执行的渲染策略：`single_pass` / `windowed_long_video` / `addguide_chain` / `tela_extend` | 导演显式声明；构建只校验与编译，不改写 |
| `generation_strategy` | H3 生成模式（`mode` 与 `motion_bridge` / `keyframes`），属于模型路线，与 `model-plan` 同一层 | 能力决策节，随 `model-plan` 核对 |

`continuity_contract.generation_preference` 与 `render_strategy` 是同一个渲染策略决定的两种写法（`single_pass` / `windowed_long_video` 同一词表）：一段写任一处即可；两处都有时 `scenes.overrides` > 段本身 > 合同。配置校验（`gen_build_config`）与构建（`apply_window_plans`）共用 `tools/generation_strategy.py` 的 `declared_render_strategy` 解析。策略逐段按镜头连续性需求决定，不由时长推断，也不应为消报错整片填同一值。

### when 规则

一条规则由条件和 `set` 组成，全部条件都满足才命中：

- `id_in`：段 id 在列表里
- `field` 加 `equals` / `not_equals` / `in` / `not_in`：来源段上该字段的取值。只写 `field` 表示该字段为真
- `set`：命中时写到段上的字段

`set` 与 `derive` 的值里可以用占位符：

- `{字段}`：来源段上该字段的值，如 `{continue_from}`
- `{basename:字段}`：该字段所指路径的文件名，如 `segments/audio/{basename:file}`
- 内置的 `{id}`、`{index}`、`{nn}`、`{prev_id}`（清单里上一段的 id）

用 `not_equals` 表达「除某值之外」，不要去枚举其余取值。实测教训：舞蹈任务变装后的服装属性叫 `reveal`，
凭设计稿里的措辞写成 `revealing` 就一条都不命中，变成「引用了三张图却一张都没分配」。

### 默认标准影视转场（独立生成段，不写 `video_ref`）

独立生成段之间默认按标准影视转场设计（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、声音桥等），下一段自足建立第一帧，不要求精确继承上一段支撑脚、重心、手位、朝向、衣摆、发丝或运镜。只为外观/动作相位辅助时，才在 `reference-map.per_segment.<id>.runtime_refs` 显式截前段 `start` / `end` / `seconds` 或 `timeline_grid` 的一帧，作本段普通 `<Picture N>` 软参考；不需要时只放空间/场景或身份参考图。`ref_files` 里只放图片或显式 `runtime_refs` 声明，不塞上一段 `.mp4`。

```json
{"per_segment": {"S03": {"runtime_refs": [{
  "source_job": "S02",
  "source_type": "generated_video_frame",
  "capture": {"mode": "end"},
  "authority": ["body_pose", "prop_state"],
  "inherit_camera": false
}]}}}
```

这些图只提供所声明的近似外观/构图或动作相位辅助；提示词必须声明不继承机位、景别、构图。普通参考是软约束，不保证支撑脚、手位、重心、衣摆或发丝运动精确复现；它不能冒充标准影视转场或真实无缝机制。要硬首帧/尾帧锚定就换 FL2VA，不要在 Ref2VA 里假装做到。

### ComfyUI 真正连续长镜头（跨 Job 例外）：显式 `addguide`

Tela 不走 `addguide`：短片只有 single_pass 可行时机械走 `single_pass`；8–15 秒单镜头若同时存在 `single_pass` 与 `windowed_long_video` 候选，导演必须在 `render_strategy` 或 `continuity_contract.generation_preference` 中显式选择，构建不会默认 `single_pass`；超过 15 秒的同一不中断长镜头在 Tela 单窗上限之外，写 `render_strategy=windowed_long_video`（或 `continuity_contract.generation_preference` 同词表）走同一 Job 自动分窗，或改走下方的 Extend/AddGuide 链；AI 写一份完整单 Shot 的带时间码正文，构建期自动编译成逐窗局部提示词（手工 ` || ` 分块仍兼容）；当导演选择分阶段生成反馈迭代（先看前段实际出片再写后段）或基于已有媒体继续发展且两 Job 间无真实导演切镜时，Tela 用 `extend_from` + `render_strategy=single_pass`（默认媒体尾部重编码桥接；Tela 0.6+ CLI 可加 `latent_extend: true` 走 `video.latent_extend` 视频潜空间直传），CF 用真实接通 `addguide: true` 的 `addguide_chain`（同 `shot_id` 无切镜，不限总时长 >15s）。区分阶段看[生成连续性政策](../../../references/generation-continuity-policy.md) §1：窗口属于生成过程内部连续（Plan-first），Extend/AddGuide 属于已有媒体条件后续生成（Generate-and-refine）；两者都不是跨 Job 同步音视频 AV latent 整体延续，`native_av_latent_continuation` 在本包不做。

只有同一个不中断镜头、总时长 >15 秒，才允许：

```json
{"id_in": ["S02"],
 "set": {"addguide": true,
         "shot_id": "sh03",
         "video_workflow": "workflow_addguide.api.json",
         "video_map": {"video_input": {"node": "193", "field": "video", "source": "source_video"}},
         "video_ref": "segments/{prev_id}.mp4"}}
```

要求：

- 必须写 `shot_id`，且拆自同一镜头的各 Job 用同一个值；
- 该 `shot_id` 下各段 `seconds` 之和 >15 秒；
- `video_ref` 指向的上一段必须存在且 `shot_id` 一致（跨镜头用 AddGuide 构建失败）；
- 工作流里 `MiniMaxH3AddGuide` 必须存在且未 bypass；
- AddGuide 的 `CONDITIONING` 输出必须接到实际 `BasicGuider`，再接到采样器；
- `video_map.video_input` 指向 AddGuide 链上的视频加载节点（`VHS_LoadVideo`）；
- 构建会校验；没接通就报 `AddGuide 未接通`，不生成可运行工程。

## copy[]

`{"from": "task/*.mp3", "to": "segments/audio"}`：构建时复制，保留原文件名。`from` 是相对任务目录的通配，匹配不到文件即失败。

## variants[]：只跑某几段

`{"name": "s01_preview", "only": ["S01"]}` 生成 `project_s01_preview.json`，只含这些段，其余配置与主工程相同。

- 运行：双击入口带上参数 `--config project_s01_preview.json`（启动入口会把参数原样传给 Runner），或 `python run_all.py --config project_s01_preview.json`。
- Runner 有段范围参数（`--segments S01,S05` 或 `--from-seg` / `--to-seg`），但没有起始段一类的交互询问；只跑某段既可以用参数，也可以靠另存一份工程文件。
- 段的 `video_ref` 依赖变体之外的段产物时，要求那个文件已经存在，否则构建失败并指出依赖的是哪一段。
- 状态文件 `.run_state.json` 是任务目录级共用的：变体里某段的配置与主工程相同，而主工程已跑完它，Runner 会按已完成跳过。

## execution_policy

ComfyUI 引擎下缺省给出 `base_url`、`auto_discovery`、`interactive_fallback`、`extra_candidates`、`comfy_input_dir`、`comfy_output_dir`，
配置里的键覆盖同名缺省。`comfy_input_dir` 留空 = 用**工程目录下的 `input`**（启动器把它作为 `--input-directory` 传给实例，Runner 也往同一目录拷素材）；显式写了就必须是运行实例真实读取的 input 目录——Runner 启动前探针校验它存在且可写，注入音频/参考视频后还会用 `GET /view?filename=…&type=input` 探测实例是否看得见该文件（该端点按实例自己的 input 目录解析路径，找不到就是 404），看不见就直接报错。`/object_info` 的 options 只是建 schema 时的快照（有缓存），只作参考不作为判据。禁止照抄其他任务的值。

Tela 引擎下缺省给出 `base_url`（`http://127.0.0.1:8791`）、`interactive_fallback: false`、`tela_transport`（`server`）、
`tela_bin`、`tela_models`、`tela_workdir`（三个路径键缺省空串，留空则读环境变量 `TELA_BIN` / `TELA_MODELS` 与 `PATH`）。
`tela_bin`、`tela_models` 按 `python tools/tela_env.py check` 的输出填——**这两个值是本机路径，只存在于任务目录，不进 skill 仓库**。
另有两个只给启动器读的键：`tela_autostart`（`false` 表示只连接、不代为拉起 `tela serve`）与 `tela_serve_args`（追加给 `tela serve` 的参数）。
Tela 不经 ComfyUI 的 input 目录，`comfy_input_dir` 不需要。

## runtime：运行层参数（段范围 / 休息 / 关机）

```json
"runtime": {
  "segments": {"from": "S03", "to": "S07", "only": []},
  "rest": {"every": 3, "minutes": 10},
  "shutdown": {"enabled": false, "delay_s": 60}
}
```

- 三块都是运行层参数：**不参与段指纹**，改它们不会让没跑的段重跑；`segments` 只决定本次提交哪几段，不改段上的提示词 / 参考图 / 音频 / 时长。
- 画幅 / 清晰度 / FPS 与它们相反：**参与段指纹**，变了会**自动重跑**对应段（旧产物备份成 `.prev`），否则合成时会拿到分辨率不统一的片。
- 生效优先级统一为 **启动参数 > 本块配置 > 包默认值**（包默认：全部段、每 3 段休息 10 分钟、不关机）。
- `segments.from` / `segments.to` 是段 id（含端点）；`segments.only` 是明确的段 id 列表。构建期会核对段 id 存在与否。
- `rest.every` = 每 N 段休息一次（0 = 关闭），`rest.minutes` = 每次休息多少分钟。休息只落在段与段之间，不打断已提交的任务；ComfyUI 走 `POST /free` 释放显存，不支持该端点的引擎退化为纯等待。
- `shutdown.enabled` 缺省 false。只在全部目标段成功 + 合并产物就绪后触发；`--silent` 下不因缺省而触发。
- 本块只认 `segments` / `rest` / `shutdown` 三个键，写别的键构建期即报错（不新增 Runner 不读的键）。
- 变体（`variants`）本身就是「只跑这些段」：构建时会把本块的段范围跟着收窄到变体包含的段，不会拿主工程的段 id 去变体里找。

## parameters：全参数账本（四层覆盖）

`build-config.json` 只是构建输入，不是完整的生成参数账本。要改模型 / LoRA / 采样 / 段级差异，
写 `parameters` 块（`parameter-ledger/v1`），构建期解析出「本次实际生效参数」并写
`parameter-snapshot.json`。优先级固定为 **Run > Job > Target > 项目默认 > 引擎默认**：

```json
{
  "parameters": {
    "schema_version": "parameter-ledger/v1",
    "project": {
      "model": {"checkpoint": "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors",
                "quant": "dit=int8,vae-video-dec=int8"},
      "loras": [{"file": "pika_h3_flex_ref2va_v1_bf16.safetensors", "strength": 1.0, "mode": "branch"}]
    },
    "targets": {"tela": {"sampler.cfg": 1.1}},
    "jobs": {"S09": {"loras": [{"file": "other_style.safetensors", "strength": 0.6, "mode": "branch"}]}},
    "runs": {"try01": {"sampler.cfg": 1.25}}
  }
}
```

规则：

- **模型与 LoRA 是对象**：模型带 checkpoint / quant / 各类 VAE 与文本编码器文件；LoRA 带
  `file` / `strength` / `mode`（`fold` / `branch` / `ref`）/ `enabled`。显式写 `"loras": []`
  表示清除预置 LoRA（写 `none`）。
- **LoRA 的合并规则**：模板 `lora` 槽里的预置 LoRA 是基础集合——没有任何层写 `loras` 就原样
  保留；某一层写了 `loras` 列表则该层替换下面的集合（同 stem 的字段仍按层合并，没写的字段
  沿用下层）；`"loras": []` 才清空；`enabled: false` 只停用那一个。也可以在层里平铺写
  `lora.<文件 stem>.strength` / `.mode`，效果与改 `loras` 列表一致。
- **预量化权重上的 LoRA 必须带 `branch` 或 `ref`**；`lcm` 采样必须配 LoRA。两条都在构建期拦下
  （规则同 `tela-engine.md` §9）。
- **映射必须落在真实工作流上**：参数要么在 `definitions` 里写 `mapping`（节点号 + 字段），
  要么由引擎规则给出映射（Tela 单节点模板槽位固定）。节点 / 字段不存在 → 构建失败，
  不允许「写了但没生效」的隐藏参数。
- **段级（Job 层）参数落到该段自己的工作流副本**：S09 换 LoRA 不会影响 S08；参数变了这一段的
  段指纹就变 → 重新生成，旧产物归档进旧 Run 目录。
- 不写 `parameters` 块时行为与从前完全一致。
- **段级 `scenes[].parameters` 允许为空，空是可解释的**：它只收「有节点映射的段级覆盖」。
  工作流没有可配枚举节点（画幅/清晰度固定映射这类）或全片同值时，段级自然为空，工程层
  `parameter-catalog.json` 照样有完整账本。空不表示账本缺失；`project.json` 的
  `parameter_catalog.segment_parameters` 会写明 `mode`（`none` / `per_job`）、
  `jobs_with_overrides`、`jobs_total` 与原因，审查看这一处即可，不必逐段找参数。

自己看一遍：

```powershell
python tools/parameter_ledger.py --config task/build-config.json --engine tela --job S09
```

## 构建期会多写两个文件：参数目录与模型清单

除 `parameter-snapshot.json` 外，构建还会写：

- `parameter-catalog.json`（`parameter-catalog/v1`）：这个引擎**真实存在**的每个参数——
  类型、显示名、当前值与来源、取值选项、引擎映射（节点号 + 字段）、可改层级、要不要重建
  工作流 / 重载模型 / 重出片、兼容性与验证状态；外加 LoRA 候选池与兼容性规则。
- `model-catalog.json`（`model-catalog/v1`）：本机装了什么、权重清单登记了什么、LoRA 要哪种
  模式。

来源只有真实模板槽位、真实工作流节点与本机模型目录；拿不到证据的取值域不猜。

构建期用目录反查账本：参数不在目录里 → 警告；值不在已装清单 / 已核对枚举之外 → **构建失败**。

```powershell
python scripts/h3av.py params list --project <工程目录>
python scripts/h3av.py params check --project <工程目录>
python scripts/h3av.py models list --engine tela
```

改配置走 CLI（`config set` 只动 `parameters` 段，其余键原样保留）：

```powershell
python scripts/h3av.py config set <工程目录> sampler.cfg 1.2 --layer project
python scripts/h3av.py config set <工程目录> sampler.cfg 0.9 --layer job --job S09
```

清单与 CLI 的完整说明见 `references/parameter-catalog.md`。

## continuity：连续性能力请求

```json
{"continuity": {"request": ["image_keyframe", "audio_continuation"]}}
```

请求的是**引擎能力标识**（`image_keyframe` / `frame_reference_chain` / `window_latent_carry` /
`native_av_latent_continuation` / `audio_continuation`），不是「接上一段」这种说法。

- 当前引擎 / 工作流给不了 → **构建失败**，错误信息写明缺什么、哪些弱能力不能顶替
  （`native_av_latent_continuation` 不能由末帧图片参考链 / 窗口携带 / 关键帧锚定代替）。
- 构建期会把逐条能力事实写进 `project.json` 的 `continuity_capabilities`（可用性 / 是否允许 /
  证据 / 原因），任何界面或报告都读它来回答「这段的连续性到底靠什么实现」。
- 合同全文见 `references/engine-capability-contract.md`。
- **`native_av_latent_continuation` 本包明确不做**（不是待办）：跨段一致靠参考图继承，
  声明这项能力会直接构建失败，不要试图用末帧图或窗口 carry 顶替。

## reference_assist：参考增强开关

```json
{"reference_assist": {"enabled": true}}
```

历史兼容字段：`true` 与 `false` 都不自动追加固定参考说明。实际参考槽位、权责、关键帧时序由 reference-resolution 提供；AI 导演根据实际映射亲自编写并审核正文。此开关不改变参考绑定或生成能力。

这是**工程策略控制项**，不是 ComfyUI / Tela 的节点参数：参数目录里单独列在
`project_controls`，工作流里没有对应输入槽。改它走正式接口：

```bash
python scripts/h3av.py config set <工程> reference_assist.enabled true
python scripts/h3av.py config get <工程> reference_assist.enabled --json
```

图片本身的用途、来源、范围、继承写在 `task/reference-map.json`（`assets` + `per_segment`），
每段最终用哪几张图由构建期算出，写进 `reference-resolution.json`。

### assets[].crop：导演指定的确定性裁剪

```json
{"label": "<Picture 3>", "role": "prop", "source": "reference/costume.png",
 "crop": {"left": 120, "top": 340, "width": 512, "height": 768}}
```

- 坐标以**原图左上角**为原点，单位像素；`width` / `height` 必须为正，越界直接构建失败。
- 只在声明了 `crop` 时才需要 Pillow；没有 Pillow 就报错，**绝不把原图冒充裁剪结果**。
- 结果落在 `refs/cropped/<原名>_<原图哈希前8位>_<left>_<top>_<w>x<h>.png`，原图不改。
- 缓存键 = 原图内容哈希 + 区域，重复构建不重复裁；同一原图的两个区域是两个独立参考资产
  （文件不同，不会按原路径去重合并）。
- **缓存要验完整性**：命中缓存也要能打开、结构完整、尺寸等于声明的 `width × height`；
  中断留下的半截文件或尺寸不符的旧缓存会被丢弃重裁，不会被当成有效结果。
- `reference-resolution.json` 每条参考记 `source`（原图）、`crop`（区域）、`file`（副本）、
  `source_sha256` / `file_sha256`，可追溯到底用的是哪块。

## reference-map 的 per_segment：段级参考继承

```json
{"per_segment": {
  "S02": {"inherit_from": "S01", "add": ["<Picture 3>"]},
  "S03": {"inherit_from": null},
  "S04": {"inherit_from": "S03", "add": ["<Picture 4>"], "remove": ["<Picture 3>"]}
}}
```

- **没声明的段默认自动继承上一段**的参考清单；
- `inherit_from: null` 解除继承（只用全片基线 + 本段 add）；
- `inherit_from: "S0X"` 指定来源段，只能指向前面的段；
- `add` / `remove` 用 `assets[].label`；`add` 里未登记的 label 直接构建失败。
- 继承只发生在配置层：不读视频、不产生产物依赖，下游段可任意单独重跑。
- **跨段继承的权威是 `reference-map.per_segment.inherit_from`**：`build-config.json` 的段字段只接受构建器定义的键，继承只认这一处。`scenes.overrides.<id>.ref_files` 只提供该段自己的基础图清单，构建期把 reference-map 解析出的图追加进去并按路径去重；同一张图不要两边重复写。
- 构建期产出 `reference-resolution.json`（`<Picture N>` 编号 + `input_slot` + `inherited_from`），并把继承到的图写进该段 `ref_files`；Runner 只核对清单，不再二次推断。

### runtime_refs：运行时参考帧（构建期预留槽位，运行期截图注入）

普通 `add`/`inherit_from` 处理静态图（文件必须已存在）。需要引用"上一段生成视频的某一帧"时，
在 `per_segment` 里用 `runtime_refs` 声明；图片此时还不存在，构建器只校验声明、不要求文件：

```json
{"per_segment": {
  "S11": {"runtime_refs": [{
    "slot": "runtime_S10_frame",
    "picture_label": "<Picture 4>",
    "source_job": "S10",
    "source_type": "generated_video_frame",
    "capture": {"mode": "end"},
    "authority": ["costume_state", "body_pose", "prop_state"],
    "inherit_camera": false,
    "required": true
  }]}
}}
```

- `source_job` 必须是更前面的真实段；`capture.mode` 取 `start` / `end` / `seconds`
  （`seconds` 需另给 `capture.seconds`）。`authority` 写清这张帧权威管哪些维度。
- 构建期：分配 `<Picture N>` 与 `input_slot`，在 `reference-resolution.json` 标记
  `type=generated_video_frame`、`status=pending`；静态图缺文件仍构建失败，pending 项不失败。
- 运行期：Runner 等源 Job 完成 → 按 `capture` 用 ffmpeg 截图 → 校验 → 填入预留槽位。
  截图文件名含源产物 sha256 前缀：**源段一重跑，旧截图自动过期失效**，下一段只用当前有效 Run 的帧。
- 依赖只落在声明了 `runtime_refs` 的段；运行时参考帧不自动继承给下一段，其它 Job 不串成长链。
- 它只是普通 `<Picture N>` 图片参考：不传上一段视频文件、不传 latent、不要求延续同一运镜，与一镜到底（`shot_execution`）是三个独立功能。设计规则见 `references/generation-continuity-policy.md`。

## shot_execution：一镜到底（镜头设计，不是参考图模式）

```json
{"shot_execution": {"mode": "normal"},
 "scenes": {"overrides": {"S03": {"shot_execution": {"mode": "single_take"}}}}}
```

- `normal`（缺省）：正常分镜，可切镜。
- `single_take`：声明本 Job 的连续镜头设计；ComfyUI、Tela 都按实际工作流、时长和连续能力校验，AI 自行编写连续运镜正文，不注入固定句。
- **工程默认 + Job 级覆盖**：顶层 `shot_execution.mode` 是工程默认；只给某一段开一镜到底时，写到 `scenes.overrides.<段 id>.shot_execution`。`reference-resolution.json` 的 `segments.<id>.shot_execution` 记录 `mode` / `source`（job|project|default）；兼容字段 `injected` 在新版为 false。
  `source` 按「配置里到底写没写」判定：工程显式写 `normal` 也记 `project`，只有完全没写才是 `default`。
- 段级覆盖的段 id 必须是真实段：`config set ... --layer job --job S099` 在 `project.json`
  里找不到该段就直接拒绝写入；构建期也会把残留的孤立覆盖列成提示（`段级覆盖指向不存在的段`）。
- 不许写在 `scenes.defaults` / `derive` / `when`：一镜到底是逐 Job 的设计决定，写了直接构建失败。
- 只约束**单个 Job 内**不切镜；不把多个 ≤15 s 的独立 Job 宣称为一条连续长镜头。
- 运镜轨迹、机位、动作仍由导演写进 `detailed_description`，脚本不代设计。

```bash
# 只给 S03 开一镜到底（按锁定引擎真实能力验证）
python scripts/h3av.py config set <工程> shot_execution.mode single_take --layer job --job S03
python scripts/h3av.py config set <工程> shot_execution.mode normal --layer job --job S03   # 收回
```

## 模板在构建期拦住的错误

 Runner 的提交前预检要等运行时才报，模板把这些提前到构建，并补上 Runner 会静默放过的情况：

- 映射指向不存在的节点或输入字段；多槽映射的槽在节点里不存在（Runner 会静默丢弃参考输入）
- 工作流不是 API 格式；删节点后连线悬空；落盘输出节点不存在、不是输出节点、或全图不唯一
- 段时长越界；引用了未定义的资产；参考图、音频、歌词文件不存在
- 提示词引用的 `<Picture N>` 超过该段的参考图数量
- 画幅、清晰度、帧率不在工作流支持值内；有音频但工作流不支持音频输入；要求口型但工作流不支持音频生成
- 声明了画幅 / 清晰度却没接到工作流的分辨率节点（`video_map` 里没有 `aspect_ratio` / `megapixels` / `width` / `height` 映射，而工作流里存在可设分辨率的节点）——改了配置也没效果
- 清晰度档（`quality_profile`）与显式 `megapixels` 不一致；`custom` 档既没给 `megapixels` 也没给 `width` + `height`
- `runtime` 里有 Runner 不读的键；`runtime.segments` 引用了不存在的段 id
- 段上写了 Runner 不读的键；段 id 重复
- `per_segment` 继承指向不存在的段 / 指向后面的段；`add` 引用未登记素材；继承来的图不存在；
  最终参考图超过工作流槽数
- `shot_execution.mode` 不是 `normal` / `single_take`；Tela 工程声明 `single_take`（工程默认或某段覆盖都算）；
  `shot_execution` 写在 `scenes.defaults` / `derive` / `when`
- `crop` 缺键、非整数像素、宽高非正；裁剪区域越界；声明了 `crop` 但本机没有 Pillow
- 段字段里出现未定义的旧继承开关（继承只认 `reference-map.per_segment`）
- **仅 Tela 引擎**：引擎与模板类型不符；`skillpack://` 解析不到；`set_inputs` 指向模板里不存在的节点；
  帧数不在 17k+5 网格、宽高不是 32 的倍数；参考图超过模板槽数；续接依赖排在后面的段；
  首尾帧与参考图 / 引导视频同用；音频模式与输入不符；预量化权重上的 LoRA 模式与权重族不匹配（INT8/BF16 用 `:fold`，INT4/NVFP4 用 `:branch` / `:ref`；完整清单见 `tela-engine.md` 第 9 节）

全部通过并写完文件后，模板调用 `tools/final_format.py`；`drama` 模式再调用
构建末尾调用 `tools/final_format.py` 做输出格式检查；报告有格式错就修，构建不调用 Gate 包装入口。

## 找不到校验器时

校验器在 skill 仓库里，发现顺序：配置的 `skillpack_root`，环境变量 `H3_SKILLPACK_ROOT`，
当前检出的 skill 仓库根。都找不到就构建失败，不允许跳过校验。
`workflows[].source` 里的 `skillpack://` 引用按同一顺序找仓库根；找不到同样构建失败，不会退回去用某个磁盘上的同名文件。

## 实测范围

- 2026-12-05：一个 13 段的短剧任务（单工作流、单参考图槽）和一个 11 段的舞蹈任务（首段加续接双工作流、
  音频注入、按服装属性选参考图、续接段引用上一段产物），两者的 `project.json` 都已用「模板加配置」逐键复现。
- 动作迁移模式的配置形态来自 `examples/motion-transfer/project.template.json`，有测试覆盖装配逻辑，未经完整实跑。
- 需要走资产生图的配置（`assets` 非空）只有测试覆盖，未经完整实跑。


### 多视频参考与正文标签

`guide_mode=slots` 要求实际引擎版本和工作流支持各自独立的 Video 槽；不支持时明确阻断，不自动退化为 concat。`guide_mode=concat` 是导演明确选择的媒体预处理，把多个源文件拼成一个实际 Video 槽；导演应针对真实的一条参考编写正文（可用自然语言描述各源时间区间）。Runner 只核查实际 Video 标签与槽位，禁止把 `<Video 2>` 等标签自动替换成 `<Video 1>`。旧工程如存在这种不一致，重新按实际绑定写作和审核，不用脚本批量替换。

**参考视频输入规则（所有路线统一）**：无论是翻拍直传、融合模式还是动作迁移，送入 H3 的每条参考视频都必须是工程内独立切片，**24 fps、2–10 秒**（走 `prepare_guide` 网格归一/拼接按 ≤9.4 秒更稳），不得整段原片直传或把全局 `source_video` 挂到工程；超长源窗按动作/剪辑自然边界拆段或拆 Job。融合模式按 `director_intent.reference_inputs[].clips` 的 `{job_id, file, start, end}` 授权并编译为对应 Job 的 `video_ref`，每个 Job 至多一条；`start/end` 记源片秒，切片内时间从 00:00 起算。翻拍和动作迁移都要在切点前后保持动势、视线、服装/光线/影调与音乐拍点连贯，硬切也不等于风格断线。
