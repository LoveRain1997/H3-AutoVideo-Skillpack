# Qwen-Image-2.1 原生迁移实施设计（Skillpack / EXE 共用）

> **归档状态：历史设计/规划记录，不参与现行创作或运行时合同；现行权威以根 `SKILL.md` 与 `core/quality/` 等运行文档为准。**

日期：2026-12-19；基线 main d5988ee28bca500927647ac10e0a61e16d5eb3a4。状态：设计，未实施、未实测。本文不改变当前默认引擎或发布合同。

## 1. 目标与边界
同一仓库内建设 engines/image 原生执行模块，标准 Skill 与未来 EXE 共用现有导演、资产、能力解析、审核及项目格式。最终原生路线在未安装 CF、无 CF 服务、无 comfy Python 包、无工作流 JSON、无第三方 CF 节点的环境运行。保留旧 CF 后端供旧工程及显式选择，不自动回退。8GB 指 GPU VRAM；系统 RAM 下限待测。质量、速度不低于同硬件同配置 CF 基线是发布条件，不是现状承诺。第一期只迁移现有 Q2 Turbo，不换模型、不新增通用节点编辑器、不开发桌面 UI。

## 2. 已核对的仓库事实
来源：IMAGE_GEN.md、templates/qwen21-image/qwen21-图生图-ui.json、tools/gen_image.py、templates/qwen21-image/galgame-image-map.json（上述提交）。
|部件|现有值|
|---|---|
|UNET 节点4|qwen_image_2.1_turbo_int8_convrot.safetensors（文档约7.3GB）|
|CLIP 节点2|qwen3vl_8b_int8_convrot.safetensors，qwen_image/default（约9.4GB）|
|VAE 节点7|qwen_image_2.1_vae_bf16.safetensors（约0.7GB）|
|LoRA 节点3|Qwen2.1 一致性无偏移_GH_V1.0.safetensors，model strength 0.7，clip 未接；模板含 Qwen-功能2.1 子目录|
|缓存 节点5|QwenImage21Cache(auto, default)|
|采样 节点23/24/26/29/30|Euler / SamplerCustomAdvanced / CFG=1 / RandomNoise / ManualSigmas|
|sigma|1.0, 0.978453, 0.954180, 0.926626, 0.895080, 0.845148, 0.704534, 0.414568, 0.150000, 0（9步）|
|画布 节点8/11/15|2 MP、multiple=32、1:1 实际1440×1440；空 latent 与参考 latent 切换|
|参考 节点14/6/9|首图 Lanczos 1MP multiple32；后续图原始 LoadImage 直连；1-based 16槽；编码器 VAE link37 必须存在|
|提示词|直接写节点9，中文可用；节点16及 TextGenerate 是辅助链，不应默认加载|
|辅助权重|qwen3.5_9b_qwen_image_2.1_pe_t2i.int8_convrot.safetensors（文档约9GB），独立可选增强链，需查明 UI 可达性与行为后迁移|
|输出|节点17 VAE decode -> 13 SaveImage；实际 CLI 上传、提交、轮询、下载|
注意 Galgame map 声明 megapixels=1，与通用默认2MP不同；必须保留实际调用者覆盖并实测，不统一改成2MP。模板含 rgthree 与 Easy-Use UI 辅助节点；不迁移 UI 装饰，迁移实际生效的 seed、LoRA 与可选增强能力。节点存在不等于执行，P0 要按输出反向可达和 bypass/switch 实际值取证。

## 3. 核心技术路线
优先以现有 CF 上游实现为算法基准，逐模块提取或移植最小计算闭包；比较 Diffusers/其他成熟实现，但只有能读取相同 ConvRot 权重并复现条件、缓存和采样的方案才可入选。禁止简单替换通用 pipeline、将 INT8 静默反量化成常驻 BF16、替换为 INT4 或把整个 CF fork 包进引擎。固定上游 commit、源码路径、许可证及 NOTICE；复用代码须保留许可义务。上游入口参考 https://github.com/Comfy-Org/ComfyUI/tree/master/comfy_extras 和 https://github.com/Comfy-Org/ComfyUI/tree/master/comfy ，实际文件与版本由 P0 定位，不能把 master 当冻结基准。

P0 需从真实运行环境导出 CF 版本、插件版本、Torch/CUDA/驱动、GPU/RAM、启动参数、模型 SHA256、转换后的 API graph、执行节点及实际 dtype/device、量化 kernel 和 cache 命中统计。重点追踪 TextEncodeQwenImage21、QwenImage21Cache、ConvRot loader、model patcher、sampling、VAE；明确每个调用的输入输出、张量形状和依赖。没有本地运行证据不得声称已完成移植。

## 4. 原生计算链（拟定）
1. resolve checkpoint：读取 safetensors header、量化元数据、tensor key/shape/dtype，匹配架构及实际算子；拒绝未知格式，不根据文件名猜测。
2. load LoRA：保持模型侧 patch 顺序、强度、目标层映射、量化权重上的实际合并/运行时计算行为；默认0.7，额外 LoRA 沿用现有授权与元数据规则。
3. preprocess：EXIF、颜色、归一化、首图 Lanczos 1MP/32 对齐、后续原图顺序；编码器内部预处理另按上游源码复现，不额外统一缩图。
4. condition：复现 Qwen3VL tokenizer/chat template、图像 token、位置编码、mask、视觉特征及 VAE reference latent 注入；必须对照真实 positive/negative/latent 输出，避免只保留视觉编码而丢失身份条件。
5. canvas：无图=纯文本+空 latent；有图默认=参考条件+参考 latent；canvas-empty=参考条件+空 latent。空画布尺寸按 ResolutionSelector 原算法；reference latent 模式禁止 aspect override；不把三者映射成一个通用 strength 参数。
6. sample：固定上述 sigma、Euler、CFG1；对照 RandomNoise 的生成设备、dtype、seed 范围、latent scaling、model sampling 转换、每步输入输出；seed=-1 在提交前解析并记录实际值。
7. cache：复现 QwenImage21Cache auto/default 的真实缓存策略与失效规则；不能假定它等于普通 KV cache。测量命中、耗时及图像误差。额外文本/参考缓存必须包含模型版本、LoRA、输入哈希、预处理参数、精度等有效依赖。
8. decode/save：复现 VAE scaling、dtype、颜色和尺寸；PNG 原子落盘、唯一文件名、真实 seed、哈希、来源；失败不留下可被资产登记误认的半成品。

## 5. 8GB 与速度
主模型文件约7.3GB，编码器约9.4GB，8GB 不可能假设全部常驻。先复现 CF 的真实量化 kernel、动态加载、显存预算与 attention backend，再优化；量化 tensor layout、scale、rotation、累加精度和 LoRA 兼容必须逐项验证。禁止把 ConvRot 当普通 INT8。分阶段加载 encoder/DiT/VAE；按实际可用 VRAM 选择层驻留与 block swap，CPU pinned memory、双缓冲异步预取与 CUDA event 同步；先测 PCIe 传输瓶颈再调整。VAE tiling/slicing 仅在等价验证后启用。Windows WDDM 预算、共享显存、RAM 峰值、分页、OOM 均记录。8/12/16/24GB 分档按实际可用资源计算，不硬编码降低质量。若2MP/16图无法完成，报告真实限制，不能宣称完整支持或自动删图/缩图/降精度。系统 RAM 和磁盘需求由实测给出；8GB 系统 RAM 不在当前承诺内。
保持持久 worker，避免每次 CLI 重启重新加载；任务间可保留权重/编码缓存。跨图片/Tela/ACE/TTS 的资源协调复用已有生命周期机制或最小扩展，EXE 与 CLI 共用，不在本轮建立新的通用调度框架。

## 6. 仓库与接口（拟定，非已存在）
engines/image/ 下放 pyproject.toml、runtime/{pipeline,loader,conditioning,sampling,quantization,lora,memory,vae,worker}.py、profiles、benchmarks；仅必要模块，避免过度拆分。模型文件不进 Git，沿用 models/diffusion_models、text_encoders、vae、loras 及用户私有层；同名不同哈希不得误选。独立依赖锁与安装/doctor，Windows RTX 5080 CUDA 兼容实测；不污染平台 Python，不要求安装 CF。标准 Skill 只加载轻量接口，EXE 打包 worker 和依赖，权重外置。
拟定 ImageRequest: project_id, prompt, ordered_refs[{path,sha256,reference_id}], canvas_mode, aspect_ratio, megapixels, seed, steps_assert, loras[{path,sha256,strength}], output_dir, timeout。ImageResult: status, output_path, sha256, resolved_seed, actual_size, engine/version, checkpoint hashes, effective_profile, timings, peak_vram/ram, provenance, error。通过 JSON/CLI 或本地 worker IPC，支持 progress/cancel/unload；原生不接受 CF graph。路径校验、取消清理、唯一 job id、原子结果写入。错误建议区分模型缺失、格式不支持、资源不足、取消、执行失败；映射现有合同三态，不另建审核门。

## 7. 现有入口改造清单
|文件（已核对存在）|改造|
|---|---|
|tools/gen_image.py|保留 prompt/prompt-file/image/seed/canvas-empty/aspect-ratio/steps/timeout/out CLI；按工程引擎派发；原生输出执行记录，CF 专用 export-txt2img/workflow-out 明确仅旧后端，不伪造 graph|
|tools/comfy_image_task.py|现有 ImageTaskClient 与 image_engine_of 只接受 comfyui/tela；扩展原生引擎 ID（拟 qwen21-native），保持旧工程解释；抽取与 CF 无关的任务接口|
|tools/storyboard_preview.py|现有 render 调 gen_image.py；沿用静态 prompt、参考槽、预览不升级正式资产|
|galgame_assets.py / templates/qwen21-image/galgame-image-map.json|原生走锚点/变体任务而非节点 map；保留用户确认、图1母版及实际尺寸覆盖；旧 map 仅 CF|
|runner/run_all.py|核对 only-assets 及资产执行链，原生资产生成不要求 CF client；视频仍可走 Tela/CF|
|tools/media_env.py|当前 image.t2i/i2i 对应 Tela、image.t2i.comfyui 对应 Q2；注册原生探测及实际证据，不能把旧 capability 名称误改含义|
|core/abstraction/capability-catalog.json|沿用现有 provider/registry/resolution，声明真实支持范围，不新增平行注册系统|
|IMAGE_GEN.md|验收后才切默认；更新安装、引擎归属、provenance 与原生用法|
|PACKAGE_MANIFEST.json|按现有发布流程重新生成；开发报告是否进入发布清单遵循现有规则|
P0 继续追踪 templates/build.py、galgame_launcher、setup_comfyui.py、scripts/h3av.py、模型计划及所有 gen_image/图引擎调用者；本表不是完整调用图。保持原有参考权威、project.assets、ref_files/ref_assets、正式首帧及预览分离。新工程原生默认须在验收后启用，已锁工程不得静默切换。

## 8. 验收与证据
先冻结 CF 基线，记录实际 graph、模型/LoRA SHA、输入图、prompt、seed、sigma、尺寸、环境；至少覆盖 t2i、单图编辑、双人多图、16图边界、reference-conditioned-empty、非方形、中文文字、默认与叠加 LoRA、可选增强、连续生成、取消、错误、Galgame 锚点/变体、正式首帧和 storyboard。8/12/16GB 真机，24GB 可扩展；每个硬件与同机 CF 对照，冷启动与热运行分开，预热后至少5次，记录中位数、尾延迟、每阶段耗时、峰值 VRAM/RAM、缓存命中。不能拿 CF HTTP 轮询开销掩盖原生计算退化；同时比较纯推理与端到端。目标中位数 native <= CF；若测量噪声无法判定，增加样本，不自行放宽。尾延迟、OOM、内存泄漏不得退化。质量先对照预处理、token/latent、sigma、首步/中间/末步、解码；固定 seed 多样本盲评身份、服装、背景、编辑强度、指令遵循、文字、多图绑定；数值误差仅诊断，不以 SSIM 替代审美。复用现有独立评审和用户取舍；无真实证据为 NOT_RUN，不标 verified。若 CF 本身在8GB某用例失败，原生仍须独立证明该用例可执行；无同机质量/速度基准时单列不可比较，不能假称等价。发布前在无 CF 的干净 Windows 环境检查依赖闭包、无 CF import/HTTP/graph，完成真实端到端出图。保留旧 CF 回退入口但不自动切换。
证据目录建议 benchmarks/qwen21/<run-id>，保存 environment.json、request.json、baseline/native timings、tensor diagnostics、图片与 review；大文件不进 Git，仅记录哈希和可定位路径。基线与原生分别记录。

## 9. 实施批次与退出条件
- P0 取证：冻结真实 CF/插件版本、模型和可达链，完成 ConvRot/cache 源码与许可调查、调用图。未完成不选最终技术栈。
- P1 基准：生成对照样本和分阶段性能数据；明确8GB硬件与RAM条件。
- P2 等价计算：同权重加载、t2i、Euler/sigma、VAE；逐张量对照。
- P3 完整能力：多图/两类图生图/LoRA/增强/尺寸与缓存；逐项回归。
- P4 低显存：8/12/16GB 分档、异步传输、缓存与稳定性；不得降级。
- P5 接入：上述调用者、安装、doctor、能力证据、资产登记；保持旧工程与标准 Skill。
- P6 发布：干净无CF环境、质量与速度验收全部完成后才切默认；EXE 后续直接复用 worker。
每批独立提交与回滚；未通过不得进入默认发布。当前全部批次未实施；仅仓库静态事实已核对，上游算子、运行数据、实际8GB支持、系统内存下限均待验证。
