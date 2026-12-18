# 排障手册：本包执行链路的真实踩坑与固化对策

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 来源：2026-12-04 h3_dance_duo_v3 从零到启动的完整排障过程。每一条都是真实失败→定位→修复的闭环，按"现象 / 根因 / 固化对策"记录。遇到同类症状先查这里，**禁止翻历史会话找命令**。

## 一、启动脚本类

### 1. 一键脚本看不到进度、还要单独停止脚本
- **现象**：隐藏窗口拉起服务 + `--silent` 跑 Runner → 窗口空白，停止要靠另一个脚本。
- **根因**：自创的"复用/隐藏/finally"变体偏离了已验证的三段式；用户要求服务生命周期绑定启动窗口。
- **对策**：`start_gen.ps1` 用 `-NoNewWindow` 把服务挂当前控制台（关窗/Ctrl+C 全停），打印 `ComfyUI 进程 pid=…` → `服务就绪（约 Ns）` → Runner 实时进度 → `Runner 退出码=N`；**不设停止脚本**。见 `PROJECT_SCAFFOLD.md §4`。

### 2. `在设置字符串格式时出错：输入字符串的格式不正确`
- **现象**：等待服务就绪时 PS 抛 FormatError，脚本中断。
- **根因**：`{0,3:s}` 不是 PowerShell 5.1 的合法格式符（TimeSpan 格式化写法）。
- **对策**：用 `{0,3}s` + 整数秒；所有 ps1 写入后必须做 `[PSParser]::Tokenize` 语法校验（本包模板已校验通过）。**语法校验通过不等于能跑**：2026-12-06 给 Tela 分支补真跑验证时抓到一个语法完全合法、实际每次都起不来服务的缺陷（见下文第 14 条），此后改动 `templates/start_gen.ps1` 必须跑 `python -m unittest discover -s tests -p "test_launcher_tela.py"`。

### 3. `SERVER FAILED` + `UnicodeEncodeError: 'gbk' codec can't encode character '\U0001f4ca'`
- **现象**：服务起了又崩，日志里 GBK 编码错误。
- **根因**：ComfyUI 启动日志含 emoji（📊），`cmd` 重定向到文件时按 GBK 编码，Python 抛异常终止。bash 环境天然 UTF-8 所以之前没暴露。
- **对策**：启动脚本必须设 `PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1`。已固化进模板。

### 4. ComfyUI 目录硬编码导致换机/换路径就失效
- **现象**：某次生成的脚本把安装目录写死成了当时那台机器的路径（盘符+用户名都在里面），换机/换路径立即失效，之前能跑纯属"恰好装在那里"。
- **根因**：没按 `cf-server-bootstrap.md §3` 的扫描合同实现。
- **对策**：模板 `start_gen.ps1` 的 `Find-ComfyDir` 按标准识别顺序扫描——`COMFYUI_DIR` 环境变量 → ComfyUI Desktop 官方配置（`%APPDATA%\ComfyUI\config.json` 的 `basePath`）→ Desktop 构建目录（`%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Installs`，旧版 `%USERPROFILE%\ComfyUI-Installs`）→ 通用盘根约定 → 限定递归 fallback；Python 解释器按 embedded > venv > system 顺序发现；input/output 从 `execution-policy.json` 读（环境变量可覆盖）。**禁止在任何随包文件里写死含盘符/用户名的安装路径**（本包要分发给其他用户）。
- PS 5.1 注意：`$drv:` 要写 `${drv}:`（否则被解析成变量作用域）；`Get-ChildItem` 没有 `-Depth` 参数，递归要限定根目录。

### 5. `--silent` 用在用户双击脚本上
- **现象**：静默是 AI 专用模式，误用到用户入口导致无交互反馈。
- **对策**：模板脚本用 `python run_all.py --base-url $base`（无 `--silent`）；显式 `--base-url` 已消除服务发现的交互等待，不会卡住。`--silent` 仅 agent 代跑时用（它同时压掉启动器的引擎提问）。见 `FIXED_PIPELINE.md P5`。模板入口现已把参数原样透传给 Runner（bat 的 `%*` 到 ps1 的 `$args`），所以 `一键启动.bat --config <工程文件>` 可直接跑试片变体；双击不带参数就是全量运行。

### 6. 双击启动时被要求选引擎 / 启动后提示引擎不一致
- **现象**：启动窗口仍停在 `引擎：[1] ComfyUI   [2] Tela`；或 Runner 报 `--engine` 与 `project.json.engine` 不一致后退出。
- **根因**：旧版启动器会问一次引擎；新合同已取消这次提问。`project.json.engine` 是唯一运行权威，`engine_lock` 在创建时写入，项目生命周期内不得切换。
- **对策**：启动器只用 `project.json.engine`；不要再用 `--engine` 换引擎。旧任务副本里的 `start_gen.ps1` 从 `templates/start_gen.ps1` 覆盖。报不一致时删掉命令行里的 `--engine`，或把它改成与 `project.json.engine` 相同。真要换引擎，新建项目并重做能力确认与导演设计。改动后必须跑 `python -m unittest discover -s tests -p "test_launcher_tela.py"`。

### 7. 在任务目录里 `python run_all.py` 直接崩（退出码 3221225477）
- **现象**：刚打印「切换到项目 .venv 解释器」整个进程就没了，没有任何报错文本。
- **根因**：`bootstrap_environment()` 用 `os.execve` 切到项目 `.venv` 解释器；Windows 上 `os.execve` 会以访问冲突崩掉（`0xC0000005`，Python 3.13 构建可复现，连 exec 自己都崩），于是这条被 README 记录的路径整条死掉、退出码也没了。
- **对策**：统一入口先准备并验证真实生成解释器；直接 Runner 需要切换时用子进程透传退出码，不再依赖 `os.execve` 或旧 `H3AV_BOOTSTRAP_DONE` 标记。

## 二、模型加载类

### 6. `POST /prompt` HTTP 400：`value_not_in_list`（所有模型列表为空）
- **现象**：UNET/CLIP/VAE 全部报 `not in []` 或 `not in ['pixel_space']`，Runner 立即中止。
- **根因**：某台机器的全局 `extra_model_paths.yaml` 指向一个旧的 ComfyUI 工作台目录（后来该目录被清空），模型实际装在用户文档目录下。之前能跑是因为旧目录当时有模型——全局配置一旦失效，所有任务跟着哑火。
- **对策**：任务内自带 `extra_model_paths.yaml`（模板提供，按本机实际目录改 `base_path`），启动加 `--extra-model-paths-config <任务内yaml>`，**禁止依赖全局配置**。启动前硬门禁（占位符/语法/base_path/12类映射）与服务后 `/object_info` 核对的完整流程见 `PROJECT_SCAFFOLD.md §4`；门禁失败时不创建服务进程。
- 同类教训（2026-12-05）：模板的 `extra_model_paths.yaml` 缺 `vae_approx` 映射，预览节点 `ModelPreviewOverrideKJ` 的 `tiny_vae` 只能选 `none`（h3_dance_duo_v3 当时就是这样绕的）。模板已补该行；映射要覆盖工作流用到的每一类模型目录。

## 三、Runner 状态机类

### 7. `ERROR scene:S01 上次在记录 prompt_id 前中断——进入 unknown，禁止重复提交`
- **现象**：失败重跑卡在状态机，拒绝提交；清了视频还是卡。
- **根因**：`.run_state.json` 被多次中断污染——S01 卡 `intent`（HTTP 400 那次留下）、S02/S03 标 completed 但产物早被删、S04 卡 `submitted`。
- **设计性修复（已进 runner/run_all.py）**：① submit 放进 try，失败写 `failed + pre_submit=True`，不再留死 `intent`；② `pre_submit` 的 failed 段下次自动重试，不需要 `--retry-failed`；③ 历史遗留 `intent`（无 prompt_id）自动重试。**根因消除，不再靠"记住删状态文件"**。
- **残留场景才手动清**：`unknown`（有 prompt_id 但结果未知）仍需查 CF /history 后人工处理（这是合理的 fail-closed）；用户要求"全新生成"时按三段清空：状态文件 + 段产物 + 当次旧输出。见 `FIXED_PIPELINE.md P7`。

## 四、提示词与素材类（已从"记忆自检"升级为"构建期硬校验"）

以下违规模式已写进 `tools/final_format.py`，并在 `task/build.py` 末尾自动调用——**违规即构建失败**，不再靠人记住逐项检查：

- `LEFT performer` / `Identity never swaps` → LEFT/RIGHT 身份锁（转身后互换）
- `Face close-up only` → 与全身主镜头冲突
- `re-clasp` → 已牵手却重新抓
- `45/90/180 degrees` → 数值角度违反运镜规则
- `<Video 1>` → 旧模板残留（例外：`engine=tela` 的动作引导段里 `<Video 1>` 是真实的引导视频，校验器按 `project.json.engine` 放行）
- `burst of scattered light` → 变装段特效污染
- H3 BODY 正文 CJK（`<d>...</d>` 歌词标签豁免）→ 正文必须纯英文
- `<Picture N>` 引用超出 `ref_files` 槽数 → 图槽错位
- 缺 `<Audio 1>` 绑定 → 无音频权威
- `DRAMA-PLAN-MISSING` / `DRAMA-MULTI-SHOT`（仅 `mode=drama`）→ 没有 `task/drama/drama-plan.json` 就写最终提示词，或一个 Job 里塞了不存在的 `[Shot 2+]`（`tools/final_format.py` 另报时间窗、引用完整性、运镜触发、handoff 位置；**这些现在都是 N_* 提醒，不阻断**；`DRAMA-PLAN-LEGACY` = 检测到旧 v1-v3 计划，先跑 `tools/migrate_legacy_plans.py`）

仍需在创作阶段做对（校验器查不出的语义项）：异步加入点写成动作事件而非备注、跨段拥抱/收势给足时间窗、剪影只留轮廓+头饰+图1定义特征且服装全消。详见 `skills/video-reverse/SKILL.md §4C` 与 `DANCE_PROMPT_COMPLIANCE_AUDIT.md`。

### 短剧片段看起来很赶、没有电影感
- **现象**：≤15s 的一段里挤了五六个镜头和好几件剧情，每个镜头刚起就被切走；或者每段都被写成一个小高潮。
- **根因**：跳过了导演规划——资产和剧情节段出来就直接写 H3，「一句台词一个镜头、一个动作一个镜头」，镜头数跟着剧本字数走而不是跟着戏剧事件走；停顿被当成「没内容」。
- **对策**：`mode=drama` 先走 `skills/drama-director/SKILL.md` 产出 `task/drama/drama-plan.json`：先定这场戏怎么拍（导演命题、调度），再定要几个镜头（每个镜头答得出「删掉它会失去什么」），最后才排 Job。一个 Job 可承载一个或多个真实镜头；15 秒是生成容量不是剪辑指标，装不下就在戏剧节点拆段或把次要信息推迟到下一段，不加速、不缩短镜头、不加切点。没有计划时 `tools/final_format.py` 直接报 `DRAMA-PLAN-MISSING`。

### 短剧节奏塌：画面在演却不出信息，台词碎（2026-12-05 实锤）
- **现象**：一份 62 分钟的成片字幕（790 条）量出来：对白覆盖率 24%，无对白占 65%，不短于 30 秒的无对白段 22 段、不短于 60 秒的 8 段，最长 2 分 43 秒；台词中位 5 字，不超过 4 字的碎句占 38%，最长连续 17 条；利害与钩子台词每分钟 0.6 条；9% 的台词在替画面交代地点时间。画面一直在演动作，却没有任何状态改变。评分门禁没拦住：停顿配比只看镜头被标成什么类型，台词检查只看容量。
- **根因**：剧本与台词这一层既没有规则也没有度量。「赶」是每 15 秒硬塞一个小高潮，这里是反面：没有冲突的段落被写成长时间的动作空转，台词退化为碎句和画面说明。
- **对策**：无对白长段是否成立由戏剧事件决定——更长的静默必须是改变状态的可见事件；台词一句一事，地点时间交给画面。落到计划后 `gate.py` 给 `W_DIALOGUE_TIGHT`（台词窗过紧）等软警告，静默是否值得由独立评审判断，不是秒表。固定呼吸秒数与片型公式已废除（旧 script-craft/决策卡退役）。

### 换装图没实际看图 → 变装失败（2026-12-04 实锤）
- **现象**：用户要求"图1 猫耳刻晴 → 图2 换装"，成片里刻晴全程旧服装，甘雨却换装成功。
- **根因**：AI 未实际看图、凭文件名判定"图2 脸型不同→身份冲突"，在提示词里同时写 `faces permanent authority from Picture 1` 和笼统的 `transition appearance to Picture 2`，两句冲突后模型整体放弃变装。**实际图2 是裁掉脸的服装写真（画面从锁骨以下开始），根本没有脸**——需求天然就是"脸锁图1，只换服装"。
- **对策**：收到图片先逐张实际查看，判定脸/发型/服装/背景的可见性（见 `skills/reference-mapper/SKILL.md §2`）；无脸的变装图 = 纯服装参考，提示词明确 `<Picture N> ONLY supplies the clothing revealed after the coat is removed: <列出上衣/下装/袜子>; do NOT adopt its face, hairstyle, headwear or background`，禁止笼统 `appearance` 措辞。甘雨能成功仅因图1 与图3 恰好是同一张脸，属巧合，不能作为映射依据。
- **"变装"≠"换装"**：用户说变装时，服装变化必须是跳舞过程中**可见的物理动作**（举臂时拉开外套→转身甩脱→外套滑落露出里面那套），不是遮脸瞬间切换/剪辑/淡入淡出。S06 原提示词写的是 `sleeve veil over face → transition at occlusion`（换装写法），与需求不符，需改成脱衣动作链。

## 五、信息获取纪律（防发散）

- 信息优先级：**问用户 > 查本包文档 > 翻历史会话**。为找服务启动命令翻数百行 jsonl 全是无用功——命令早已固化在 `cf-server-bootstrap.md`。
- 启动参数唯一来源：`cf-server-bootstrap.md` + `templates/start_gen.ps1`，禁止自造 `_boot_server.py` 之类一次性脚本。
- 已确认产物不重复校验；改动只落在本任务范围，不碰其他 agent 的文件。

### 命令本身没跑起来（沙箱 / 文件权限）≠ 脚本报错
- **现象**：工具报的是沙箱拦截、文件权限被拒、路径不可访问这类**环境类错误**，不是脚本自己的报错；命令根本没执行。
- **根因**：把「命令没跑起来」误当成「脚本跑出这个错」，于是改脚本、改断言、甚至把校验步骤当成已经失败而跳过。
- **对策**：按环境问题处理——先修环境（Windows 沙箱 ACL 用 `diagnose-windows-sandbox-acl` 修复），**再原样重跑那条原命令**；修完拿到的结果才算数。**不允许因为校验被环境挡住就跳过校验继续推进**：那一轮的产物实际未校验。

## 六、构建脚本类

### 每个 AI 现写的 `task/build.py` 都要靠读 Runner 源码才能写对（2026-12-05 定案）
- **现象**：构建脚本每个任务重写一遍；`assets` 非空会触发生图、单槽映射写法、秒与帧的换算、能力清单取值这些合同全靠读 `run_all.py` 才确认；仓库里没有样例，它的职责在六处文档里说法不一；一次手写的五万字符计划漏了花括号，直到 13 段提示词全写完跑构建才发现。
- **根因**：构建脚本和启动脚本早先一样，处在「AI 每次现写」的位置。
- **对策**：`task/build.py` 改为模板（`templates/build.py` 原样复制，禁止手改），`task/build-config.json` 由 `python scripts/h3av.py config generate <工程> --write` 从工程事实生成；合同见 `skills/python-script-generator/references/build-config.md`，Schema 只作校验合同，测试夹具在 `tests/fixtures/build-config/`（禁止复制为工程配置）。模板把 Runner 预检提前到构建期，末尾调用校验器。实测：一个 13 段短剧与一个 11 段舞蹈（首段加续接）任务的 `project.json` 均已用「模板加配置」逐键复现。
- **规则取值要核对，不要凭措辞推测**：舞蹈示例配置最初把变装后的服装属性写成 `revealing`（设计稿里的词），真实值是 `reveal`，规则一条都不命中，构建报「引用了三张图却一张都没分配」。表达「除某值之外」用 `not_equals`。

### 只想跑某一段试片，却不知道怎么做
- **现象**：以为启动后会询问起始段，等不到；或者建议「跑一段后关窗」。
- **根因**：Runner 的运行选项是**命令行参数**，不是交互询问（交互询问是旧舞蹈包脚本的行为），文档照旧习惯写着。
- **对策**：直接给参数——`一键启动.bat --segments S01,S05` 或 `--from-seg S01 --to-seg S05`；也可以在构建配置里用 `variants` 声明只含目标段的工程文件，启动时 `一键启动.bat --config project_<name>.json`。入口透传参数（bat 的 `%*` 到 ps1 的 `$args`）。

## 七、Tela 引擎类（`engine=tela`）

规则全文见 `skills/python-script-generator/references/tela-engine.md`，安装与权重见 `TELA_SETUP_GUIDE.md`。下面是按现象查的速查表。

### 14. 启动器 `SERVER FAILED`，`tela-server.log` 里是端口被占用（2026-12-06 实锤）
- **现象**：双击 `一键启动.bat`，打印 `tela serve 进程 pid=…` 后立刻「服务启动失败」。
- **根因**：启动器拉服务的那条命令是 `cmd /c "…tela.bat" serve … > "日志" 2>&1`——以引号开头且引号多于两个时，`cmd /c` 按老规则剥掉首尾两个引号，重定向目标变成未闭合的文件名，报「文件名、目录名或卷标语法不正确」。ComfyUI 分支以 `cd /d` 开头所以从没踩到。语法解析查不出这类问题。
- **对策**：模板改用 `/s /c "…"`（整条命令外再包一对引号）。这是代码缺陷已修；若你手上的任务目录是旧模板复制来的，用 `python tools/verify_task_scaffold.py <任务目录> --fix` 覆盖成新模板。另一种同名现象是真的端口被占：别的 `tela serve` 还开着（同一时间只应有一个）。**新模板已在起服前查端口：被占用（或落在 Windows 保留段，bind 会 WSA 10013）时自动往上找一个空闲端口、写回来源配置并继续启动**，不再需要手改；只有 `tela_autostart: false`（只连外部服务，不代拉）或邻近 40 个端口都不可用时才停下，并打印占用 PID 与进程名。

### 15. 启动器 `tela not found`
- **根因**：`execution-policy.json.tela_bin`、环境变量 `TELA_BIN`、`PATH` 三处都找不到 `tela`。
- **对策**：按 `TELA_SETUP_GUIDE.md` 安装；把 `tela.exe` 的完整路径写进 `tela_bin`（由 `tools/tela_env.py check` 的输出给出），不改编译脚本。

### 16. Runner：`tela serve 不可达：http://127.0.0.1:8791`
- **根因**：直接运行 `python run_all.py` 而服务没起；或设了 `tela_autostart: false` 但没有在线的服务。Tela 路线不做交互询问、不自动探测，连不上直接报错。
- **对策**：用 `一键启动.bat` 启动（它会代为拉起）；或自己先起 `tela serve`；不想跑常驻服务就把 `tela_transport` 设成 `cli`。

### 17. Runner：`tela serve 没有安装模板需要的权重：[…]`
- **对策**：`python tools/tela_env.py check --project <任务目录>/project.json` 出缺失清单与下载命令，经用户确认后下载，再 `check` 一次。模型目录不在 `~/.tela/models` 时把 `tela_models` 写进 `execution-policy.json`。

### 18. Runner：`模板被改成了只支持 Blackwell 的量化，只能在 sm_120 / sm_121`
- **根因**：模板的 `quant` 被写成只支持 Blackwell 的档位（例如 `dit=nvfp4a8`），本机显卡不是 RTX 50 系。
- **对策**：非 Blackwell 机器别用 NVFP4——把模板改回 INT8 融合主干（`checkpoint` = `minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors`、`quant` = `dit=int8,vae-video-dec=int8`），或显式 `--profile int4`（INT4 是两份按模式拆的权重，解析器不会自动回落），重跑 `task/build.py`。默认按架构选：RTX 50 系 16GB 档用 Tela 原生 `minimax-h3-ref2va-nvfp4`（仅 Ref2VA），50 系 24GB+、40 系用 INT8 融合主干；AMD 不能跑 Tela，走 ComfyUI；`fl2va-nvfp4` 与两份 INT4 都不在自动选模范围，ComfyUI 打包的 b25-49 NVFP4 已被禁用。

### 19. 构建失败：`视频帧数必须是 17k+5 网格值` / `width=… 必须是 32 的正倍数`
- **对策**：`seconds` 映射必须带 `"transform": "seconds_to_frames_17k5"`；`output.align` 写 `32`（照抄 Tela 示例配置就不会漏）。

### 20. 构建失败：`引导视频是 30 fps，Tela 要求 24 fps`
- **根因**：Tela 硬约束：引导视频必须恰好 24 fps，且没有起点偏移（比本段长时只按开头的帧做动作）。
- **对策**：先按每段的 `source_range` 剪出引导片段并转成 24 fps（`ffmpeg -i src.mp4 -r 24 -ss <start> -t <dur> reference/motion_S01.mp4`），每段的 `video_ref` 指向剪好的那一段。模板 `audio=forced` 时它还必须带音轨。

### 21. 提示词里的 `<Picture N>` 与实际输入对不上
- **现象**：段首人物形象被上一段截帧带偏，或提示词指向的图不是想引用的那张。
- **根因（旧版）**：Tela 的续接段多一张图——上一段末帧排在角色参考图之后，是最后一张 `<Picture N>`。
- **新规则**：不自动挂末帧。需要动作状态继承时，在 `reference-map.per_segment[sid].runtime_refs` 显式声明 `source_job` + `capture.mode=start/end/seconds`，构建期把它展开成一张普通 `<Picture N>`；提示词逐张声明“只提供身体状态/道具状态，不继承机位、景别、构图”。不需要身体状态时，只取空间/场景参考图，数量按参考槽预算，不机械凑 2 张。工程里还有 `chain_last_frame` 的，构建会报 `LEGACY_CONTINUITY_FIELD`，按 `references/generation-continuity-policy.md` 迁移；不要用调整 `<Picture N>` 编号的方式继续维持旧续接。
- **同一任务内的连续长镜头**：Tela 用 `render_strategy=windowed_long_video`，按 `||` 分窗并保留 `rope=global`；跨 Job 同步音画延续才改用 ComfyUI `addguide: true` + `video_input` 的 VHS_LoadVideo 链，构建/预检会核对 AddGuide 是否真实接通。

### 22. Runner：`ERROR tela 队列里找不到 vid_…（tela serve 重启过或任务已被清理）`
- **对策**：不用处理，直接重跑——产物从未落盘，状态机会自动重新提交，不会重复出片。

### 23. Runner：`等待 tela 超时（…）；它正在 tela 上执行、无法取消`
- **对策**：不用重新提交：等它结束后重跑同一条命令，启动时会查服务端并直接取回结果。想放弃就得停掉 `tela serve`（关启动窗口），之后该段按「任务已不在」自动重投。

### 24. 非 ASCII 路径报错 / `找不到纯 ASCII 的 Tela 工作目录`
- **根因**：Tela 在 Windows 上是窄字符入口；任务目录与系统临时目录都含中文时连 8.3 短路径也拿不到。
- **对策**：在 `execution-policy.json` 里把 `tela_workdir` 设成一个纯 ASCII 路径。参考图、音频的中文文件名不用改，Runner 会暂存。

### 25. 启动器：`tela: checkpoint '…' not found`
- **根因**：`tela serve` 没拿到显式 `--checkpoint`，落到了发行包 `presets/default.txt` 里那份本机没有的社区权重。旧模板只在 `engine=tela` 构建时写 `tela_checkpoint`，ComfyUI 工程在菜单里临时切 Tela 时就没有记录。
- **对策**：更新到新模板（`python tools/verify_task_scaffold.py <任务目录> --fix`）。新启动器按「`tela_serve_args` 显式 > 工程记录 > `resolve-ref2va` 自动选 > 停止」解析，不再空手起服；若仍报此错，说明解析也没找到合格候选，控制台会列出每份权重的拒绝原因（缺能力 / 格式未验证 / 架构不符）。别把别的权重改名冒充。

### 26. 启动器：`量化与权重格式不一致`
- **根因**：checkpoint 是 INT8 / INT4，`quant` 还是别的档位（如 `dit=w4a8` 或旧的 `dit=nvfp4a8`），或反过来。Tela 按权重格式解码，两者必须成对。
- **对策**：按 `templates/tela/profiles.json` 的 `runtime_compatibility` 改成同一套：默认 INT8 → `dit=int8,vae-video-dec=int8`、INT4 → `dit=w4a8,vae-video-dec=int8`、W6A8 → 同样请求 `dit=int8`。改模板的 `set_inputs` 后重跑 `task/build.py`，让 `tela_quant` 一起更新。

### 27. 启动器：预检输出中文乱码，把 READY 当成「预检无法运行」
- **现象**：探针明明给出 `"ok": true, "state": "READY"`，启动器却把整段 JSON 打出来当失败，中文是乱码，引号像被吞掉（典型如 `"state_guidance": "鐜灏辩华…`）。
- **根因**：中文 Windows 的控制台代码页是 cp936，`tela_env.py --json` 曾用 `ensure_ascii=False` 输出 UTF-8 中文；PowerShell 按 cp936 解码后字节错位，连 JSON 的闭合引号一起吞掉，`ConvertFrom-Json` 解析失败，于是走「无法运行」分支。
- **对策**：更新到新模板（`python tools/verify_task_scaffold.py <任务目录> --fix`）。探针的 `--json` 现在固定 `ensure_ascii=True`（中文以 `\uXXXX` 传输，任何单字节编码解码都不坏），启动器调用时另把 `PYTHONIOENCODING` / `[Console]::OutputEncoding` 钉在 UTF-8；即使输出仍被损坏，只要 `ok=true`、`state=READY` 且 `issues` / `missing` 为空，就按兜底放行并明确标注。`issues` 非空时绝不放行。

### 28. 启动器：换端口后起服失败，只有一句 `The process cannot access the file …`
- **根因**：已有 `tela serve` 还开着（例如上一次的启动窗口没关），它独占持有任务目录的 `tela-server.log`。启动器发现端口被占、自动换端口后仍往同一个日志文件重定向，于是被文件锁拦下，报的是 PowerShell 的英文错误。
- **对策**：更新到新模板（`python tools/verify_task_scaffold.py <任务目录> --fix`）。日志现在按端口命名（`tela-server.log` = 8791，其余 `tela-server-<port>.log`）；万一目标日志仍被锁，会自动改写成 `tela-server-<port>-<HHmmss>.log` 并在控制台说明。

### 29. 启动器打印「已有 tela serve 在跑，直接复用」
- **这不是错误**：该端口的 `/health` 有响应，说明已有一个可用的 Tela 服务（你自己开的、或上一轮窗口还在）。权重常驻显存，16GB 卡上不允许起第二个实例（会 OOM），所以启动器直接连它、不再拉新进程。
- **注意**：复用的是那个进程已装载的 checkpoint / 量化。若它与你本次要跑的不是同一套，先关掉它再启动；想一直用外部服务就把 `tela_autostart` 设成 `false`。

### 30. Tela 的「舞蹈」到底能跑到哪一步
- **支持**：音乐驱动型舞蹈 MV（参考图 + 提示词 + 每段音频）；普通段间连续性先判断继承什么，需要身体状态时用 `runtime_refs` 显式截帧，不自动取末帧。
- **支持但需显式声明**：动作迁移 / 编舞复刻。模板有 `ref_video_0`，把段级（或顶层 `source_video`）映射到 `ref_video_0` 即可；引导视频必须**恰好 24 fps**、且不超过本段时长。视图生成只认字段语义（`ref_video*` → `ref_video_0`），不会再把 `segments/*.mp4` 自动解释成 `chain_last_frame`。
- **支持但走窗口化**：Tela 侧没有 `MiniMaxH3AddGuide`，单一任务内超过 **651 帧（约 27.125 秒）** 的真正连续长镜头改用 `windowed_long_video`（≤651 帧 single_pass，更长按 `17j+5` 分窗），不是换机位、不是切段；15 秒不是 Tela 的切窗阈值。跨 Job 的同步音画 latent 延续仍不支持，需要时改 ComfyUI 的 AddGuide/续接分支。

### 31. 成片比音频长/短 0.2–0.5 秒（提示词写的秒数 / 音频长度 / H3 出片长度不一致）
- **现象**：提示词写 13.38 秒、音频切片 13.38 秒，Tela 出片 328 帧 = 13.6667 秒；或反过来短一点。用户看到三个秒数不一样。
- **根因**：H3 的帧数只能落在 **17k+5** 网格（5 / 22 / 39 / 56 … 328），24 fps 下每格 0.0417 秒；`seconds` 经 `seconds_to_frames_17k5` 取整后必然与原秒数有差。这是引擎运行时行为，不是提示词写错、不是音频切错、不是构建失败。
- **对策**：**什么都不做**——不裁剪视频到音频长度、不拉伸音频、不为对齐改秒数或帧数、不加“视频时长 = 音频时长”校验脚本。音频原样复制，视频按引擎输出帧数交付；说明里也不要写成“已知问题/限制”。口径见 `skills/python-script-generator/references/tela-engine.md` §9.4.1（用户 2026-12-08 定：合理差异，已接受）。

### 32. 段内高度来回跳：9 秒后又回跪、末尾一帧站一帧跪
- **现象**：13 秒的段里，入场跪→高跪→站立之后又在 12.9 秒跪回去，13.5 秒再站，像跳帧；或本该 2.76 秒才抬髋，2 秒就起来了。
- **根因（旧版行为）**：`tela serve` 单次过不去时把整段切成 6 个 90 帧窗口（`W=27 S=15 O=12 blend=pin`），每个窗口都重读**同一份整段提示词**，且 `rope=local` 让窗口内部时间从 0 起算——晚窗口把“Open on the exact kneeling arrangement”当成自己的开场，于是回读开头姿态；窗口内 3.75 秒又要演完全段文字，动作被压快。文字约束（“只有两次垂直位移”）是自然语言，模型没有跨窗口计数器，压不住重读。
- **对策（现行窗口合同）**：`TELA_LONG_VIDEO_POLICY` —— 不再永久禁止分窗。≤651 帧走 `single_pass`；更长走 `windowed_long_video`，窗口数由 `tools/tela_window_plan.py` 计算，提示词用 ` || ` 一窗一块，`rope=global` 保留连续时间轴，`blend=warmup:4:5`（0-history sampler）或 `pin`。Runner 读日志 `windows=N`，必须等于构建期 `expected_windows`；不一致立即中止并把产物改名 `*.badwindows.mp4`，禁止进合成。16 GB 实测：1.0MP / 736×1344 / 328 帧单窗峰值 14.99 GB、5 分 03 秒，比 6 窗更快且段内高度连续（2026-12-09）；651 帧与 30/60 秒窗口接缝仍需真实样片验证，不能凭离线测试宣称通过。

### 33. 单窗爆显存（CUDA out of memory / 17.1 GiB > 预算）
- **现象**：日志出现 `out of memory`、`allocation failed`、或 `single-pass needs ~X GiB > Y GiB VRAM budget`；任务失败。
- **口径**：这是**真实失败**，不是提示词或参数写错。**不许**用切窗、缩时长、降分辨率去“绕过”——单窗是硬合同，预算只决定用哪套工作流 / 权重档。
- **对策**：Runner 会打印【显存不足 · 真实失败】和处理顺序：① 换更省的权重档（50 系先回 INT8 融合主干的 `--profile int8`，再 w6a8 / 显式 `--profile int4`；NVFP4 按模式拆的专用权重只在明确单模式时用）；② 经用户确认后才降 MP；③ 换卡 / 释放显存后 `--retry-failed` 重跑。查峰值用直播日志里的 `peak` 行，不要用 `cards` 估算。

### 34. 日志里没有窗口记录，凭什么说是单窗
- **现象**：`tela serve` 日志没有 `windows=` 行，无法直接数窗口。
- **口径**：v0.4.31 单次采样不打印窗口规划行，Runner 以“本次新增日志无分窗记录”判单窗；一旦出现 `context_window` 却读不到窗口数、或找不到 serve 日志，就判**未验证并失败**，不静默放行。外接服务（`tela_autostart=false`）必须把 `execution-policy.json` 的 `tela_server_log` 指到它的日志，否则不给过。

### 35. 显式启用了模式专用 NVFP4，首尾帧段不动 / 报 checkpoint 不支持
- **现象**：手动 `--profile nvfp4`（或把模板 checkpoint 改成 `minimax-h3-ref2va-nvfp4.safetensors`）后，first_frame / last_frame 段跑出空镜或直接失败。
- **根因**：那份是按模式拆开的专用权重——`ref2va-nvfp4` 只覆盖 Ref2VA，`fl2va-nvfp4` 只覆盖 FL2VA，不能互换，也都不覆盖 T2VA/L2VA；一个 `tela serve` 只装载一份 checkpoint。
- **对策**：首尾帧段改用 FL2VA 专用 `minimax-h3-fl2va-nvfp4`（显式指定）或回落 INT8 融合主干 `…-int8` + `dit=int8`；要用同一份权重覆盖首尾帧与多参考，只能用 INT8 融合主干。ComfyUI 打包的 b25-49 NVFP4 融合权重 Tela 加载不了，不能拿来顶。确实要按模式拆工程时，按段换 checkpoint。Runner 只在日志里“提醒（不阻断）”，不会因这一条停任务；同一工程同时装两份模式专用 NVFP4 仍会拦（一个 serve 只装一份权重）。

## 图片引擎与环境约束（2026-12-08 实锤）

### 35. `ModuleNotFoundError: No module named 'torch'`
- **现象**：用 ComfyUI 根目录下的 `standalone-env\python.exe` 起 `main.py`，直接报缺 torch。
- **根因**：`standalone-env` 与真正的运行环境 `.venv` 不是同一个；torch 只装在 `.venv` 里。
- **对策**：用 `python tools/media_env.py doctor` 拿到 `venv_python` 再起服；“缺 torch”会被列为 `reason`，不用再靠猜。

### 36. `tela serve` 起来后 `/system_stats` 返回 404
- **现象**：按 ComfyUI 的习惯探活，一直 404，误判服务没起。
- **根因**：tela serve 是 OpenAI 风格 API（`/health`、`/v1/models`、`/v1/images/generations`、`/v1/images/edits`），不是 ComfyUI API。
- **对策**：用 `tools/media_env.py doctor` 的 `api_8765` 判断；探活用 `/health`。

### 37. 检查脚本说“权重全在场”，生成却找不到模型
- **现象**：`extra_model_paths.yaml` 里写的目录已不存在，检查仍报全部在场。
- **根因**：指向不存在目录会被静默吞掉，文件存在性不代表运行时可见。
- **对策**：以运行实例的 `object_info`（或 `doctor` 的模型清单）为准，不以目录里“看起来有文件”为准。

### 38. 图片与视频用了不同引擎，成片质感回不去
- **现象**：图是一个模型出的、视频是另一个引擎跑的，动起来风格突变。
- **根因**：出图与出视频是两条独立路线——图片默认 ComfyUI + Qwen2.1，视频可锁 Tela；不同源时质感可能对不上。这是默认行为，不是配置错误。
- **对策**：图引擎路线以 `IMAGE_GEN.md §0` 为唯一权威——默认 Qwen2.1，只有用户明确要求「图与视频同源」时才改走 Tela + H3-Image，并在计划里声明，禁止静默混用。是否同源由用户决定，不因视频走 Tela 而自动跟随；产物侧由 `tools/final_format.py` 的 `image-engine` 步骤核对 `reference-registry.json` 每条记录的 `engine.name` 与 `sha256` 是否齐全（缺字段记 `N_IMAGE_ENGINE` 提示，不阻断），它不替你判断质感是否一致。

## 九、参数账本与连续性合同（2026-12-10 改造）

### 39. 改了模型 / LoRA / 采样参数，产物还是旧的（或提示要手动删视频）
- **现象**：在配置里换了 checkpoint / LoRA / CFG，重跑时旧视频还在，Runner 直接跳过。
- **根因**：Runner 过去只把「配置指纹变了」当提示，仍按已有产物跳过；配置系统本身也只有 `build-config.json` 这一个输入，没有可复核的参数账本。
- **对策（已改）**：段指纹变了就按新配置重新生成，旧产物**归档**到它自己那个 Run 的目录（`runs/<引擎>-<配置指纹>/`），不删除也不覆盖——不再需要手动删旧视频。参数写进 `build-config.json` 的 `parameters` 块（四层覆盖；模型与 LoRA 是对象），构建期算出「本次实际生效参数」并写 `parameter-snapshot.json`；映射对不上真实节点 / 字段直接构建失败。合同见 `references/engine-capability-contract.md`，自检命令：
  `python tools/parameter_ledger.py --config task/build-config.json --engine tela --job S09`

### 40. 说要「原生续接 / latent 续接」，实际只做了末帧接图
- **现象**：工程要求跨段携带上一段的视频与音频 latent，实际只把上一段末帧当图片参考送进下一段。
- **根因**：末帧图片参考、关键帧锚定、单次任务内窗口携带、原生 AV latent 续接被混成同一件事。
- **对策（已改）**：五种连续性是互相独立的引擎能力（`image_keyframe` / `frame_reference_chain` / `window_latent_carry` / `native_av_latent_continuation` / `audio_continuation`）；能力事实只从真实工作流节点与真实模板槽位算出，没有证据就是不可用。`frame_reference_chain` 只允许 `runtime_refs` 显式截帧；自动末帧链仍禁用。工程声明了拿不到的能力 → 构建失败并点名「哪些弱能力不能顶替」，不静默降级。自检命令：
  `python tools/continuity_capability.py --project <工程目录>`
## 十、参数目录与工程配置 CLI（2026-12-11 改造）

### 41. 改了 `parameters`，模板预置的 LoRA 没了
- **现象**：给工程加了 `parameters` 段（哪怕只改一个采样参数），再构建后模板里预置的 LoRA 消失，`lcm` 采样直接报「必须配 LoRA」。
- **根因**：旧账本只从「各层写过的 LoRA 列表」合并，没写就等于空列表，于是把引擎默认（模板 `lora` 槽）里的预置 LoRA 一起清了。
- **对策（已改）**：预置 LoRA 现在是基础集合——没有任何层写 `loras` 就原样保留；某一层写了 `loras` 列表则该层替换下面的集合（同 stem 的字段仍按层合并）；显式 `loras: []` 才清空；`enabled: false` 只停用那一个。合并规则见 `references/parameter-catalog.md` §五。

### 42. 界面里把 LoRA 强度改了，引擎那边强度没变
- **现象**：`config set lora.<stem>.strength 0.75` 写进去了，`parameter-snapshot.json` 里也是 0.75，但引擎槽 `lora` 里的强度还是旧值。
- **根因**：层里平铺写的 `lora.<stem>.<字段>` 只更新了参数条目，引擎真正吃的 `lora` 槽是合并出来的 LoRA 对象，两边没打通。
- **对策（已改）**：平铺覆盖现在会落到合并后的 LoRA 对象上，引擎槽与快照一致。命令行改 LoRA 走 `loras` 列表（`file` / `strength` / `mode`），效果相同。

### 43. 构建失败：`参数 model.checkpoint 的值 'xxx.safetensors' 不在本机已装清单里`
- **现象**：构建期直接失败，点名的值在磁盘上确实存在。
- **根因**：目录里的「已装清单」来自本机模型目录的**实际扫描**；目录没扫到（ComfyUI 装在别处、`extra_model_paths.yaml` 没写对、权重在别的机器上）时，目录是空的或不全。
- **对策**：核对 `model-catalog.json` 里的 `roots` / `type_paths` 与真实安装位置；ComfyUI 侧按 ComfyUI 原生格式写 `extra_model_paths.yaml`（每个模型类型各写一个路径，相对 `base_path`），或在命令行走 `--models-root` / 设 `COMFYUI_MODELS_DIR`。自检命令：
  `python scripts/h3av.py models list --engine comfyui --project <工程目录>`

### 44. `config set` 说「参数 xxx 不在参数目录里」
- **现象**：想改一个参数被拒（退出码 2），但配置里明明写过这个参数。
- **根因**：目录只登记**真实存在**的参数（Tela = 模板真实槽位，CF = 真实工作流节点）；目录里没有的参数在界面上不会出现，写进去也不生效，所以默认拒绝。
- **对策**：先看目录里到底有什么（`python scripts/h3av.py params list --project <工程目录>`）；确认要用就加 `--force` 强写，或在 `parameters.definitions` 里补上真实节点号与字段（构建期会核对节点与字段确实存在，对不上直接失败）。

## 十一、跨段续接画质（2026-12-15 补充）

### 45. 接缝处「重复一小段 + 发亮发油」，或续接段起步就换姿
- **现象**：AddGuide 接力的成片，段与段之间能看出约 0.5–1 秒的重复动作，画面比周围偏亮偏滑；或新段第一帧人物姿势与上一段末帧对不上。
- **根因**：引导帧给法不对。只喂 1 张尾帧 = 软贴图，管不住动作；只喂 5 帧 = 批次被 `17k+5` 网格压到最小档，模型在接缝处会重新起姿；完全不喂视频只靠尾帧图 = 根本不是连续引导。另外「纯帧复制」的高光过渡过于干净，视觉上就是油腻。
- **对策（已改）**：引导链走 **尾 22 帧 + 加噪**——`VHS_LoadVideo`（`frame_load_cap=0` 整段解码、`skip_first_frames=0`、`format=None`）→ `GetImageRangeFromBatch`（`start_index=-1`、`num_frames=22`）→ `ImageAddNoise`（`seed=567`、`strength=0.5`，0.2–0.5 调）→ `MiniMaxH3AddGuide.image`，`frame_idx=0`。这 22 帧是复刻段，**合并时按段头裁掉**再拼；生成端不裁（会破坏音频与帧数对齐）。规范见 `references/generation-continuity-policy.md` §5、§7.3，配方见 `skills/python-script-generator/references/workflow-recipes.md` R-005。
- **现在会被拦下**：构建期与 Runner 提交前都跑 `addguide_wiring_errors()`，不足 22 帧、没有取帧节点、没过 `ImageAddNoise`、`frame_load_cap` 被截到 22 以下，都直接失败并点名节点。正常做法不用额外命令：`tools/enable_continue_chain.py` 转 API 时自动把取帧和加噪两个节点补进图里；自己拼工作流的话，照 R-005 的三段接法写。
