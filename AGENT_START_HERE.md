# AGENT START HERE —— 每次任务的首读入口（强制）

**本文件是整个 Skillpack 的唯一入口。任何舞蹈/短剧/动作迁移/Galgame 任务，AI 必须先读完本文件再动手。**

根 `SKILL.md` 的职责是能力总览；本文件负责规定「AI 如何读、如何引用、如何证明自己真的用了知识」。两者冲突时以本文件为准。

> **任务分流（强制，先于一切）**：读完本文件后**第一步调用 `skills/intent-router/SKILL.md` 判定任务类型**，再按下方「一、任务路线」进入对应路线。G0–G8 **只适用于舞蹈创作**（motion_transfer 的设计阶段部分借用），不是所有任务的通用流程。禁止把任意任务塞进 G0–G8。
>
> **项目工作区（P0，先于一切素材分析，强制）**：判定意图后立即按 `PROJECT_WORKSPACE.md` 完成工作区识别/新建/沿用与确认（W0–W3，工具 `tools/project_workspace.py`）——`project.manifest.json` 落盘并经用户确认前，禁止分析媒体、生成提示词、写配置或运行脚本。禁止把共享输入目录、ComfyUI input/、下载目录或历史任务目录当成当前项目工作区；`comfy_input_dir` 是运行实例属性（留空 = 工程目录下的 `input`），启动前探针校验。

> **LoRA 决策（剧本分析阶段，提示词之前）**：用户启用私有资料层或任务涉及 LoRA 时，按 `LORA_DECISION.md` 从 `loras/` 目录的**同名 json** 读取每个 LoRA 的用途/触发词/建议强度（不凭文件名猜），生成候选清单交用户确认，确认后才写进 `task/lora_decision.json` 与提示词。dance 在段计划前、drama 在 SD1 前、galgame 在资产计划前完成；**未经确认不得使用任何 LoRA 效果**。工作流内建的 LoRA 开关另按 `per-segment-api.md` 分析。
>
> **私有资料层（P0 每次必问）**：开场必须问用户是否启用本地私有资料层（LoRA 触发器 / 私有提示词写法 / 私人锚点图）。用户说"没有/不用"就跳过、不追问；给了路径则按 `PRIVATE_LAYER.md` 协议加载——按 intent-router 判定的方向只取对应条目，作为"用户私有权威"参与深层 H3 提示词生成（优先级低于用户当场指令），**禁止把私有内容写进仓库文件**。建立方法见 `templates/private-layer/README.md`。
>
> **排障手册（遇错先读）**：`TROUBLESHOOTING.md` 收录所有真实踩坑（HTTP 400 模型列表空、GBK 崩溃、PS 格式符、状态机卡死、目录硬编码等），按"现象/根因/对策"查，禁止翻历史会话找命令。**命令本身没跑起来**（工具报沙箱或文件权限错误、不是脚本报错）属于环境问题：走 `diagnose-windows-sandbox-acl` 修复后重跑原命令，不允许因此跳过校验继续（教训：校验被沙箱挡住后跳过，那一轮产物实际未校验）。
>
> **新手安装引导（环境缺失时强制触发）**：用户是第一次用、说"不懂怎么装"、或本机找不到 ComfyUI / 缺 H3 插件 / 缺模型时，**必须读 `COMFYUI_SETUP_GUIDE.md` 并按步骤引导**——里面有从零安装、4 个第三方插件、7 个模型（含准确下载地址）与工作流导出的完整流程。随包默认工作流按路线分：**舞蹈** `templates/dance-default-workflow/`（UNET `minimax_h3_hybrid_fl2va_ref2va_b25-49-int8`）、**短剧** `templates/drama-default-workflow/`（UNET `Cobijada_H3_Hybrid...`）、**图片** `templates/qwen21-image/`（见 `IMAGE_GEN.md`）。禁止只说"请自行安装"或丢一个 GitHub 首页。首次介绍本 skill 给新用户时，主动提一句这份教程的存在。
>
> **执行引擎（ComfyUI 或 Tela，只要实际出片就先定）**：视频可以由两种引擎执行。**ComfyUI**：用户自带 API 工作流，AI 分析后写映射（本文件其余各节说的"工作流"都是指它）。**Tela**：MiniMax-H3 的原生引擎，不经过 ComfyUI、不需要用户给工作流——AI 改用包内模板 `templates/tela/`，Runner 直连引擎；规则见 `skills/python-script-generator/references/tela-engine.md`，安装与权重见 `TELA_SETUP_GUIDE.md`。判定顺序：用户指定 > 本机只装了一种就用那种（Tela 用只读探针 `python tools/tela_env.py check` 探测）> 都没有或都有则列出两种的准备成本让用户选。段计划、提示词、参考图权责、构建配置、Runner、一键启动在两种引擎下完全相同；Galgame 生图与 `tools/gen_image.py` 只走 ComfyUI。Tela 的下载同样要过确认门：探针出的缺失清单给用户看、明确同意后才下载，**不提供也不允许自动安装**。
>
> **用户输入分类（给路径或粘贴内容时）**：用户给本地路径或直接粘贴内容（提示词写法/触发词/规则/报错）时，按 `PRIVATE_LAYER.md §6` 先分类——**只对该用户成立的存本地私有层（永不进 git），对所有项目成立的才改 skill**（走既有确认门）。拿不准就问一句"只给你自己用还是写进 skill"，默认按本地私有处理；一次输入含两类就拆开分别确认。
>
> **自动安装的确认门（不可跳过）**：安装/下载必须先跑 `tools/setup_comfyui.py plan` 出缺失清单 → **把清单给用户看并明确问"是否安装这些（约 XX GB）？"** → 用户明确同意后才 `apply --plan ... --confirmed`。没有确认就下载/安装 = 违规；AI 不得自己加 `--confirmed`。**能力集用 `--preset` 选**：`h3` 视频 / `qwen-image` 图生成 / `all`。
>
> **补图能力（用户没给图时主动提）**：舞蹈/短剧/互动小说的资产阶段用户**没有提供参考图**时，主动提议用随包 Qwen2.1 工作流补图（图生图/文生图，完整能力见 `IMAGE_GEN.md`）——先问用户，同意才生成。用户给了图则不启用。图生图时提示词用「图1/图2」指代参考图。
>
> **ComfyUI 服务（仅真正提交生成时）**：**只有用户要求实际提交图片/视频生成任务时**才检查/启动 ComfyUI。只要反推报告、H3 提示词、编舞/运镜设计、图片分析、Galgame 纯文本 → **一律不碰服务**。需要时按 `skills/python-script-generator/references/cf-server-bootstrap.md` 三段式处理——检查在线 → **扫描本机含 `main.py` 的目录**（`COMFYUI_DIR` → 各盘候选 → 有限递归，禁止硬编码路径）以纯 server 模式拉起 → 仍失败才提示手动启动。停止时 `POST /interrupt` + `POST /queue {"clear":true}`。
>
> **Tela 服务（引擎是 Tela 且真正提交生成时）**：同样只在真正提交时才碰。服务是 `tela serve`（HTTP，缺省端口 8765），由任务目录的一键启动脚本代为拉起、绑定启动窗口，AI 不手工拼命令拉服务；本机没有 `tela` 或缺权重时按 `TELA_SETUP_GUIDE.md` 引导（先 `python tools/tela_env.py check` 出清单，用户确认后才下载）。停止时停 Runner、删除还在排队的任务（`DELETE /v1/videos/{id}`；执行中的删不掉），再关启动窗口。ComfyUI 的 `/interrupt`、`/queue` 对 Tela 不适用。

> **一段一 API（仅实际生成视频时）**：只有用户要求真正提交视频生成时才做工作流 API 分析；只做提示词/编舞/设计、只要反推报告的任务**跳过本项**。需要时：不同段可用不同 API（`scenes[].video_workflow`/`video_map`），按输入槽位数与特殊能力选择，并列出 bool 开关意图与 LoRA 分类（加速类保留、特效类问用户是否关闭）；规则见 `skills/python-script-generator/references/per-segment-api.md`。Tela 路线没有这一步：不同段用到的参数差异（例如动作引导段的 `audio`）用 `workflows[]` 的 `set_inputs` 另存一份模板副本，再按段指定 `video_workflow`，不分析工作流。

> **固定执行流水线（仅视频执行任务）**：需要实际生成图片/视频时，按 `FIXED_PIPELINE.md` 的 P0–P7 推进——每阶段只做该阶段的事、只读列出的文件；不确定直接问用户，禁止翻历史会话找文件/命令、禁止扫描磁盘找素材、禁止自造启动脚本或构建脚本（`task/build.py` 是 `templates/build.py` 的原样副本，AI 只写 `task/build-config.json`）。P0 的工作流 API 是**条件门**：分析/只要提示词/视频反推设计阶段不索取。**条件门只免工作流这一项**：P0 的素材路径、成片意图与结构参数在任何路线都必问（见下方「开工前必须钉死的结构参数」）；要实际出片时还必问执行引擎（ComfyUI / Tela，见上方「执行引擎」）。
>
> **目录与文件名固化（执行路线建全，其余路线用最小骨架）**：**只有进入视频生成执行时**才按 `PROJECT_SCAFFOLD.md` 建任务目录树、`project.json`（`task/build.py` 产物，永不手编；`task/build.py` 本身是从 `templates/build.py` 原样复制的模板）、一键启动脚本；任何阶段不得发明新文件名/新目录/新日志名；不设单独停止脚本（服务生命周期绑定启动窗口）。`image_only` 只出分析报告、`galgame` 用 `galgame.json` + launcher、**均不建 project.json 目录树**；反推/只要提示词的任务不建 project.json、不复制 Runner 与启动脚本，但**任务目录名与 `prompts/segNN.md` 从第一个产物起就按 `PROJECT_SCAFFOLD.md §0` 的最小骨架**，进入执行路线时只补文件、不迁移。

> **开工前必须钉死的结构参数**：视点（客观 / 主观 / 混合）、每张参考图的角色、出场人物及各自是否入画、单段时长上限、是否实际出片。这些任一项改动都意味着导演计划与全部提示词返工，必须在写第一个镜头或第一段提示词前向用户确认；用户给的约束词有歧义时（例如「男主不出现」是否允许第一人称的手入画），把自己的解读列成明确问题。教训：先按「客观视点」写完 13 段提示词，用户改为「全程 POV」后导演计划与全部提示词重做。

> **路线终点告知义务**：任何一条路线交付完（提示词、编舞设计、反推报告、分析报告），末尾必须有一节「进入下一阶段还缺什么」，逐项列出还缺的输入以及它解锁的阶段，并写成明确的问题等用户回答；禁止用「校准点」「待确认」之类的清单代替提问。教训：三集提示词交付后只列了「待确认」，没说出片还缺工作流、参考图路径与 project.json，用户只能反问「为什么没输出启动脚本」；用户四次说「图1 是女主」，没有一次被问「图1 是哪个文件」。

## 一、任务路线（先分流，再进对应路线）

```
AGENT_START_HERE → intent-router 判定任务类型
   ├─ dance          → G0–G8 舞蹈创作（下方总流程）
   ├─ motion_transfer→ video-reverse 取证 → 复述确认门 → 分段 → H3 →（出片时才需工作流）
   ├─ drama          → novel-to-assets（角色/场景/道具 + 剧情节段）→ drama-director（SD1–SD6 镜头设计）→ 逐 Job H3
   ├─ image_only     → 图片视觉分析 → 按需调用 reference-mapper；不编舞、不出 H3、不生成
   └─ galgame        → GALGAME_MODE.md + galgame-director/runtime → galgame.json + launcher
                        （不写 project.json、不调 run_all.py、不进 G0–G8）
   ↓
共享交付层：工作流分析或 Tela 模板选择（按需）→ 引擎服务启动（按需）→ Runner 执行（按需）→ 成片/交付
```

**每条路线有独立质量门**：dance 用质量门+合规审核；motion_transfer 用 §4 七铁律+复述确认门；drama 用资产契约 + 导演评审 10 项（`task/director_plan.json` 须过 `tools/validate_drama_plan.py`，**计划落盘后立即校验，通过前 `status` 只能是 `review`**）；image_only 只做分析不审核编舞；galgame 用 GALGAME_MODE 的门禁。**禁止跨路线套用 G0–G8 产物清单**。

### 舞蹈路线总流程（不可跳过、不可乱序）

```
读取来源 → 定位原文 → 比较候选 → 选择方案 → 展开执行细节 → 通过质量门 → 编译最终提示词
```

舞蹈路线对应产物（全部落盘到 `task/`，缺一不可进入 H3 提示词）：

| 阶段 | 必读文件 | 必交产物 |
|---|---|---|
| G0 素材清点 | `USER_INPUT_GUIDE.md` §0.5 + §2 | 素材清单；**仅实际生成视频时**才含工作流 API 格式核验（只做提示词/设计的舞蹈任务跳过） |
| G1 知识索引 | `references/KNOWLEDGE_SOURCE_INDEX.md` | 已读文件列表（写入 knowledge_trace） |
| G2 引用权责 | `skills/reference-mapper/SKILL.md` | `task/reference-map.json` |
| G3 原文定位 | `references/source-library/dance-motion-chain-h3-Rev1.14.md` 等 | 条目编号 + 来源曲（写入 knowledge_trace） |
| G4 候选比较 | 动作库 / 运镜库 / 成品范本 | ≥2 个真实候选 + 选择理由（写入 knowledge_trace） |
| G5 结构展开 | `skills/dance-choreography/SKILL.md` 十要素 | `task/choreography.json`、`task/camera-plan.json`、`task/segment-plan.json` |
| G6 质量门 | `references/quality-gates.md` G0–G8 | 逐项 pass/fail，失败写明退回阶段 |
| G7 合规审核 | `DANCE_PROMPT_COMPLIANCE_AUDIT.md` 10 项 | `task/prompt_audit.json` |
| G8 编译 | `skills/h3-multimodal-prompt/SKILL.md` | H3 PROMPT（只在这最后一步产生） |

**禁止**：跳过 G1–G7 直接写 H3 PROMPT；用摘要冒充原文；声称"参考了动作库"却给不出条目编号。

### 短剧路线总流程（不可跳过、不可乱序）

> **P0 规则：电影感优先于镜头密度，叙事完整性优先于信息覆盖率。** 镜头数由戏剧事件决定，不由剧本字数决定；不是每 15s 都要一个小高潮。

`skills/drama-director/SKILL.md` 是剧本分析与镜头生成之间的独立规划层。短剧不是「绝不出分镜」，而是**不出图像分镜、必出文字版镜头设计**。三个概念分开：戏剧场景（Scene）、镜头（Shot）、生成任务（Job，≤15s）。**一个 Job 只承载一个真实镜头；15 秒是生成容量，不是剪辑指标**——装不下就在戏剧节点拆段或推迟次要信息，不加速、不缩短镜头、不加切点。

```
读取剧情节段 → 戏剧节拍 → 空间与人物调度 → 片型 → 镜头设计 → 时间预算与分段 → 逐 Job 提示词
```

| 阶段 | 必读文件 | 必交产物（写入 `task/director_plan.json`） |
|---|---|---|
| SD0.5 剧本节奏与画面感 | 剧本或字幕（已有则先按诊断方法量一遍，脚本与原始剧本留在会话工作区）；`skills/drama-director/references/script-craft.md` | 无对白段里的可见事件、台词一句一事、地点时间交给画面 |
| SD1 戏剧节拍分析 | 剧情节段（novel-to-assets） | 每场戏的事件 / 冲突 / 各方目标 / 情绪转折 / 信息揭示 / 权力变化 |
| SD2 空间与人物调度 | `skills/drama-director/references/decision-cards.md` DC-03～DC-07 | 空间图、初始站位、视线、轴线、每一步移动的含义、前景与道具 |
| SD3 导演语法选择 | `references/film-type-state-machine.md`、决策卡 DC-01 | 片型（一镜到底 / 静与爆 / 快剪 / 对话戏）+ 理由 + 被否方案 |
| SD4 摄影与剪辑设计 | 决策卡；按导演意图只读 `references/source-library/lapian-research/01_拍摄技巧总纲.md` 对应分组 | 每镜的戏剧动机、运镜动机、景别、机位、切点理由、删镜测试 |
| SD5 时间预算与分段 | `config/shortdrama-defaults.json` 的 `director` 块 | 容量五项、Job 表、交接状态 |
| SD6 执行与连续性检查 | `skills/h3-multimodal-prompt/SKILL.md` §9 | 导演评审 10 项全过，`python tools/validate_drama_plan.py check task/director_plan.json --project project.json` 通过 |

导演规则的读法（有界阅读，不灌提示词）：必读 24 张决策卡 → 由 SD1 得出 1–3 个导演意图 → 只读总纲对应分组的行段（`python tools/validate_drama_plan.py find <关键词>` 可检索）→ 每场选用不超过 6 条并记下 `rule_id`。`DR-*` 是本包的索引别名，不是原研究编号。

**禁止**：没有 `task/director_plan.json` 就写短剧最终提示词；一个 Job 里写 `[Shot 2+]`；把推、环绕、横移、低角度、后拉堆在同一个 Job；把「电影感」「专业运镜」当要求写进提示词；把规则原文或 `DR-*` 编号写进 H3 正文。

## 二、知识使用的四条铁律

1. **按任务读取**：先读索引，再按舞种/片型/镜头需求定位原文条目，不要求一次读完所有大文件。
2. **完整条目**：不能只看目录、编号、摘要或搜索片段——必须读取该条目的「入态/分解/H3/来源」全文。
3. **候选比较**：至少比较两个真实候选；只有一个适用项时必须写明原因。
4. **知识溯源**：所有引用写入 `task/knowledge_trace.json`（模板见 `templates/knowledge-trace.template.json`）。

短剧路线同一精神：先读决策卡 → 按导演意图只读总纲对应分组 → 引用的 `DR-*` 编号写入 `task/director_plan.json`。`DR-*` 是本包的索引别名，引用时必须能回到 `references/source-library/lapian-research/` 的原文行号；规则原文不进 H3 正文。

## 三、动作零重复 + 有据（2026-12-03 强化，用户实锤问题）

**问题背景**：用户指出已产出的琥珀矿洞提示词中，SEG01 与 SEG02 都用了 A7 侧平指顶胯、A6 V 字踮脚——"两段重复写动作"。这是只复述动作名、不做全局台账的必然后果。

**强制规则**：

1. **建立全局动作台账**：在 `task/choreography.json` 维护 `used_chains` 数组，逐段登记已用的 A/B/C 条目编号。下一段选链前先读它。
2. **动链层零重复**：同一作品的所有段之间，**动链条目不得复用**。持续层（A1 内八弹跳等待机律动）是贯穿全片的连续物理状态，单独声明为 `floor_layer`，不计入动链去重，但同一段内不得把 A1 当作一条"表演动作"重复描述。
3. **每条有据**：每个动链必须在 `knowledge_trace.json` 里记录：条目编号（如 `A13`）、原文「来源」行（如 `《宅舞vs抖舞》左屏 10-12s`）、`read_status=full_entry`、选择理由、改编内容。
4. **禁止自我发挥**：写不出来源的动作词（如自创的 "side-step groove"、"shoulder-shimmy"）不得进入 H3 正文。若某风格知识缺失，诚实降级为通用编舞并在 trace 里标 `downgrade`，不得假称来自动作库。
5. **段间动作与钩子**：上段结尾动作与下段开头必须构成身体/道具/局部细节的 hand-off，各自使用不同条目；运镜"1:1 同步"指相机响应**一个主体主峰**时共享时间码，不是逐动作触发相机。

## 四、缺知识即降级、门禁可退回

- 原文库不可访问 → 不得输出"已按 Rev.1.14 编舞"的最终稿，只能输出标注 `unverified_draft` 的草案。
- 质量门失败 → 必须指明段号、时间窗、失败项、退回阶段与修复方式；不许在最终稿里写"已检查"了事。

## 五、首读检查清单（回答前自检）

- [ ] 我读过本文件与 `references/agent-knowledge-use-protocol.md` 了吗？
- [ ] 我能列出本次用到的每一条动作链的编号与来源曲吗？
- [ ] 我的 `used_chains` 台账里有没有重复编号？
- [ ] 每段是否只有一个主运镜、且与动作主峰共享绝对时间码？
- [ ] 我的 H3 提示词里有没有来源不明的自创动作词？
- [ ] 短剧：`task/director_plan.json` 过了 `tools/validate_drama_plan.py` 吗？每个 Job 是否只承载一个真实镜头？
- [ ] 每个镜头都答得出「删掉它，观众会失去什么」吗？装不下的内容是拆段或推迟了，还是被压缩塞进去了？
- [ ] 这次交付的末尾写清「进入下一阶段还缺什么」了吗？每一项都写成了明确的问题、而不是「待确认」清单吗？
- [ ] 进了执行路线的话：构建是不是只写了 `task/build-config.json`，没有手改 `task/build.py`、`run_all.py` 或 `project.json`？
- [ ] 要实际出片的话：执行引擎问过了吗？引擎是 Tela 时，`python tools/tela_env.py check` 的缺失清单给用户看过并得到明确同意了吗（没同意就不下载）？P4 摘要里写了引擎、Tela 模板名、checkpoint / 量化 / LoRA 文件名与通道吗？
- [ ] 仓库目录里有没有留下临时脚本、补丁、报告，或用户的原始剧本与字幕？它们应在会话工作区；提交前是否逐项核对过 `git status`？
