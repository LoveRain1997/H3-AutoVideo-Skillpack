# FIXED_PIPELINE —— 固定执行流水线（防发散、省 token，强制）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](REVIEW_POLICY.md)。

> 本文件是 H3 视频实际执行的详细操作参考。P0–P7 为历史操作章节号，不是第二套阶段机；现行创作顺序、交付范围、阅读版本和能力门禁以根 SKILL.md、task next、reading plan 与 DICI 为准。只查本次适用章节；不把较旧的更严格字眼当作额外门禁。目录结构与命名按现有 schema 和 PROJECT_SCAFFOLD.md。

## 总原则

- **单向推进**：上一阶段产物未确认不进下一阶段；返工只回指定阶段，不重做全部。
- **信息获取优先级**：问用户 > 查本包文档 > 翻历史会话。翻历史会话 jsonl 是最后手段且必须先说明理由（教训：为找服务启动命令翻数百行历史，全是无用功——命令早已固化在 `cf-server-bootstrap.md`）。
- **禁止自行找素材**：参考图/工作流/音频路径未明确给出时，直接问用户要文件地址，禁止扫描磁盘、翻历史任务、从旧项目里挑。

## P0 开场（1 轮对话内完成）

下面六项是按任务取用的检查清单，不是六项强制提问。先读用户已给素材和授权范围；能可靠确认的不重复问，仅实质歧义和授权向用户确认。无音乐任务不索取音乐，纯设计/提示词不强制工作流或环境探测；私有层默认不启用。
1. **素材**：音频 + 歌词/SRT；参考图逐张说明用途，并要具体文件的完整路径（确认门：路径不得自行猜测，用户只说「图1 是女主」也要问「图1 是哪个文件」）。
2. **工作流或 API 文件（条件门）**：先由 intent-router 判断任务类型。`image_only` / 只要提示词 / 视频反推的设计阶段 / Galgame 纯文本 → **不索取工作流**，直接进入对应能力路线；只有用户要实际生成图片/视频时，才解析执行工作流。用户已有 API/界面工作流 → 按 `workflow-to-api.md` 分析并派生；用户没有 → **AI 直接使用随包工作流底料在任务目录内无头派生**，不得要求用户先回 ComfyUI 搭好再导出。Tela 路线用包内模板（`templates/tela/`），不向用户要任何工作流。
3. 成片意图一句话：这次要不要实际出片。
4. **结构参数（写第一个镜头、第一段提示词之前必须钉死）**：视点（客观 / 主观 / 混合）、每张参考图的角色、出场人物及各自是否入画、单段时长上限。任一项改动都意味着导演计划与全部提示词返工。用户给的约束词有歧义时，把自己的解读列成明确问题让用户裁决，不要默认。教训：先按「客观视点」写完 13 段提示词，用户改为「全程 POV、男主不出现」后全部重做。
5. **私有资料层（需要时确认，不默认启用）**："是否启用本地私有资料层（你的 LoRA 触发器 / 私有提示词写法 / 私人锚点图）？"用户说不用 → 跳过、不追问；用户给路径 → 按 `PRIVATE_LAYER.md` 校验 manifest 并按方向加载。**禁止擅自扫描磁盘找私有资料、禁止把私有内容写进仓库文件**。详见 `PRIVATE_LAYER.md`。
6. **执行引擎（进入可执行视频设计前就由 AI 定并锁定，不抛给用户）**：先读创作需求并提取必须满足的能力（普通 Ref2VA、源视频动作参考、单一任务内超过 15 秒的不中断镜头、跨 Job 音画 latent 延续、多节点后处理等），再结合本机能力门选择引擎与工作流。**任务能力匹配优先于引擎偏好**：普通生成可走 Tela-first；Tela 用 `windowed_long_video` 承担单一任务内的长镜头，跨 Job 同步音画延续或任意多节点后处理才显式选 ComfyUI 并派生续接分支、验证接线，不能先接受一个引擎再在构建期失败。用户明确指定引擎时照办，但显式 Tela 仍须过能力门；失败要说明缺哪项，不静默改引擎。只有安装下载、覆盖删除、创作结果的实质取舍才询问用户。引擎没定之前不下载、不安装任何东西。

**禁止**：未授权即扫描私人目录、下载或起生成服务。允许只读素材识别、元数据获取和任务分流。

**素材清点后的分析阶段（写提示词之前）**：若用户启用私有资料层或任务涉及 LoRA，必须按 `LORA_DECISION.md` 完成 LoRA 决策——从 `loras/` 目录下同名 json 读取用途/触发词/建议强度，生成候选清单，**经用户确认**后写入 `task/lora_decision.json`，未确认不得写进提示词。此步骤在剧本分析阶段完成（dance 段计划前 / drama `drama-director` 之前 / galgame 资产计划前），不得拖到提示词写成之后。

## P1 素材清点（一次性）

**提示词不是第一步**：写任何 `prompts/<段号>.md`（dance `segNN.md`，drama `jobNN.md`）之前，分析阶段必须把这些"前置准备"做完——① 素材元数据与权责映射（reference-map）；② 私有资料层（若启用）；③ **LoRA 决策（LORA_DECISION.md，同名 json + 用户确认）**；④ dance 的段计划 / drama 的 `task/drama/drama-plan.json`（v2）/ galgame 的路线节点；⑤ 工作流能力分析（若实际生成）；⑥ **提取影响提示词的能力需求（正式执行 DICI 发现/解析在构建前按当前阶段进行）**。**设计与素材权责未就绪之前不动笔写提示词**——教训：提示词写完后才发现要换 LoRA 或改风格锚点，整批返工。

- 一次性读完用户给的所有文件；时长/尺寸/格式等元数据自动读，不向用户索取。
- **用户没提供参考图时先问是否补图**（三路线通用）：按 `IMAGE_GEN.md` 提议 Qwen2.1 文生图/图生图生成角色或场景锚点图，用户同意才生成，产出回填 `reference-map.json` 作为图1 权威。需要成组角色/场景/道具或开场关键帧时，走 `skills/asset-art-director/SKILL.md` 做盘点、设计与三处登记，并用 `tools/asset_audit.py --strict` 验链。舞蹈路线默认依赖参考图做身份/动作锚定，**没图必须走这一步或明确记录"纯文字生成"风险**；短剧见 `novel-to-assets` 资产策略；互动小说走 `skills/galgame-director/references/asset-preparation.md` §0A 自有锚点流程（见该节）。
- **能力请求（DICI）**：导演设计时先明确硬需求与可选实现，实际构建前按 core/abstraction/README.md 完成全工程 discover、逐 Job context、resolve --project、decisions-check。纯设计/提示词不强制执行解析回执。`hard_blocked=true` 时不得继续编译或生成，必须先补能力、换实现或让用户裁决；不得把 `needs_derivation` 当成已满足，也不得把普通参考图写成硬首帧。
- 缺项列**一张清单**一次问齐，禁止挤牙膏式逐条追问。
- 工作流格式判定用 `USER_INPUT_GUIDE.md §0.5` 三秒判断法。
- **任务目录按 `PROJECT_SCAFFOLD.md` 一次性建全**（目录树、文件名、一键启动脚本、`task/build.py` 构建模板全部照抄）；此后任何阶段不得发明新文件名、新目录、新日志名。Tela 任务不需要 `extra_model_paths.yaml`。ComfyUI 启动前必须通过 `PROJECT_SCAFFOLD.md §4` 的模型路径硬门禁（构建期 lint + 启动期验证器 + 服务后 object_info）。
- **Tela 路线的环境确认（非阻塞状态机，见 `TELA_SETUP_GUIDE.md §9`）**：引擎定为 Tela 后可跑一次 `python tools/tela_env.py check`（只读，不下载）登记环境状态；`SETUP_REQUIRED` 只提示缺什么，**不阻断**剧本分析、舞蹈设计、镜头规划与 H3 提示词编写——不要在这里停下来问「是否下载」，更不要因用户未回答就停掉整条设计流程。把探针打印的 `tela_bin` / `tela_models` 写进 `task/build-config.json` 的 `execution_policy`（缺项先留空，不照抄机器路径）。缺权重只在**真正进入生成阶段**时阻断（`EXECUTION_BLOCKED`）；那时才展示清单与下载命令，未经明确同意不下载、不替换权重。

## P2 工作流分析 → 定制 API

按 `skills/python-script-generator/references/workflow-to-api.md` 执行。产物：`task/api-analysis.md` + 定制 `.api.json`（首段/续接/变体，落任务根目录）+ 模型清单（UNET/LoRA/CLIP/VAE）。**先看能力解析结果**：`task/capability-resolution.json` 的硬要求必须全部 `satisfied`（不能以 degraded 满足；用户明确变更目标后须重新决策与解析）；`blocked/unknown/needs_confirmation` 不得进入编译。`config generate` 会强制读取该文件：存在请求却没有 resolution、`hard_blocked` 或引擎不一致都直接失败，已选实现写入 `build-config.source.json`。**工程事实写完后先写模型方案**：按 `references/model-selection-policy.md` 为每个需要偏离默认的 Job 写 `task/model-plan.json`（`profile_id` + 硬需求 + 取舍），再跑 `python tools/model_plan.py check --plan task/model-plan.json --engine <引擎>`；`profile.base_mode` / `template_mode` 就是后面 `h3_mode` 与 Tela 模板的唯一依据。然后才用 `python scripts/h3av.py config generate <工程> --write` 生成 `task/build-config.json`（合同见 `skills/python-script-generator/references/build-config.md`；禁止复制 `examples` 或测试夹具）。`task/build.py` 是从 `templates/build.py` 原样复制的模板，禁止手改、禁止自造。API/project.json/execution-policy.json 全部由它生成，禁止手编。需要新增节点的定制（如续接链）由 AI 直接编辑 API 文件后落盘，构建只做复制、删节点、改输入值与静态校验。映射与 project.json 的写法先对照 `skills/workflow-adapter/SKILL.md` 的「Runner 行为合同」（assets 何时会触发生图、单槽与多槽映射、秒与帧、能力清单取值），不要靠读 Runner 源码临时确认。`build.py` 末尾必须调用 `tools/final_format.py`——违规即构建失败；`mode=drama` 时它会连带校验 `task/drama/drama-plan.json`（见 P3）。

**Tela 路线（`engine: "tela"`）没有工作流可分析，本阶段只写工程事实，然后运行 `config generate`**，规则见 `skills/python-script-generator/references/tela-engine.md`：按每段的 `generation_strategy.mode` / `job.h3_mode` 选包内模板——`ref2va` → `tela-video-ref2va.json`，`i2va` → `tela-video-i2va.json`，`l2va` → `tela-video-l2va.json`，`fl2va` → `tela-video-fl2va.json`；首尾帧需求走 `fl2va`，不能套 `ref2va`。生成器从 `templates/tela/profiles.json` 读 651 帧 / 27.125 s / windowed 600 s 工程防呆上限，并把 `workflows[].source` 写成 `skillpack://templates/tela/…`（配置里不带任何机器路径）。参数差异用 `set_inputs`（例如显卡不是 RTX 50 系时把 `checkpoint` 换成 INT4、`quant` 换成 `dit=w4a8,vae-video-dec=int8`），`output.align` 写 32；这些参数由生成器或明确配置提供，不靠抄示例。不产出 `task/api-analysis.md`。

**铁律**：必须全量读取工作流 JSON 再下结论（教训：只读 30 节点裁剪版误判「无续接」，完整 65 节点版有首段/续接双链）；有实质创作取舍或授权问题才向用户确认；只读分析不是另一个审批点。

## P3 锚定 → 切段 → 提示词

- 按根 SKILL.md 的 design / prompts 与命中专业 Skill 执行，产物落 task/ 与 prompts/。有音频才取拍点，先整体创作后切分。
- **开场英雄特写（可选）**：`features.opening_hero_keyframe: true` 时，先按 `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md` 写清开场功能、姿态/表情、物理机位、后续动作出口；有参考图保留身份重设计镜头，无参考图先建身份锚点。生成图必须在写提示词前登记到 `reference-map`（身份 `all` / 开场姿态 `job:S01` 两条权责）；`native_keyframe` 由构建期自动接成该 Job 的 `first_frame` 并移出普通参考槽，不要再手写一份；软参考才留在 `<Picture N>`。
- **图槽语义自检**：提示词里每句 `<Picture N> …` 必须与 reference-map 中该槽**实际文件**一致（教训：S01–S05 把清凉版图槽写成 `adds the target look: outerwear`，图与文矛盾）。Tela 的 `runtime_refs` 显式截帧也占一张 Picture，排在普通参考图之后；提交时以 `run.log` 里的 `Tela 输入：` 一行为准。
- **短剧（drama）先过导演规划**：`novel-to-assets` 出完资产与剧情节段后，走 `skills/drama-director/SKILL.md` 产出 `task/drama/drama-plan.json`（v2），**写完跑 `python scripts/h3av.py check --project . --stage design`**（合同 + JSON/字段/时间码格式，PASS 才算设计阶段完成）；不需要独立评审批准，也不需要 `status=approved` 才写提示词。教训：计划手写漏了花括号，13 段提示词全部写完跑格式检查才发现——所以先写计划、先过一次门禁。P0 规则：电影感优先于镜头密度，叙事完整性优先于信息覆盖率——一个 Job 可承载一个或多个真实镜头，`scenes[].prompt` 不写 `[Shot 2+]` 这种伪切点；装不下就拆段或推迟信息，不靠加速、缩短镜头或凭空加切点来压缩。固定机位、静默、慢节奏是合法导演方案。

## P4 确认门（停下等用户）

**生成前视觉分镜（按执行范围）**：执行范围以 `AGENT_ROUTE_GUIDE.md` 的「执行范围与图片预演边界」为准。`generate` 短剧与舞蹈/MV 在提示词复核通过并 `h3av build` 后、进入 `check --stage build` / `run` 前，按 `IMAGE_GEN.md` 经已注册图片引擎适配层自动完成全部计划镜头的专业分镜线稿、纯图拼版、机器检查与 `task/storyboard-preview.json` 自动登记；动作时刻按 `action_previsualization.status` 显式三态按需预演（`status: "required"` 才生成动作时刻静帧并写 `moments`/`delivery`；`status: "not_required"` 写 `reason` 且不生成；`status: "unresolved"` 不得进入编译/生成），不设固定关键帧/宫格数量；不设人工确认等待门禁，用户可随时在只读画布查看并决定是否提出局部返修。缺失、过期、丢镜、占位图或机器检查未通过由现有 build 合同与 Runner 阻断；可选人工反馈不参与门禁判定。视觉分镜是否进入 H3 由独立的 `keyframe_shots` 决定，不影响覆盖；`design_only` / `prompts` 不强制预演且不启动引擎；用户明确要求图片预览时按授权范围执行。Galgame 按场景/立绘需求；若任一业务的 Scene 显式声明 `action_previsualization`，动作预演与 `action_storyboard` 绑定合同对该业务生效。ENTRY/HERO/EXIT 只是内部选帧元数据，不是 H3 或图像语法；草稿不进入 reference-map、正式首尾帧或 Runner。图片预览授权不等于视频生成授权。

展示：段数与切点、每段一句概要、API 文件名与用途、模型清单；启用 `opening_hero_keyframe` 时另附开场图路径、它承担的身份/开场姿态权责、原生首帧还是普通软参考；短剧另附每个 Job 对应的镜头、时长与切点理由（来自 `task/drama/drama-plan.json`）。Tela 路线把「API 文件名与用途、模型清单」换成：引擎与通道（server / cli）、Tela 模板文件名及其与包内原件的差异、checkpoint / 量化 / LoRA 文件名。用户明确说「确认/可以生成」才进 P5；**沉默不算答复**；输出摘要 ≠ 授权执行。摘要末尾固定附一节**「还缺什么」**：逐项列出进 P5 之前仍缺的输入与需要用户裁决的解读（例如 ComfyUI 程序目录、tela 可执行文件与模型目录的位置、约束词的解读），每项写成明确的问题。试片（只跑某几段）在构建配置里用 `variants` 声明，启动时 `一键启动.bat --config project_<name>.json`；也可以直接给段范围参数（`--segments S01,S05` / `--from-seg S01 --to-seg S05`）。Runner 不询问运行选项；交互运行时由**启动器菜单**统一询问（工程文件 / 段范围 / 段间休息 / 完成后关机 / 画幅清晰度），选择转成 Runner 的 CLI 旗标传入（优先级仍是启动参数 > project.json runtime > 包默认），除清晰度外全部回车 = 跟随工程配置；清晰度菜单回车 = **0.8MP**（选 2 才跟随工程配置）；`--silent`/`--no-interactive` 跳过菜单。**引擎不在启动器菜单里问**：新工程由 AI 在 P1 按创作需求完成能力匹配并写入配置，启动器只按已定的引擎执行。

## P5 启动（唯一授权点）

启动只有一条路径：**任务根目录的 `一键启动.bat` → `start_gen.ps1` → 引擎服务 + Runner**（ComfyUI 是 `main.py --server`；Tela 是 `tela serve`，或 `tela_transport=cli` 时不拉服务）。用户自己双击它；agent 代跑长任务直接调用 CLI `h3av project run <项目>` 或 `h3av run --project <项目>`：非交互环境（agent/管道/无 TTY）默认自动用系统级 detached 进程运行并立即返回（显式 `--detach` 可强制，`--wait` 可强制前台），日志写任务根 `run.log`、pid 写 `run.pid`，不依赖工具是否支持后台任务；启动器同样支持 `--detach --silent`。不得用工具自带的会话绑定后台任务（如 `run_in_background`）承载跨轮次生成。运行中先用 `run.pid` / 日志 / `/queue` 确认已有进程，禁止重复启动。不另写等价命令、不手工拼 Popen、不单独拉服务。引擎只认 **`project.json` 的 `engine`（唯一运行权威）**；启动器传的 `--engine` 只能与它相同，Runner 发现不一致直接 fail-fast。项目锁定后不得切换引擎；要换引擎必须新建项目、重做能力分析与导演设计。新工程缺 `engine` 时，先由 AI 在 P1 完成能力确认并写死，不由启动器猜测或默认。

任务目录的这两个脚本在 P1 从 `templates/一键启动.bat` 与 `templates/start_gen.ps1` **原样复制**；模板更新时同步覆盖任务副本。模板负责服务发现、venv 选择、`--extra-model-paths-config`、Tela 可执行文件发现、health 轮询与 Runner 调用，脚本内已有的逻辑不在 P5 重做。

启动步骤：清掉 `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY/all_proxy`（本机代理污染 Runner 请求）→ 执行 `一键启动.bat`（用户双击走窗口绑定；agent 代跑加 `--detach --silent`，试片加 `--config project_<name>.json`）→ 读模板播报：`ComfyUI 进程 pid=...`（Tela 引擎是 `tela serve 进程 pid=...`）→ `服务就绪（约 Ns）` → Runner 实时进度（detached 模式在 `run.log`）→ `Runner 退出码=N`。agent 代跑必须用 `--detach` 让服务和 Runner 活在独立于对话会话的系统进程里，轮次结束后继续跑；下一轮只读 `run.pid`、`run.log`、`segments/` 与 `/queue` 续看，不重复提交。用户双击时脚本自己管理生命周期（关窗即停）。禁止用工具自带的会话绑定后台任务跑跨轮次长任务。

`--silent` 只用于 agent 代跑，用户双击入口不带它；它同时让启动器不询问运行选项，直接用 `project.json` 的 `engine`；没有声明时由 AI 先确认并补写，不由启动器默认成 ComfyUI。Runner 有起始段 / 段范围 / 段间休息 / 完成后关机这些**运行参数**，但**不弹交互询问**——要么写命令行参数，要么写进 `project.json` 的 `runtime` 块（优先级：启动参数 > 配置 > 包默认）。

**首次用某个引擎出片时先试片**：用 `variants` 只跑一段，确认显存够、画面与提示词编号对得上，再跑全片。

**Tela 长视频窗口合同（P5 起效，不可关）**：`TELA_LONG_VIDEO_POLICY` —— 不再把 15 秒当所有引擎的导演上限。Tela single_pass ≤651 帧（约 27.1 s）；更长或显式要求时走 `windowed_long_video`，窗口数由构建期按 `17j+5` 网格、overlap 与总帧数计算，写进段级 `window_plan.expected_windows`。窗口参数随每个 Job 追加到 `tela render`（`--window-frames / --window-overlap / --window-blend / --window-rope`）；HTTP `tela serve` 的请求级 `window_*` 会被忽略，所以 windowed 第一阶段只走 CLI。运行期读日志 `windows=N` 必须等于预期值，不一致即中止并把该段产物移出正式路径。显存预算只选工作流/权重档；OOM 原样报给用户，不允许为了过显存自动改窗口计划、缩时长或降分辨率。

## P6 监控与中途修复

- 常规监控只看 `run.log` 尾部 + `/queue` 计数（running/pending），不做多余验证、不反复 --check。Tela 引擎没有 `/queue`：进度看 `run.log` 里的 `tela进度 <任务号> <状态> <百分比>%`（或 `GET /v1/videos/{id}`），服务侧的问题看任务目录的 `tela-server.log`。
- **中途修提示词的标准窗口**：等当前段落盘（`segments/` 出文件）、下一段刚提交的瞬间 → 停 Runner → 改该段的 `prompts/<段号>.md` → 重跑 `task/build.py` 重建 `project.json` → 重启 Runner（状态机自动跳过已完成段）。禁止在段生成中途改 project.json，禁止直接手编 project.json。

## P7 收尾

- 停止约定按引擎：ComfyUI 是 `POST /interrupt` + `POST /queue {"clear":true}`（不是 DELETE /queue）；Tela 是停 Runner → 对还在排队的任务 `DELETE /v1/videos/{id}`（执行中的 Tela 拒绝删除，等它结束）→ 关掉启动窗口（启动器会收掉自己拉起的 `tela serve`；`tela serve` 是别处起的由用户自己收）。
- 中断后重跑：两个引擎都直接重跑同一条命令，状态机自动跳过已完成段。Tela 的 `server` 通道下，等待超时的段若任务仍在服务端会被直接取回而不是重新提交；渲染失败的段：交互重跑自动重试（用户启动即重跑意图），agent 代跑需 `--retry-failed`。
- 清理范围只限本任务产物：`segments/*.mp4`、`.run_state.json`、当次原始输出；**旧文件一律不动**。
- 交付说明里的时长口径固定一句：提示词段长、音频切片长度、H3 出片长度（`frames/24`，17k+5 网格）三个秒数天然有 0.2–0.5 s 级差异，**正常、已接受、不修不裁不校验**，不要写成“已知问题/限制”，也不要反复向用户解释（细则见 `skills/python-script-generator/references/tela-engine.md` §9.4.1）。
- Tela 收尾核对 `run.log` 按 `expected_windows` 分口径，不再一律要求 `单窗已验证`：
  - `expected_windows > 1`（`windowed_long_video`）：日志 `windows=N` 必须等于 `expected_windows`；没有 `windows=` 记录、或出现 `*.multiwindow.mp4`，该段为 `UNVERIFIED`，不得计入交付。
  - `expected_windows = 1`（`single_pass`）：日志没有 `windows=` 是正常单次采样，按 PASS 计入交付；不要求 `单窗已验证` 标记。
- 本次若改了 skill 文件：在源仓库提交并推送 origin/main（用户要求 skill 与 git 实时同源）。
- **提交前逐项核对 `git status --short`**：只提交本轮预期清单里的文件，按显式路径 `git add`。临时脚本、补丁、验证脚本、诊断报告，以及用户的原始剧本、台词、字幕，都是任务资料，一律放会话工作区，**不得落在仓库目录里**；来历不明的改动（其他会话的）不并入，单独说明。skill 只吸收从任务里得出的规则。

## 全阶段 Token 纪律

1. 执行确认与交付注明实际 API 工作流名与模型文件名；Tela 路线带 Tela 模板名与 checkpoint / 量化 / LoRA 文件名。
2. 复用仍有效的产物，来源变化时按依赖重检，保留阶段门禁。
3. 找不到的信息先问，不发散搜索；每次工具调用前自问「这一步的产出会被哪个阶段消费」，没有答案就不调用。

