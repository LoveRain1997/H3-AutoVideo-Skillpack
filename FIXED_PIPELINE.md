# FIXED_PIPELINE —— 固定执行流水线（防发散、省 token，强制）

> 本文件规定 H3 视频/短剧任务从开场到收尾的**固定步骤**。每阶段只做该阶段的事、只读列出的文件；不确定就问用户。与 `AGENT_START_HERE.md` 冲突时以更严格的为准。目录结构与文件命名以 `PROJECT_SCAFFOLD.md` 为唯一来源。

## 总原则

- **单向推进**：上一阶段产物未确认不进下一阶段；返工只回指定阶段，不重做全部。
- **信息获取优先级**：问用户 > 查本包文档 > 翻历史会话。翻历史会话 jsonl 是最后手段且必须先说明理由（教训：为找服务启动命令翻数百行历史，全是无用功——命令早已固化在 `cf-server-bootstrap.md`）。
- **禁止自行找素材**：参考图/工作流/音频路径未明确给出时，直接问用户要文件地址，禁止扫描磁盘、翻历史任务、从旧项目里挑。

## P0 开场（1 轮对话内完成）

一次问齐下面五项。**条件门只免第 2 项里的工作流**：第 1、3、4、5 项，在「只要提示词」「只要设计」的路线同样必问。
1. **素材**：音频 + 歌词/SRT；参考图逐张说明用途，并要具体文件的完整路径（确认门：路径不得自行猜测，用户只说「图1 是女主」也要问「图1 是哪个文件」）。
2. **工作流或 API 文件（条件门）**：先由 intent-router 判断任务类型。`image_only` / 只要提示词 / 视频反推的设计阶段 / Galgame 纯文本 → **不索取工作流**，直接进入对应能力路线；只有用户要实际生成图片/视频时，才索取对应工作流（API 格式优先，界面版也可），给不出 → 问完整路径，到此为止。禁止对分析类任务索要工作流。
3. 成片意图一句话：这次要不要实际出片。
4. **结构参数（写第一个镜头、第一段提示词之前必须钉死）**：视点（客观 / 主观 / 混合）、每张参考图的角色、出场人物及各自是否入画、单段时长上限。任一项改动都意味着导演计划与全部提示词返工。用户给的约束词有歧义时，把自己的解读列成明确问题让用户裁决，不要默认。教训：先按「客观视点」写完 13 段提示词，用户改为「全程 POV、男主不出现」后全部重做。
5. **私有资料层（每次必问，不默认启用）**："是否启用本地私有资料层（你的 LoRA 触发器 / 私有提示词写法 / 私人锚点图）？"用户说不用 → 跳过、不追问；用户给路径 → 按 `PRIVATE_LAYER.md` 校验 manifest 并按方向加载。**禁止擅自扫描磁盘找私有资料、禁止把私有内容写进仓库文件**。详见 `PRIVATE_LAYER.md`。

**禁止**：P0 阶段开始任何分析、读库、找图、起服务。

**素材清点后的分析阶段（写提示词之前）**：若用户启用私有资料层或任务涉及 LoRA，必须按 `LORA_DECISION.md` 完成 LoRA 决策——从 `loras/` 目录下同名 json 读取用途/触发词/建议强度，生成候选清单，**经用户确认**后写入 `task/lora_decision.json`，未确认不得写进提示词。此步骤在剧本分析阶段完成（dance 段计划前 / drama SD1 前 / galgame 资产计划前），不得拖到提示词写成之后。

## P1 素材清点（一次性）

**提示词不是第一步**：写任何 `prompts/segNN.md` 之前，分析阶段必须把这些"前置准备"做完——① 素材元数据与权责映射（reference-map）；② 私有资料层（若启用）；③ **LoRA 决策（LORA_DECISION.md，同名 json + 用户确认）**；④ dance 的段计划 / drama 的 `director_plan.json`（SD1–SD6）/ galgame 的路线节点；⑤ 工作流能力分析（若实际生成）。**准备好之前不动笔写提示词**——教训：提示词写完后才发现要换 LoRA 或改风格锚点，整批返工。

- 一次性读完用户给的所有文件；时长/尺寸/格式等元数据自动读，不向用户索取。
- **用户没提供参考图时先问是否补图**（三路线通用）：按 `IMAGE_GEN.md` 提议 Qwen2.1 文生图/图生图生成角色或场景锚点图，用户同意才生成，产出回填 `reference-map.json` 作为图1 权威。舞蹈路线默认依赖参考图做身份/动作锚定，**没图必须走这一步或明确记录"纯文字生成"风险**；短剧见 `novel-to-assets` 资产策略；互动小说走 `galgame-director` §0A 自有锚点流程（见该节）。
- 缺项列**一张清单**一次问齐，禁止挤牙膏式逐条追问。
- 工作流格式判定用 `USER_INPUT_GUIDE.md §0.5` 三秒判断法。
- **任务目录按 `PROJECT_SCAFFOLD.md` 一次性建全**（目录树、文件名、一键启动脚本、`task/build.py` 构建模板全部照抄）；此后任何阶段不得发明新文件名、新目录、新日志名。

## P2 工作流分析 → 定制 API

按 `skills/python-script-generator/references/workflow-to-api.md` 执行。产物：`task/api-analysis.md` + 定制 `.api.json`（首段/续接/变体，落任务根目录）+ 模型清单（UNET/LoRA/CLIP/VAE）。构建配置一律写 `task/build-config.json`（契约见 `skills/python-script-generator/references/build-config.md`，三种模式各有一份示例在 `examples/build-config.*.example.json`）；`task/build.py` 是从 `templates/build.py` 原样复制的模板，禁止手改、禁止自造。API/project.json/execution-policy.json 全部由它生成，禁止手编。需要新增节点的定制（如续接链）由 AI 直接编辑 API 文件后落盘，构建只做复制、删节点、改输入值与静态校验。映射与 project.json 的写法先对照 `skills/workflow-adapter/SKILL.md` 的「Runner 行为契约」（assets 何时会触发生图、单槽与多槽映射、秒与帧、能力清单取值），不要靠读 Runner 源码临时确认。`build.py` 末尾必须调用 `tools/validate_prompts.py`——违规即构建失败；`mode=drama` 时它会连带校验 `task/director_plan.json`（见 P3）。

**铁律**：必须全量读取工作流 JSON 再下结论（教训：只读 30 节点裁剪版误判「无续接」，完整 65 节点版有首段/续接双链）；分析结果先给用户确认再进 P3。

## P3 锚定 → 切段 → 提示词

- 按 `AGENT_START_HERE.md` 一~四章（G1–G8）执行，产物落 `task/` 与 `prompts/`。
- **图槽语义自检**：提示词里每句 `<Picture N> …` 必须与 reference-map 中该槽**实际文件**一致（教训：S01–S05 把清凉版图槽写成 `adds the target look: outerwear`，图与文矛盾）。
- **短剧（drama）先过导演规划**：`novel-to-assets` 出完资产与剧情节段后，必须走 `skills/drama-director/SKILL.md` 的 SD1–SD6，产出 `task/director_plan.json`，先做导演评审 10 项，**计划落盘后立即跑 `python tools/validate_drama_plan.py check task/director_plan.json`**（此时 project.json 还不存在，不带 `--project`），通过前 `status` 只能是 `review`；校验通过、`status` 落为 `final` 之后才进入逐 Job 提示词。教训：计划手写漏了一个花括号，13 段提示词全部写完跑构建时才发现。P0 规则：电影感优先于镜头密度，叙事完整性优先于信息覆盖率——一个 Job 只承载一个真实镜头，`scenes[].prompt` 不写 `[Shot 2+]`；装不下就拆段或推迟信息，不靠加速、缩短镜头或凭空加切点来压缩。

## P4 确认门（停下等用户）

展示：段数与切点、每段一句概要、API 文件名与用途、模型清单；短剧另附每个 Job 对应的镜头、时长与切点理由（来自 `task/director_plan.json`）。用户明确说「确认/可以生成」才进 P5；**沉默不算答复**；输出摘要 ≠ 授权执行。摘要末尾固定附一节**「还缺什么」**：逐项列出进 P5 之前仍缺的输入与需要用户裁决的解读（例如 ComfyUI 程序目录、约束词的解读），每项写成明确的问题。试片（只跑某几段）在构建配置里用 `variants` 声明，启动时 `一键启动.bat --config project_<name>.json`；Runner 没有起始段参数，也不询问运行选项。

## P5 启动（唯一授权点）

- **用户双击入口 = 任务根目录的 `一键启动.bat`**（模板见 `PROJECT_SCAFFOLD.md §4`）；agent 代跑时执行等价命令，行为一致：清代理 → 用 `cf-server-bootstrap.md` 三段式的纯 serve 模式（`main.py --disable-auto-launch`，不弹 UI）拉起 → 跑 `run_all.py`。输出照模板原样：`ComfyUI pid=...` → `SERVER READY after ~Ns` → Runner 实时进度 → `runner exit=N`，禁止自创其他播报格式。
- **`--silent` 只给 agent 代跑用**（静默 = 无交互，AI 专用）：用户双击的脚本禁止带 `--silent`，走正常交互模式（显式 `--base-url` 已消除服务发现的交互等待，不会卡住）。启动入口把参数原样透传给 Runner（bat 的 `%*`、ps1 的 `$args`）：`一键启动.bat --config <工程文件>` 跑试片变体；`--silent` 仅供 agent 代跑。统一包 Runner 没有起始段、段间休息、完成后关机这类运行选项询问，不要等它问。
- agent 会话内代跑时**服务 + Runner 放进同一个后台任务托管**（教训：孤立的 DETACHED 服务进程会被会话中断连带杀掉；用户自己双击的 bat 不受此限）。
- 全程清掉 `HTTP_PROXY/HTTPS_PROXY/ALL_PROXY/all_proxy`（本机代理指向不通地址，污染 Runner 网络请求）。
- **禁止自造启动脚本**（教训：`_boot_server.py` 事件）；启动参数以 `cf-server-bootstrap.md` 与一键启动模板为唯一来源。用户入口 = 双击 `一键启动.bat`：服务用 `-NoNewWindow` 绑定窗口，关窗/Ctrl+C 全停，不设单独停止脚本；agent 代跑才需要同任务托管（孤立的 DETACHED 服务会被会话中断连带杀掉）。

## P6 监控与中途修复

- 常规监控只看 `run.log` 尾部 + `/queue` 计数（running/pending），不做多余验证、不反复 --check。
- **中途修提示词的标准窗口**：等当前段落盘（`segments/` 出文件）、下一段刚提交的瞬间 → 停 Runner → 改 `prompts/segNN.md` → 重跑 `task/build.py` 重建 `project.json` → 重启 Runner（状态机自动跳过已完成段）。禁止在段生成中途改 project.json，禁止直接手编 project.json。

## P7 收尾

- 停止契约：`POST /interrupt` + `POST /queue {"clear":true}`（不是 DELETE /queue）。
- 清理范围只限本任务产物：`segments/*.mp4`、`.run_state.json`、当次原始输出；**旧文件一律不动**。
- 本次若改了 skill 文件：在源仓库提交并推送 origin/main（用户要求 skill 与 git 实时同源）。
- **提交前逐项核对 `git status --short`**：只提交本轮预期清单里的文件，按显式路径 `git add`。临时脚本、补丁、验证脚本、诊断报告，以及用户的原始剧本、台词、字幕，都是任务资料，一律放会话工作区，**不得落在仓库目录里**；来历不明的改动（其他会话的）不并入，单独说明。skill 只吸收从任务里得出的规则。

## 全阶段 Token 纪律

1. 每轮回复带上当前 API 工作流名与模型文件名（用户实锤要求）。
2. 已确认过的产物不重复校验。
3. 找不到的信息先问，不发散搜索；每次工具调用前自问「这一步的产出会被哪个阶段消费」，没有答案就不调用。
