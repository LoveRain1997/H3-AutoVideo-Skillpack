# FIXED_PIPELINE —— 固定执行流水线（防发散、省 token，强制）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 本文件规定 H3 视频/短剧任务从开场到收尾的**固定步骤**。每阶段只做该阶段的事、只读列出的文件；不确定就问用户。与 `AGENT_START_HERE.md` 冲突时以更严格的为准。目录结构与文件命名以 `PROJECT_SCAFFOLD.md` 为唯一来源。

## 总原则

- **单向推进**：上一阶段产物未确认不进下一阶段；返工只回指定阶段，不重做全部。
- **信息获取优先级**：问用户 > 查本包文档 > 翻历史会话。翻历史会话 jsonl 是最后手段且必须先说明理由（教训：为找服务启动命令翻数百行历史，全是无用功——命令早已固化在 `cf-server-bootstrap.md`）。
- **禁止自行找素材**：参考图/工作流/音频路径未明确给出时，直接问用户要文件地址，禁止扫描磁盘、翻历史任务、从旧项目里挑。

## P0 开场（1 轮对话内完成）

一次问齐下面六项。**条件门只免第 2 项里的工作流**：第 1、3、4、5 项，在「只要提示词」「只要设计」的路线同样必问；第 6 项只在要实际出片时必问。
1. **素材**：音频 + 歌词/SRT；参考图逐张说明用途，并要具体文件的完整路径（确认门：路径不得自行猜测，用户只说「图1 是女主」也要问「图1 是哪个文件」）。
2. **工作流或 API 文件（条件门）**：先由 intent-router 判断任务类型。`image_only` / 只要提示词 / 视频反推的设计阶段 / Galgame 纯文本 → **不索取工作流**，直接进入对应能力路线；只有用户要实际生成图片/视频时，才索取对应工作流（API 格式优先，界面版也可），给不出 → 问完整路径，到此为止。禁止对分析类任务索要工作流。**执行引擎是 Tela 时这一项直接跳过**——Tela 路线用包内模板（`templates/tela/`），不向用户要任何工作流。
3. 成片意图一句话：这次要不要实际出片。
4. **结构参数（写第一个镜头、第一段提示词之前必须钉死）**：视点（客观 / 主观 / 混合）、每张参考图的角色、出场人物及各自是否入画、单段时长上限。任一项改动都意味着导演计划与全部提示词返工。用户给的约束词有歧义时，把自己的解读列成明确问题让用户裁决，不要默认。教训：先按「客观视点」写完 13 段提示词，用户改为「全程 POV、男主不出现」后全部重做。
5. **私有资料层（每次必问，不默认启用）**："是否启用本地私有资料层（你的 LoRA 触发器 / 私有提示词写法 / 私人锚点图）？"用户说不用 → 跳过、不追问；用户给路径 → 按 `PRIVATE_LAYER.md` 校验 manifest 并按方向加载。**禁止擅自扫描磁盘找私有资料、禁止把私有内容写进仓库文件**。详见 `PRIVATE_LAYER.md`。
6. **执行引擎（只要实际出片就必问）**：ComfyUI 还是 Tela。用户指定 → 照办；没指定 → **默认 ComfyUI（CF 工作流路线，包内 `templates/dance-default-workflow/workflow.api.json` 即 API 格式默认工作流）**，不再询问；ComfyUI 不可用（未装/缺 H3 插件或模型且用户不愿装）或用户点名 Tela 时才走 Tela：按 `cf-server-bootstrap.md` 第三节的目录扫描只读探测 ComfyUI，跑 `python tools/tela_env.py check` 探测 Tela，探测结果复述给用户确认。Tela 准备成本：一个可执行文件 + 量化权重，默认按架构与显存档选（RTX 50 系 16GB 用 Tela 原生 `minimax-h3-ref2va-nvfp4`，仅 Ref2VA / I2V / 单图；50 系 24GB+、40 系用 INT8 融合主干，8GB 卡用同款主干的 W6A8 版；AMD 不能跑 Tela，走 ComfyUI），本 Skill 只走 Ref2VA，见 `TELA_SETUP_GUIDE.md`。**引擎没定之前不下载、不安装任何东西。**探测命令失败（探针退出码 2）不是换引擎的理由，如实报告后由用户决定。

**禁止**：P0 阶段开始任何分析、读库、找图、起服务。

**素材清点后的分析阶段（写提示词之前）**：若用户启用私有资料层或任务涉及 LoRA，必须按 `LORA_DECISION.md` 完成 LoRA 决策——从 `loras/` 目录下同名 json 读取用途/触发词/建议强度，生成候选清单，**经用户确认**后写入 `task/lora_decision.json`，未确认不得写进提示词。此步骤在剧本分析阶段完成（dance 段计划前 / drama SD1 前 / galgame 资产计划前），不得拖到提示词写成之后。

## P1 素材清点（一次性）

**提示词不是第一步**：写任何 `prompts/segNN.md` 之前，分析阶段必须把这些"前置准备"做完——① 素材元数据与权责映射（reference-map）；② 私有资料层（若启用）；③ **LoRA 决策（LORA_DECISION.md，同名 json + 用户确认）**；④ dance 的段计划 / drama 的 `task/drama/drama-plan.json`（v1）/ galgame 的路线节点；⑤ 工作流能力分析（若实际生成）。**准备好之前不动笔写提示词**——教训：提示词写完后才发现要换 LoRA 或改风格锚点，整批返工。

- 一次性读完用户给的所有文件；时长/尺寸/格式等元数据自动读，不向用户索取。
- **用户没提供参考图时先问是否补图**（三路线通用）：按 `IMAGE_GEN.md` 提议 Qwen2.1 文生图/图生图生成角色或场景锚点图，用户同意才生成，产出回填 `reference-map.json` 作为图1 权威。舞蹈路线默认依赖参考图做身份/动作锚定，**没图必须走这一步或明确记录"纯文字生成"风险**；短剧见 `novel-to-assets` 资产策略；互动小说走 `galgame-director` §0A 自有锚点流程（见该节）。
- 缺项列**一张清单**一次问齐，禁止挤牙膏式逐条追问。
- 工作流格式判定用 `USER_INPUT_GUIDE.md §0.5` 三秒判断法。
- **任务目录按 `PROJECT_SCAFFOLD.md` 一次性建全**（目录树、文件名、一键启动脚本、`task/build.py` 构建模板全部照抄）；此后任何阶段不得发明新文件名、新目录、新日志名。Tela 任务不需要 `extra_model_paths.yaml`。ComfyUI 启动前必须通过 `PROJECT_SCAFFOLD.md §4` 的模型路径硬门禁（构建期 lint + 启动期验证器 + 服务后 object_info）。
- **Tela 路线的环境确认（非阻塞状态机，见 `TELA_SETUP_GUIDE.md §9`）**：引擎定为 Tela 后可跑一次 `python tools/tela_env.py check`（只读，不下载）登记环境状态；`SETUP_REQUIRED` 只提示缺什么，**不阻断**剧本分析、舞蹈设计、镜头规划与 H3 提示词编写——不要在这里停下来问「是否下载」，更不要因用户未回答就停掉整条设计流程。把探针打印的 `tela_bin` / `tela_models` 写进 `task/build-config.json` 的 `execution_policy`（缺项先留空，不照抄机器路径）。缺权重只在**真正进入生成阶段**时阻断（`EXECUTION_BLOCKED`）；那时才展示清单与下载命令，未经明确同意不下载、不替换权重。

## P2 工作流分析 → 定制 API

按 `skills/python-script-generator/references/workflow-to-api.md` 执行。产物：`task/api-analysis.md` + 定制 `.api.json`（首段/续接/变体，落任务根目录）+ 模型清单（UNET/LoRA/CLIP/VAE）。构建配置一律写 `task/build-config.json`（契约见 `skills/python-script-generator/references/build-config.md`，三种模式各有 ComfyUI 与 Tela 两份示例在 `examples/build-config.*.example.json`）；`task/build.py` 是从 `templates/build.py` 原样复制的模板，禁止手改、禁止自造。API/project.json/execution-policy.json 全部由它生成，禁止手编。需要新增节点的定制（如续接链）由 AI 直接编辑 API 文件后落盘，构建只做复制、删节点、改输入值与静态校验。映射与 project.json 的写法先对照 `skills/workflow-adapter/SKILL.md` 的「Runner 行为契约」（assets 何时会触发生图、单槽与多槽映射、秒与帧、能力清单取值），不要靠读 Runner 源码临时确认。`build.py` 末尾必须调用 `tools/final_format.py`——违规即构建失败；`mode=drama` 时它会连带校验 `task/drama/drama-plan.json`（见 P3）。

**Tela 路线（`engine: "tela"`）没有工作流可分析，本阶段换成「选模板 + 写映射」**，规则见 `skills/python-script-generator/references/tela-engine.md`：舞蹈 / 短剧 / 动作迁移都用包内 `templates/tela/tela-video-ref2va.json`，`workflows[].source` 写 `skillpack://templates/tela/…`（配置里不带任何机器路径），参数差异用 `set_inputs`（例如显卡不是 RTX 50 系时把 `checkpoint` 换成 INT4、`quant` 换成 `dit=w4a8,vae-video-dec=int8`），映射照该文件第 3 节的表写，`output.align` 写 32。不产出 `task/api-analysis.md`。照抄对应的 `examples/build-config.tela-*.example.json` 起手，不要凭记忆拼。

**铁律**：必须全量读取工作流 JSON 再下结论（教训：只读 30 节点裁剪版误判「无续接」，完整 65 节点版有首段/续接双链）；分析结果先给用户确认再进 P3。

## P3 锚定 → 切段 → 提示词

- 按 `AGENT_START_HERE.md` 一~四章（听歌取拍点→格式审计）执行，产物落 `task/` 与 `prompts/`。
- **图槽语义自检**：提示词里每句 `<Picture N> …` 必须与 reference-map 中该槽**实际文件**一致（教训：S01–S05 把清凉版图槽写成 `adds the target look: outerwear`，图与文矛盾）。Tela 的续接段多一张图：上一段末帧是最后一张 `<Picture N>`（N = 参考图数 + 1），提交时以 `run.log` 里的 `Tela 输入：` 一行为准。
- **短剧（drama）先过导演规划**：`novel-to-assets` 出完资产与剧情节段后，走 `skills/drama-director/SKILL.md` 产出 `task/drama/drama-plan.json`（v2），**写完跑 `python scripts/h3av.py check --project . --stage design`**（合同 + JSON/字段/时间码格式，PASS 才算设计阶段完成）；不需要独立评审批准，也不需要 `status=approved` 才写提示词。教训：计划手写漏了花括号，13 段提示词全部写完跑格式检查才发现——所以先写计划、先过一次门禁。P0 规则：电影感优先于镜头密度，叙事完整性优先于信息覆盖率——一个 Job 可承载一个或多个真实镜头，`scenes[].prompt` 不写 `[Shot 2+]` 这种伪切点；装不下就拆段或推迟信息，不靠加速、缩短镜头或凭空加切点来压缩。固定机位、静默、慢节奏是合法导演方案。

## P4 确认门（停下等用户）

展示：段数与切点、每段一句概要、API 文件名与用途、模型清单；短剧另附每个 Job 对应的镜头、时长与切点理由（来自 `task/drama/drama-plan.json`）。Tela 路线把「API 文件名与用途、模型清单」换成：引擎与通道（server / cli）、Tela 模板文件名及其与包内原件的差异、checkpoint / 量化 / LoRA 文件名。用户明确说「确认/可以生成」才进 P5；**沉默不算答复**；输出摘要 ≠ 授权执行。摘要末尾固定附一节**「还缺什么」**：逐项列出进 P5 之前仍缺的输入与需要用户裁决的解读（例如 ComfyUI 程序目录、tela 可执行文件与模型目录的位置、约束词的解读），每项写成明确的问题。试片（只跑某几段）在构建配置里用 `variants` 声明，启动时 `一键启动.bat --config project_<name>.json`；也可以直接给段范围参数（`--segments S01,S05` / `--from-seg S01 --to-seg S05`）。Runner 不询问运行选项；交互运行时由**启动器菜单**统一询问（引擎 / 工程文件 / 段范围 / 段间休息 / 完成后关机 / 画幅清晰度），选择转成 Runner 的 CLI 旗标传入（优先级仍是启动参数 > project.json runtime > 包默认），除清晰度外全部回车 = 跟随工程配置；清晰度菜单回车 = **0.8MP**（选 2 才跟随工程配置）；`--silent`/`--no-interactive` 跳过菜单。

## P5 启动（唯一授权点）

启动只有一条路径：**任务根目录的 `一键启动.bat` → `start_gen.ps1` → 引擎服务 + Runner**（ComfyUI 是 `main.py --server`；Tela 是 `tela serve`，或 `tela_transport=cli` 时不拉服务）。用户自己双击它；agent 代跑时执行同一个 bat/ps1（带 `--silent`），不另写等价命令、不手工拼 Popen、不单独拉服务。引擎按 **`--engine`（命令行）> `project.json` 的 `engine` > 交互问一次（回车 = 默认）** 的顺序定；启动器把选定的引擎以 `--engine` 传给 Runner，因此**启动器是引擎的唯一决定方**，Runner 不再自己从 `project.json` 猜。

任务目录的这两个脚本在 P1 从 `templates/一键启动.bat` 与 `templates/start_gen.ps1` **原样复制**；模板更新时同步覆盖任务副本。模板负责服务发现、venv 选择、`--extra-model-paths-config`、Tela 可执行文件发现、health 轮询与 Runner 调用，脚本内已有的逻辑不在 P5 重做。

启动步骤：清掉 `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY/all_proxy`（本机代理污染 Runner 请求）→ 执行 `一键启动.bat`（agent 加 `--silent`；试片加 `--config project_<name>.json`）→ 读模板播报：`ComfyUI 进程 pid=...`（Tela 引擎是 `tela serve 进程 pid=...`）→ `服务就绪（约 Ns）` → Runner 实时进度 → `Runner 退出码=N`。agent 把服务与 Runner 放进同一后台任务托管，让会话中断时一并结束；用户双击时脚本自己管理生命周期。

`--silent` 只用于 agent 代跑，用户双击入口不带它；它同时让启动器不问引擎（直接用 `project.json` 的 `engine`，没声明就是 ComfyUI）。Runner 有起始段 / 段范围 / 段间休息 / 完成后关机这些**运行参数**，但**不弹交互询问**——要么写命令行参数，要么写进 `project.json` 的 `runtime` 块（优先级：启动参数 > 配置 > 包默认）。

**首次用某个引擎出片时先试片**：用 `variants` 只跑一段，确认显存够、画面与提示词编号对得上，再跑全片。

**Tela 单窗合同（P5 起效，不可关）**：`TELA_SINGLE_PASS_POLICY` —— 所有段 ≤15 秒，一窗装得下，永久禁止分窗。启动器在起服前强制 `--window-frames 384`（缺省自动补写回 `execution-policy.json` 的 `tela_serve_args`；写成 0/auto/小于 384/`local` 直接退出）；Runner 在提交前预检同一规则，运行中读 `tela-server.log` 复核 `windows`：`>1` 立即中止并把该段产物改名 `*.multiwindow.mp4`（不进合成）。显存预算只选工作流/权重档；单窗 OOM 报给用户，换挡顺序 w6a8 → int4（显式 `--profile int4`）→ NVFP4（显式 `--profile nvfp4`），降 MP 需用户确认。**禁止**为过显存切窗、缩时长、降分辨率。

## P6 监控与中途修复

- 常规监控只看 `run.log` 尾部 + `/queue` 计数（running/pending），不做多余验证、不反复 --check。Tela 引擎没有 `/queue`：进度看 `run.log` 里的 `tela进度 <任务号> <状态> <百分比>%`（或 `GET /v1/videos/{id}`），服务侧的问题看任务目录的 `tela-server.log`。
- **中途修提示词的标准窗口**：等当前段落盘（`segments/` 出文件）、下一段刚提交的瞬间 → 停 Runner → 改 `prompts/segNN.md` → 重跑 `task/build.py` 重建 `project.json` → 重启 Runner（状态机自动跳过已完成段）。禁止在段生成中途改 project.json，禁止直接手编 project.json。

## P7 收尾

- 停止契约按引擎：ComfyUI 是 `POST /interrupt` + `POST /queue {"clear":true}`（不是 DELETE /queue）；Tela 是停 Runner → 对还在排队的任务 `DELETE /v1/videos/{id}`（执行中的 Tela 拒绝删除，等它结束）→ 关掉启动窗口（启动器会收掉自己拉起的 `tela serve`；`tela serve` 是别处起的由用户自己收）。
- 中断后重跑：两个引擎都直接重跑同一条命令，状态机自动跳过已完成段。Tela 的 `server` 通道下，等待超时的段若任务仍在服务端会被直接取回而不是重新提交；渲染失败的段：交互重跑自动重试（用户启动即重跑意图），agent 代跑需 `--retry-failed`。
- 清理范围只限本任务产物：`segments/*.mp4`、`.run_state.json`、当次原始输出；**旧文件一律不动**。
- 交付说明里的时长口径固定一句：提示词段长、音频切片长度、H3 出片长度（`frames/24`，17k+5 网格）三个秒数天然有 0.2–0.5 s 级差异，**正常、已接受、不修不裁不校验**，不要写成“已知问题/限制”，也不要反复向用户解释（细则见 `skills/python-script-generator/references/tela-engine.md` §9.4.1）。
- Tela 收尾核对 `run.log`：每个本次跑完的段都要有 `单窗已验证：视频段 SNN`；没有任何 `windows=` 记录或出现 `*.multiwindow.mp4`，都不得把该段计入交付。
- 本次若改了 skill 文件：在源仓库提交并推送 origin/main（用户要求 skill 与 git 实时同源）。
- **提交前逐项核对 `git status --short`**：只提交本轮预期清单里的文件，按显式路径 `git add`。临时脚本、补丁、验证脚本、诊断报告，以及用户的原始剧本、台词、字幕，都是任务资料，一律放会话工作区，**不得落在仓库目录里**；来历不明的改动（其他会话的）不并入，单独说明。skill 只吸收从任务里得出的规则。

## 全阶段 Token 纪律

1. 每轮回复带上当前 API 工作流名与模型文件名（用户实锤要求）；Tela 路线带 Tela 模板名与 checkpoint / 量化 / LoRA 文件名。
2. 已确认过的产物不重复校验。
3. 找不到的信息先问，不发散搜索；每次工具调用前自问「这一步的产出会被哪个阶段消费」，没有答案就不调用。

