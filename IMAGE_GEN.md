# IMAGE_GEN —— 资产补图、正式关键帧与可选分镜预演（Qwen2.1 / H3-Image）

**已有图默认继承，不重绘视觉设计。** 仅用户明确要求或已获授权的特殊剧情确需改变外观/世界状态时，才改变指定维度；没有现成合格目标图时，必须先用原始权威图（必要时附当前状态图）走现有图生图框架，生成并登记正式状态参考，再供视频或 Galgame 使用。禁止仅靠视频正文重新设定既有款式、颜色、妆发或持续性伤妆。已有合格目标状态图直接复用；普通姿态、运镜、表情和构图变化不等于外观变化。 详细规则见仓库根 `core/quality/reference-authority.md`。


**有图也可按需派生正式首帧**：dance / drama 的 `derived_keyframe` 允许经授权使用原图进行高级静态图生图，解决原图与目标姿态、摄影距离、机位和空间关系不适配。复用 `gen_image.py --image ... --prompt-file ...`，大幅构图变化可比较 `--canvas-empty`（参考条件不丢失）；不得把预演图默认升级为正式资产。全片第一段常是最值得先构建的开场；后续不要按分段机械派生，先对照上一段结束和本段开始状态。确需派生时按连续性目标构建（匹配动作、换机位的同一世界状态或有意硬切），不是从原图默认姿势重新起势；其 boundary_tradeoff 在导演母稿登记。先生成、登记来源和哈希，再将派生首图与原图分别按开场构图及原始视觉权威绑定到 Ref2VA；原生首帧/多图组合须另行验证。完整合同见 `references/entry-preparation.md`，不越权生成。


> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。


> **阶段门禁四问（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 1. **何时检查**：开写前确认上游设计产物在位 → `python scripts/h3av.py check --project <项目根> --stage design`（缺什么它会点名）；全部提示词写完 → `--stage prompts`。
> 2. **check 什么**：合同层（上游产物存在/数量/schema/引用/新鲜度）+ 格式层（本文件 E_* 编号/时间码/字段族/标签）。
> 3. **失败怎么修**：BLOCKED 按每条 ERROR 的 Path/Reason/Action 修文件，重跑同一命令；`N_*` 是提示不是修复令；`NOT_RUN` 是依赖缺失，不是 PASS。
> 4. **通过后**：PASS 才能宣布提示词阶段完成并交给编译/执行；格式层单独 PASS 不算。
> 触发时机：**舞蹈 / 短剧 / 互动小说** 任一路线的资产阶段，用户需要角色设定图/场景图/参考图
> 但**没有提供图片**时，主动提议用随包 Qwen2.1 工作流补图（先问，用户同意才生成）。
> 底料：`templates/qwen21-image/`（**UI 版唯一权威**，API 按任务用 `ui_to_api`/`gen_image.py` 现场生成，不维护副本），LoRA 只保留一致性无偏移（0.7）。

## 0. 引擎归属（先裁决，再出图）

**图片生成默认走 ComfyUI + Qwen2.1（图 2.1 turbo）。** 只有用户明确要求「图与视频同源」或明确指定 Tela 出图时，才改走 Tela + H3-Image；AI 不为图引擎做自动选择，视频引擎锁在 Tela 也不改变图片的默认路线。这条口径是本文件与全仓图片描述的唯一权威，其它文件只引用不复制。

| 路线 | 状态 | 入口 | 何时采用 |
|---|---|---|---|
| **ComfyUI + Qwen2.1** | **默认**（默认选它） | `templates/qwen21-image/` 底料 + `tools/gen_image.py` | 默认，无需用户指定 |
| Tela + H3-Image | **已接通并真跑过**（`image.t2i` verified；`image.i2i` unverified） | `templates/tela/image/h3-image-t2i.json`、`h3-image-i2i.json`；`templates/build.py:stage_tela_dual_engine()` 按 `image_map` 有无参考槽选模板；`runner/run_all.py --only-assets` 走 `/v1/images/*` 或 `tela render --frames 1` | 仅用户明确要求同源或指定 Tela 时 |

**图片默认分辨率 = 2.0 MP**（2026-12-18 定；为让传入视频的图片物料更清晰，2026-12-18 实跑验证）。这是图片生成的默认值，本文件为唯一权威：Qwen 底料 `templates/qwen21-image/qwen21-图生图-ui.json` 的 ResolutionSelector 写 `megapixels: 2`（`widgets_values` 与 `widgets_values_named` 两处同值），1:1 下经该节点 `multiple=32` 对齐实测输出 **1440×1440**（约 2.07 MP）；Tela 模板 `h3-image-t2i.json` / `h3-image-i2i.json` 写死 `width/height: 1440`（32 的倍数，满足 Tela 对齐，与 Qwen 同尺寸）。分镜预演画幅跟随工程、分辨率仍走 Qwen 底料的 2.0 MP。这套默认值只作用于图片；**视频输出分辨率不受影响**，仍按 `output.aspect_ratio` + `megapixels` 或 `quality_profile` 推导（16 GB 卡上视频建议不超过 1.0 MP）。需要更大或更小的图时按各工具的参数覆盖，不改动默认。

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
python tools/gen_image.py --prompt "保持图1人物特征，生成正面+侧面+背面三视图设定图" \
  --image 角色图.png --out-dir gen_images/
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

## 可选配方：视频分镜预演（Storyboard Previsualization）

适用于 dance / drama 已有导演设计与 H3 提示词、需要在正式视频生成前确认构图的工程。复用现有 IMAGE_GEN 与 P4 确认，不新增导演 Skill、强制门禁或参考权威。用户启用预演才实际生图；纯设计、只要提示词、未部署图引擎均可跳过。图引擎须符合项目已选图像路线；此配方目前仅实现 ComfyUI + Qwen-Image-2.1，不把 Qwen 标签送入 Tela H3-Image，也不切换视频引擎。

### 提取与转换

在当前提示词已通过既有阶段检查、构建得到最新 project.json 后运行。project.json 中的 prompt 是从原始 prompts/*.md 的 H3 BODY 编译出的正文；源文件变更须先重新构建，不手改 project.json。脚本提取 subject_definitions、retention_analysis 和 detailed_description / integrated_multimodal_description 中的真实镜头。summary 和声音字段中引用的 Shot 不算镜头声明。未使用 Shot 分段的正文按单镜头处理。保留原文与参考槽顺序，不猜测角色或帧。

```bash
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/draft01 prepare --job S01 --shot 1 --moment entry
```

可重复 --job；--shot all 提取所有实际镜头；--moment entry / hero / exit 指定选帧意图。默认首个镜头起点。这三个名称仅为内部数据，不是 H3 官方字段，也不是 Qwen 图像提示词语言。HERO/EXIT 需导演选择具体可见时刻，不把整个动作序列压成一张图。已有原生首尾帧的 Job 可提取供检查，当前渲染配方不重新生成此类 Job；待生成运行时参考帧缺失时也不猜图或跳槽。

AI 导演读取 packet JSON、原文 .raw.txt、已有 storyboard/导演计划与 reference-map，将指定瞬间转写成单幅电影分镜的自然语言，保存 UTF-8 的 still.txt。不是复制整段 Shot，也不是按固定关键词生成姿态。写清图片权责、可见角色及服装、姿势与左右站位、表情视线、景别、静态机位高度/方向、背景与构图。不得凭空加焦距、角度数字、灯光、道具或新身份；已有参考图的背景、服装锁定按原权责保持。运动路径转成选定时刻的构图；音频、对白、唱词、时间码、动态过程不送图片模型。H3 <Picture N> 转为 Qwen 原生 <imageN>，<Subject N> 解析为自然语言角色身份，移除 H3 标签和内部字段。脚本只做可判定的标签及槽位检查，不用关键词评分审美或声称自动理解镜头。

示例（仅说明语法；实际图号与姿势取自本 Job）：

> 保持 <image1> 中人物身份、服装和原始场景不变；<image2> 仅用于补充第二位角色身份。两人并肩站立，第一位在画面左侧，第二位在右侧，身体略朝镜头，脸部清晰可辨，双手处于原设计指定的舞姿。近距离中景，摄影机位于两人正前方偏侧、低于眼平线，背景元素和光线保持 <image1> 原样。单幅连续构图，不是拼贴。

### 实际渲染（用户已同意预演、图像路线已确认）

先按本文件既有规则执行 media_env doctor 的图像任务检查，确认目标 CF 实例的模型与节点可用。不要因为视频走 Tela 就擅自启动另一个图像引擎。将导演转写的 still.txt 与 packet 配对：

```bash
python tools/storyboard_preview.py --project PROJECT --out-dir PROJECT/previews/storyboard/render01 render --packet PROJECT/previews/storyboard/draft01/S01-shot01.json --prompt-file still.txt --base http://127.0.0.1:8188 --seed 336
```

默认取项目画幅；缺失时明确指定 --aspect-ratio 9:16 等支持值。采用参考条件 + 空 latent 画布，保持 encoder.vae 与原有图片输入接线；不沿用参考图自身 latent 构图。固定 Sigma 步数从 UI 底稿读取（当前 9 步），不自行改曲线。普通图生图默认仍用 reference latent。每次渲染独立目录，记录源 packet、最终图片提示词、实际提交的 API 图、seed、画幅及输出图片哈希。不会写 reference-map、keyframe-prompts、project.json、first_frame 或 last_frame，不改变授权，不覆盖已存在的预览目录。

预览后在现有 P4 确认中展示实际图片，按人物/服装、场景、姿态站位、摄影机/构图检查。修正回到原导演产物和 H3 正文，重新构建并提取；不直接用草稿图替代视频输入。预览确认不代表用户同意开始视频生成。若要提升为正式开场帧，必须重新走已有 opening_hero_keyframe 资产设计、权责、授权和能力绑定流程。

### 验证范围

当前是可选实验配方，CPU 测试只证明提取、引用绑定、格式转换、调用与隔离行为。尚无本配方真机对照样片，不保证模型遵循画幅、站位或镜头。实际验证以 S20 等代表性段落做原文 A / 静态转写 B 的同 seed 对照，固定参考图、模型、画幅和 Sigma；至少单人 2、双人 2、换装 1。独立评审对身份、服装、场景、姿态站位、机位分别评价，记录失败与复现条件，禁止脚本按审美关键词评分。A/B 为独立实验，不把未转换的 A 原文送进正式预览转换入口。仅凭一次样图不得提升能力证据等级。

参考：[Qwen-Image-2.1 官方仓库](https://github.com/QwenLM/Qwen-Image)、[ComfyUI 图像节点](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_qwen.py)、[画幅节点源码](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_extras/nodes_resolution.py)。官方多参考写法不等于本地 Turbo 画质验证。

## 多格分镜预演

先按镜头顺序列出每格动作落点、景别、视线、光线、承接和变化，保持同一身份与空间轴线。沿用单格预演流程取得图片后，用 Pillow 离线合成。九宫格按顺序传入九个图片路径。示例为一行三格。

`python tools/storyboard_preview.py --project P --out-dir P/previews/storyboard/board01 grid --columns 3 --frames A.png B.png C.png`

交付 storyboard.png。此图只用于比较镜头，不自动写入视频参考、首帧或 timeline_grid。
