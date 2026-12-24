# EXPECTED_OUTPUT —— 强制交付合同（统一包）

> 三条边界（2026-12-11 修订）：脚本不参与创意内容的生成和艺术判断，不在每次写作操作后打断 AI；但每个规定的阶段交付边界（设计 / 提示词 / 编译 / 执行前），必须经统一入口 `python scripts/h3av.py check` 做确定性合同检查——**没有通过，不得宣布阶段完成，也不得进入依赖阶段**。`h3av.py` 是唯一公开入口（inspect / check / build / run），AI 不直接调用 `gate.py`、`final_format.py`、`verify_task_scaffold.py`、`check_deliverables.py` 等内部模块。评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

> AI 负责理解与生成；执行引擎（ComfyUI 或 Tela）负责执行；Runner 负责可靠调用与取回结果。
> 工作流 = API 参数模板；不把工作流分析做成独立执行引擎。本文件是交付合同的唯一来源；目录与命名的唯一权威是 `PROJECT_SCAFFOLD.md`，项目工作区生命周期见 `PROJECT_WORKSPACE.md`。
> **执行引擎二选一**：ComfyUI（用户自带 API 工作流，本文件各节默认指它）或 Tela（`project.json.engine: "tela"`，用包内单节点模板，Runner 直连引擎）。Tela 路线下本文的差别集中写在「Tela 引擎的交付差异」一节，规则全文见 `skills/python-script-generator/references/tela-engine.md`。

## 职责边界：脚本是 AI 生成的产物模板（强制，2026-12-02 实战定案）

用户把**素材和工作流都发给 AI**（对话里），由 AI 分析后生成**针对本任务的构建配置**（`task/build-config.json`）。配置才是一次性产物；脚本是从模板原样复制的，不是通用工具，也不由 AI 现写。**严禁让脚本承担本该 AI 在生成时做掉的事**——这就是「不要妄想用脚本搞定一切」。

| 该谁做 | 正确做法 | 反模式（本次踩过，禁止） |
|---|---|---|
| AI 读用户发来的工作流（可为 UI 格式） | AI 用 `tools/workflow-tools/ui_to_api.py` 转换，**再做两道校验**：① `/object_info` 校验所有 COMBO 值合法（widget 顺序错位实测把 `tiny_vae` 取成 `8`、`ref_image_size` 取成空串 → HTTP 400 `value_not_in_list`）；② 检查产物里是否存在指向**已被省略节点**的引用（典型：`GetNode`/`SetNode` 全局虚拟节点——某些网络下载的 UI 工作流里 `ref_videos.ref_video_0` 指向虚拟节点、转换后该节点消失导致视频参考断链）。任一不通过就阻断并让用户换干净导出，禁止静默交付；通过后把 API 图作为**产物**存进任务目录（如 `workflow.api.json`），脚本顶部常量引用它 | 脚本运行时列目录让用户选工作流、加 `--workflow` 参数、弹「请先上传工作流 API」提醒、脚本内嵌 UI→API 转换器；转换后不校验就当产物 |
| AI 分析工作流并写映射 | 生成脚本时按 `class_type` 定位节点，写进 `task/build-config.json` 的映射 | 脚本运行时让用户填节点 ID、选比例候选清单当通用选项 |
| AI 写死本次任务的输入 | 提示词 md、参考图、音频切片路径、段数由 AI 写进 `task/build-config.json` | 运行时扫描/猜测素材路径、把一次性参数全都做成命令行通用开关 |
| 提醒用户上传 API | **在 AI 向导层做**（`USER_INPUT_GUIDE.md §0.5`，对话里提醒 Export (API)） | 在脚本启动时打印上传教程——脚本是产物，用户不会再对它「上传」什么 |

**生成脚本的正确形态**：AI 不现写脚本，先写 `task/model-plan.json`（每 Job 的模型路线与理由）、再写 `task/build-config.json`（合同见 `skills/python-script-generator/references/build-config.md`），由模板 `templates/build.py` 落成工程文件并校验；启动用模板 `start_gen.ps1` 与 `一键启动.bat`。执行期真正由用户决定的事都落在**运行层参数**上：跑哪份工程文件（试片变体用 `--config` 指定）、是否静默（`--silent`，仅 agent 代跑），以及段范围 / 段间休息 / 完成后关机 / 画幅 / 清晰度这几个开关（见下「运行层参数」）。Runner **不弹交互询问**这些选项——旧舞蹈包脚本那套「问起始段、问休息、问关机」的交互早就不存在，别等它问；要调就写命令行参数或 `project.json` 的 `runtime` 块。服务发现/断点续跑/清理显存属于 Runner 的可靠调用职责，保留。**全程只保留一次交互提问，在启动器上**：启动时问一次用哪个引擎（`引擎：[1] ComfyUI   [2] Tela`，回车 = 默认 = `project.json` 的 `engine`，没声明就是 ComfyUI），`--silent` 连这一句也不问；Runner 侧仍然一个运行选项都不问。

**生成脚本必须实现的两条工程底线（2026-12-03 实战定案）**：

1. **`--silent` / `--detach` 静默与后台模式**：AI 代跑时用 `--silent`（等价 `--no-interactive`），不询问任何东西，直接失败或按默认值续传，不能卡在 `input()`（AI 侧无 TTY）。统一包 Runner 里唯一的交互是服务发现失败或发现多个服务时询问地址，判据是 `interactive = not (silent or no_interactive) and sys.stdin.isatty()`。启动入口把参数原样透传：bat 用 `%*`，ps1 用 `$args`，所以 `一键启动.bat --silent`、`一键启动.bat --config <工程文件>`、`一键启动.bat --segments S01,S05` 都成立；用户双击不带参数，走交互模式。**跨轮次长任务（ComfyUI/Tela 批量生成、Topaz 放大等）在非交互环境自动后台**：`h3av project run <项目>` / `h3av run --project <项目>` 在非 TTY（agent/管道）默认以系统级独立进程启动（Windows `DETACHED_PROCESS`，POSIX `start_new_session`），输出写任务根 `run.log`、进程号写 `run.pid` 并立即返回；可显式 `--detach` 强制后台、`--wait` 强制前台。`start_gen.ps1 --detach` 作为启动器路径同样支持。轮次结束不会回收；禁止使用工具自带的会话绑定后台任务（`run_in_background`）承载这类长任务。
2. **以产物文件为续传判据**：判断是否跳过某段，看 `segments/<id>.mp4` 是否存在且 >512B（Runner 源码阈值），**不要只看状态文件的 status**——状态文件丢失/损坏时仍要能续传，不重复提交烧显存。**配置指纹变了不再跳过旧视频**：该段按新配置重新生成，旧产物**归档**到它自己那个 Run 的目录（`runs/<引擎>-<配置指纹>/`），既不删除也不覆盖——改了模型 / LoRA / 采样参数不必再手动删旧视频（这是《H3 生成工程系统改造方案》P0-3 的要求）。要无条件重跑用 `--force-rerun` 强制重跑：旧产物自动改名备份再重新提交；只跑某几段用 `--segments S01,S05` / `--from-seg`+`--to-seg`，也可以用 `--config` 指定一份只含这些段的工程文件。**例外是画幅 / 清晰度 / FPS**：这三项变了的那一段会自动重跑（旧产物的分辨率与当前配置不一致，混着合成会得到不统一的片），旧产物先改名备份成 `<段名>.prev<后缀>`。合成前还会核对各段分辨率，不一致直接报错并列出对不上的段，不替用户缩放。合成前确保 `output/` 目录存在，ffmpeg 报错用 `(r.stderr or '')` 容错。

> 判断准则：一件事若只取决于**这次的素材/工作流**（路径、映射、段数、提示词）→ AI 生成时定；若取决于**每次执行的环境/策略**（CF 地址、从哪段续、是否关机、散热间隔）→ 运行时定。

## 意图路由产物

AI 先判意图（dance / drama / **motion_transfer** / **galgame**）。视频意图写进 `project.json.mode`；混合需求用 `features.music_sync` / `dance_choreography` / `dialogue_lipsync` 表达，**hybrid 不是第三种 mode**。drama 路径产角色/场景/道具、剧情节段与**文字版导演镜头设计**（`task/drama/drama-plan.json`：导演命题 / 故事与观众模型 / Scene 权威七轨时间轴（含声音事件），Job 可承载一镜或多镜；不出图像分镜）；dance 路径产音乐分析/动作链/运镜/段计划/逐段 H3 提示词；**motion_transfer 路径先反推视频（五通道取证）再写每段定制 H3，动作/时间/不对称结尾全部忠于源片，按已锁定引擎上限分段；只有存在会实质改变迁移结果的歧义时才请用户确认**。显式 mode 不被素材中的音乐覆盖。

**Galgame 意图是独立产物链**：不写 `project.json`、不调 `run_all.py`、不出视频分段。产物为 `galgame.json`（故事节点/分支/flags/资产）+ `galgame_launcher.py`（零依赖本地服务）+ 可选 `workflows/image_map.json`。默认最小体验：下一步、分支、route flags、3 存档槽、自动存档；图片走 ComfyUI 后台按进度预生成，缺图占位不阻塞阅读。**UI 测试用 `--mock-images`**：标准库手写占位 PNG，无需 ComfyUI 即可显示背景/立绘并跑通全流程，菜单标注模拟模式，占位图不是交付美术。详情见 `GALGAME_MODE.md`。

生成任何配置前先过 `USER_INPUT_GUIDE.md`：素材/工作流能自动读取的不问用户；需要用户决定的字段必须有通俗选项、推荐、默认与后果；用户可答「按推荐」。

## 阶段与产物

| 阶段 | 产物 |
|---|---|
| 用户输入预检 | 确认摘要（画档/清晰度/FPS/时长/参考图角色/声音策略/执行引擎）；`project.json.user_options`（含来源与确认状态） |
| 意图判断 + 工作流检查（Tela：模板选择 + `tools/tela_env.py check`） | `project.json.mode`、`features`、`capabilities`、`workflow-capability.md`（输出不可用即停） |
| 素材分析（图/音乐/可选歌词） | 素材分析记录（留在会话工作区/任务侧报告，仓库不固化文件名）；ASR 草稿标「未校对」 |
| 工作流接口分析（Tela：不做分析，照 `tela-engine.md` 的表写映射） | `project.json` 的 `image_map` / `video_map`（沿连线验证；不确定的留空让脚本报错） |
| 设计与分段 | dance：`task/segment-plan.json`（带 beats/字位）；motion_transfer：`master/transfer-plan.json`（模式与分段，含源时间范围 + 每段开场/结尾状态）；drama 另有 `task/drama/drama-plan.json`（导演命题/故事模型/Scene 权威七轨时间轴，Job 可承载一镜或多镜；写完跑 `python scripts/h3av.py check --stage design` 过合同与格式门禁，独立评审只给建议） |
| 反推取证（motion_transfer） | `reverse-engineering/<source_id>.json` 每来源一份结构化证据（source-evidence/v1：ffprobe 档案、证据帧、因果事件链、机位、剪辑特效、事实三态、缺口、推测标注；不写 Markdown 报告）、`task/reference-map.json`、歧义确认记录（仅存在实质歧义时需要）；无歧义可直接编译提示词 |
| 提示词与执行 | 提示词文件名以 `task/build-config.json` 的 `scenes.prompt_file` 为准：dance / motion_transfer 用 `prompts/segNN.md`，drama 用 `prompts/jobNN.md`（同内容写入 `project.json.scenes[].prompt`）、唯一 `run_all.py`；drama 的每个 Job 可承载一镜或多镜，正文按真实切点写 `[Shot n]`，不得伪造 `[Shot 2+]` |
| 环境准备 + 服务发现 + 执行验收 | `segments/Sxx.mp4`、`.run_state.json`、可选 `output/merged.mp4` |

## 输出分级

- **成功**：`/history` completed + 有视频产物 + 本地文件真实落盘（三者缺一不可）。Tela 引擎：任务 `completed` 且 `/v1/videos/{id}/content` 下载成功、媒体校验通过后才落为 `segments/Sxx.mp4`（落盘即完成判据）。
- **诚实失败**：输出不可用阶段 1 停；`node_errors` 原样；完成但 outputs 空明确报；缺 prompt/参考图运行前指名段号；下载失败保留可恢复状态。
- **降级**：无音乐→纯文本节奏（不编造 BPM/歌词）；无歌词→只按已有音乐；ASR 未校对→标草稿不正式切割；无 FFmpeg→分段照常、跳过合并。

## 路线终点告知义务（任何路线交付完都要写）

任何一条路线交付完（提示词、编舞设计、反推报告、分析报告），交付文本末尾必须有一节**「进入下一阶段还缺什么」**：逐项列出还缺的输入以及它解锁的阶段，并**写成明确的问题**等用户回答；禁止用「校准点」「待确认」之类的清单代替提问。

- 该节属于交付物本身，不是可选项；缺了等于没交付完。
- 每项写清三件事：缺什么 → 解锁哪一步 → 具体问句。
- 执行路线另有 P4 确认门（见 `FIXED_PIPELINE.md`），那里也带一节「还缺什么」；两处口径一致，不要一边问一边不问。

教训：三集提示词交付后只列了「待确认」，没说还缺工作流、参考图路径与 project.json，用户只能反问「为什么没输出启动脚本」；用户四次说「图1 是女主」，没有一次被问「图1 是哪个文件」。

## 输出配置合同（P0）

- `project.json.output` 统一表达 `profile` / `aspect_ratio` / `megapixels`（或固定 `width`/`height`）/ `fps` / `align` / 来源；比例与 MP 为一组，推导并对齐后得到最终宽×高，禁止「9:16 比例 + 固定 832×480」冲突。
- 只有工作流 `capabilities` 确认可变的字段才允许映射注入；固定或不支持的显示在 `workflow-capability.md`，不得列为可选或静默替换。
- `render()` 的 defaults 含 aspect_ratio/megapixels/width/height/fps，映射支持 `aspect_mp_to_width` / `aspect_mp_to_height` 转换；比例/MP/FPS 变化会改变任务指纹并触发重跑。
- 声明了画幅 / 清晰度就必须接到工作流的分辨率节点：`output.aspect_ratio` / `output.megapixels` 只有被 `video_map` 里的 `aspect_ratio` / `megapixels` / `width` / `height` 映射带进去才生效；工作流里存在可设分辨率的节点却没接，构建期即报错（改了配置也没效果，不静默忽略）。工作流分辨率固定时不算错，那时的取值只作为能力清单里的说明。
- `output.quality_profile` 是清晰度档（`preview` / `standard` / `high` / `custom`）：模板在构建期把档位解析成 MP（`preview` 0.3 / `standard` 0.8 / `high` 1.2；`custom` 必须显式给 `megapixels` 或 `width`+`height`），并过 `capabilities.megapixels` 门控；档位与显式 `megapixels` 不一致即报错。
- `fps` 当前固定 24（帧数公式、H3 时长、输出校验共同支持前不开放其他值）。

### 运行层参数（段范围 / 休息 / 关机 / 画幅 / 清晰度）

统一放两处：**启动参数**与 `project.json` 的 `runtime` 块。优先级固定为 **启动参数 > 工程配置 > 包默认值**，生效值与来源都写进 `run.log` 的「运行层参数」一行。

| 参数 | 启动参数 | `runtime` 块 | 包默认 | 说明 |
|---|---|---|---|---|
| 段范围 | `--segments S01,S05` / `--from-seg S01 --to-seg S05` | `segments.from` / `segments.to` / `segments.only` | 全部段 | 只决定本次提交哪几段，不改段上的提示词 / 参考图 / 音频 / 时长；已完成段照旧按产物跳过 |
| 强制重跑 | `--force-rerun` | — | 关 | 已有产物先改名备份再重新提交 |
| 段间休息 | `--rest-every N` / `--rest-minutes M` / `--no-rest` | `rest.every` / `rest.minutes` | 关闭（`every=0`，`minutes=10` 待启用后生效） | 缺省不休息。显式 `--rest-every 3`（或 `runtime.rest.every=3`）时，第 1 次休息在 S03 完成后暂停提交，释放显存并等待 10 分钟；`--no-rest` 本次运行强制跳过全部休息（优先级最高，覆盖工程配置）。**只有本次真正提交并等待的段才推进休息计数**：跳过已完成段不计数，重启续跑不会因跳过后立刻休息。休息只落在段与段之间，ComfyUI 走 `POST /free`，不支持该端点的引擎退化为纯等待 |
| 完成后关机 | `--shutdown` / `--no-shutdown` / `--shutdown-delay S` | `shutdown.enabled` / `shutdown.delay_s` | 关 | 只在全部目标段成功 + 合并产物就绪后触发；`--silent` 下不因缺省而触发 |
| 画幅 / 清晰度 | `--aspect-ratio` / `--megapixels` | `output.aspect_ratio` / `output.megapixels` | 工作流默认 | 参与段指纹；改了会**自动重跑**对应段（旧产物备份为 `.prev`），合成前核对各段分辨率 |

运行层参数**不参与段指纹**：收窄段范围不会让没跑的段重跑；反过来，画幅 / 清晰度 / FPS 参与指纹，改了会触发对应段重跑。
段范围与 `variants` 叠加时以变体为准：变体工程只含它那几段，构建时会把运行层的段范围一起收窄，不会拿主工程的段 id 去变体里找。

## 幂等与状态（工程诚实）

指纹 = 工作流哈希 + 提示词/seed + 实际引用资产 SHA + 音频 SHA + 分辨率配置（比例/MP/宽高/对齐/FPS）+ 段级参数账本。状态：`completed` 跳过 / `submitted` 查 `/history` 续等 / `intent`（提交意图已落盘但未拿到 prompt_id）→ 无 prompt_id 的遗留 intent 自动重试；unknown 状态 fail-closed 禁止盲目重投 / `failed` 保留错误（传输类断连自动重投；其余确定性失败在交互运行下自动重试——用户亲自启动就是重跑意图，`--silent`/`--no-interactive` 代跑需显式 `--retry-failed`）/ `not_submitted` 可提交。本地状态文件不承诺绝对「只执行一次」——不确定窗口如实暴露。
**Run（历史不覆盖）**：Run 标识 = `引擎-配置指纹`（`project.json` 全量 + 参数账本快照），同一份配置重复跑是同一个 Run（可续跑），改任何一处参数就是新 Run。本次产物同时挂在 `runs/<run_id>/`（同盘硬链接，不占第二份空间），被新配置取代的旧产物归档进**它自己那个 Run** 的目录，不删除、不覆盖。CF 与 Tela 的 Run 标识带引擎前缀，两边产物各归各的目录。运行层参数（段范围 / 休息 / 关机）不参与配置指纹。
**连续性与参数的事实来源**：`project.json` 的 `continuity_capabilities`（五个能力标识逐条的可用性 / 是否允许 / 证据）与 `parameter_snapshot`（本次实际生效参数的值与来源层）由构建期算出；完整快照在 `parameter-snapshot.json`。能力与账本的合同见 `references/engine-capability-contract.md`。
**参数描述与模型清单**：构建期还会写 `parameter-catalog.json`（这个引擎真实存在的每个参数：类型、显示名、当前值与来源、取值选项、引擎映射、可改层级、要不要重建 / 重载 / 重出片、兼容性与验证状态）与 `model-catalog.json`（本机装了什么、登记了什么、LoRA 要哪种模式）。两者的来源只有真实模板槽位、真实工作流节点与本机模型目录；拿不到证据的取值域不猜。构建期用目录反查账本：参数不在目录里 → 警告；值不在已装清单 / 枚举之外 → 构建失败。清单与命令行用法见 `references/parameter-catalog.md`。
Tela 引擎沿用同一套状态与指纹，另加三条如实的语义：服务端已没有该任务（`tela serve` 重启过或被清理，产物从未落盘）→ 自动重新提交；等待超时的段在下次启动时先查服务端，任务还在就续等取回、不重新提交；渲染失败与 ComfyUI 一样是确定性问题——交互运行重跑即自动重试，agent 代跑需 `--retry-failed`。

## Tela 引擎的交付差异（`engine: "tela"`）

与本文其余各节相比，只有下面几处不同；没提到的（素材预检、意图判断、设计分段、提示词、目录树、构建配置、启动入口、合成）完全一致。

| 环节 | ComfyUI | Tela |
|---|---|---|
| 用户要提供什么 | 素材 + 工作流 API | 只要素材；不索取任何工作流 |
| AI 的映射工作 | 分析用户工作流，沿连线验证后写映射 | 选包内模板（`templates/tela/`），参数差异用 `set_inputs`，映射照固定表写；不产出 `task/api-analysis.md` |
| 产物 | `workflow*.api.json`（单节点 Tela 模板副本）、`project.json`（含 `engine`）、`execution-policy.json`（含 `tela_*` 键）、其余同左 | |
| 环境探针 | `tools/setup_comfyui.py plan` | `tools/tela_env.py check`（只读；缺失清单经用户确认后才下载，不自动安装） |
| 任务目录 | 需要 `extra_model_paths.yaml` + 任务内 `tools/validate_extra_model_paths.py`（启动前硬门禁，见 `PROJECT_SCAFFOLD.md §4`） | 不需要；多 `.tela-work/`（缓存）与 `tela-server.log` |
| 停止 | `/interrupt` + 清空队列 | 停 Runner、删除排队任务（进行中的删不掉）、关启动窗口 |
| 生图 | 资产生图、Qwen2.1 均可 | 仅 H3 静态图模板；资产生图与 Galgame 生图仍走 ComfyUI |

## 环境自举与服务发现（Runner 强制能力）

优先级：`--base-url` > `COMFYUI_BASE_URL` > `project.json.server` > `execution-policy.json` > 本机 8188 探测（+配置候选/本机进程端口）> 交互输入；只查本机与明确配置，不扫局域网；选定后写回策略文件，重跑仍重新验证。
Tela 引擎：通道由 `execution-policy.json.tela_transport` 决定；地址 `--base-url` > `TELA_BASE_URL` > `project.tela_server` > `execution-policy.json.tela_base_url` > `127.0.0.1:8791`（ComfyUI 的 `base_url` / `server` 只在原生旧 Tela 工程里作迁移 fallback）；可执行文件 `tela_bin` > `TELA_BIN` > `PATH`；不做探测、不做交互询问，连不上直接报错。启动时先解析 checkpoint + quant（工程记录 > `tools/tela_env.py resolve-ref2va` > 停止，禁止落发行包 preset），再跑 `tela_env.py check` 与端口预检；缺了先列 `setup_tela.py plan` 清单，交互模式询问 y/N，确认后才 `apply --confirmed`，静默模式不下载；不静默换模型。
正式生成在合同通过后由 `tools/runtime_paths.py` 统一准备项目 `.venv`；按真实依赖检查 `requirements-gate.txt`、`requirements-runner.txt` 与按需 ASR，缺失才安装，复核实际解释器，失败保留 pip 日志。显式 `H3AV_PYTHON` 只检查不自动安装；只读预检不创建环境、不安装；Runner 不自行安装。FFmpeg 用 `shutil.which` 检查，缺失只跳过合并（Tela 的 `runtime_refs` 显式截帧也要 ffmpeg，缺了该段报错）。

## 最终目录

唯一权威是 `PROJECT_SCAFFOLD.md` §2 的固定目录树；本节不再另立样板（2026-12-06 冲突矩阵 C-4 消除）。
视频工程出片形态要点：`project.json`（build.py 产物，单份 build-config 驱动）+ `run_all.py` +
`execution-policy.json` + `workflow-capability.md` + `prompts/` + `task/`（build.py、build-config.json、
director_plan 等）+ `segments/` + `output/merged.mp4` + `.venv/` + `.run_state.json` + `run.log`。
设计阶段（不出片）只建最小骨架，见 `PROJECT_SCAFFOLD.md` §2 双态。

用户操作：提供素材与 build-config 所需的工作流底料 → AI 生成 `task/build-config.json` →
`python task/build.py` → `python run_all.py [--config <变体>]`。

## 命名与产物合同（2026-12-02 审核修订）

- 分段统一 `segments/Sxx.mp4`（segment_id=Sxx），合并固定 `output/merged.mp4`；文档/Runner/manifest/示例一律使用同一规则。
- 视频段产物只接受 videos（工作流用 SaveVideo 输出；绝不回退 images）——下载后过 ffprobe 可解码校验，否则该段不算成功（T11）。Tela 引擎的产物由 Runner 从 `/v1/videos/{id}/content` 下载后走同一套校验。
- 音频注入仅支持本机 CF；`comfy_input_dir` 是**运行实例的属性**，必须等于该实例的真实 input 目录，禁止照抄其他任务的值。**留空 = 用工程目录下的 `input`**（启动器把它作为 `--input-directory` 传给实例，Runner 也往同一目录拷素材，两边天然对齐，素材不落 ComfyUI 安装目录）；显式写了就必须是实例真实读取的目录，Runner 启动前探针校验它存在且可写。Tela 引擎不经 input 目录：音频文件以路径直接交给 Tela（`ref_audio_0` / `--audio`），`comfy_input_dir` 不适用。

## 执行经验（2026-12-04 实战，通用原则）

- **输入目录不要硬编码**：`comfy_input_dir` 必须从运行中的服务或用户/配置确认，不能凭历史习惯写死（缺省是工程目录下的 `input`，不是 ComfyUI 安装目录）。提交前用 `/object_info/<音频加载节点>` 的 options 确认切片已在列表里；该列表可能有缓存，且各环境支持的音频格式不同，切片格式以目标环境实际列出的为准。（Runner 已自动做这一步，判据用 `GET /view?filename=…&type=input`——该端点按实例自己的 input 目录解析路径，找不到就是 404，比 options 可靠；options 只是建 schema 时的快照，有缓存，Runner 只用它做参考提示。实例看不见就直接报错并指出该目录不是实例真实读取的目录。）
- **产物字段不可假设**：提交后在 `/history` 里核对真实输出结构，不要假定视频一定在 `videos`；某些 SaveVideo/SaveImage 实现会放进 `images` 并用 `metadata.kind=video` 标注。Runner 的 `pick_output` 已兼容这种情况，其他工作流仍需按实际 history 核对。
- **通过统一执行入口**：使用 `h3av run`；控制层与生成层解释器由 `runtime_paths.py` 解析，禁止用环境标记跳过依赖或合同复核。
- **lipsync_policy 只用约定值**：`none`/`off`/`false` 才会被判为「不要求口型」；自然语言值会被能力检查误判为要求口型而阻断。
- **帧网格以工作流表达式为准**：若工作流用表达式换算帧数（如 `n % 17 == 5`），分段秒数必须等于 `frames/24`，秒数注入用 `transform: none`，让表达式自己算帧，不要在 Runner 侧重复换算。

