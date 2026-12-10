# H3 AutoVideo Skillpack

> **本文面向人类读者**（项目定位、安装、命令与配置说明）。AI 执行任务时不需要通读本文件：按 `SKILL.md` 的读法索引与 `AGENT_START_HERE.md`，只读当前任务真正需要的文件。

> **面向 MiniMax H3 的多模态创作与自动执行技能包。**  
> AI 负责理解素材、导演设计和提示词；模型执行由 **ComfyUI** 或 **Tela** 引擎完成；Runner 负责提交、监控、续跑与取回产物。

**舞蹈 MV · 短剧视频 · 动作迁移 · Galgame 视觉小说**  
另提供图片分析、音乐分析、参考图权责映射、工作流分析与提示词校验能力。

**仓库**：<https://github.com/LoveRain1997/H3-AutoVideo-Skillpack> ｜ **版本**：见 [VERSION.json](VERSION.json)（`python scripts/h3av.py version`）｜ **升级**：[版本与升级](#版本与升级)

---

## 这个项目是什么

H3 AutoVideo Skillpack 不是一个单独的提示词模板，也不是另一个 ComfyUI 执行引擎。它把创作决策、知识库、H3 提示词、工作流适配和生成执行组织成一条可追溯的生产流程。

```text
用户素材与创作意图
        │
        ▼
AI Skillpack：识别任务 → 分析参考素材 → 制定导演/编舞计划
        │
        ▼
结构化产物：reference-map / music-analysis / choreography
             / director-plan / segment-plan / H3 prompts
        │
        ▼
构建阶段：build-config.json → build.py → project.json
        │
        ▼
Runner：提交到 ComfyUI 或 Tela → 监控任务 → 续跑 → 下载产物
        │
        ▼
分段视频 / 合成视频 / 互动小说项目
```

Galgame 使用独立运行链，不经过视频 Runner：

```text
小说 / 剧本 → Canon 与路线设计 → 角色/场景锚点 → galgame.json
                                                     │
                                                     ▼
                                  galgame_launcher.py → 浏览器本地游玩
```

**核心边界：** 模型推理由 ComfyUI 或 Tela 完成，Skillpack 不实现自己的推理引擎；ComfyUI 路线下不硬编码工作流节点 ID，也不把用户工作流伪装成项目自带的执行引擎。Tela 路线下用的是包内的单节点参数模板（`templates/tela/`）。

## 四种创作模式

| 模式 | 主要输入 | 核心设计过程 | 主要产物 |
|---|---|---|---|
| **Dance MV** | 人物/场景参考图、音乐、可选歌词 | 音乐证据 → 动作链编舞 → 摄影机设计 → 分段与交接 → H3 提示词审核 | 分段 H3 prompts、视频段、合成 MV |
| **Drama** | 小说/剧本、角色/场景/道具参考或资产 | 原文事实账本 → 剧情节拍 → 空间调度 → 文字版导演镜头计划 → 逐 Job 提示词 | 资产图、director_plan、视频段 |
| **Motion Transfer** | 参考视频、目标角色/场景参考图 | 五通道取证 → 动作因果重建 → 用户复述确认 → ≤15 秒分段 → 定制 H3 提示词 | 反推报告、迁移提示词、复刻视频 |
| **Galgame** | 小说/剧本、角色与场景视觉设定 | Canon → 角色/场景 Bible → 路线图 → 节点与分支 → 图片资产锚定 | galgame.json、本地可玩的视觉小说 |

另有 **image_only** 分析路线：只分析图片和参考关系，不自动转成舞蹈或短剧，也不虚构图片中没有的动作。

### Dance MV：让动作和摄影机都可追溯

舞蹈路线不是让模型自由编一串姿势，而是先从随包的 Rev.1.14 动作库检索来源，再按音乐时间轴组合。

- 每条主动作链记录来源编号，并展开入口状态、身体机制、受力来源、动作路径、逐拍阶段、峰值、惯性、回收和出口状态。
- 全片维护已用动作链台账，避免不同段落反复使用同一条主动作链；持续律动层单独管理。
- 编舞包含持续律动层、主动作链层和微表情层；动作数量服从真实时间容量，不按每拍机械堆动作。
- 段与段的边界由 AI 根据歌词、乐句和编舞决定：延续的乐句或用户要求"一镜到底／无缝对接"时启用**引导帧 AddGuide**（默认工作流的多帧续接链，连续最多 3 段）；新乐句、音乐断点或重置点另起独立段，开场换机位完成转场。工作流没有引导帧能力时，所有段独立生成。
- 每段提示词在定稿前通过 [DANCE_PROMPT_COMPLIANCE_AUDIT](DANCE_PROMPT_COMPLIANCE_AUDIT.md)；缺少可检索来源时必须诚实降级，不能伪称引用了动作库。

### 摄影机设计：物理机位 + 虚构机位

摄影机不是舞蹈动作后面附加的一串装饰词，而是与舞者共用时间轴的第二条运动轨迹。设计时遵循 **NO DEGREE LAW**，也不使用具体物理尺寸。

每个镜头交代以下信息：

| 要素 | 要回答的问题 | 描述方式 |
|---|---|---|
| 承载方式 | 摄影机如何固定或移动？ | 三脚架、手持、稳定器、滑轨、移动平台 |
| 相对位置 | 摄影机在人物/场景的哪里？ | 正前方、侧后方、肩后、人物外侧 |
| 离地高度 | 摄影机与地面及人物身体是什么关系？ | 贴地、膝部、腰部、视线高度、正上方 |
| 拍摄距离 | 画面希望呈现什么范围？ | 微距、贴近、近景、中景、全身 |
| 运动路径 | 摄影机实际经过哪里？ | 平行横移、短弧跟随、升降、肩后穿越 |
| 运动触发点 | 什么可见动作让摄影机开始移动？ | 脚掌落地、手臂展开、身体下沉、转身启动 |
| 运动过程 | 如何完成这段运动？ | 缓慢贴近、快速跟随、随身体同步下降 |
| 结束构图 | 运动结束时看见什么？ | 面部近景、双人全身、侧后方构图 |

同时明确镜头的视轴目标、前景关系和最终透视效果。**角度数字、离地厘米数、人物距离米数和移动尺寸一律不写；音乐时间、Segment 时间及 Shot 切点仍使用精确时间码。**

支持两种机位表达，按镜头需要选择或组合：

- **真实摄影机机位法**：描述摄影机/承载设备在真实空间中的起点、路径和终点。
- **虚构机位模拟法**：用想象中的设备位置定义观察视点，例如“模拟手机平放在地面、镜头朝上拍摄”“模拟运动相机贴近舞者脚边”。设备只用于解释视点，**手机、相机、摄影师和承载设备本身不得出现在成片画面中**。

运动必须由人物动作或空间关系变化触发。固定机位也是有效选择；不为了“电影感”堆叠推拉、环绕和随机抖动。低机位、贴地和俯拍仍须保证人物比例自然、面部可辨；正上方俯拍必须是真正位于人物上方的视点，而不是旋转或裁切画面伪造。

详见 [摄影机导演 Skill](skills/h3-camera-director/SKILL.md) 与 [物理摄影机参考](references/physical-camera-and-movement.md)。

### Drama：先做导演规划，再写 H3

短剧路线先从原文建立人物、场景、道具和剧情节段，再制作文字版导演计划。导演计划将 **Scene（戏剧场景）/ Shot（真实镜头）/ Job（一次生成任务）** 分开记录，说明戏剧动机、人物调度、摄影机动机、镜头节奏和时间预算。

- 一个 Job 默认只承载一个真实 Shot；H3 的生成时长上限不是剪辑节奏指标。
- 镜头切换在装配层组织，不把多个镜头随意塞进一个提示词。
- 本项目不生成宫格、关键帧图或视觉分镜；短剧使用的是**文字版导演镜头设计**。

详见 [Drama Director](skills/drama-director/SKILL.md)。

### Motion Transfer：反推不是重新创作

参考视频是动作、时序、互动和摄影机运动的证据来源。流程包含稀疏采样、局部密帧、音频取证、状态变化核对和动作因果链重建。事实区分 observed / uncertain / user_requested；写 H3 前必须先用中文复述重建结果并处理关键歧义。

源片没有的动作、道具、旋转、运镜和结尾，不得为了“丰富”而添加。参考图与源视频的身份、环境和动作权责必须先分清。

详见 [Video Reverse](skills/video-reverse/SKILL.md)。

### H3 多模态提示词：按官方任务类型组织

Skillpack 会按参考素材与生成任务选择 H3 模式，而不是把不同任务的字段混成一份自定义格式：

| 模式 | 输入关系 | 适用情况 |
|---|---|---|
| **Ref2VA** | 多参考输入 | 参考图 / 引导视频 / 预切音频统一走六段字段族，本 Skill 只走这一条路 |
| **Ref2VA** | 多参考与权责关系 | 多张图片、参考视频、人物与音频需要分别定义作用范围 |

Ref2VA 使用固定六段结构，字段名与顺序不可随意改写：

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

多模态引用标签保留大小写与空格，例如 `<Picture 1>`、`<Video 1>`、`<Audio 1>`、`<Subject 1>`。每个参考素材都要定义自己的职责；人物身份编号不随画面左右位置变化。提示词产物采用中文设计说明 + 英文 H3 正文的分隔结构，便于导演审阅与模型执行分开管理。

详见 [H3 Multimodal Prompt Skill](skills/h3-multimodal-prompt/SKILL.md)。

### Galgame：最小可玩的本地视觉小说

Galgame 是独立的轻量视觉小说运行时，不是通用商业游戏引擎。当前核心体验包括：

- 背景、角色立绘与 CG 展示；
- 说话人、文本框与下一步推进；
- 选择分支、route flags 与条件判断；
- 3 个手动存档槽和自动存档；
- 可选 ComfyUI 图片后台预生成；缺图时可继续阅读；
- `--mock-images` 可在不连接 ComfyUI 的情况下测试 UI。

运行界面使用 Python 标准库本地服务与浏览器原生 UI，不依赖 Flask、Node.js、npm、Electron 或第三方前端框架。详见 [GALGAME_MODE.md](GALGAME_MODE.md)。

---

## 安装与快速开始

### 1. 获取仓库

```bash
git clone https://github.com/LoveRain1997/H3-AutoVideo-Skillpack.git
cd H3-AutoVideo-Skillpack
```

### 2. 安装到 DeepSeek Harness（DSH）

Windows 双击：

```text
install_dsh_skill.bat
```

macOS / Linux：

```bash
bash install_dsh_skill.sh
```

安装脚本会自动发现并安装根 Skill、各个 `skills/*/SKILL.md` 子 Skill，以及音频歌词切分 Skill；随后写入 `SKILLPACK_ROOT`，供已安装 Skill 定位仓库内的 references、schemas、tools 和 Runner。安装后重启 DSH。

> **重要：安装脚本只复制 Skill 文档，不复制 Runner、工具、Schema 和知识库。** 请保留当前仓库目录不变；移动或删除仓库后，需要重新安装或更新根路径标记。

其他 Agent 环境可从仓库根目录的 [SKILL.md](SKILL.md) 和 [AGENT_START_HERE.md](AGENT_START_HERE.md) 接入。无论哪种环境，任务开始都必须遵守 Agent 首读入口与意图路由。

### 3. 准备执行引擎（仅实际生成时需要）

视频有两种执行引擎，二选一：

| | ComfyUI | Tela |
|---|---|---|
| 是什么 | 节点式生成平台 | MiniMax-H3 的原生推理引擎，一个可执行文件，不经过 ComfyUI |
| 用户要准备 | 程序 + 插件 + 模型 + 自己的 API 工作流 | `tela` 可执行文件 + 量化权重（50 系 16GB 默认 Tela 原生 `minimax-h3-ref2va-nvfp4`（仅 Ref2VA），其余显卡用 INT8 融合主干 `…_b25-49-int8`，8 GB 显存用 `…_w6a8`；文本编码器默认 `qwen3vl_32b_minimax_h3_ultra_uncensored_heretic_int8_convrot`，必须 `text=int8`）；不需要工作流 |
| 安装引导 | [ComfyUI 新手安装指南](COMFYUI_SETUP_GUIDE.md) | [Tela 安装与权重引导](TELA_SETUP_GUIDE.md) |
| 覆盖 | 视频、资产生图、Qwen2.1 生图 | 仅舞蹈 / 短剧 / 动作迁移三条视频路线 |

用 ComfyUI：第一次使用、缺少插件或模型时，按 [ComfyUI 新手安装指南](COMFYUI_SETUP_GUIDE.md) 操作。指南包含安装、模型、插件和工作流导出步骤。仓库提供舞蹈与短剧默认工作流模板，也提供 Qwen 图像生成工作流；用户也可以使用自己的工作流。实际生成前，Agent 必须分析本次工作流的输入、输出和可调参数，建立真实节点映射，不能照搬示例节点 ID。

用 Tela：Agent 先跑只读探针 `python tools/tela_env.py check`，把缺失的权重清单（体积、官方下载命令）给用户看，**用户明确同意后才下载**；不自动安装。Tela 路线不向用户索取工作流——Agent 选包内模板（`templates/tela/`）并写映射，规则见 [tela-engine.md](skills/python-script-generator/references/tela-engine.md)。

#### 工程级引擎切换（engine-views/v1）

创作源只有一份，ComfyUI 与 Tela 都是它的执行视图。`engine-views.json` 只记录当前引擎、视图路径、创作源指纹和投影指纹，不复制、不重生成剧本 / 分镜 / 提示词：

```bash
python scripts/h3av.py project engine list <工程>
python scripts/h3av.py project engine validate <工程> --engine tela
python scripts/h3av.py project engine derive <工程> --to tela   # 只生成，不切换
python scripts/h3av.py project engine switch <工程> --to tela   # 派生 + 校验 + 切换
```

- 切换只改变 `active_engine`；`project run` 会按当前引擎自动把 `project.tela.json` 或 `project.json` 通过 `--config` 交给 Runner。
- 创作源指纹变了，旧视图变 `stale`，`switch` 拒绝继续用旧节点图；Tela 视图可由 `make_tela_view.py` 重新派生，ComfyUI 视图必须重新构建。
- **不把 Tela 单节点 JSON 机械逆向成 ComfyUI 节点图**。Tela 原生工程没有登记 ComfyUI 工作流模板时，`switch --to comfyui` 直接报缺失。
- 连续性请求与引擎能力不匹配时阻止切换，不静默丢参数；详细口径见 `references/engine-capability-contract.md`。

#### 工程素材库（asset-manifest/v1）

参考图、视频、音频、遮罩和文档统一进工程 `assets/`，不把模型权重复制进工程，也不把本机路径当参数手填：

```bash
python scripts/h3av.py assets add <工程> --file D:/refs/person.png --kind reference_image
python scripts/h3av.py assets add <工程> --url https://example.com/ref.png
python scripts/h3av.py assets list <工程>
python scripts/h3av.py assets remove <工程> --id img_001
```

导入按 SHA256 去重，生成稳定 `asset_id`，来源写入 `assets/manifest.json`。URL 只允许 http/https，拒绝 localhost、私网、链路本地和带账号密码的地址；每一跳重定向重新校验，下载先到 `assets/.incoming/`，校验通过才移入正式目录。`remove` 默认只移除登记，删实体文件要显式 `--delete-file`。

#### 工程备份与还原（h3av-project-backup/v1）

```bash
python scripts/h3av.py project backup <工程>
python scripts/h3av.py project backup <工程> --out D:/backups/demo.h3backup.zip
python scripts/h3av.py project inspect D:/backups/demo.h3backup.zip
python scripts/h3av.py project restore D:/backups/demo.h3backup.zip --to D:/H3Projects/demo-restored
```

备份包含创作源、提示词、素材、配置、引擎视图、参考解析、Run、分段与成片；默认排除虚拟环境、引擎安装目录和模型权重，只在清单记录模型依赖。生成任务未结束时拒绝创建“完整”备份（要记录运行中快照必须显式 `--allow-running`）。还原只写新目录，校验清单、文件大小与 SHA256，并拒绝 ZIP 路径穿越与符号链接；还原后默认重新登记工程。

#### 任务生命周期（task-state/v1）

工程台启动生成时不再直接占住界面进程，而是派生后台 worker；状态只认 `runs/<task_id>/task-state.json`，控制只认同目录 `control.json`：

```bash
python scripts/h3av.py task start <工程>
python scripts/h3av.py task list <工程>
python scripts/h3av.py task status <工程> --id task-20261210-231504-e321
python scripts/h3av.py task logs <工程> --id task-20261210-231504-e321 --lines 40
python scripts/h3av.py task pause <工程> --id task-20261210-231504-e321
python scripts/h3av.py task resume <工程> --id task-20261210-231504-e321
python scripts/h3av.py task stop <工程> --id task-20261210-231504-e321
python scripts/h3av.py task rerun <工程>
python scripts/h3av.py task rerun <工程> --segments 1,5
python scripts/h3av.py task rerun <工程> --from 3 --to 7
```

`pause` / `stop` 不是挂起进程，而是写控制文件，Runner 在**当前段完成后**停在段边界；`stop` 超过宽限期才终止进程树。日志全量落 `runs/<task_id>/task.log`，状态机为 `queued → running → paused → running → completed/failed/cancelled`。同一工程同时只允许一个未结束任务；`task start` 默认给 Runner 加 `--silent`，不弹交互。

`task rerun` 是用户级重跑入口：

- 不带段范围：归档旧产物、`run.log`、`.run_state.json`，然后构建 + 生成全片；
- `--segments 1,5`：只强制重跑第 1、5 段；
- `--from 3 --to 7`：只强制重跑第 3 到第 7 段，其他段保留；
- `--purge`：整片重跑时直接删除旧文件，不归档；
- `--dry-run`：只报告会做什么，不启动任务。

`3` / `S3` / `S03` 都按 `S03` 处理。底层 `task reset` 仍保留给需要单独清跑、暂不启动的用户；默认归档到 `runs/reset-<时间戳>/`。

| 任务 | 是否需要 ComfyUI |
|---|---|
| 图片分析、音乐分析、只设计动作/镜头、只生成 H3 提示词 | 不需要 |
| 参考视频反推与提示词设计阶段 | 不需要 |
| 实际生成图片或视频 | ComfyUI 路线需要对应的生图/视频工作流；Tela 路线的视频不需要 |
| Galgame 纯文字或已有图片游玩 | 不需要 |
| Galgame 后台生成图片 | 需要生图工作流（只走 ComfyUI） |

视频生成需要 Python 3.9+，以及可用的 ComfyUI 服务和对应 API 工作流，或者 Tela（`tela` 可执行文件与量化权重）。FFmpeg 为可选依赖：缺少时仍可交付各段视频，但不会自动合成总片（Tela 的续接段取末帧也需要它）。

### 版本兼容性

先跑一次总检，脚本、探针和 Runner 的口径一致：

```bash
python scripts/h3av.py compat          # 人读
python scripts/h3av.py compat --json   # Agent / CI 读
```

| 组件 | 最低支持 | 本包验证基线 | 更高版本 |
|---|---|---|---|
| Python | 3.9 | 3.13（全量回归） | 3.14+ 未验证，出错先换 3.13 |
| Skillpack 核心 | 1.0.0（`VERSION.json` 的 `min_core_version`） | 1.0.0 | — |
| Tela | 0.4.31 | 0.5.4（abi v4） | 高于 0.5.4 未验证，先跑 `tools/engine_smoke_matrix.py` |
| 桌面 EXE | Python 3.9+ | 本机 3.13 | EXE 只做启动器，执行仍调 Skillpack CLI |

Tela 能力门槛随版本变化：**0.4.36+** 才有单请求多 guide 槽（`guide_mode=slots`）；**0.5.0+** 才有 `serve --api-key` / `TELA_API_KEY` 与文本量化 `text=auto|nvfp4|nvfp4a8`；`/render` 在 0.5.x 已是 deprecated shim，新工程走 `/v1/videos`。低于最低版本会直接阻断生成，高于验证基线只提示、不假装已支持。

`tools/tela_env.py check` 会在探针输出里附一行“兼容性”，工程构建也会把 `tools/compat.py` 一起复制进任务，任务换机器后仍能给出同样的提示。

### 4. 开始一个任务

直接向 Agent 描述目标并提供素材路径。示例：

```text
制作一支双人舞 MV。
图1是两位舞者与完整环境的权威参考图；
音乐是 audio/song.mp3，歌词在 audio/song.srt。
希望保留两个人物身份，舞蹈由你按动作库设计，
摄影机使用近距离电影感运镜。
这轮先完成编舞、运镜和逐段 H3 提示词，不提交生成任务。
```

Agent 会先判断任务类型，再按路线读取必要知识。素材路径、人物出场关系、参考图职责、主观/客观视点和单段时长等结构参数需要在设计前确认；能从素材中可靠读取的信息不要求用户重复填写。

**只做分析或提示词时不会启动 ComfyUI，也不会启动 Tela。** 只有用户明确要求实际生成，并确认生成配置摘要后，才会进入执行阶段。执行摘要会列出执行引擎、工作流（Tela 路线是 Tela 模板与 checkpoint / 量化 / LoRA 文件名）、模型、参考图、音频、段数与提示词产物。

**两条能力边界（写作层约束，不靠脚本拦）：**
- H3 单次生成 **≤15 秒**，这是能力边界，不是可协商的偏好。要 30 秒、3 分钟，就是多个 ≤15 秒的 Job。
- **“一镜到底”靠普通参考图接缝**：裁切点切在 ≤15 秒处，相邻段用上一段前部最多 2 张普通参考图保持空间/光线/走位一致；接缝两侧机位、光向、走位写成同一套。没有“一次生成长镜头”这种东西。

### 5. 模拟对话：几种典型开场

下面都是“用户怎么说、Agent 第一轮怎么接”的真实形态。任何一条的终点都不是直接开跑，而是先给设计、再等确认。

**① 给一段小说，要短剧**

```text
用户：下面这篇小说第三节，改成 3 分钟左右的短剧，先不生成。
（粘贴正文 / 给出文件路径）

Agent：按 drama 路线处理。先做四件事：锁定原文事实（Canon，逐条标 source_fact / inference / proposal）、
抽角色与场景资产、写导演命题与七轨时间轴（含声音事件）、编译 Scene→Shot→Job。
完成给你：改编边界说明 + 每场戏剧任务 + 镜头表 + 逐 Job 时长。
这一轮只出设计，不动镜头以外的原文，也不提交生成。
```

**② 给图片和音乐，要舞蹈 MV**

```text
用户：图1是两位舞者，音乐 audio/song.mp3，歌词 audio/song.srt，做一支双人舞 MV。

Agent：先确认三件事——两位舞者的身份锚点是否都取自图1、
音乐是否要按歌词切段（切分后每段配一个 H3 提示词）、机位走贴近还是全景。
然后按动作库设计编舞，逐段写 Ref2VA 提示词；不提交生成任务。
```

**②b 同样是图 + 音乐，但要的是短剧**

```text
用户：这三张图（林地、棚屋、屋内）加这首 2 分钟的曲子，做个短剧，没有人说话。

Agent：这属于“有叙事诉求但没有剧本”。先定改编边界：三张图各自承担哪一段事实、
哪些情节必须新增（新增部分逐条标 proposal，你确认才算数）。
再把音乐切成与段落对齐的段，编 Scene→Job，逐 Job 写提示词；
无对白时声音只有环境声与画面动作声，曲子只作垫底或不用。
```

**③ 给剧本和人物图，要短剧分镜**

```text
用户：这是剧本第一场，两个人物图在 refs/，出一场 60 秒的分镜和提示词。

Agent：先做 Canon 与角色锚定（谁在画面里、谁不在），再定这一场的戏剧任务；
按实际镜头编译，一个 Job 可承载一个或多个真实镜头；每个 Job 单独给提示词与交接状态。
评审只跑一轮、只给改进建议，改不改由你定。
```

**④ 给一段参考视频，要反推提示词**

```text
用户：照着这个视频的风格，给我能复现的 H3 提示词。
（给出视频）

Agent：先复述视频里的内容与叙事逻辑，与你确认理解一致后，再逐镜反推：
机位、镜头运动、人物动作链、光线与色彩；产出可直接粘贴的提示词，不生成。
```

**⑤ 给原视频和人物图，要换角**

```text
用户：把这个视频里的人换成我给的这张图，动作不变。

Agent：先比对原视频的人物出现时长、遮挡与转身，判断哪些镜头能换、
哪些需要补拍式处理；给出替换方案与风险镜头清单，确认后再做。
```

**⑥ 只想让 AI 评一遍**

```text
用户：这版分镜你评一下，别改。

Agent：跑一轮回测，按“阻断 / 建议”分级列出改进点，不动稿；
你确认后我再按你圈定的条目改。
```

这些开场都不需要预装模型：只有第 ②③ 步走到“确认生成”之后，才会碰 ComfyUI 或 Tela。

---

## 版本与升级

**仓库地址**：<https://github.com/LoveRain1997/H3-AutoVideo-Skillpack>

版本号只有一个权威来源：[VERSION.json](VERSION.json) 的 `package_version`（SemVer，`X.Y.Z`）。`PACKAGE_MANIFEST.json` 的 `version` 由 `h3av.py manifest` 从它同步，不手写；`scripts/h3av.py` 里的 `VERSION` 是**核心运行时版本**，不是包版本。`VERSION.json` 还记录 `release_channel`、`git.source_commit`（发布基线）、`min_core_version`（要求的最低核心版本）和 `notes`（逐版变更史）。

查当前版本与升级路径：

```bash
python scripts/h3av.py version          # 包版本 / 通道 / 核心 / Git 基线 / 仓库地址 / 升级三步
python scripts/h3av.py --version        # 一行版本号
python scripts/h3av.py version --json   # 供脚本读取
```

升级（**两步都要做**：安装脚本只复制 Skill 文档，不复制 Runner、工具和 Schema）：

```bash
git -C <仓库目录> pull --ff-only
# 重跑 install_dsh_skill.bat（Windows）或 bash install_dsh_skill.sh
python scripts/h3av.py doctor           # 应输出 DOCTOR OK: 0 issue(s)
```

只检查有没有新版、不改动任何文件：

```bash
python scripts/h3av.py update --check   # 只读 GitHub，24 小时缓存，离线不阻塞
```

`doctor` 会校验版本一致性：`VERSION.json` 与 `PACKAGE_MANIFEST.json` 版本不一致、`package_version` 不是 `X.Y.Z`、核心版本低于 `min_core_version` 都会报出来（Git 基线与清单指纹不符的文件只警告，更新器不会覆盖它们）。

`status` 报的是**仓库现状**，另有一行「安装记账」是你初始化时的快照：快照过期只会明确标出来（`h3av.py init` 幂等重跑即刷新），它不影响构建——构建、Runner 都直接读仓库文件，不经过这份记账。

包版本语义：`X` 大版本＝工程合同或 Schema 不兼容；`Y` 次版本＝新增能力、向后兼容；`Z` 修订＝修 Bug、补文档。升级后若工程 Schema 不兼容，`doctor --strict` 会直接失败。

---

## 视频生成：构建与执行

Dance、Drama 和 Motion Transfer 共用视频执行底层，但创作路线不同。

### 固定构建关系

```text
prompts/ + task/设计产物 + API 工作流（Tela 路线：包内模板）+ 参考素材
                         │
                         ▼
              task/build-config.json
                         │
                         ▼
       task/build.py（从 templates/build.py 复制）
                         │
                         ├── project.json
                         ├── execution-policy.json
                         ├── workflow*.api.json
                         └── 全部提示词合并.md
                         │
                         ▼
               run_all.py（固定 Runner）
                         │
                         ▼
                  ComfyUI 或 Tela
```

Agent 负责创作、分析工作流（Tela 路线：选模板）并填写构建配置；构建模板负责把已确认配置转成 Runner 工程。**不要手写 project.json、不要手改 task/build.py，也不要自行创建另一套执行脚本。**

### 常用执行命令

以下命令在任务目录中运行；普通用户优先使用任务目录里的 `一键启动.bat`（启动器会问一次用 ComfyUI 还是 Tela，回车取默认；默认取 `project.json` 的 `engine`，没声明就是 ComfyUI）。

预检会顺手在任务目录生成 `workflow-capability.md`：中文能力清单（工程、引擎、段数、参考图槽、动作指导、音频、时长，以及本次实际宽高）。这份就是发给用户看的说明，不需要另外写简介。

```bash
# 构建并校验配置（从 Skillpack 模板复制到任务目录的 task/build.py）
python task/build.py

# 只预检，不提交生成任务
python run_all.py --check

# 执行资产图、视频段与合成
python run_all.py

# 只生成资产图
python run_all.py --only-assets

# 只生成视频段
python run_all.py --only-videos

# 修复后重试失败段
python run_all.py --retry-failed

# 明确指定 ComfyUI 地址
python run_all.py --base-url http://127.0.0.1:8188

# 显式指定引擎（缺省读 project.json 的 engine）
python run_all.py --engine tela

# 只跑指定的几段（或 --from-seg S01 --to-seg S05）
python run_all.py --segments S01,S05

# 强制重跑选中的段（旧产物自动改名备份）
python run_all.py --segments S01,S05 --force-rerun

# 显式启用段间休息：每 3 段释放显存休息 10 分钟（第 1 次在 S03 完成后；缺省不休息）
python run_all.py --rest-every 3 --rest-minutes 10

# 全部目标段完成且合并产物就绪后关机（缺省关）
python run_all.py --shutdown
```

Runner 的常用参数：

| 参数 | 用途 |
|---|---|
| `--check` | 静态预检，不提交生成任务 |
| `--only-assets` | 只生成资产图 |
| `--only-videos` | 只生成视频段；依赖所需资产已存在 |
| `--base-url URL` | 指定引擎服务地址（ComfyUI 或 `tela serve`） |
| `--engine comfyui\|tela` | 指定执行引擎；缺省读 `project.json.engine`，再缺省 `comfyui` |
| `--retry-failed` | 允许重新提交之前失败的任务（交互运行默认允许——用户启动即重跑意图；`--silent`/`--no-interactive` 代跑时必需） |
| `--config FILE` | 指定另一份项目配置 |
| `--no-interactive` / `--silent` | 非交互执行；主要用于自动化代跑 |
| `--segments ID[,ID...]` | 只跑指定的几段；优先于 `--from-seg` / `--to-seg` |
| `--from-seg ID` / `--to-seg ID` | 段范围：起始段 / 结束段 id（含端点） |
| `--force-rerun` | 强制重跑选中的段：已有产物先改名备份，再重新提交 |
| `--rest-every N` / `--rest-minutes M` / `--no-rest` | 段间休息：缺省关闭（`every=0`）；显式 `--rest-every 3 --rest-minutes 10` 时第 1 次休息在 S03 完成后暂停提交、释放显存并等待 10 分钟；`--no-rest` 本次强制跳过全部休息。跳过已完成段不推进休息计数，重启续跑不会立刻休息 |
| `--shutdown` / `--no-shutdown` / `--shutdown-delay S` | 完成后是否关机（缺省关）与关机前延时秒数 |
| `--aspect-ratio RATIO` / `--megapixels MP` | 覆盖画幅 / 清晰度；改动会改变段指纹并触发重跑 |

`--only-assets` 与 `--only-videos` 不能同时使用。普通用户无需自己填写节点 ID；ComfyUI 路线的工作流映射由 Agent 根据当次 API 文件分析生成，Tela 路线按固定映射表填写。

运行层参数（段范围 / 休息 / 关机 / 画幅 / 清晰度）的优先级统一为 **启动参数 > `project.json` 的 `runtime` 块 > 包默认值**，生效值与来源写进 `run.log` 的「运行层参数」一行。段范围 / 休息 / 关机**不参与段指纹**：收窄段范围不会让没跑的段重跑。画幅 / 清晰度参与指纹，且变了会自动重跑对应段（旧产物备份成 `.prev`）——否则合成时会拿到分辨率不统一的片。

### 可靠性与失败处理

Runner 通过引擎的 HTTP API 提交任务并检查真实产物，不只依赖队列显示的完成状态。它支持任务指纹、提交状态记录和断点续跑：

- 已完成且文件有效的任务会跳过；
- 已提交任务会根据 prompt_id 查询历史记录继续等待；
- 提交结果不确定时标记为 unknown，不会盲目重复提交；
- failed 默认不自动重投，修复后由用户明确选择重试；
- ComfyUI 的 node_errors 会如实暴露；outputs 为空、文件无效或无法解码都不算成功。
- Tela 路线另有两条：服务端已经没有该任务（`tela serve` 重启过）时自动重新提交，因为产物从未落盘；等待超时的段在下次启动时先查服务端，任务还在就直接取回而不是重新提交。

服务发现只检查本机和明确配置的服务地址，不扫描局域网。ComfyUI 路线的音频输入需要 ComfyUI 与 Runner 共享可访问的输入目录；远程服务没有共享目录时必须明确处理，不能假装文件已上传。Tela 路线把输入以路径直接交给引擎，不需要共享目录。

---

## Galgame 启动

完成 `galgame.json` 后，将 `galgame_launcher.py` 放在游戏项目目录，使用：

```bash
# 检查剧情数据
python galgame_launcher.py --check --project galgame.json

# 启动本地视觉小说
python galgame_launcher.py --project galgame.json

# 模拟图片模式：不需要 ComfyUI
python galgame_launcher.py --project galgame.json --mock-images

# 只读剧情，不启动图片预生成
python galgame_launcher.py --project galgame.json --no-prefetch
```

启动器默认只监听本机回环地址。存档和游戏数据留在本地项目目录中；图片缺失不会阻塞剧情推进。详细数据结构、视觉资产准备和图片预生成规则见 [GALGAME_MODE.md](GALGAME_MODE.md)。

---

## 桌面工程台（主要桌面入口）

`H3 AutoVideo 工程台` 是这套 Skillpack 的项目管理界面：安装一份、管理多个工程，
工程目录与安装目录分离。它是 Python 标准库 **Tkinter** 窗口，不需要 Vue / Qt / Node，
也不需要单独安装 GUI 框架。

```powershell
python scripts/h3av_ui.py                       # 打开工程台
python scripts/h3av_ui.py --project D:\p\proj   # 直接选中某个工程
.\启动工程台.bat                                 # Windows 双击入口（等同上面）
```

工程台默认是「普通用户模式」，只显示四页：

- **开始**：当前项目 → 开始生成视频 → 看出片工具 → 看视频；
- **设置**：自动扫描本机 ComfyUI / Tela，找不到时用文件浏览器选安装位置；
- **进度**：启动、暂停、继续、停止、重跑、看运行记录；
- **视频**：分段与成片，双击或按钮调系统播放器打开。

参数、策略、引擎视图、层级、模型、日志都在右上角「显示高级功能」里，需要时再打开。
现有工程用「导入现有项目…」通过文件浏览器选工程文件夹导入，不需要手填路径；
新建工程选保存位置、工程名称和类型（舞蹈 / 短剧），建完自动加入列表并打开。

设置页的扫描命令是 `python scripts/h3av.py engines scan --json`：按“上次选的路径 → 环境变量 → 常见安装位置”找 ComfyUI 根目录、模型、LoRA，以及 Tela 程序、模型、LoRA；找不到返回 `found:false` 和候选路径，不抛异常。用户选择的位置保存在 `H3AV_HOME/engine-paths.json`，后续扫描和构建优先使用。

工程台只做六件事：管理/导入/新建工程、改配置（项目 / Target / Job / Run 四层）、
切换引擎、启动与管控任务、触发构建与生成、看产物与日志；真正的执行全部走 `scripts/h3av.py`（CLI 是唯一执行入口）。

「引擎」页显示当前执行引擎、ComfyUI/Tela 两份视图的状态（`ready / stale / missing`）、配置与工作流；
支持派生、校验、切换。ComfyUI 视图过期时不会拿旧节点图继续生成，Tela 缺已登记模板时直接报缺失。
开始页也能直接切换引擎；旧工程 `project.json` 没有 `engine` 字段时，切回 ComfyUI 按 ComfyUI 视图处理，不会只能单向切走。
引擎页下半段显示这个项目实际会用到的 checkpoint、量化与 LoRA；选择 LoRA 后可以写整部默认，或按「集（工程里标了集时）/ 段范围」覆盖强度与模式。

「任务」页把后台任务生命周期收成按钮：启动、整片重跑、按段范围重跑、暂停、继续、停止、看日志。
段范围留空是整片，`3-7` 是第 3 到第 7 段，`1,5` 是只跑第 1、5 段；界面只调 CLI，不自己生成。
任务页只在有活动任务且页面可见时轮询状态，空闲时不产生额外的 CLI 子进程。
菜单里的“构建 / 构建试跑 / 生成”也不再直接跑脚本，而是转成 `task start --build-only / --generate-only`，
和任务页共用同一份状态与日志。

参数页对枚举/布尔参数给下拉，其余参数保留文本输入；产物页的分段和成片支持双击或按钮调系统播放器打开，
也可以打开所在目录、复制路径。播放依赖系统已有的视频程序，不引入播放器库。

新建工程：点左侧「新建…」，选保存位置与工程名称，选舞蹈 / 短剧模板；
工程建在你自己选的目录（默认 `H3Projects`，可用 `H3AV_PROJECTS_HOME` 改），
不会放进 Skillpack 本体，建完自动加入列表并打开。

同一套入口也支持命令行与 AI 调用（无窗口、全自动、退出码即结论）：

```powershell
python launcher/entry.py                       # 无参数 = 开工程台
python launcher/entry.py project create D:\H3Projects\demo --template dance
python launcher/entry.py project run D:\H3Projects\demo          # 构建 + 生成
python launcher/entry.py project run D:\H3Projects\demo --dry-run --build-only
python launcher/entry.py project engine switch D:\H3Projects\demo --to tela
```

每个新建工程里会带一个 `H3AutoVideo.bat`：不带参数就是「构建 + 生成」，带参数原样
转给 CLI，AI/脚本可以直接调用它；若 `H3_SKILLPACK_ROOT` 下有 `H3AutoVideo.exe`，
bat 优先调 exe，没有才回落 `python launcher/entry.py`。

想打成 exe（可选，需本机装 PyInstaller）：`python tools/build_launcher_exe.py`。
打包的只是启动壳，CLI、构建脚本、Runner 仍从 Skillpack 目录读，不会封成脱离仓库的
黑盒。冻结后的 **EXE 不是 Python 解释器**，也不内嵌 Python：它按
`H3_SKILLPACK_ROOT` → EXE 所在目录及上级 → 源码位置找仓库，再解析真实 Python
（`H3AV_PYTHON` > PATH 的 `python` / `py -3`），最后用 `python scripts/h3av.py …`
或 `python scripts/h3av_ui.py` 委派执行。所以运行环境需要 Python 3.9+。
分发时把 `H3AutoVideo.exe` 放在 Skillpack 根目录即可；放到别处就设置
`H3_SKILLPACK_ROOT`。打包脚本结束前会真实调用 `__runtime`、`--version` 和
`project list --json`，三项都过才算成功，不再只看窗口是否弹出。

> `h3_launcher.py` 是另一个工具：只看单份 ComfyUI API 工作流、手动提交一次生成，
> 不做多项目管理，也不代替工程台。

---

## 其他工具

- **单工作流启动器**：`h3_launcher.py` 提供 Windows/macOS 可用的 Tkinter GUI，可载入单份 ComfyUI API 工作流、自动识别常见输入并交互提交一次生成任务。Windows 可双击 `start_windows.bat`；macOS 可运行 `start_macos.command`。它适合单次手动生成，不替代视频批量流水线 Runner，也不做多项目管理（那是工程台）。
- **ComfyUI 安装检测工具**：`tools/setup_comfyui.py` 可先生成缺失项计划，再由用户确认后安装插件与模型；安装前必须先 review 计划，不会默认静默下载。
- **Tela 环境探针**：`tools/tela_env.py check` 只读地找到 `tela`、读 `tela doctor` 报告、按 `templates/tela/profiles.json` 核对权重并列出缺失项与官方下载命令；它不下载、不安装，下载由用户确认后按 [TELA_SETUP_GUIDE.md](TELA_SETUP_GUIDE.md) 进行。
- **工作流分析与转换工具**：`tools/analyze_workflow.py` 和 `tools/workflow-tools/` 用于检查 / 转换工作流结构；实际映射仍需按本次工作流验证。
- **短剧导演**：`skills/drama-director/SKILL.md`（AI 原生导演）产出 `task/drama/drama-plan.json`（drama-director-plan/v2：导演命题、故事/观众模型、Scene 权威七轨时间轴、声线与声音设计、4–15 秒 Job 与音画交接），写完即可直接编译 H3 提示词，**不需要结构门、独立评审或 approved**。**四条业务线相同：AI 按 Skill 写完全部产物后，如需自查可运行一次 `tools/gate.py <项目根>`**，它只查 JSON / 字段 / 段号 / 标签 / 时间码 / 文件名与编号等输出格式；设计合同、能力登记、母稿先行、批准状态都不由它判定，也不回写合同状态。实际执行条件（工作流输入槽、模型权重、参数、硬件与服务）只在提交生成时由 Runner 检查。拉片研究原文归档在 `research-archive/drama-lapian-research/`，是非规范性参考，不是流程步骤。H3 字段与提示词契约以 `skills/h3-multimodal-prompt/SKILL.md` 为准。

---

## 项目结构

```text
H3-AutoVideo-Skillpack/
├── AGENT_START_HERE.md          # Agent 每次任务的强制首读入口
├── SKILL.md                     # 根 Skill：能力总览与边界
├── USER_INPUT_GUIDE.md          # 用户输入向导
├── EXPECTED_OUTPUT.md            # 交付契约
├── FIXED_PIPELINE.md             # 固定执行流水线
├── TELA_SETUP_GUIDE.md           # Tela 引擎：安装、权重与验证引导
├── PROJECT_SCAFFOLD.md           # 任务目录与文件命名规范
├── DANCE_PROMPT_COMPLIANCE_AUDIT.md
├── skills/                       # 意图、编舞、摄影、短剧、反推、H3 等子 Skill
├── references/                   # 动作库、音乐证据、摄影机、连续性与质量规则
├── dance-quality-system/         # 独立设计稿 v0.1，尚未接入默认舞蹈路线
├── schemas/                      # JSON Schema 契约
├── examples/                     # 任务与工作流示例（ComfyUI 与 Tela 两套构建配置示例）
├── templates/                    # 构建模板、默认工作流、图像工作流与 Tela 单节点模板（templates/tela/）
├── runner/run_all.py             # 视频任务固定 Runner
├── tools/                        # 工作流转换/分析、音频分析、校验与安装工具
├── apps/h3av_ui/                 # 桌面工程台（Tkinter：项目管理 / 配置 / 构建 / 产物）
├── launcher/entry.py             # 单入口：无参数开工程台，带参数转 CLI
├── scripts/h3av_ui.py            # 工程台启动入口
├── 启动工程台.bat                 # Windows 一键开工程台
├── galgame_launcher.py           # 独立 Galgame 运行时
└── h3_launcher.py                # 单工作流桌面 GUI 启动器（与工程台不同）
```

---

## 文档导航

| 想做什么 | 从这里开始 |
|---|---|
| 让 Agent 正确使用本 Skillpack | [AGENT_START_HERE.md](AGENT_START_HERE.md) |
| 了解全部能力与硬边界 | [SKILL.md](SKILL.md) |
| 新手安装 ComfyUI、插件、模型 | [COMFYUI_SETUP_GUIDE.md](COMFYUI_SETUP_GUIDE.md) |
| 安装 Tela 引擎与权重、用 Tela 出片 | [TELA_SETUP_GUIDE.md](TELA_SETUP_GUIDE.md)、[tela-engine.md](skills/python-script-generator/references/tela-engine.md) |
| 按步骤完成视频任务 | [USAGE.md](USAGE.md) |
| 确认输入、参考图、工作流与选项 | [USER_INPUT_GUIDE.md](USER_INPUT_GUIDE.md) |
| 查看输出文件、构建与执行契约 | [EXPECTED_OUTPUT.md](EXPECTED_OUTPUT.md) |
| 理解固定执行阶段和用户确认门 | [FIXED_PIPELINE.md](FIXED_PIPELINE.md) |
| 查看任务目录结构与固定命名 | [PROJECT_SCAFFOLD.md](PROJECT_SCAFFOLD.md) |
| 舞蹈提示词定稿审核 | [DANCE_PROMPT_COMPLIANCE_AUDIT.md](DANCE_PROMPT_COMPLIANCE_AUDIT.md) |
| 摄影机物理机位与运动规则 | [h3-camera-director](skills/h3-camera-director/SKILL.md)、[物理摄影机参考](references/physical-camera-and-movement.md) |
| 舞蹈动作链与身体机制合同 | [dance-choreography](skills/dance-choreography/SKILL.md)、[音乐证据](references/music-evidence-and-onset.md) |
| 短剧导演规划 | [drama-director](skills/drama-director/SKILL.md) |
| 参考视频反推 / 动作迁移 | [video-reverse](skills/video-reverse/SKILL.md) |
| Galgame 模式与运行 | [GALGAME_MODE.md](GALGAME_MODE.md) |
| 图像生成能力 | [IMAGE_GEN.md](IMAGE_GEN.md) |
| DeepSeek Harness 安装说明 | [DSH_PLUGIN_ASSESSMENT.md](DSH_PLUGIN_ASSESSMENT.md) |
| 常见错误与排障 | [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |

### 舞蹈质量评价系统的状态

`dance-quality-system/` 包含动作、Hero、摄影机、Shot、转场和 Routine 等目录，以及合规门禁和评分规则。**当前它是独立设计稿 v0.1，尚未接入默认的舞蹈全流程。** 不要把该评分器描述为所有舞蹈任务都会自动执行的现成功能。详情见 [Dance Quality System](dance-quality-system/README.md)。

---

## 明确的能力边界

- **不生成图像分镜**：不自动产出宫格、关键帧图或视觉故事板；短剧使用文字版导演镜头计划。
- **不替代执行引擎**：模型执行由 ComfyUI 或 Tela 完成；Runner 只负责可靠调用引擎和取回结果，本包不实现推理。
- **不硬编码节点 ID**：ComfyUI 路线的节点、字段和输入能力必须从本次工作流分析确认（Tela 路线用包内单节点模板，没有节点 ID 可写错）。
- **不猜素材路径**：用户未指定的图片、音频、视频或工作流路径不会通过扫描磁盘或旧项目自行补齐。
- **不擅自启动生成**：创作设计、图片分析和提示词工作不会提交任务；实际执行前必须展示配置摘要并获得明确确认。
- **不擅自下载**：ComfyUI 与 Tela 的安装、权重下载都要先把清单给用户看，明确同意后才执行。
- **不扫描局域网**：仅检查本机和用户明确配置的 ComfyUI / `tela serve` 地址。
- **Galgame 不是完整游戏引擎**：默认聚焦阅读、选择、路线 flags 和存档，不默认实现战斗、背包、语音或复杂养成系统。
- **私有资料不入库**：个人 LoRA 触发词、私有提示词规则和私人锚点图按本地私有资料层处理，不写入公开仓库。

---

## 许可证与项目资料

本仓库的许可证和第三方模型/插件许可应以仓库内实际文件及各上游项目声明为准。模型、LoRA、ComfyUI 自定义节点与音频/图像素材可能有各自独立的使用条款。

- [项目介绍视频](docs/intro.mp4)
- [版本声明：VERSION.json](VERSION.json)
- [版本与文件清单](PACKAGE_MANIFEST.json)
- [问题排查](TROUBLESHOOTING.md)
- 仓库：<https://github.com/LoveRain1997/H3-AutoVideo-Skillpack>（升级见[版本与升级](#版本与升级)）

