# workflow-to-api —— 分析用户工作流并定制 API 文件

> 适用：用户给了工作流（UI 版或 API 版），需要判定格式、分析结构、导出或**定制**出可执行 API 变体（首段、续接、按段开关组件等）。这是 `USER_INPUT_GUIDE.md §0.5` 的执行细则；`per-segment-api.md` 管「每段选哪份 API」，本文件管「怎么从用户工作流造出这些 API」。

## 流程（固定六步）

### 1. 格式判定
三秒判断法：顶层是 `{"nodes":[...],"links":[...]}` → UI 版；顶层直接是 `{"1":{"class_type":...}}` → API 版。
- API 版：直接进入分析。
- UI 版：**定制一律从 UI 版现场生成 API**——`ui_to_api.py` 现场转换 + 按任务需求定制（开关/接线/扩槽），产物落任务目录（见 §7 单一权威）。
- 转换/导出后无可达输出节点 → 阻断，让用户回 ComfyUI 补输出节点，禁止猜。

### 2. 全量节点清单
**先跑分析器（2026-12-05 用户要求：自动触发、避免过度分析）**：

```bash
python tools/analyze_workflow.py <工作流.json> --out task/workflow-draft.md
```

分析器一次性产出：格式/节点数、链路（首段 vs 续接）、分组与 bypass 状态、输入槽/LoRA/开关、grow 槽位、建议动作。AI **复核初稿并判断意图**，只有初稿标了歧义或建议不全时才回头读原始 JSON——**禁止分析器跑完再手工重读全文件做重复分析**。

全量铁律不变：分析器自己读的就是完整 JSON，禁止只读文件开头就下结论（教训：30 节点裁剪版误判「无续接」，完整 65 节点版含首段/续接双链与作者注释）。

**命中配方直接套用**：初稿建议与 `workflow-recipes.md` 某条触发签名匹配时，按配方执行，不再重复推导；签名不完全匹配才走完整六步。

**成功后回写**：改造的工作流**测试通过后**（无需等真实出片），必须把本次修改登记进 `workflow-recipes.md`（触发签名 + 精确修改 + 验证方法），让下次同签名工作流直接套用——这是"模板修复代码"沉淀，见该文件回写规则。

### 3. 四类结构识别
| 识别对象 | 看什么 | 记录什么 |
|---|---|---|
| 输入槽 | `LoadImage` / `LoadAudio` / `VHS_LoadVideo` | widget 值、是否可被 Runner 覆盖（→ project.json 映射） |
| bool 开关 | `Fast Groups Bypasser` 等 | 逐个标注意图：加速 / 特效 / 对口型；bool 开关必须列意图清单 |
| LoRA | `LoraLoader` 系列 | 未修改的 Provider 默认加速/兼容 LoRA（匹配 `config/project-defaults.json` 或 Tela `profiles.json`）自动保留，不逐次询问；创作型（DANCE/style/卡点/人物/运镜等）与未知来源按 `task/lora_decision.json` 的导演决策执行，不在此处临时改选；未决策项不自动写入 |
| 输出节点 | `SaveVideo` / `SaveImage` / `VHS_VideoCombine` / `Save Image (LoraManager)` | 输出节点号；API 格式下产物在 `outputs[node]["images"]` 且 `metadata.kind=video` |

UI→API 的三个真机口径（2026-12-07 用 LoraManager 0.8.30 示例校准）：

- `widgets_values_named` 只在**值与声明类型相符**时采信；老工作流会把 LoRA 语法串存到 `merge_loras` 这类 BOOLEAN 槽位，此时退回按位置取值并警告，别硬搬。
- `Reroute` 是前端接线柱，后端没有这个类；按输入穿透后丢弃，残留会导致 `POST /prompt` 400。
- LoraManager 的 `loras` 可能落在隐藏 widget（`__lm_autocomplete_meta_text`）上：写入器发现 `loras` 为空而别的字段有 LoRA 列表会直接拒绝，要求重新 Export (API)，不猜也不覆盖。
- 预览节点（`PreviewImage` / `PreviewAny` / `ModelPreviewOverrideKJ` / `NF_PreviewSelector`）在 ComfyUI 里也是 `output_node`：转换剪枝必须把它们算作终端，否则只有预览的图会被清空；但预检的"有没有产物"只认 Save*，只有预览仍报 `NO_OUTPUT`。

### 4. 链路识别
- **首段链**：参考图 + 音频 → 视频。
- **续接链**：`VHS_LoadVideo → GetImageRangeFromBatch(-1,N) → ImageAddNoise → MiniMaxH3AddGuide(frame_idx=0) → …`。
- 两者都存在 → 定制两份 API（first + cont）；只识别到一条时如实报告，禁止假设。
- JSON 里的 `MarkdownNote` 是作者注释，必须读。

### 5. 定制产物
- `workflow_first.api.json`：首段（图+音频）。
- `workflow_cont.api.json`：续接（含 video_ref 槽）；`VHS_LoadVideo` 设 `format=None`、`force_rate=0`（默认 `AnimateDiff` 是隐患）。
- **开关组件——以任务输入为准，底模状态只是快照**：底模里的 bypass（mode 4）与启用状态是上次导出的快照，不是定制决策。每条链路是否启用由本次任务要传什么决定：任务声明的每项输入（音频、图片、视频、参考）其**加载与消费链路必须启用并接入最终产物**——音频要出现在成片音轨（LoadAudio → CreateVideo/SaveVideo 的 audio 输入），而不只是作为 H3 参考喂给采样节点；任务不用的链路才关闭。导出后逐项核对：project.json 声明的每个 `audio_file`/`ref_files`/`video_ref` 都能沿连线走到成片输出节点。
- **关闭组件**：API 版直接删节点并补连线；UI 版改节点 mode（4=bypass / 2=mute）或删连线后重新导出。关闭 bool 组前先问用户（特效类）或按分类规则处理（加速类保留）。
- **成片输出统一 SaveVideo**：工作流末端用 `SaveVideo`（`videos` 键），Runner 只接受该键；`VHS_VideoCombine` 的 `gifs` 键不被接受，也不存在产物类型开关。
- **参考视频/音频槽位必须先查再跑（不是报错后再补）**：`MiniMaxH3ReferenceToVideo` 的 `ref_videos` / `ref_audios` 是 autogrow 可选输入，**只有 UI 里实际连线并导出到 API 才会出现在 inputs 里**。复用别处导出的 API 图（只接了参考图的）时，这两族槽会整族缺失。项目只要声明了 `video_ref` / `video_refs` / `guide_video` / `source_video` / `audio_file`，构建/生成前就要核对并补齐：`motion_transfer` 的默认 ComfyUI 图自带 `VHS_LoadVideo → ref_videos.ref_video_0` 与 `video_map.video_input`；已有工程在 `prepare_workflows` 中**只有工程/段实际声明外部参考视频时才自动补槽**。仅有 `source_start` / `source_end`（源视频只作离线翻拍证据）的纯参考图翻拍不补空 VHS；预检遇到空 `VHS_LoadVideo → ref_videos` 接线且没有可注入视频源时报 `E_EMPTY_VIDEO_SLOT`，必须删除空节点及 `ref_videos` 输入，或声明真实源视频并把 `video_map.video_input` 指向该节点。其他/自定义图用 `python tools/expand_workflow_ref_slots.py <api.json> --videos 1 --audios 1 --out <refs.api.json>`（缺槽自动补 `VHS_LoadVideo` / `LoadAudio` 并接线；已有槽保持不动）。
- 每段不同 API 的挂载方式见 `per-segment-api.md`（`scenes[].video_workflow` / `video_map`）。

### 6. 校验与确认
产出 `api-analysis.md`：节点总数、两条链路图、每份 API 的输出节点号、模型清单（UNET/LoRA/CLIP/VAE 文件名）、被关闭/修改的组件及理由。**给用户确认后**才写 `project.json`。

## 坑位清单

- UI json 节点 id ≠ API json 节点 id，禁止混用映射。
- `SaveVideo` 产物在 `images` 字段、`metadata.kind=video`（Runner `pick_output` 已兼容，别按 `videos` 字段找）。
- 只读局部/截断 json 会误判工作流能力——必须全量读。
- 分析不出节点行为（自定义节点、无文档）时：查 `/object_info`；仍不行 → **直接问用户该节点用途或索要能跑通的原始工作流**，禁止凭名字猜。
- `ModelPreviewOverrideKJ`（KJNodes 预览覆写）：纯预览用途、不影响成片——任务派生时删除该节点并让 model 链直连；KJNodes 本体仍需安装（续接链 `GetImageRangeFromBatch` 依赖）。

## 随包默认工作流是可操作底料（2026-12-05 用户明确）

两条路线的底料都可无头派生：**舞蹈** `templates/dance-default-workflow/工作流-ui.json`（CF 主力 UNET `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`，16GB 档；显存 >16GB 改 `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`）、**短剧** `templates/drama-default-workflow/工作流-ui.json`（同为 Singularity V3，按显存档选择）。下面以短剧底料为例，它——AI **可以直接在它上面无头操作**，产出任务所需的 API 变体，**不要**让用户回 ComfyUI 手改后重新导出：

| 需求 | 操作 | 工具 |
|---|---|---|
| 开续接链 | 复刻 rgthree 组开关：`--group 续接` | `tools/enable_continue_chain.py` |
| 加图片槽 | 给 Ref2VA 接新 LoadImage（上限 9） | `tools/expand_workflow_image_slots.py` |
| 补视频/音频参考槽 | 给 Ref2VA 补 `ref_videos.ref_video_k`（挂 VHS_LoadVideo）和 `ref_audios.ref_audio_k`（挂 LoadAudio），上限各 3 槽；已有槽保留 | `tools/expand_workflow_ref_slots.py` |
| 加新 LoRA | 读已批准的 `task/lora_decision.json` 写进目标节点：`python tools/add_lora.py <api.json> --decision task/lora_decision.json --node <id> --out <new>.json` | `tools/add_lora.py`（rgthree 多槽 / LoraLoaderModelOnly / LoraManager Loader·Stacker·WanVideo Select；**写入器自己校验决策记录门**：`status=approved` + `decision=enable` + 文件与 sha256，不再靠提示） |
| 开/关 LoRA | 改 `PrimitiveBoolean`（节点161）的 value 或 switch 分支 | 直接改 API JSON |
| 改参数 | 改对应 Primitive 节点输入值 | 直接改 API JSON |

两个底模 LoRA 机制（`add_lora.py` 自动区分）：舞蹈/短剧的 `LoraLoaderModelOnly`（节点 169，一节点一 LoRA，加=插链、换=`--replace`）；短剧节点 239 与 qwen 图底料节点 3 的 `Power Lora Loader (rgthree)`（多槽 `lora_N`，追加制）。UI 转换已会把底料里全部 `lora_N` 条目原样带进 API。**编辑或删除 rgthree 槽位时必须同时清 `widgets_values` 与 `widgets_values_named` 两处**——只清单侧会被下一次转换按 named 原样复活（2026-12-06 验证：短剧底稿清 12 槽后转换整清单回来）。

手动调试仍可 `--manual --lora X --strength 0.8`，但必须显式加 `--manual`：不加会被拒并提示改走 `--decision`。写入后工具会重新解析落盘文件逐项比对（名称/启用/模型强度/CLIP 强度），不一致直接失败；触发词只核对提示词里是否已有，不自动注入。

用户只给需求（"要续接""传 3 张图"）时，默认从这份 UI 底料推导，不要先问"有没有现成 API"。派生文件落在**任务目录**（`workflow_cont.api.json` 等），不往 templates 里堆变体。

## §7 单一权威：UI 底料是唯一底料，API 是一次性产物（2026-12-06）

```
UI 工作流（唯一权威，随包交付）
   │  analyze_workflow.py 分析 → 按任务需求定制（开关/接线/扩槽）
   │  ui_to_api.py 转换 + expand 工具扩槽
   ▼
任务目录的 api.json（一次性定制产物，按任务生成，不是维护资产）
```

- **templates 里禁止维护 API 副本**（教训：舞蹈/短剧/qwen21 三份 API 副本与 UI 版漂移——副本缺续接链与 LoadAudio、qwen 副本 images.image_2 错接显示节点）。需要 API 时现场转换，不引用、不更新任何副本。
- qwen21 图片路线同样走这条链：底料 `templates/qwen21-image/qwen21-图生图-ui.json`，`tools/gen_image.py` 现场转换并按任务图数接 `TextEncodeQwenImage21` 的 autogrow 槽 `images.image_N`（**1-based**，上限 16）——第 1 张复用底料 14→6 缩放链，第 2 张起动态扩 LoadImage 直连编码器（与工作流本体一致，不再套缩放链；编码器 vae 由模板自带，缺线时 `ensure_encoder_vae()` 兜底）。配套映射 `templates/qwen21-image/galgame-image-map.json`（`image_input` 单槽吃第 1 张，`image_input_slots` 从 `start_index=2` 起承接附加图）；Runner/make_workflow 的注入器按 `start_index` 对齐槽号。
- 纯文生图（无需参考图）时 `gen_image.py --export-txt2img` 直接从底料导出 switch=true 的 API，同样不落 templates。
