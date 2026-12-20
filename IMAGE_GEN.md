# IMAGE_GEN —— 资产补图、正式关键帧与分镜预演（经图片能力注册/引擎适配层；短剧按 scope 强制）

**图片权限**　所有生图、重绘和分镜预演只走本机 ComfyUI 或本机 Tela 的已支持路线。禁止在线生图、宿主自带云生图工具、远程 API、代理转发及云端回退。本地不可用就保留提示词和待执行状态，不上传素材。默认由用户查看本地图并反馈；AI 不打开、预览、反推或识别图片，也不委派其他模型看图。仅用户明确要求 AI 查看时，主窗口按指定图片和目的读取。提供路径、授权生成、要求自检或授权一次读图均不代表授权其他读图。脚本本地校验格式、哈希、拼版和授权生成的素材输入照常执行。提示词独立审核始终只读文字。

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


**有图也可按需派生正式首帧**：dance / drama 的 `derived_keyframe` 允许经授权使用原图进行高级静态图生图，解决原图与目标姿态、摄影距离、机位和空间关系不适配。复用 `gen_image.py --image ... --prompt-file ...`，大幅构图变化可比较 `--canvas-empty`（参考条件不丢失）；不得把预演图默认升级为正式资产。全片第一段常是最值得先构建的开场；后续不要按分段机械派生，先对照上一段结束和本段开始状态。确需派生时按连续性目标构建（匹配动作、换机位的同一世界状态或有意硬切），不是从原图默认姿势重新起势；其 boundary_tradeoff 在导演母稿登记。先生成、登记来源和哈希，再将派生首图与原图分别按开场构图及原始视觉权威绑定到 Ref2VA；原生首帧/多图组合须另行验证。完整合同见 `references/entry-preparation.md`，不越权生成。


> 阶段门禁与三类检查（合同检查 / 提示词语义审核 / 作品艺术评审）的定位见 `REVIEW_POLICY.md`；统一入口 `python scripts/h3av.py check`。本文件只管图片用途、尺寸、分镜预演与图片引擎适配，不重复阶段合同全文。

触发时机：**舞蹈 / 短剧 / 互动小说** 任一路线的资产阶段，用户需要角色设定图/场景图/参考图但**没有提供图片**时，主动提议用随包 Qwen2.1 工作流补图（先问，用户同意才生成）。
底料：`templates/qwen21-image/`（**UI 版唯一权威**，API 按任务用 `ui_to_api`/`gen_image.py` 现场生成，不维护副本），LoRA 只保留一致性无偏移（0.7）。

## 0. 引擎归属与适配层（先裁决，再出图）

**普通资产生图默认走 ComfyUI + Qwen2.1（图 2.1 turbo）。** 只有用户明确要求「图与视频同源」或明确指定 Tela 出图时，才改走 Tela + H3-Image；AI 不为图引擎做自动选择，视频引擎锁在 Tela 也不改变图片的默认路线。这条口径是本文件与全仓普通图片描述的唯一权威，其它文件只引用不复制。

**图片能力注册与引擎适配层**：`tools/image_engine_adapter.py` 从 `core/abstraction/capability-catalog.json` 的 `visual.image_generation` 实现注册中解析并调用后端，`tools/storyboard_preview.py` 不再写死 Qwen/ComfyUI。当前注册实现为 `impl.image_generation.qwen`（`engines: ["comfyui"]`，`tools/gen_image.py`）；未来的 Tela Image H3 或独立图片引擎在能力目录登记新的 `visual.image_generation` 实现及可执行 `path`，脚本即可按其适配方式调用：非 `gen_image.py` 的后端实现 `--request <请求.json>`（含 `prompt_file`、`out_dir`、`references[{slot,file}]`、`seed`、`count`、`aspect_ratio`、`workflow_out`，schema 为 `preview-image-request/v1`，输出真实图片到 `out_dir`）。没有已注册且 `ready/allowed` 的实现时，预演/适配调用应报未注册或未就绪，不得静默改用 Qwen 或伪造输出。

| 路线 | 状态 | 入口 | 何时采用 |
|---|---|---|---|
| **ComfyUI + Qwen2.1** | **默认**（默认选它） | `templates/qwen21-image/` 底料 + `tools/gen_image.py`（经 `image_engine_adapter` 适配） | 默认，无需用户指定 |
| Tela + H3-Image | **已接通并真跑过**（`image.t2i` verified；`image.i2i` unverified） | `templates/tela/image/h3-image-t2i.json`、`h3-image-i2i.json`；`templates/build.py:stage_tela_dual_engine()` 按 `image_map` 有无参考槽选模板；`runner/run_all.py --only-assets` 走 `/v1/images/*` 或 `tela render --frames 1` | 仅用户明确要求同源或指定 Tela 时；若用于分镜预演，需先在能力目录注册对应的 `visual.image_generation` 实现 |

**按用途分流，不设覆盖所有图片用途的全局默认尺寸。** 新建场景主图、空间补图和多人物关系图默认 16:9、2560×1440，独立于最终视频。Qwen 直接调用 `python tools/gen_image.py --asset-role scene_reference --prompt-file scene.txt`，补图用 `scene_supplement`，关系图用 `ensemble`。**角色缺图时默认出角色设定板** `--asset-role character_sheet`（2560×1440，左大特写 + 正/侧/背全身三视图；已有角色图/选角卡作底时传 `--image` 用「图1」指代保持身份），参考槽一次加载带全脸、体型比例、服装背面结构与配色；只有需要单一干净视角时（Galgame 立绘、表情差分、派生底稿、单帧参考）才用 `character` / `face`（1440×1440 干净单图）。道具/单件物件用 `--asset-role prop`（1440×1440）。机甲、怪兽、Q 版公仔等巨物/非人身份主体与人物共用 `character_sheet`（灰棚设定板 + 三视图），不另设 role。写法与 H3 清障句见 [角色设定板](skills/asset-art-director/references/character-design-sheet.md)。有授权原图时加 `--image`，保留编码器参考并独立设定输出画布。Runner 按资产 kind=scene 或 asset_role 选用；Galgame 按 scene_anchor / background / cg 选用场景规格、character_anchor / character 选用人物规格（`galgame_launcher.make_workflow` 与 Runner 共用同一个 `purpose_size()`）。Qwen 设置空潜空间原生宽高，Tela 设置 TelaImage 宽高。目标尺寸仅为请求；模型不支持时说明限制，明确选定其他原生规格再生成，分别记录原生与后期放大尺寸，不静默降档。首尾帧使用 `--asset-role shot_entry` 或 `shot_exit` 加项目 `--aspect-ratio "9:16 (Portrait Widescreen)"` 等原生枚举。区分场景母图预览与真实镜头首帧预览。空间覆盖检查见 [资产导演](skills/asset-art-director/SKILL.md)。

| 图片用途 | 默认规格 | 设计目标与实现 |
|---|---|---|
| 短剧场景主设定图 | 2560×1440 | 完整横向空间关系；`scene`/`scene_reference`/`scene_supplement`/`ensemble`/`scene_anchor`/`background`/`cg` 默认 2560×1440（`tools/asset_canvas.py`） |
| Galgame 场景背景 / 事件 CG | 2560×1440 | 背景与人物合成空间；`scene_anchor`/`background`/`cg` 同上，16:9 横版 |
| 通用人物设定图 | 1440×1440 | 单一干净视角（立绘/表情/派生底稿/单帧参考）；`character`/`face`/`character_anchor` 默认 1440×1440，显式比例或 megapixels 可覆盖 |
| 角色设定板（身份参考默认） | 2560×1440 | 参考加载用：左大特写 + FRONT/SIDE/BACK 全身三视图 + 可选底部信息条，中性灰棚；`character_sheet`/`character_design`/`turnaround` 默认 2560×1440；灰棚/分格/文字不进成片，H3 Look Block 写清障句；写法见 [角色设定板](skills/asset-art-director/references/character-design-sheet.md) |
| 道具 / 单件物件 | 1440×1440 | 单件道具、武器、发光体或多态道具插框；`prop` 默认 1440×1440，显式 `width/height/aspect_ratio` 可覆盖（如 16:9 横板 `--aspect-ratio "16:9 (Widescreen)"`） |
| 短剧分镜预演图 | 跟随目标镜头比例 | 验证构图与站位；由 `render/render-all` 取项目画幅或 `--aspect-ratio`，分辨率按已注册图片后端能力（Qwen 默认 ResolutionSelector 1:1 2MP → 1440×1440，其他比例同档 2MP、32 对齐），不套全局默认 |
| 舞蹈首帧 | 按最终视频比例 | 动作与机位初始化；`shot_entry`/`shot_exit` 必须指定项目目标画幅 |
| 视频交付关键帧 | 按引擎能力与目标规格 | 视频生成输入；以具体工作流/能力解析的规格为准 |
| 运行时截图 | 保持原始比例 | 仅作既有软参考；由时间轴与 Python/FFmpeg 生成 |

各用途的默认画布由 `tools/asset_canvas.py` 的 `purpose_size()` 按 asset_role 分流；显式 `width/height/aspect_ratio/megapixels` 按各工具既有接口覆盖。Galgame 启动器与 Runner 资产请求共用 `purpose_size()`，Qwen/Tela 底料只作未另设用途时的引擎侧模板参数，不再表述为覆盖所有图片的 2.0 MP 全局默认。图片默认值不影响视频输出分辨率（视频仍按 `output.aspect_ratio` + `megapixels` 或 `quality_profile` 推导）。

**批量候选**：多张迭代由 `gen_image.py --count N`（1–8）一次提交 N 个不同 seed（`--seed` 给定时为 seed..seed+N-1，随机种则各自随机），全部落到同一 `--out-dir`；`--workflow-out` 在 N>1 时写成 `<stem>-01.json`、`-02.json`… 逐张留证。分镜预演用 `render --count N` / `render-all --count N` 透传并沿用现有 `--select N` / `--select STEM=N` 显式选图（`--resume` 可改选已生成候选）。选哪张始终由人/导演评审决定，脚本不做自动语义挑选，也不把候选当已验收。

Tela 出图的真跑记录（0.5.4，RTX 5080 16 GB）：cli 通道 `--only-assets` 一次 1.00 MP / 66.0 s（DiT 46.7 / encode 14.3 / decode 0.1），产物 1,016,541 B PNG；serve 通道 3.7 s / 0.38 MP（矩阵 A）。两条通道都**不挂 LoRA**——图片主干 `minimax_h3_image_pruned_bf16` 自带蒸馏，视频那条「6 步 lcm 必须配蒸馏 LoRA」的纪律不适用于图片。

默认选 Qwen2.1 是速度考虑：Tela 出图在 16 GB 卡上 1 MP 要 66 s，Qwen2.1 更快；是否切到 H3-Image 按上面的采用条件由用户决定，不因视频引擎是 Tela 而自动跟随。

视频 = Tela + H3 Ref2VA。图片与视频是两条主干（图侧 BF16 图片权重、视侧 INT8/NVFP4 视频权重），同一个 `tela serve` 能按请求切模型（矩阵 A 实测），但 16 GB 卡上切换要重载权重，批量任务仍建议分批。

- `templates/tela/tela-image.json`（TelaImage 出单帧，Ref2VA 主干加 `frames: 1`）是**旧借道方案，已停用**：`templates/build.py` 现在按 `image_map` 选 `image/h3-image-t2i.json` 或 `h3-image-i2i.json`，不再引用它。保留文件只为了不让旧工程里的路径突然失效；新工程不要再写它，用它产生的图也不能作为 `image.t2i` 能力位的验证证据。
- 同一工程禁止混入第二个图引擎。
- **出图前先跑 `python tools/media_env.py doctor`**：`BLOCKED` 时不得提交生成，先把 `reason` 对应的修复命令跑完。分发到新机器时这一步是强制的，禁止凭“目录里有文件”判断可用。
- 每张图落盘后必须回填 `engine{name,version,checkpoint,lora,seed,size,steps}` 与 `provenance`；缺字段由 `tools/final_format.py` 记 `N_IMAGE_ENGINE`（评审提示，不阻断），但不得把缺字段当成已验证。`reference-registry.json` 里的图还必须写 `reference_id` 与 `sha256`。
- 引擎归属与显存/权重要求：图侧约 26GB 权重、视侧约 12GB 权重；16GB 显存档一次只驻留一个引擎，出图与出视频要分批，不要指望同时常驻。

## 两种模式的判定（用户规则 2026-12-05）

| 模式 | 判定 | 提示词写法 |
|---|---|---|
| **文生图** | 图片输入**完全禁用**（不传 `--image`） | 直接描述画面，无图可指代 |
| **图生图** | 传入了图片 | 用 **「图1」「图2」**（Picture 1/2）指代参考图，如 "把图1的角色换成冬季服装" |

工具按 `--image` 的有无自动切开关（节点 15）：传图 = 图生图分支（TextEncodeQwenImage21 ref latent），不传 = 文生图分支（EmptyLatentImage），并同时**摘除参考链**（`images.image_1` 出线，LoadImage 桩图不执行）。参考图上限 **16 张**（`TextEncodeQwenImage21.images` autogrow 槽，1-based：图1 走底料 14→6 链，图2 起动态扩）。prompt 直接写进编码器节点 9 的 `prompt` widget（UI 里的节点 16 只喂"看图生文"辅助链，与生图无关）。

## 用法

```bash
# 文生图（无图）
python tools/gen_image.py --prompt "赛博朋克城市夜景，霓虹雨夜，电影感构图" --out-dir gen_images/

# 图生图（传 1-2 张，提示词用 图1/图2 指代）
python tools/gen_image.py --asset-role character_sheet \
  --prompt "保持图1人物特征，生成左侧大特写+正面/侧面/背面三视图角色设定板" \
  --image 角色图.png --out-dir gen_images/

# 批量候选（4 张，seed 100..103；逐张看过后由人/导演显式选图，不自动挑选）
python tools/gen_image.py --asset-role character_sheet --prompt-file sheet.txt --seed 100 --count 4 --out-dir gen_images/
```

默认读取模板固定曲线（当前 9 步 turbo；ManualSigmas 不自行改步数）、CFG 1、种子随机（`--seed` 固定复现）。

### 参考图接线（2026-12-16 实锤：身份丢失的根因）

编码器 `TextEncodeQwenImage21` 的 `vae` 口是**参考图进条件的入口**。模板 `templates/qwen21-image/qwen21-图生图-ui.json`
里这根线原先悬空（`vae` 输入 link=null），转换出的 API 自然也没有它；缺线时参考图只剩 CLIP 侧弱提示，
出图表现为多长一支角、换一张脸，而脚本不报错、门禁全绿。
已修两处：① 模板本体补线 `VAELoader -> TextEncodeQwenImage21.vae`（link 37）；
② `load_base_graph()` 里的 `ensure_encoder_vae()` 兜底，模板再丢也不会静默失败。

多图槽位照抄工作流本体：图1 复用底稿 `LoadImage → ImageScaleToTotalPixels → images.image_1`，
图2 起 `LoadImage` 直连编码器（工作流里 image_2 就是原始 LoadImage），**不要**给后续槽位自加缩放链。
回归测试：`tests/test_gen_image_wiring.py`。

### filename_prefix 与模型在场（2026-12-06 实锤）

- UI 底稿的 `filename_prefix` 是 `QW21-%date:yyyyMMddhhmmss%`——模板只在网页端展开；API 提交时字面进入文件名，Windows 把冒号解析成 NTFS 数据流，**每次运行覆盖同一个 0 字节主文件，history 各段全部指向最后一张图**。`gen_image.py` 现已在提交前自动展开模板并追加 `_s{seed}` 后缀；自行派生工作流时同样要展开模板或设唯一前缀。
- 模型根不在 ComfyUI 默认位置时，用**任务级** `extra_model_paths.yaml` + 启动参数 `--extra-model-paths-config` 接入（舞蹈任务模式）。全局 yaml 指向不存在的目录会静默吞掉模型根，文件存在性检查会误报「全部在场」——**权威核对 = 运行实例的 `object_info`**，字段映射：`UNETLoader→unet_name`、`CLIPLoader→clip_name`、`VAELoader→vae_name`，LoRA 在 `LoraLoader(ModelOnly)→lora_name` 的并集。
- 提示词可直接用中文（实测：qwen2.1 对中文配方忠实落图，美术条目的材质/光线/构图细节均生效）。
- 已知问题：`setup_comfyui.py plan --preset qwen-image` 的在场检查可能因上述原因误报「All present」——以 `object_info` 为准；该工具的在途重构由其会话负责。

## 模型与插件（完整下载清单，setup_comfyui 可自动装）

**模型**（仓库 `Comfy-Org/Qwen-Image-2.1`，国内把域名换成 `hf-mirror.com`）：

| 角色 | 文件 | 大小 | 下载地址 | 放置目录 |
|---|---|---|---|---|
| UNET | `qwen_image_2.1_turbo_int8_convrot.safetensors` | 7.3GB | https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/diffusion_models/qwen_image_2.1_turbo_int8_convrot.safetensors | `models/diffusion_models/` |
| CLIP | `qwen3vl_8b_int8_convrot.safetensors` | 9.4GB | https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3vl_8b_int8_convrot.safetensors | `models/text_encoders/` |
| CLIP(提示词增强) | `qwen3.5_9b_qwen_image_2.1_pe_t2i.int8_convrot.safetensors` | ~9GB | https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/text_encoders/qwen3.5_9b_qwen_image_2.1_pe_t2i.int8_convrot.safetensors | `models/text_encoders/` |
| VAE | `qwen_image_2.1_vae_bf16.safetensors` | 0.7GB | https://huggingface.co/Comfy-Org/Qwen-Image-2.1/resolve/main/vae/qwen_image_2.1_vae_bf16.safetensors | `models/vae/` |
| 一致性 LoRA | `Qwen2.1 一致性无偏移_GH_V1.0.safetensors` | 0.15GB | https://huggingface.co/GooHAI/Qwen-image-2.1_loras/blob/main/Qwen2.1%20%E4%B8%80%E8%87%B4%E6%80%A7%E6%97%A0%E5%81%8F%E7%A7%BB_GH_V1.0.safetensors | `models/loras/` |

**插件**（本工作流需要，与 H3 视频侧有重叠）：

| 插件 | 提供的节点 | 仓库 |
|---|---|---|
| rgthree-comfy | `Seed (rgthree)` / `Image Comparer (rgthree)` / `Power Lora Loader (rgthree)` | https://github.com/rgthree/rgthree-comfy |
| ComfyUI-Easy-Use | `easy showAnything` | https://github.com/kcnick328/ComfyUI-Easy-Use |
| ComfyUI 核心 ≥0.38 | 其余全部：`ComfySwitchNode` / `ResolutionSelector` / `ManualSigmas` / `TextGenerate` / `BatchImagesNode` / `TextEncodeQwenImage21` / `QwenImage21Cache` / `ImageScaleToTotalPixels` | https://github.com/Comfy-Org/ComfyUI/releases/latest |

**只有 2 个第三方插件**——鲁班式反查（2026-12-05 用户纠正）：`ResolutionSelector`、`ManualSigmas`、`TextGenerate` 等节点在 T8mars 插件目录里**只是 tests/tools 的字符串引用**，真正注册在 ComfyUI 核心 `comfy_extras/`。**不涉及 T8mars 任何插件**，不要装。

## 自动安装依赖（插件装完后自动补模型）

```bash
# 只补图生成这条线（约 26GB）
python tools/setup_comfyui.py plan --root <CF根目录> --preset qwen-image --mirror-hf --out plan.json
# → 清单给用户确认 → 用户同意后
python tools/setup_comfyui.py apply --plan plan.json --confirmed --plan-sha256 <plan 打印的指纹>
```

`--preset`：`qwen-image` 只扫图生成依赖；`h3` 只扫 H3 视频；`all` 全扫（默认）。确认门规则同 `COMFYUI_SETUP_GUIDE.md`——AI 不得自行加 `--confirmed`。

**LoRA 管理规则（用户定：一个就行）**：只保留
`Qwen2.1 一致性无偏移_GH_V1.0.safetensors`（strength 0.7，放 `models/loras/` 平级目录）。
模板原带的换头/换身/其他特效 LoRA 已**全部移除**（UI 底料 2026-12-06 清理：仅剩 lora_1）；用户明确要求时按 `LORA_DECISION.md` 流程（同名 json → 候选 → 用户确认）再加回。

**加新 LoRA（用户确认后）**：对转换产物执行
`python tools/add_lora.py <api.json> --lora <文件名> --strength <同名json建议值> --out <新文件>`
——工具自动向 Power Lora Loader 追加 `lora_{N+1}`（rgthree 服务端收任意 `lora_*` 键，无上限；源码 `load_loras(**kwargs)` 实锤），也支持 dance/drama 的 `LoraLoaderModelOnly` 插链与 `--replace`。

## 与三条路线的衔接（执行点已挂钩，2026-12-05 补齐）

| 路线 | 触发点（执行 skill 内的硬规则） | 本能力角色 | 生成后去向 |
|---|---|---|---|
| **舞蹈** | `FIXED_PIPELINE.md` P1 素材清点：用户没图时先问是否补图 | **主路径**——没图必须走本流或明确记录"纯文字生成"风险 | 人物/场景设定图 → `ref_files` 进 H3 视频工作流 |
| **短剧** | `skills/novel-to-assets/SKILL.md` 资产策略：选"缺失补齐/全部生成/只出设定图"时 | **主路径**——资产图上缺什么补什么 | 角色/场景/道具图 → `task/reference-map.json`（图1 权威）+ `project.json.assets[]` 的 `file` / `sha256` + Runner 读取的 `ref_files` / 段级 `ref_assets` |
| **开场英雄特写** | `opening_hero_keyframe: true` 且导演已写清开场功能、姿态、表情、镜头与后续动作 | **派生资产生成**——有参考图保留身份重设计镜头；无参考图先建身份锚点再生成开场 | 开场图 → `reference-map` 两条权责（身份 `all` / 开场姿态 `job:S01`）+ `ref_files` 或原生 `first_frame`；不覆盖原角色资产 |
| **互动小说** | `skills/galgame-director/SKILL.md` §0A | **随包生图引擎**——`galgame_assets.py` 管锚点链（母版→确认→变体），本流转成其生图工作流：`galgame-image-map.json` 已验证；**一份派生工作流同时服务锚点与变体**——`switch_by_refs` 按 refs 有无切文生图/图生图，`make_workflow` 随 refs 摘/接主参考槽（锚点图免桩图依赖，变体图图1=母版） | 角色立绘/场景图 → `galgame_launcher` 资产 |

**三处执行点与入口 `AGENT_START_HERE.md` 的钩子一致**：都是"用户没图时先问、同意才生成"，不默认自动生图。需要成组角色/场景/道具或开场关键帧时，先走 `skills/asset-art-director/SKILL.md` 做盘点、设计与三处登记，再用 `tools/asset_audit.py --strict` 验链。产物落任务目录（如 `assets/`），并同时登记三处：`task/reference-map.json`（图1 权威与逐 Job 槽位）、`project.json.assets[]`（保留 `id/kind/prompt`，并写 `file` / `sha256` 指向已有图）、以及 Runner 真正读取的 `ref_files` / 段级 `ref_assets`。**只登记 reference-map 而没有进 `ref_files` / `ref_assets`，视频段拿不到图；`assets[]` 的 `file` 没指向已有图，Runner 会按默认路径找不到而重新生成。**

## 配方

本工作流签名（QwenImage21 + Power Lora Loader + 双 Switch）与 R-001~003 不同；**测试通过后**登记为 R-004（见 `skills/python-script-generator/references/workflow-recipes.md`）。

## 视频分镜预演（Storyboard Previsualization）

适用于 dance / drama 已有导演设计与 H3 提示词、需要在正式视频生成前确认分镜的工程。执行范围以 `AGENT_ROUTE_GUIDE.md` 的「执行范围与图片预演边界」为准：

| 执行范围 | 真实生图预演 | 引擎 |
|---|---|---|
| `design_only` / `prompts` | 不强制，不启动引擎；用户明确请求图片预览时按授权范围执行图片流程（需已有当前 `project.json`，图片授权不等于视频生成授权） | 仅用户明确授权时 |
| `build` | 仅交付 build 时不强制；工程声明 `delivery_scope=generate` 的短剧在 `check --stage build` 阶段即检查预演回执 | 构建脚本不自动启动引擎 |
| `generate` 短剧 | **强制**：提示词 G1/G2/G3 通过并 `h3av build` 得到当前 `project.json` 后、进入 `check --stage build` / `h3av run` 之前，完成全部计划镜头真实预演、纯图宫格与用户看图确认并签发 `task/storyboard-preview.json` | 经图片能力注册/适配层选择已选图片引擎 |
| `generate` 舞蹈 / Galgame | 舞蹈按现有首帧决策、Galgame 按场景/立绘需求按需执行，不额外新增统一强制门禁 | 按现有图片能力与授权 |

短剧预演缺失、过期、丢镜、占位图或未确认由 build/preflight/final 合同与 Runner 阻断；阻断依据是产物合同事实，不是审美评分（见 `REVIEW_POLICY.md`）。预演必须经 `tools/image_engine_adapter.py` 从能力注册中解析图片后端，当前默认 `impl.image_generation.qwen`；Tela Image H3、独立图片引擎通过注册新的 `visual.image_generation` 实现接入（见 §0），不把 Qwen/ComfyUI 写死在预演脚本里。不新增导演 Skill、审美评分或固定风格规则；图引擎须符合项目已选图像路线。若图片引擎未运行或项目声明的实现未注册/未就绪，停在本阶段并说明；不得擅自启动模型/服务，也不得以“先跑视频再补看”绕过。

### 第一步：提取全部镜头包

在当前提示词已通过既有阶段检查、构建得到最新 project.json 后运行。**计划镜头的权威清单是当前 `project.json` 已编译的提示词正文**（`expected_shots()` 由其中的 `[Shot N]` 得出）；创意草图、draft plan 或旧版 `variants` 与当前 `project.json` 镜数不一致时，以当前 `project.json` 为准并先修正/重建，不能让草稿覆盖可执行镜头清单。project.json 中的 prompt 是从原始 prompts/*.md 的 H3 BODY 编译出的正文；源文件变更须先重新构建，不手改 project.json。脚本提取 subject_definitions、retention_analysis 和 detailed_description / integrated_multimodal_description 中的真实镜头。summary 和声音字段中引用的 Shot 不算镜头声明。未使用 Shot 分段的正文按单镜头处理。保留原文与参考槽顺序，不猜测角色或帧。

```bash
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/draft01 prepare --shot all --moment hero
```

可重复 --job 只抽指定 Job；`--shot all` 提取全部实际镜头（短剧强制检查必须覆盖全片所有计划镜头）；`--moment entry / hero / exit` 指定选帧意图，默认 entry（镜头起点），分镜板通常用 hero 选每镜关键瞬间并在全套中保持一致。这三个名称仅为内部数据，不是 H3 官方字段，也不是 Qwen 图像提示词语言。HERO/EXIT 需导演选择具体可见时刻，不把整个动作序列压成一张图。已有原生首尾帧的 Job 仍原样保留权威首尾帧，预演图独立生成且绝不覆盖它们；待生成运行时参考帧在 packet 中保留为显式 `preview_pending` 槽，不伪造正式参考路径。

**复杂动作镜头（动作分镜）**：导演在导演母稿的 Shot 上声明 `action_previsualization`（`required`、`reason`、`moments[]`（`id` / `scene_time` / `purpose`，可选 `note` / `state_ref` / `camera_ref` / `depends_on`）、`delivery.control` = `storyboard_panels` 或 `reference_images`、`delivery.required_model_input`），`h3av build` 把每个 moment 的 Scene 时钟时间换算为 Job 本地时间写入 `project.json` 的段级 `action_previsualization`，并校验 moment 依赖 DAG：`depends_on[{moment_id, inherit[]}]` 只能指向同 Shot 更早或同时刻节点，`inherit` 取 `pose/blocking/equipment/damage/environment/camera`，拒绝循环、未来依赖与未知 ID；`depends_on` 项也可写 `{source, inherit}` 指向跨 Shot / 跨 Job 的上游静帧（见下文「长剧情的跨镜头连续性」）；`state_ref` 指向本 Scene `blocking.state_timeline` 的 `state_id`，`camera_ref` 指向本 Scene `camera_events[].event_id`。凡声明了 moments 的 Shot，`prepare` 自动为该 Shot 的每个动作节点各抽一个 packet（`<job>-shotNN-action-<moment-id>.json`，`moment=action:<id>`），并按依赖拓扑顺序排列；动作节点数量不限，脚本不按关键词判断动作复杂度。`pack` 合成动作宫格时每张最多九格，节点超过九个按同一顺序拆成多张（`action-<job>-shotNN-01.png`、`-02.png`…），`pack.json` 的 `action_montages[]` 逐张记录 `part`/`parts`，绑定校验合并各页覆盖全部节点。`purpose` 常用 `preparation/windup/dash/weapon_contact/contact/impact_reaction/recoil/recovery/finish/other`，高速连续攻防另可用 `disengage`（借力脱离）、`reposition`（换位）、`reacquire`（重新锁定）、`cast_release`（移动施法释放）、`false_finish`（假性结束）。每个动作静帧写清该时刻的身体力学与支点、握持/兵器指向、接触点与双方间距、受击反应姿态，并同时表达此刻的摄影关系与构图理由（高速瞬间用身体前倾、衣料/头发惯性、碎屑与前景/背景视差表达运动方向；Moving Hero 保持脸/接触点/剪影可读，不靠速度线）；不写时间过程、音效或宫格边框/编号。Hero 标签不强制宫格——安静 Hero 镜头可以只抽单张，非 Hero 的复杂接触/遮挡才需要动作时刻。

**两段式确认（P0-E）**：每个 packet 记录 `content_fingerprint`（导演内容指纹：Job / Shot / moment 身份、动作时刻的 Scene 时间与 purpose、画幅、非动作参考图内容哈希；按路线读取导演计划子树作内容锚点——短剧 `task/drama/drama-plan.json` 的 scene/shot/job/scene_timeline 子树（含可选 `still_design`）、舞蹈 `task/storyboard.json` 的 segment+shot、动作迁移 `master/transfer-plan.json` 的 segment、Galgame `task/galgame/story-master.json` 的 scene/location/characters；同一计划子树也写入 packet 的 `director_plan` 字段供静帧提示词作者直接读取；舞蹈等路线的 `task/art-direction.json` 中导演已写的 `still_design` 与视觉母题同样进入 `director_still_context` 指纹）。已渲染静帧绑定导演内容指纹：动作、姿态、人物状态、场景、机位或身份参考图**真的变化**时该镜必须重新 `prepare`/渲染；仅 `<Picture N>` 重新编号、参考绑定位置变化、正文补充动作参考用法等**执行配置变化**不会让静帧失效——只需重新 `pack`（复用原渲染）并由 `approve` 重新绑定最终 `project.json`。`E_STORYBOARD_PREVIEW_CONTENT_STALE` 表示内容过期需重渲，`E_STORYBOARD_PREVIEW_STALE` 表示执行配置已变、需重新 `pack` 并 `approve`。

AI 导演逐镜读取 packet JSON、原文 .raw.txt、已有 storyboard/导演计划与 reference-map，将指定瞬间转写成单幅电影分镜的自然语言，按 packet 同名保存为 UTF-8 的 `<packet-stem>.txt`（例如 `S01-shot01.txt`，放在 draft 目录或 `--prompt-dir`）。不是复制整段 Shot，也不是按固定关键词生成姿态。按三层导演意图写（仍是一段连续画面语言，不输出层名）：① 事实一致性——图片权责、可见角色及服装、姿势与左右站位、表情视线、道具与空间关系、承接状态；② 摄影构图——视觉中心与第一/第二阅读点、前中后景与遮挡、视线、负空间、几何关系、光影层次、尺度参照；③ 电影叙事——与前后镜头/剪辑的关系、视觉母题（若导演声明）、情绪变化、尺度递进与高潮位置。不得凭空加焦距、角度数字、灯光、道具或新身份；已有参考图的背景、服装锁定按原权责保持。运动路径转成选定时刻的构图；音频、对白、唱词、时间码、动态过程不送图片模型。H3 <Picture N> 转为 Qwen 原生 <imageN>，<Subject N> 解析为自然语言角色身份，移除 H3 标签和内部字段。脚本只做可判定的标签及槽位检查，不用关键词评分审美或声称自动理解镜头。逐镜转写完成后可再由独立 AI 子代理按 prompt 与 packet 核对标签/槽位/静态画面逻辑；发现错位先回改 H3 正文或导演母稿，不靠脚本猜姿态。

packet 的 `director_still_context` 携带导演已写的 `still_design`（`facts` / `composition` / `narrative` / 可选 `motif`）、全片视觉母题、前后镜与剪辑关系：写了 `still_design` 就按导演意图保留三层并于静帧提示词中兑现；没写则由导演据计划、相邻镜头与参考图自行推导。`still_design` 缺失不阻塞、不要求每镜填写，脚本不判断静帧审美。

示例（仅说明语法；实际图号与姿势取自本 Job）：

> 保持 <image1> 中人物身份、服装和原始场景不变；<image2> 仅用于补充第二位角色身份。两人并肩站立，第一位在画面左侧，第二位在右侧，身体略朝镜头，脸部清晰可辨，双手处于原设计指定的舞姿。近距离中景，摄影机位于两人正前方偏侧、低于眼平线，背景元素和光线保持 <image1> 原样。单幅连续构图，不是拼贴。

### 实际渲染（用户已同意预演、图像路线已确认）

先按本文件既有规则执行 media_env doctor 的图像任务检查，确认目标图片引擎的模型与节点可用。用户已明确要求启用本预演流程时，按项目 `engines.image_source_engine`（未声明则默认 `qwen`）经图片能力适配层解析实际实现；可用 `--image-engine` 显式指定已注册实现。`--base` 仅用于非默认服务地址（Qwen 默认 `http://127.0.0.1:8188`）。不要因为视频走 Tela 就擅自启动或切换另一个图像引擎，也不要在未获确认时自行拉起 ComfyUI；声明实现未注册/未就绪或服务未运行就停在待执行，不得跳过本阶段。

全部 packet 的 `<packet-stem>.txt` 写齐后，按 Job / Shot 顺序批量渲染：

```bash
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/render01 render-all --draft PROJECT/previews/storyboard/draft01 --seed 336
```

单镜补渲或调试仍可用：

```bash
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/render01-S01-shot01 render --packet PROJECT/previews/storyboard/draft01/S01-shot01.json --prompt-file PROJECT/previews/storyboard/draft01/S01-shot01.txt --seed 336
```

默认取项目画幅；缺失时明确指定 `--aspect-ratio`。预演使用空 latent 画布并保持参考条件接线（不沿用参考图自身 latent 构图）；具体后端参数由 `image_engine_adapter.py` 按其已注册实现映射，例如 Qwen 走 `gen_image.py --canvas-empty --aspect-ratio ...`，固定 Sigma 步数从该后端模板读取，不自行改曲线。每次渲染独立目录，记录源 packet、最终图片提示词、引擎/实现 ID、workflow（或请求）哈希、seed、画幅、输出图片哈希、候选选择与运行时承接替换记录。不会写 reference-map、keyframe-prompts、project.json、first_frame 或 last_frame，不改变授权，不覆盖已存在的预览目录（`render-all --resume` 重渲已有节点时，旧版本在新版本完整生成后才移入 `_superseded/`）。输出小于 256 像素边的占位图会直接拒绝。

**候选选择与原生首尾帧**：若后端一次产出多张候选（`render-all --count N` / `render --count N` 主动要 N 张候选，或后端模板自身多输出），必须显式 `--select N`（1-based）选定一张，脚本不静默取首图；未选时候选与 `selected_candidate: null` 的回执照样落盘，然后报 `select one explicitly`，用 `--resume --select` 选图不再调用引擎。单候选也记录 `selected_candidate{file, sha256, index, candidates, policy}` 与完整候选列表，`pack` 只使用所选候选并核对哈希。Scene 已有的 `first_frame`/`last_frame` 不再只是 packet 里的字段：渲染时按 `native_first_frame` / `native_last_frame` 追加为参考条件输入（排在普通 references 之后，`<imageN>` 编号顺延），文件哈希与 packet 核对，实际输入写入 `preview-run.json` 的 `native_frame_inputs`；它们仍是正式视频首尾帧，不被预演图覆盖。

**待生成运行时参考**：packet 中的 `status: preview_pending` 槽在视频生成前没有真实帧。`render-all` 只把来源 Job 已渲染的 receipt 静帧作为该槽的**预演专用承接图**并写入 `preview-run.json` 与最终 manifest；它永不写回正式 reference-map、首帧或视频输入。承接必须来自 `previews/storyboard/` 下有 `source.json` + `preview-run.json` 的真实预演静帧、Job 与图片哈希一致；`capture.mode=start` 取来源 Job **最早的一张 entry 静帧**，`capture.mode=end` 取它**最后的一张 exit 静帧**（按静帧数据包的真实 moment 判定，不按它在宫格里的位置，也不把 Job 的最后一格当成 exit），`hero` 或动作时刻静帧不是首尾帧，默认阻断——缺合格的 entry/exit 静帧时在渲染任何镜头之前就报出。项目显式声明 `storyboard_preview.allow_approximate_runtime_standin: true` 时才可退而取该 Job 的首/末张静帧作近似承接，替换记录写 `approximate: true` 并记 `upstream_moment`，不得冒充真实视频帧。单独 `render` 某个依赖运行时槽的镜头时，必须显式传 `--runtime-preview JOB=PATH`（或 `JOB:MODE=PATH`）；不得伪造占位图或跳槽。

**动作依赖继承与断点续跑**：声明 `depends_on` 的下游动作时刻在生成时会真实接收上游已选定静帧作为动态参考输入（排在 references 与原生首尾帧之后，slot 为 `dep_<moment_id>`）；`render` 必须提供 `--dependency-image MOMENT_ID=PATH`，`render-all` 按拓扑顺序自动解析同 Job/Shot 的上游静帧并核对上游 `source.json` 的 Job/Shot/Moment 与所选图哈希，实际输入写入 `preview-run.json` 的 `action_dependency_inputs` 与 `pack.json` 的 `shots[].action_dependency_inputs`。**参考权责由编译器写入实际生图提示词**：渲染时在 AI 撰写的静态描述后追加 `Reference scope (binding contract, compiler-applied)`，逐张写明 `<imageN>` 对应哪个上游 moment、`inherit only: ...` 的允许继承项，并禁止复制未列出的构图、机位、背景、光照或风格；`inherit` 为空时声明为仅排序依赖、不复制视觉特征（正式提示词里还有一段对所有输入都生效的 `Reference authority`，见下文）。上游静帧变更后 `pack`/`validate_manifest` 会拒绝仍引用旧哈希的下游图，并按当前计划派生必需依赖集合做完整对账（漏记、重复、多记或 `inherit` 不一致都报 `E_STORYBOARD_PREVIEW_ACTION`）。多候选时 `render-all` 支持 `--select STEM=N`（或全局 `N`）；未选时用 `--select STEM=N --resume` 改选另一张已生成候选，不重新调用引擎。`--resume` 不再因为提示词或上游变化而中止：每张静帧按其实际输入指纹判定，变化的节点自动重渲（旧版本在新版本完整生成后才移入 `_superseded/`），只重渲真正依赖它的下游，不受影响的节点继续复用（见下文「调度与局部返修」；当前仍按拓扑串行执行，未并行）。内容指纹现同时绑定路线计划子树、`director_still_context` 与去除 `<Picture N>` 编号及 action_storyboard 用法句后的提示词正文（`storyboard-content/v4`）：只删以 `<ActionRef:...>` 开头的动作参考用法句，同一行中位于它之前的视觉句（如 "The character closes her eyes."）仍保留在指纹中；只改编号/动作参考绑定位置可复用静帧，真实改写画面语义（睁眼→闭眼、左侧→右侧、机位/动作/光照）会使旧预演内容失效。

**静帧视觉导演**：每个 packet 的静帧提示词按 `asset-art-director` §2A / `h3-camera-director` 第 7–8 条设计：视觉层级（第一阅读/第二阅读/背景秩序）、前中后景与纵深、尺度参照、轮廓可读性、主辅轮廓光与暗部预算、特效分层与邻近照明、连续性 `Carries/New/Handoff`、H3 起点可用性；不是视频提示词截帧或海报。普通静帧与动作时刻静帧同一标准；审核复用现有导演/视觉审阅与独立 AI 审核会话，不新增独立门禁或母稿。按改动选用 `core/quality/final-acceptance.md` 的 A–J 能力回归矩阵。案例仅用于授权范围内的对照。

**运行请求边界证据（Batch G）**：`runner/run_all.py` 每次真实提交后把 ComfyUI `/prompt` 实际 payload（或 Tela HTTP body / `tela render` 实际 argv）写入 `runs/<run_id>/request_evidence/<job>.json`，记录编译后提示词及 SHA256、输入顺序与 control（reference / first_frame / last_frame）、原始文件与提交文件哈希、Tela `pins`、ComfyUI 从输出节点回溯的有效节点链、上传/暂存/取末帧预处理关系、引擎任务 ID 与输出文件哈希；`run.json` 的段条目与 `.run_state.json` 记录证据路径。`python tools/engine_request_evidence.py <project> [--run-id <id>]` 只校验请求边界事实：payload/提示词/输入/输出哈希、动作参考是否为已批准 SHA 的软参考、是否被写成原生 pin。该证据不声明模型内部已遵守参考权责。

**动作参考绑定身份**：`action_binding_errors` 与 Runner preflight 共用同一校验实现，按 `(Job, Shot, Moment, control, sha256)` 核对已批准回执：`storyboard_panels` 必须匹配本 Job 本 Shot 且 `control=storyboard_panels` 的 `action_montages`，`reference_images` 必须唯一匹配本 Job 本 Shot 对应动作时刻静帧且该节点导演声明的 control 就是 `reference_images`；同一哈希对应多个已批准动作时刻按歧义拒绝（`E_ACTION_REF_INVALID`）。并检查所有 `required_model_input` 的动作节点均被**其声明的 control** 对应参考覆盖（只有宫格不能顶替声明为 `reference_images` 的必需节点）；动作参考在 Tela `pins` 中若被写成原生帧号同样报 `E_ACTION_REF_INPUT`（只能是软参考）。跨 Job 借用其它镜头的宫格或普通 hero 图不能满足绑定。该合同对 Drama / Dance / Motion Transfer 等任何声明了 `action_previsualization` 的路线生效，不依赖 route 名称。

### 长剧情的跨镜头连续性（Storyboard Continuity）

单张静帧是生成单位；永久资产（身份、服装、场景）每次渲染都随本 Job 的参考图整份重传，上游静帧只按导演声明的维度被有限继承，剧情状态由导演的状态时间轴与状态资产承载，不靠"上一张图"口口相传。现有同 Shot 动作依赖 DAG 扩展为全剧一张视觉依赖图（`tools/storyboard_continuity.py`，构建期校验与预演调度共用；不是新 Skill，不是平行时间轴，也不是新的质量门禁）。

**声明（导演写，构建期编译）**

- 普通 Shot：在导演母稿的 Shot 上写 `visual_continuity`：`still_time`（这张镜头级静帧代表的 Scene 时钟时刻，须在本 Shot 的 `[scene_start, scene_end]` 内）、`state_ref`（它引用的本 Scene `blocking.state_timeline` 状态）、`depends_on[{source: {scene_id?, shot_id, moment?}, inherit[]}]`。`shot_id` 是导演镜头身份，跨 Scene 重名时必须写 `scene_id`；普通 Shot 每个只有一张镜头级静帧，不写 `moment` 即指向它；上游是动作镜头时必须写 `moment: action:<id>`（`entry/hero/exit` 没有图可指，会被拒绝而不是猜）。`inherit` 取 `pose / blocking / equipment / damage / environment / camera`，至少写一项。
- 只给某个动作时刻加跨镜头上游：在该 moment 的 `depends_on` 里写 `{source, inherit}`（原 `{moment_id, inherit}` 同 Shot 形态不变，旧工程零迁移）。
- `h3av build` 把导演寻址换算成 Job 节点身份写入 `project.json` 段级 `visual_dependencies` 与 `moments[].visual_depends_on`（Runner 不读这两个字段），并在全部段装配完后做一次全图校验：未知节点、自依赖、成环、维度越界都报 `E_VISUAL_DEPENDENCY_*` 并带节点路径。非短剧路线可在 build-config 的段项里直接写编译形态，走同一校验。
- 硬切、时间跳跃、换场景应当**不声明**图片依赖——那是状态时间轴与状态资产的事，不是静帧的事。

**继承收窄（编译器逐节点求值，剔除原因写入回执与 render-report）**

| 情形 | 处理 |
|---|---|
| 镜头级声明作用在动作镜头上 | `pose / blocking / camera` 只到达该镜头最早的节点；持续维度到达每个节点 |
| 两张静帧之间状态时间轴改变了道具、伤痕或站位 | 对应维度剔除（`state_changed`）：上游静帧不得覆盖已经发生的剧情变化 |
| 上游是未钉住时刻的镜头级静帧 | 按其镜头时间窗内的任一状态比较，任一不同即剔除 |
| 上游来自另一个 Scene | 只借 `pose / camera`（`cross_scene`）；伤痕、装备、环境由本 Scene 的时间轴与状态资产给出 |
| 声明的维度全部被剔除 | 这张上游图不进入输入 |
| 同 Shot 动作依赖（既有合同） | 图片照传、宫格绑定不变；只有写入提示词的范围句按时间轴收窄 |

**实际生图提示词**：导演写的静态描述之后，编译器**总是**追加 `Reference authority (binding contract, compiler-applied)`：逐张 `<imageN>` 的权责（取自 reference-resolution 已声明的 role / controls / forbid）、运行时承接图的免责说明、"永久身份、服装、道具与场景权威只来自上述参考图，绝不来自上游静帧或承接图"、被剔除维度的禁止继承句、按本静帧自身时刻解析的 `World state`，以及机位归属声明。世界状态的取时刻规则：动作节点用自身 `scene_time`；镜头级静帧 entry 取 `scene_start`、exit 取 `scene_end`、hero 取 `still_time`；hero 未钉住时刻时记为未解析并在报告里点名，不悄悄借用镜头起点的状态；引用了但未绑定到本镜头参考槽的状态资产同样点名。这段不可关闭：`--experimental-plain-prompt` 只用于 A/B 对照，产物在回执里标记 `experimental_plain_prompt: true`，`pack` 拒绝（`E_STORYBOARD_PREVIEW_EXPERIMENTAL`），不能进入正式批准；导演原文另存 `image-prompt.author.txt` 供对照。`--state-detail compact|full` 控制世界状态转写的详略。

**输入计划与容量**：每次渲染的 `preview-run.json` 写 `input_plan[]`——唯一有序输入计划（普通参考 → 原生首尾帧 → 上游静帧；运行时承接图占原参考槽位），全部 `<imageN>` 由它派生。总数超过后端容量（`tools/gen_image.py` 的 `MAX_REFS`，当前 16，经 `image_engine_adapter.describe_reference_capabilities` 单一来源读取）时在启动引擎前报 `E_VISUAL_REFERENCE_CAPACITY` 并列出各类占用，不自动丢任何参考；容量不足时减哪条依赖或参考由导演按镜头风险决定。

**调度与局部返修**：`render-all` 按全剧拓扑序串行渲染；跨镜头依赖只要求无环，不要求故事时间先后（倒叙的制作依赖合法）。每张静帧有 `render_fingerprint`，覆盖编译后提示词、有序输入及逐张权责、原生帧、运行时替换、上游依赖、引擎实现文件哈希、seed、画幅、候选数与编译器版本；模型权重、ComfyUI 版本和实际输出分辨率无法从仓库文件核实，回执里列为 `implementation.evidence_missing`，不填占位值。

```bash
# 先看计划：逐节点给出 reuse / rerender / reselect / pending 与原因，不生成、不写任何文件
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/render01 render-all --draft PROJECT/previews/storyboard/draft01 --resume --dry-run
# 只重渲变化的节点及真正依赖它的下游
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/render01 render-all --draft PROJECT/previews/storyboard/draft01 --resume
```

| 改动 | 需要重渲的范围 |
|---|---|
| 改某张静帧的提示词 | 这一张，以及输入里用到它的下游 |
| 改选某张候选 | 不重新生成；只重渲实际用到它的下游 |
| 更换永久资产（身份、服装、场景图） | 实际引用它的静帧：先重新 `prepare`（数据包绑定参考哈希），再 `--resume` |
| 改导演计划或状态时间轴 | 先 `h3av build` 与 `prepare`；内容指纹变化的静帧重渲，再按依赖传播 |
| 改引擎实现文件（`gen_image.py`、工作流模板、`ui_to_api.py`、`asset_canvas.py`） | 全部缓存失效 |
| 只改宫格每页张数 | 不生图，`pack --per-page N` 重新拼版 |

`--jobs S01` 只渲染指定 Job；`--invalidate STEM` 强制重渲某张（可重复）；`--jobs` 之外的上游需要重渲时必须显式加 `--include-dependencies`，不会悄悄扩大范围。每次真实运行写 `render-report.json`（逐节点决定与原因、被剔除的维度、未解析状态的静帧、未绑定的状态资产、需要复审的静帧）。渲染先在 `.staging/` 内完成并写出回执，再原子换入目标目录：失败或中断时旧版本、选图回执与批准原样保留，下游不会读到半成品，而 `pack` / `validate_manifest` 会报出旧版本已与上游不符（`E_VISUAL_RENDER_STALE` / `E_VISUAL_DEPENDENCY_STALE`），不会让过期的依赖关系悄悄通过。

**事件驱动的锚点重校准**：长剧情不靠"每镜都继承上一镜"。只在导演判断画面连续性确有风险时声明依赖（受伤、换装、换武器之后的第一镜，同一动作跨镜延续，回到此前的场景）；发生换装、受伤、换场景、时间跳跃等事件后，旧静帧不再是锚点——由状态时间轴与状态资产接管，必要时为事件之后的状态准备正式状态图（见 `core/quality/reference-authority.md`）。判断表见 `skills/drama-director/SKILL.md`。

**审核辅助**：`pack --continuity-board` 为每条跨镜头依赖输出一张"上游｜本镜"对照图（`continuity-<stem>.png`，记入 `pack.json` 的 `continuity_boards`），仅供用户看图核对连续性，不算宫格页，不进任何模型输入。声明了跨镜头依赖的静帧在 draft 目录另有一个 `<stem>.context.json`，写明该静帧时刻的世界状态与每条依赖的实际继承与剔除情况，供撰写提示词的人阅读；它不是数据包。

**验证范围（如实说明）**：以上行为由 CPU 测试用模拟后端覆盖（`tests/test_storyboard_continuity.py`，含三场景 27 张静帧的端到端回归）。**未经真机验证**的是画面效果：授权块对出图质量的影响、模型是否真的遵循跨镜头的有限继承，只能由用户看图确认；在代表性段落做过"授权块开 / 关"的同 seed 对照并记录结论之前，不提升能力证据等级。内容指纹仍是 `storyboard-content/v4`（整个 Scene 子树入指纹）：本次交付的是**依赖级**的局部返修（改一张只重渲相关节点），不是任意计划修改的单镜失效——Scene 级修改仍会让该 Scene 的静帧内容过期，指纹细化留作后续。

### 第二步：合成纯图片宫格并逐镜检查

全部镜头渲染完成后，离线合成纯图片宫格分镜板与绑定清单（3 列 × 3 行，每页默认最多 9 镜，`--per-page N`（1–9）可改每页张数——只重新拼版，不生图，也不影响任何依赖；只贴真实生成图，不叠文字卡、示意卡或参数标注）：

```bash
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/pack01 pack --draft PROJECT/previews/storyboard/draft01 --renders PROJECT/previews/storyboard/render01
```

产物为 `previews/storyboard/pack01/storyboard-01.png`、`storyboard-02.png`……以及 `pack.json`（`storyboard-preview/v2`）。`pack` 分两阶段：先给全部静帧建索引（所选图、哈希、回执），再核对依赖，所以上游静帧可以落在任何 Job / Shot，生成顺序不必等于剪辑顺序。它会核对：所有计划镜头与动作时刻覆盖且顺序一致、每个 packet 的导演内容指纹与当前 `project.json` 一致、渲染来源一致、回执记录的实际输入（参考图、承接图、上游静帧）与磁盘文件哈希仍一致、静帧提示词在渲染之后没有再被改写、图片哈希与最小尺寸有效、运行时预演承接已记录、同 Shot 动作依赖与跨镜头依赖都与当前计划及已打包的上游一致（`E_VISUAL_DEPENDENCY_STALE`）、没有用 `--experimental-plain-prompt` 渲染的静帧、宫格页覆盖全部镜头。`--continuity-board` 另出跨镜头对照图（见「长剧情的跨镜头连续性」）。对声明了动作时刻的 Shot，`pack` 还会按 Scene 时钟顺序把该 Shot 的动作静帧合成 Job 专用**动作宫格**（纯图、无文字、无边框、无编号，每张最多九格；单张时命名 `action-<job>-shotNN.png`，超过九格时按同一顺序拆成 `action-<job>-shotNN-01.png`、`-02.png`…），并把文件、哈希、`part`/`parts`、面板数、control 与逐格 `image_sha256` 写入 `pack.json` 的 `action_montages[]`（校验时合并同一 Shot 的各页，逐格核对与当前计划一致）。随后由用户实际查看这些纯图分镜页（或逐张预演图）并用正常导演分镜眼光检查：人物身份与服装、场景与道具、姿态/心理状态与行动逻辑、左右站位与轴线、机位/景别/构图、跨镜连续性，以及画面是否与对应镜头的 H3 提示词和台词意图一致；不得只凭清单存在或测试通过宣布检查完成。发现错位时回到导演计划、H3 正文或 still 转写修正；动作/姿态/状态/场景/机位变化须重新构建、`prepare`、渲染受影响镜头、重新 `pack`，旧回执自动失效。检查确认后签发回执：

```bash
python tools/storyboard_preview.py --project PROJECT approve --pack PROJECT/previews/storyboard/pack01/pack.json --reviewer user --notes "实际检查过的镜号与结论"
```

`approve` 写入 `task/storyboard-preview.json`，绑定当前 `project.json` 执行配置哈希、全部镜头图片与哈希、内容指纹、宫格页哈希、动作宫格 `action_montages` 及审阅人/说明。默认由用户审阅。只在用户明确授权主窗口看图时用 `--reviewer ai --ai-image-authorization "用户原话及授权范围"`，提示词独立审查者不得看图，这只是**预演视觉确认**：不替代 G2/G3 提示词审核，也不因这里写“导演”而放宽 G2/G3 的独立要求。之后按范围跑 `h3av check --stage build` / `h3av run`；任何 `project.json` 变化都会使回执 STALE 并阻断——若只是参考编号/绑定位置变化，重新 `pack`（复用原渲染）并 `approve` 即可；若是导演内容变化，须重渲受影响镜头。此回执只证明真实图片已生成、覆盖完整并经视觉确认，不替代 G1/G2/G3 提示词独立复核；普通预演宫格不会自动升级为视频输入。

### 第三步：复杂动作参考进入 H3 输入（P0-C / P0-D）

动作宫格是**正式动作参考**而不是普通确认板：先 `python tools/asset_manager.py add PROJECT --file previews/storyboard/pack01/action-S01-shot02.png --kind action_storyboard` 登记图片哈希（超过九格拆成多页时逐张登记 `action-S01-shot02-01.png`、`-02.png`…，每张各占一个 `action_storyboard` 参考槽，合起来覆盖全部动作节点），再在 `task/reference-map.json` 的 asset 里声明 `role: action_storyboard`、`keyframe_control: storyboard_panels`（单张关键接触图用 `reference_images`）、限定 `scope`/`effective_scope` 到该 Job（如 `job:S01`，动作参考不默认继承到下一段）、并写清有限权责 `controls` / `preserve` / `forbid`（只提供 body mechanics / combat spacing / weapon trajectories / contact relationships / reaction poses，不覆盖身份、服装、场景权威）。动作参考永远不是 `native_keyframe`/首帧，也不能写 `opening_keyframe`；编译器把它按普通 Picture 槽编号写入 `reference-resolution.json`（`role: action_storyboard`、`picture_label: <Picture N>`、`input_slot`、`file_sha256`）。H3 正文按参考映射实际给出的 `<Picture N>` 写用法（有序动作规划参考、从左到右/从上到下读作同一动作链的连续时刻、重复人物是同一主体不同时刻而非新角色、不复制宫格布局/静态姿势/重复兵器、由正文时间轴决定发生时刻），不写死图号。随后重新 `h3av build` → `storyboard_preview pack`（复用原渲染）→ `approve`。最终 `h3av check --stage build` 与 Runner preflight 的 `action_binding_errors` 只验事实：声明 `required_model_input` 的段必须在 reference-resolution 有 `action_storyboard` 引用、有编译出的 `<Picture N>` 与 `input_slot`、不在 `first_frame`/`last_frame`、在本段 `ref_files`、图片哈希与已批准回执中的动作宫格或动作时刻图一致、不超模板槽位；缺绑定或未审阅图片报 `E_ACTION_REF_MISSING` / `E_ACTION_REF_INPUT` / `E_ACTION_REF_UNVERIFIED`。强制输入动作参考不等于强制模型逐格复现动作，动作宫格不是硬时间控制。普通 `preview_only` 预演始终不写正式资产：正式动作参考在回执批准后由现有 `asset_manager.py` + `reference-map` + `h3av build` 登记并编译进实际槽位；`approve` 只读签发回执，不修改 `project.json`，避免“批准→改工程→再批准”的循环。

### 验证范围

当前已有 CPU 测试覆盖镜头提取、待生成运行时槽标记、真实预演包/pure-image 宫格编排、哈希与项目指纹绑定、占位图与缺镜拒绝、未确认/过期回执阻断、图片能力适配解析（Qwen 注册, 未注册引擎报错，不静默回落）、按用途默认尺寸（场景/背景/CG/设定板 2560×1440，人物/道具 1440×1440）、动作宫格九格分页（part/parts）与批量候选透传（`--count`/`--select`），以及跨镜头连续性的全部可判定行为（声明编译与全图校验、依赖解析与拓扑调度、继承收窄、授权块内容、输入容量预检、逐节点失效与局部重渲、原子发布与中断恢复、依赖对账、实验提示词拒绝批准——均用模拟后端，`tests/test_storyboard_continuity.py`）；尚无本配方真机样片级 A/B 对照，不保证模型遵循画幅、站位、镜头或跨镜头继承。实际验证以代表性段落做原文 A / 静态转写 B 的同 seed 对照，固定参考图、模型、画幅和 Sigma；独立评审判读身份、服装、场景、姿态站位、机位，记录失败与复现条件，禁止脚本按审美关键词评分。A/B 为独立实验，不把未转换的 A 原文送进正式预览转换入口。仅凭一次样图不得提升能力证据等级。

参考：[Qwen-Image-2.1 官方仓库](https://github.com/QwenLM/Qwen-Image)、[ComfyUI 图像节点](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_qwen.py)、[画幅节点源码](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_resolution.py)。官方多参考写法不等于本地 Turbo 画质验证。

## 多格分镜预演（手工离线拼版）

标准的全部镜头分镜请用上面的 `pack` 自动分页生成；以下 `grid` 仅用于临时手工对照。先按镜头顺序列出每格动作落点、景别、视线、光线、承接和变化，保持同一身份与空间轴线。用 Pillow 离线合成，传真实图片路径，不叠文字。

`python tools/storyboard_preview.py --project P --out-dir P/previews/storyboard/board01 grid --columns 3 --frames A.png B.png C.png`

交付 `storyboard.png`。此图只用于比较镜头，不自动写入视频参考、首帧或 timeline_grid。
