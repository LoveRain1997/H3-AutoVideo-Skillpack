# 模型能力的艺术用途与发现边界

本文供导演 AI 通过语义检索发现“某类模型控制手段能解决什么创作问题”，再用 CLI 核实真实接入与运行条件。本文维护艺术用途、机制原理与适用条件；**具体接线进度、可用通道与本机是否可执行属于动态事实，以 `python scripts/h3av.py capability list`（含 `--id` 精确查询）与当前预检返回为准，本文不替代实时查询**。引擎参数以当前 Provider 模板、Schema 与官方规范为准。能力抽象术语见[能力抽象说明](capability-abstraction/README.md)与[导演能力接口](capability-abstraction/director-interface.md)。

## 1. 双层机制：HNSW 发现艺术用途，CLI 核实接入与运行条件

一项能力“听起来适合当前创意”只代表它在知识层面相关，不自动证明当前工程已接入或本机现在可执行。每次因语义召回而考虑某能力时，核实三个事实：

| 核实对象 | 要问清的问题 | 权威核实方式 |
|---|---|---|
| 上游官方支持 | 当前引擎/模型官方是否实现了该机制？ | Provider 版本与官方能力合同（`tools/compat.py`、能力目录 `status`） |
| Skill 是否完整接入 | 本包的参数入口、构建/模板与 Runner/生产链是否真实消费该输入？ | `python scripts/h3av.py capability list --id <能力ID>` 返回的实现、`consumed_by` 或消费者路径；通用目录 ID 与 Provider 能力单元（如 `video.latent_extend`、`video.ref_scoping`、`image.inpaint`）均优先用精确 ID 查询，不能只看 `profiles/` 里有没有槽位或 compat 登记 |
| 当前环境是否可执行 | 当前用户的引擎版本、权重、显存、通道（cli/server）是否满足？ | CLI 运行时判定：`capability list` 返回的环境/实现状态、`render-plan` 与阶段 Preflight；环境不满足由 CLI 如实报原因，不等于官方不支持或拒绝接入 |

真实生成验证属于可选开发测试（L4），用于评估效果风险，不是能力接入或可用性的前置门禁；未做真实生成时如实说明尚未真机验证，但不因此把已完整接入的官方能力标为不支持，也不虚构生成结果。HNSW 只负责帮你发现候选方案与替代方案，不参与上述技术裁决。

## 2. 连续、续接与状态约束：先按作用阶段与创作模式区分

**创作问题**：一个镜头需要连续不断，但导演可能还没想好整段怎么演（想先看前 7 秒实际效果再接着写后 9 秒），也可能已经完整设计好 20 秒一镜到底；还有时只是需要在精确时刻出现指定姿态或构图。

**核心区分**：滑动窗口（同任务内滚动推理）与 Extend/AddGuide（消费已有媒体参与后续任务）不在同一层，也不互相淘汰。按“是否存在真实导演切镜、整段是否已预先设计完、后续是否依赖前次实际出片媒体”三个问题选阶段类别（完整教材、三案例与组合边界见[生成连续性政策](generation-continuity-policy.md) §1）：

| 作用阶段 | 能力 / 精确 ID 或入口 | 什么时候用（典型模式） | 关键边界 |
|---|---|---|---|
| **生成过程中的连续性（Intra-generation Continuity）** | Single Pass（`single_pass`）；Tela Sliding Window（`windowed_long_video` + `window_plan`）；ComfyUI Context Windows（`windowed_long_video`，Runner 注入 `MiniMaxH3ContextWindows`）；统一能力 `video.continuity.long_shot` | **预规划式创作（Plan-first）**：整段 20 秒动作/机位/声音时间轴已设计完，交给单任务内部窗口滚动融合；窗口不是剪辑点 | 不为了规避窗口而人为拆成多 Job 再拼接；Tela 窗口参数走 CLI 通道；整份时间轴由构建编译逐窗局部提示词（CF 为整段一份正文） |
| **已有媒体条件下的后续生成（Media-conditioned Continuation）** | Tela Extend：`extend_from` + `single_pass`（默认媒体尾部桥接）；潜空间直传 **`video.latent_extend`**（`extend_from` + `latent_extend: true`）；ComfyUI AddGuide（`addguide_chain` / `addguide: true`） | **生成反馈式创作（Generate-and-refine）**：已生成一段后要看实际人物动作/构图/表演，再动态设计后续 9 秒，且前后无导演切镜；也用于基于已有素材继续发展、临时追加内容或窗口机制不满足的跨任务延长 | 后段必须真实消费前次媒体/latent（Tela `--extend`、CF `MiniMaxH3AddGuide`），文字“接着演”不算；视频条件引导不等于跨任务同步音视频 AV latent 整体延续（`native_av_latent_continuation` 不支持）；当前 Tela Extend 不与首尾帧/Pins/分窗混用，CF AddGuide 与同 Job 窗口互斥且要求同 `shot_id`（总时长 >15s 旧限制已取消） |
| **镜头状态约束（Keyframe-conditioned Generation）** | 首帧 `video.condition.first_frame` / I2VA `video.h3.i2va`；尾帧 `video.condition.last_frame` / L2VA `video.h3.l2va`；首尾帧 `video.h3.fl2va`；时间码 Pins `video.condition.timed_keyframe` | 精确起止姿态、打斗/舞蹈关键帧编排、构图与空间调度目标、特定时刻画面变化 | 关键帧与长镜头并不天然互斥，能否组合按 Provider 合同与预检判断（Tela 0.6.1 首尾帧可与参考图及不冲突帧号 Pins 组合，但与 Extend 在当前 `extend_plan` 合同互斥）；硬 Pins 要映射到真实输入槽 |
| **独立镜头与影视剪辑（Shot-based & Editing）** | 按真实切点独立生成（各镜头内部可选上述任一阶段能力）+ `h3av edit` / 剪辑 | **标准影视分镜剪辑**：7s 全景完整动作硬切到 9s 侧面近景，或 MV 卡点、正反打、景别跳变 | 存在真实导演切镜时不需 Extend/AddGuide，也不伪造精确姿态继承；靠人物参考一致性、轴线、动作逻辑、声音与剪辑连贯 |

- **Latent Extend 接线与画质价值**：Tela `latent_extend: true`（查询 `capability list --id video.latent_extend`）已完整接入 Tela CLI 生产链：Runner 让源段以 `--decode off` 产出 `.latent.safetensors` 并调 `tela decode` 交付 mp4，续接段 `--extend <latent>:overlap` 直接跳过 VAE encode，适合分阶段连续镜头中在意前段画质损耗的场景。
- **Prefix Noise Augmentation（`prefix_noise_aug`）**：作用于参考前缀或 `--extend` 条件，缓解前缀与新内容的衔接；范围 0..0.5（0 关闭），与 `--dub` / `--canvas` / `--mask` / `--facefix` 互斥。

## 3. 动作起止与中间姿态精确控制（FL2VA、首尾帧与 Pins）

**创作问题**：五秒剑术必须准确完成起手、格挡、刺击、收势，或者动作要从特定姿态开始并收束到另一个指定姿势。

- **首尾帧模式（FL2VA，`video.h3.fl2va`）**：已有明确的起始画面与结束画面，要求模型生成从首到尾的运动过渡时适用，适合精确锁定动作起点与终点、复杂状态变化（如换装、道具交接完成态、变身起止）。首尾两张图必须本身符合动作力线逻辑；中间过程仍需提示词写清动作因果，不能把首尾帧当成自动保证中间动作的魔法。Tela 上官方 FL2VA 配方与参考图、不冲突 Pins 的组合随版本变化，以当前 `capability list --id video.h3.fl2va` 与预检结果为准。
- **单端硬条件（`video.condition.first_frame` / I2VA，`video.condition.last_frame` / L2VA）**：只需锁定开场画面或只需收束到指定落幅、起点自由时，比双端锁定给模型留出更多运动自由度。
- **中间姿态与时刻约束（Pins / 时间码关键帧，`video.condition.timed_keyframe`）**：需要在指定时间点出现关键姿态（剑术第几拍格挡、某拍回头、指定时刻的闪电亮部）而不锁死整段首尾画面时适用。注意区分 Provider 的硬时间槽位与提示词文字时间码：文字时间码是软引导，硬 `pins`/关键帧输入槽才形成时间条件。硬条件帧号与首尾帧（第 0 帧或末帧）碰撞等限制由生产预检检查，碰撞时调整关键帧时刻或减少重复锚点，而不是绕过校验。
- **普通参考与提示词重建（`video.condition.soft_reference`）**：普通机位或常规表演没必要上首尾帧硬条件时，软参考加清楚的动作相位描述往往更自然、更少僵住风险。

## 4. 参考作用域、分阶段参考与素材权责

**创作问题**：前半段保持角色外观，后半段改变环境参考；或参考图只想管脸，不想把它的背景/构图带进新片；或参考某段视频的运镜但不要它的角色服装。

- **参考权责与维度裁权（`reference.authority_mapping`）**：先明确每张参考图管身份、服装、环境、动作、视角还是构图，再把授权维度写进参考映射与提示词。参考作用域（某参考只作用特定时间段/特定维度）是艺术控制诉求，可由多种机制实现：分段生成各自绑定参考后在剪辑处切换（最可控、无跨参考串扰）、Provider 支持的参考修饰/时间范围参数，或分阶段关键帧重建。
- **参考修饰后缀（Tela `ref_modifiers` / `--ref` 修饰）**：Tela 0.6.1 支持在参考路径后附尺寸匹配、覆盖比例、生效窗口范围与纯提示参考等修饰后缀：`w<spec>`（如 `w0` / `w0-2` / `w0,2`）把参考作用限制在指定窗口范围，`prompt`（纯提示参考）只送 Qwen3-VL 而不进 VAE/DiT 行，`match` / `max` / `<WxH>` / `<Xmp>` 控制尺寸/覆盖比例。**Skillpack 接线**：段级 `ref_modifiers` 数组与参考图顺序一一对应，已进入构建 Schema、`project.json` 与 Runner 的 Tela **cli 通道**（拼成 `--ref path:mods`）；server 通道不支持参考修饰后缀，非 Tela 引擎预检拒绝。`:prompt` 与 pins 钉住的参考槽互斥；音频参考不接受 `:w<spec>` / `:prompt` / `:match` / `:max`。采用前先用 `capability list --id video.ref_scoping` 确认接线。

## 5. 局部修复与保画面修改（Inpaint）

**创作问题**：人物和背景都满意，只想修复手中的剑、一处穿帮小道具或一块局部瑕疵，不想整图重绘把满意的部分也改坏。

- **局部遮罩重绘（Inpaint，`image.inpaint`）**：通过遮罩限定重绘区域、保留遮罩外像素（或低去噪强度保留结构）实现局部修改，配套 `mask`（可带反转、扩张、羽化）与 `denoise` 控制重绘幅度。
- **当前接线边界**：上游 Tela 0.6.1 的 `image.inpaint` 已完整接入 Skillpack：资产配置写 `canvas`、`mask`（可带 `:invert` / `:grow=<px>` / `:feather=<px>`）与 `denoise`（0..1），构建期选择 `templates/tela/image/h3-image-inpaint.json`，Runner 的资产生产链把三个字段送入 Tela `--canvas` / `--mask` / `--denoise` 并做文件存在性、范围与依赖校验。mask 按 RGB 亮度读取（0.299R+0.587G+0.114B），忽略 PNG alpha：白=重绘、黑=保留、灰=软混合；`--mask` 与 `--denoise<1` 都要求 `--canvas`。该入口属于 Tela Provider（ComfyUI 走其自身工作流，不冒充等价内置能力）。

## 6. 单镜内的多镜头组织与独立镜头比较（`--shots` 与 Shot 编排）

**创作问题**：一段五到十秒的表演里包含全景、反应特写和突然推近，希望镜头有变化。

- **先比较两种基本路线**：① 单次生成内的镜头变化（在原生提示词里写清视点/景别的转换动机与过渡方式，让 H3 在一次生成内完成推近或视点切换）；② 独立镜头分别生成再剪辑（现有“一镜一 Job + 后期剪辑”主链，画面质量与构图可控性通常更稳，切点精确落在音乐或反应重音上）。多镜头叙事常因独立镜头可控而更清晰，是否采用单请求内多镜取决于模型对镜头内切换的真实遵循能力。
- **Tela `--shots` 批量分镜模式**：上游 `--shots <@storyboard.json>`（根可为 `[...]` 或 `{"shots":[...]}`，单次最多 64 shots，每 shot 必填 `prompt`，可选 `prompt_neg` / `frames` / `seconds` / `seed` / `cfg` / `refmod` / `ref` / `first_frame` / `last_frame` / `chain`）已完整接入：段上设 `render_strategy: "multi_shot"` 并提供 `storyboard`（路径或内联 JSON），构建期保留，Runner 静态校验后以 `tela render --shots @storyboard.json` 执行，各 shot 单独渲染后由 Tela 拼接（音频硬切）。它与“一镜一 Job + 后期精确剪辑”以及 `windowed_long_video` 是并列编排，不并存于同一段；shot 级 `ref` / `refmod` / `first_frame` / `last_frame` 写在 storyboard 内，不依赖顶层视频映射。仅 Tela CLI 通道。

## 7. 采样质量档位与 25-step（重点镜头细节优先）

**创作问题**：重要镜头（英雄特写、复杂材质或精细手部动作）优先保证细节表现，允许增加生成时间；普通过渡镜头则希望快一些。

- **本质**：25-step 不是一项独立的镜头艺术类型，而是 Provider 采样配方与步数档位的选择。多数 H3 视频默认配方使用蒸馏加速 LoRA 配合 6 步或 8 步低步数采样（速度优先）；去除加速 LoRA、改用无蒸馏采样（官方 FL2VA 为 `euler` 25 步、`shift 6/3`、`--lora none`）通常能提升细节与运动平滑度，代价是采样耗时成倍增加。
- **可选 Profile**：模型目录提供 `h3-fl2va-int8`（官方 FL2VA INT8 + LightX2V 8-step）与 `h3-fl2va-int8-25step`（同权重 + 无 LoRA 的 25-step base euler、`shift 6/3`）两个显式可选方案；选择 Profile 后采样参数写入参数账本并覆盖模板，不需要手改模板。能力目录中采样参数属于 Provider 技术配置而非独立能力 ID，用精确配置与 `render-plan` 预检确认合法性。
- **组合约束**：步数、`sampler`、`cfg`、`shift`/时间 knots 与 LoRA 配方是一整套耦合的采样配方，不能只把步数从 8 改成 25 却保留只适配 8 步蒸馏的 LoRA 或 knots；`steps` 与 `knots` 互斥。高价值镜头、复杂手部/材质细节或 8-step 不满意时可显式选择 25-step；普通过渡镜头选 8-step 是合理决策。

## 8. 清晰度提升（Upscale）

**创作问题**：动作和表演已经满意，需要更高的成片分辨率或清晰度。

- **超分能力（`post.upscale`）**：在不动已生成动作与表演内容的前提下做分辨率放大与细节增强，是后处理阶段的独立环节，已作为通用能力在能力目录登记（含对应实现条目）。选用前用 `capability list --id post.upscale` 确认实现与当前环境条件，输出交付前核对实际媒体分辨率与音画同步，不把超分当成修复错误动作的手段（错误动作应回到生成或编辑重做）。

## 9. 开放组合与主动放弃

遇到复杂诉求（例如“动作复杂，同时首尾姿势准确、身份还要稳定”）时，AI 应组合多域检索结果做方案比较：身份稳定优先由角色参考与参考权责承担，首尾姿势由首尾帧或关键帧硬条件承担，复杂中间运动靠动作机制提示词或动作参考承担——三者来源不同，不能指望单个开关包打天下。相反，普通三秒静态镜头或简单摇镜没有复杂状态变化时，主动选择普通参考加常规配方、不调用 FL2VA/Pins/超分等高成本控制，同样是合格的导演决策。是否采用某项能力始终由 AI 权衡艺术收益与生产代价决定，检索命中不构成使用理由。
