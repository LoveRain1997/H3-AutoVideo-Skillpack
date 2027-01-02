# 意图路由 — engine-and-model

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。

## 执行引擎判定（第二步，进入可执行 H3 导演设计之前）

纯故事、人物、世界观、小说或剧本写作不进入本节、不判引擎；一旦用户要把它做成可执行的短剧 / 视频工程，**必须在写导演设计、拆 Shot、排 Job 之前完成引擎确认与能力读取**，不能等设计完、构建时才发现引擎不支持。

意图判定之后、任何素材分析之前，视频任务还要定**由谁执行**。结果写进 `task/build-config.json` 的 `"engine"`（具体引擎，不允许留 `auto`），由构建器透传进 `project.json.engine`。

**先任务能力，后引擎偏好**：从用户话里提取本次必须满足的能力（普通 Ref2VA、源视频动作参考、超过 15 秒真正不中断镜头、跨 Job 音画 latent 延续、多节点后处理等），对照 `compiled-execution-context/v1` 的事实看 Tela / ComfyUI 谁能满足。Tela-first 只是普通生成时的默认偏好，不能覆盖创作需求：单一任务内的 >15 秒不中断长镜头可以由 Tela `windowed_long_video` 或 ComfyUI 同 Job `windowed_long_video`（`MiniMaxH3ContextWindows`，工程上限 600 秒）满足（`window_latent_carry` 限定同一任务内部的窗口携带）；Tela 也可通过 `tela_extend` 做跨 Job 媒体续接，ComfyUI 可通过真实接通的 `addguide_chain` 做视频条件引导。注意两者都不是跨 Job 同步 AV latent 延续——本包明确不做 `native_av_latent_continuation`，不得把 AddGuide/Extend 写成 AV latent 延续。引擎判断属于 AI 的内部调度，不向用户提问“选 ComfyUI 还是 Tela”。

| 用户信号 / 任务能力 | engine | 后续差别 |
|---|---|---|
| 用户明说「用 Tela / tela」，或配置 `engine_policy.preference=tela` | `tela` | 不索取工作流；选包内模板 `templates/tela/`。**build 时仍要过四道门**：能验证且任一门失败就路由失败，不静默改 ComfyUI；`H3AV_DISABLE_TELA_PROBE=1` 时按“无法验证”放行并留 warning |
| 用户明说「用 ComfyUI」，或给了自己的 API 工作流 | `comfyui` | 建项写 `--engine comfyui`；同时给了工作流文件就加 `--workflow <文件>` 直接锁定，走工作流分析与映射 |
| 任务要求单一任务内 >15 秒不中断镜头 | `tela`（普通生成） | 走 `windowed_long_video`，按 `17j+5` 生成段级 window_plan；server 只支持 single_pass，windowed 走 cli |
| 任务要求跨 Job 同步音画 latent 延续 | **停下说明限制** | 本包明确不做 `native_av_latent_continuation`：ComfyUI AddGuide 与 Tela Extend 都是跨 Job 媒体桥接，不能冒充同步 AV latent 延续；可提供同一不中断镜头的 AddGuide/Extend/窗口化替代并说明差异 |
| 任务需要任意多节点后处理 | `comfyui` | 即使 Tela 四门全过也不能选 Tela；走工作流分析与接线验证后再生成 |
| 任务只需要普通 Ref2VA / 源视频动作参考，且四道能力门全过 | `tela` | 告知用户「本机能力满足，按 Tela 建」；权限、权重下载确认门不变 |
| 没说，能力门未过（AMD / 无 CUDA / sm_75/80 / 缺权重 / 缺模板），ComfyUI 可用 | `comfyui` | 告知用户没过的门（例如「AMD 显卡不受 Tela 支持」），按 ComfyUI 走 |
| 没说，两种都不可用 | **停下说明限制** | 用通俗语言说明缺什么、可选替代；只有安装下载或创作结果实质取舍才问用户，不要求用户理解引擎 |

- 任务能力判断只决定“谁更适合本次创作”，不重写 P7/P8 的路由合同。`project create --engine <comfyui|tela>` 把用户指定的引擎直接写成锁定值；用户自带 API 工作流时加 `--workflow <文件>`：工作流原样收为工程 `workflow.api.json`，引擎按 `comfyui` 锁成用户显式锁（与 `--engine tela` 同时给出会建项失败）；随后经 `cf-workflow-analyzer` → `workflow-adapter` 得出 `video_map` 再构建（核对 `VHS_LoadVideo` 等参考视频加载节点未处于 bypass 模式）。`--engine auto` 或缺省只在用户未指定引擎、也未自带工作流时生效：按包默认 `default_engine` 或本机能力路由选（通常 `tela`），落 `PROVISIONAL` 锁，正式生成前用 `project engine confirm` 确认；无人值守且已获授权时可在创建时加 `--accept-route`（与 `--engine auto` 同用）。用户约束通过建项参数落成引擎锁，不依赖事后提醒纠偏；锁定后换引擎只能新建项目。
- 不得为了让 Tela 可用而删掉“同一不中断镜头”等创作要求；无法满足时先评估其他实现，再说明损失。

- 路由只发生在建工程、导演设计之前：`project create` 把结论写死成具体 `engine` + `engine_lock`；`auto` 只作为创建时的路由入口，构建/Runner 不再接受。自动路由留下的 `PROVISIONAL` 由 `project engine confirm` 显式推进到 `CONFIRMED`；`project engine refresh --yes` 在重检能力门后同步重建锁。已有工程没写 `engine` 时构建失败，必须回到确认步骤；要换引擎只能新建项目，`project engine refresh/switch` 对已锁定工程不改 active。
- 权重缺失不允许在生成期静默回退 ComfyUI：路由阶段可以选 ComfyUI，引擎定了之后再缺权重就是硬失败。

- 只要提示词 / 设计 / 反推报告、`image_only`、Galgame 纯文本 → **不判引擎、不探测、不启动任何引擎**。
- `galgame` 永远不需要引擎判定（它不调 Runner）；Galgame 的后台生图与 `tools/gen_image.py` 只走 ComfyUI。
- 引擎没定之前不下载、不安装任何东西；定成 Tela 后确需下载缺失权重时，先确认目标模型与用户下载授权（AI 默认用当前已部署能力，不重复询问已知信息）。
- 两种引擎的模板不能混用：`engine=tela` 的任务里出现 ComfyUI 工作流（或反过来）会被构建与 Runner 直接拒绝。

## 模型路线判定（第三步，导演设计完成后、写 H3 提示词之前）

**Engine Lock ≠ Model Lock。** 锁定 ComfyUI / Tela 只决定执行后端，不决定每段用哪条模型路线。导演设计完成、每段的参考需求明确后，AI 按 `references/model-selection-policy.md` 读取
`references/model-profiles/catalog.json`，为每个 Job 写出 `task/model-plan.json`：

- 需要人物 / 服装 / 场景 / 道具多参考 → `h3-ref2va-int8`（或同族 Ref2VA）；
- 需要严格首帧、尾帧或起止姿态 → `h3-fl2va-int8`；
- 仅限 Tela，参考简单、明确起止、追求高速 → `pih3-1.5-dwd-4step`；Tela 支持即默认可用，按需安装官方 FL2VA 基座与 1.5 Adapter，不需要额外验证开关或跑通记录；
- 只写 `profile_id` + `reason` + 硬需求；脚本负责检查本机权重、Adapter、显存、引擎是否真的能执行。

硬需求（必须多参考、必须首尾帧、必须同一不中断镜头）不能被“更快 / 更省显存”的偏好静默降级；做不到就明确阻断或让用户选。Engine Lock 之后不允许换后端，但允许在已锁后端内按 Job 切换模型、LoRA、Adapter 与采样。

