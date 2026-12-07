# AGENT START HERE —— 每次任务的首读入口（强制）

**本文件是整个 Skillpack 的唯一入口。任何舞蹈/短剧/动作迁移/Galgame 任务，AI 必须先读完本文件再动手。**

根 `SKILL.md` 的职责是能力总览；本文件负责规定「AI 如何读、如何引用、如何证明自己真的用了知识」。两者冲突时以本文件为准。

**用户环境（任何宿主，普通 Skill 独立可用）**：首次调用先 `python scripts/h3av.py status || python scripts/h3av.py init`；用户个人知识只读登记（`h3av.py knowledge register/search/verify`）在仓库外的 `~/.h3-autovideo`，官方 Skill 更新绝不覆盖。宿主的生命周期 Hook 只是可选自动化，见 `references/HOST_ADAPTERS.md`。Tela 环境采用非阻塞状态机：设计阶段不因缺模型停工，只在真正生成前阻断（见 `TELA_SETUP_GUIDE.md §9`）。

> **任务分流（强制，先于一切）**：读完本文件后**第一步调用 `skills/intent-router/SKILL.md` 判定任务类型**，再按下方「一、任务路线」进入对应路线。G0–G8 **只适用于舞蹈创作**（motion_transfer 的设计阶段部分借用），不是所有任务的通用流程。禁止把任意任务塞进 G0–G8。
>
> **触发条件索引**：下面每条规则都有明确的触发条件。**命中哪条做哪条；没命中的不要读、不要问、不要提前启动任何东西。** 各条规则的完整口径在「读哪里」指向的文件里，本表只给触发条件与入口。

| 命中条件 | 必须做 | 读哪里 |
|---|---|---|
| 任何任务（第一步） | 判定 `mode`；判不出就停下问用户，**不许猜** | `skills/intent-router/SKILL.md` |
| 用户明确要求项目化管理 / 跨领域项目（如"小说同时出短剧和互动小说"） | 走 Creative OS 路线：总控判定 primary + supporting domains，初始化共享 Core（合同/Canon/参考权责/资产注册），再按路由表进领域导演；审批门命中时必须显式问用户 | `skills/creative-orchestrator/SKILL.md`、`core/README.md` |
| 判完意图、**任何素材分析之前** | 走工作区识别/新建/沿用（W0–W3）；`project.manifest.json` 落盘并经用户确认前，禁止分析媒体、生成提示词、写配置或运行脚本；禁止把共享输入目录、ComfyUI input/、下载目录或历史任务目录当成当前项目工作区 | `PROJECT_WORKSPACE.md`、`tools/project_workspace.py` |
| 任务涉及 LoRA（剧本分析阶段，提示词之前） | 从 `loras/` 下的**同名 json** 读用途/触发词/建议强度（不凭文件名猜），出候选清单交用户确认；确认前不得使用任何 LoRA 效果 | `LORA_DECISION.md` |
| 开场必问；用户给了本地路径或粘贴内容 | 问是否启用私有资料层，说"没有/不用"就跳过不追问；给了路径/内容先分类——只对该用户成立的存本地私有层（永不进 git），对所有项目成立的才改 skill（走既有确认门），拿不准就问一句 | `PRIVATE_LAYER.md`（§6） |
| 用户第一次用 / 本机缺 ComfyUI、插件或模型 | 完整安装引导，不得只丢一个下载链接；首次介绍本 skill 时主动提一句这份教程的存在 | `COMFYUI_SETUP_GUIDE.md` |
| 要装或下载任何东西（ComfyUI 或 Tela） | 先出缺失清单 → 给用户看并明确问「是否安装这些（约 XX GB）？」→ 用户明确同意后才执行；**沉默不算同意，不得自己加 `--confirmed`** | `tools/setup_comfyui.py plan/apply`、`TELA_SETUP_GUIDE.md` |
| 用户没给参考图 | 主动提议用随包 Qwen2.1 工作流补图，先问用户；用户给了图则不启用 | `IMAGE_GEN.md` |
| 要实际出片（提交生成任务） | 先定执行引擎（用户指定 > 本机只装了一种 > 列出两种准备成本让用户选）；**Tela 路线不索取任何工作流** | `skills/intent-router/SKILL.md`（引擎判定）、`TELA_SETUP_GUIDE.md` |
| 只做分析 / 提示词 / 编舞设计 / 反推报告 / Galgame 纯文本 | **一律不碰引擎服务**：不判引擎、不探测、不启动、不索取工作流 | — |
| 用户要求实际提交图片/视频生成 | 才检查/启动引擎服务；停止时按各自的停止契约（ComfyUI：`/interrupt` + 清队列；Tela：删排队任务 + 关启动窗口） | `skills/python-script-generator/references/cf-server-bootstrap.md`、`skills/python-script-generator/references/tela-engine.md` |
| 要实际生成视频且各段用不同 API | 按输入槽位与特殊能力选 API，列出 bool 开关意图与 LoRA 分类（加速类保留、特效类问用户是否关闭）；**只做提示词/编舞/设计、只要反推报告的任务跳过本项**；Tela 路线没有这一步 | `skills/python-script-generator/references/per-segment-api.md` |
| 要实际出片（图片/视频） | 按 P0–P7 推进，每阶段只做该阶段的事、只读列出的文件；**条件门只免工作流这一项**，素材路径、成片意图与结构参数在任何路线都必问 | `FIXED_PIPELINE.md` |
| 进入视频生成执行 | 按规范建任务目录树、`project.json`、一键启动脚本；任何阶段不得发明新文件名/新目录/新日志名；不设单独停止脚本（服务生命周期绑定启动窗口） | `PROJECT_SCAFFOLD.md` |
| 遇错 | 查「现象/根因/对策」；**命令本身没跑起来**（工具报沙箱或文件权限错误，不是脚本报错）属于环境问题：修好环境后原样重跑原命令，不允许因此跳过校验继续 | `TROUBLESHOOTING.md` |

> **开工前必须钉死的结构参数**：视点（客观 / 主观 / 混合）、每张参考图的角色、出场人物及各自是否入画、单段时长上限、是否实际出片。这些任一项改动都意味着导演计划与全部提示词返工，必须在写第一个镜头或第一段提示词前向用户确认；用户给的约束词有歧义时（例如「男主不出现」是否允许第一人称的手入画），把自己的解读列成明确问题。教训：先按「客观视点」写完 13 段提示词，用户改为「全程 POV」后导演计划与全部提示词重做。→ 完整口径见 `USER_INPUT_GUIDE.md §0.7`。
>
> **路线终点告知义务**：任何一条路线交付完（提示词、编舞设计、反推报告、分析报告），末尾必须有一节「进入下一阶段还缺什么」，逐项列出还缺的输入以及它解锁的阶段，并写成明确的问题等用户回答；禁止用「校准点」「待确认」之类的清单代替提问。教训：三集提示词交付后只列了「待确认」，没说出片还缺工作流、参考图路径与 project.json，用户只能反问「为什么没输出启动脚本」；用户四次说「图1 是女主」，没有一次被问「图1 是哪个文件」。→ 完整口径见 `EXPECTED_OUTPUT.md`「路线终点告知义务」。

## 一、任务路线（先分流，再进对应路线）

**环境门通过后不直接汇报"环境就绪"就结束**：按 `skills/intent-router/SKILL.md §意图引导` 先确认用户意图——信号足够就直接分流，不足就引导式询问（只问当前缺的关键项，不抛固定问卷）。固定流程：`环境门检查 → 根 Skill 加载 → 用户意图引导 → 需求分析 → 必要信息补齐 → 工作流路由 → 素材确认 → 执行`。

```
AGENT_START_HERE → intent-router 判定任务类型
   ├─ dance          → G0–G8 舞蹈创作（下方总流程）
   ├─ motion_transfer→ video-reverse 取证 → 复述确认门 → 分段 → H3 →（出片时才需工作流）
   ├─ drama          → novel-to-assets（角色/场景/道具 + 剧情节段）→ drama-director（D0–D6 导演规划）→ 逐 Job H3
   ├─ image_only     → 图片视觉分析 → 按需调用 reference-mapper；不编舞、不出 H3、不生成
   ├─ galgame        → GALGAME_MODE.md + galgame-director/runtime → galgame.json + launcher
   │                      （不写 project.json、不调 run_all.py、不进 G0–G8）
   └─ creative_os    → creative-orchestrator 总控：primary + supporting domains 判定
                          → Core 初始化与校验（user-contract / canon / reference / asset registry）
                          → 按路由表进领域导演 → 审批门 → 执行前三查 → 评审闭环
   ↓
共享交付层：工作流分析或 Tela 模板选择（按需）→ 引擎服务启动（按需）→ Runner 执行（按需）→ 成片/交付
```

**每条路线有独立质量门**：dance 用质量门+合规审核；motion_transfer 用 `skills/video-reverse/SKILL.md` 的七条铁律 + 复述确认门；drama 用资产契约 + 结构校验 + 独立导演审阅（`task/director_plan.json` 须过 `tools/validate_drama_plan.py check` 与 `knowledge-check`，**计划落盘后立即校验，通过前 `status` 只能是 `review`**；无成片时成片评估必须 `NOT_RUN`）；image_only 只做分析不审核编舞；galgame 用 GALGAME_MODE 的门禁。**禁止跨路线套用 G0–G8 产物清单**。

**跨路线三条通用契约**（写提示词前必须满足）：素材职责表（`skills/reference-mapper/SKILL.md §1.5`：控制对象/必须保留/禁止继承/生效范围）、案例继承边界（`references/reference-inheritance-contract.md`：只继承声明的维度）、矛盾诊断（`references/contradiction-audit.md`：六类冲突未解不得编译 final）。AI 行为契约在 `tests/cases.json`（10 类约束，`python tools/validate_behavior_cases.py` 校验格式）——它是行为回归契约，不证明生成结果。

### 舞蹈路线总流程（不可跳过、不可乱序）

```
读取来源 → 定位原文 → 比较候选 → 选择方案 → 展开执行细节 → 通过质量门 → 编译最终提示词
```

舞蹈路线对应产物（全部落盘到 `task/`，缺一不可进入 H3 提示词）：

| 阶段 | 必读文件 | 必交产物 |
|---|---|---|
> 以下阶段统一加 `PIPELINE-G` 前缀，与动作库 G0–G5 Hero 技术章节（用 `HERO-G` 前缀）消歧。
| PIPELINE-G0 输入与授权 | `USER_INPUT_GUIDE.md` §0.5 + §2 | 素材清单、角色/服装/空间约束、改编权限；仅实际生成时才验工作流 API |
| PIPELINE-G1 音乐证据 | `skills/music-analysis/SKILL.md` | BPM/置信度/onset/乐句/歌词；无音频标 `music.status=unavailable`，禁止编造 |
| PIPELINE-G2 知识检索 | Rev.1.14 原文 + `dance-quality-system/catalogs/` | 目录定位→完整原文条目→≥2 真实候选比较→`knowledge_trace.json` |
| PIPELINE-G3 编舞方案 | `skills/dance-choreography/SKILL.md` 十要素（以 Schema 为准） | `task/dance-composition.json`（编排唯一权威源） |
| PIPELINE-G4 分镜计划 | `skills/h3-camera-director/SKILL.md` | `task/storyboard.json`（动作与相机共用段内绝对时间线） |
| PIPELINE-G5 机器门禁 | `dance-quality-system/check_composition.py` | ERROR 阻断、WARN 逐项回应；不通过不得评分或编译提示词 |
| PIPELINE-G6 独立评审 | `dance-quality-system/evaluation/` | `task/dance-score.json`（8 维 100 分，≥80 且合规通过才放行；无独立评审只能 review） |
| PIPELINE-G7 H3 编译 | `skills/h3-multimodal-prompt/SKILL.md` | H3 PROMPT 草稿（编号不进正文） |
| PIPELINE-G8 提示词审核 | `DANCE_PROMPT_COMPLIANCE_AUDIT.md` 10 项 | `task/prompt_audit.json` + final prompt（只在这最后一步定稿） |

**禁止**：跳过 PIPELINE-G1–G7 直接写 H3 PROMPT；用摘要冒充原文；声称"参考了动作库"却给不出条目编号。

### 短剧路线总流程（不可跳过、不可乱序）

> **P0 规则：电影感优先于镜头密度，叙事完整性优先于信息覆盖率。** 镜头数由戏剧事件决定，不由剧本字数决定；不是每 15s 都要一个小高潮。

`skills/drama-director/SKILL.md` 是剧本分析与镜头生成之间的独立规划层。短剧不是「绝不出分镜」，而是**不出图像分镜、必出文字版镜头设计**。三个概念分开：戏剧场景（Scene）、镜头（Shot）、生成任务（Job，≤15s）。**一个 Job 只承载一个真实镜头；15 秒是生成容量，不是剪辑指标**——装不下就在戏剧节点拆段或推迟次要信息，不加速、不缩短镜头、不加切点。

```
D0 事实权责 → D1 剧作人物 → D2 场景节拍 → D3 表演 → D4 知识辅助视听 → D5 连续性/Shot/Job/H3 → D6 独立审核 → 生成 → 成片评估
```

| 阶段 | 必读文件 | 必交产物（写入 `task/director_plan.json`） |
|---|---|---|
| D0 原文事实与资产权责 | 原文 + 三类资产；`skills/drama-director/references/script-craft.md`（已有剧本时诊断） | `source_facts`；角色/说话人/Subject/参考槽/道具/场景映射 |
| D1 剧作与人物关系 | 剧情节段（novel-to-assets） | 每人目标/恐惧/策略/底线/认知/关系；每场因果与信息状态 |
| D2 场景与戏剧节拍 | 剧情 + 空间 | 每场事件/冲突/转折/刺激/退出点；空间图与轴线；beats |
| D3 演员表演导演 | `skills/drama-director/references/decision-cards.md`（候选入口，非模板） | 关键 Beat 的驱动→行为→对手反应→状态变化（`performance`） |
| D4 拉片知识辅助视听 | `skills/drama-director/references/lapian-adaptation-rules.md`（**有效迁移层**）；`tools/search_drama_knowledge.py` | 每场 1–3 个导演问题 + 基线 + 2–4 候选比较 + `knowledge_decisions`；每镜 audience_purpose/visual_evidence/performance_direction/technique_refs |
| D5 连续性与 H3 生成 | `skills/h3-multimodal-prompt/SKILL.md` §9、`skills/h3-camera-director/SKILL.md` | 连续性账本、Shot/Job 拆分、交接状态、逐 Job H3（一镜一 Job） |
| D6 独立审核与评估 | `references/drama-scorecard.md`（三报告不混分） | 结构 `PASS/FAIL`；独立导演审阅 `APPROVE/REVISE/BLOCKED`；成片 `NOT_RUN`（无实片时）；`validate_drama_plan.py check` 与 `knowledge-check` 通过 |

**导演规则的读法（顺序不可倒置）**：先由 D1–D3 写出导演问题 → 写不使用特殊技法的基线方案 → 用 `tools/search_drama_knowledge.py rules|cases|blueprints <关键词>` 取 2–4 个候选 → 逐个核对原规则 IF、当前动机、空间/资产/工作流适配 → 选择/改编/拒绝（`not_used` 合法且不扣分）→ 只把可见执行结果写进 Shot/H3。**拉片库不是统一风格滤镜**：三份随包研究原文只提供规则、案例与蓝图证据；具体执行必须经过当前迁移规范适配，不能把原片镜头直接套成通用模板。每场不超过 6 条规则引用，且 `DR-*` 必须有原文定位才能标 `direct`。

**禁止**：没有 `task/director_plan.json` 就写短剧最终提示词；一个 Job 里写 `[Shot 2+]`；把推、环绕、横移、低角度、后拉堆在同一个 Job；把「电影感」「专业运镜」当要求写进提示词；把规则原文或 `DR-*` 编号写进 H3 正文。

## 二、知识使用的四条铁律

（舞蹈 / 动作迁移 / 短剧路线适用；三层证据模型、trace 字段、降级与自我发挥信号的完整口径见 `references/agent-knowledge-use-protocol.md`。）

1. **按任务读取**：先读索引，再按舞种/片型/镜头需求定位原文条目，不要求一次读完所有大文件。
2. **完整条目**：不能只看目录、编号、摘要或搜索片段——必须读取该条目的「入态/分解/H3/来源」全文；**只有 L3 原文才算「使用了知识」**。
3. **候选比较**：至少比较两个真实候选；只有一个适用项时必须写明原因。
4. **知识溯源**：所有引用写入 `task/knowledge_trace.json`（模板见 `templates/knowledge-trace.template.json`）。

短剧路线同一精神：先读决策卡 → 按导演意图只读总纲对应分组 → 引用的 `DR-*` 编号写入 `task/director_plan.json`。`DR-*` 是本包的索引别名，引用时必须能回到 `references/source-library/lapian-research/` 的原文行号；规则原文不进 H3 正文。

## 三、动作零重复 + 有据（2026-12-03 强化，用户实锤问题）

**问题背景**：用户指出已产出的琥珀矿洞提示词中，SEG01 与 SEG02 都用了 A7 侧平指顶胯、A6 V 字踮脚——"两段重复写动作"。这是只复述动作名、不做全局台账的必然后果。

**强制规则**：

1. **建立全局动作台账**：在 `task/choreography.json` 维护 `used_chains` 数组，逐段登记已用的 A/B/C 条目编号。下一段选链前先读它。
2. **动链层零重复**：同一作品的所有段之间，**动链条目不得复用**。持续层（A1 内八弹跳等待机律动）是贯穿全片的连续物理状态，单独声明为 `floor_layer`，不计入动链去重，但同一段内不得把 A1 当作一条"表演动作"重复描述。
3. **每条有据**：每个动链必须在 `knowledge_trace.json` 里记录条目编号（如 `A13`）、原文「来源」行（如 `《宅舞vs抖舞》左屏 10-12s`）与选择理由；字段口径见 `references/agent-knowledge-use-protocol.md §3`。
4. **禁止自我发挥**：写不出来源的动作词（如自创的 "side-step groove"、"shoulder-shimmy"）不得进入 H3 正文。若某风格知识缺失，诚实降级为通用编舞并在 trace 里标 `downgrade`，不得假称来自动作库。
5. **段间动作与钩子**：上段结尾动作与下段开头必须构成身体/道具/局部细节的 hand-off，各自使用不同条目；运镜"1:1 同步"指相机响应**一个主体主峰**时共享时间码，不是逐动作触发相机。

## 四、缺知识即降级、门禁可退回

- 原文库不可访问 → 不得输出"已按 Rev.1.14 编舞"的最终稿，只能输出标注 `unverified_draft` 的草案。
- 质量门失败 → 必须指明段号、时间窗、失败项、退回阶段与修复方式；不许在最终稿里写"已检查"了事。

## 五、首读检查清单（回答前自检）

- [ ] 我读过本文件了吗？（舞蹈 / 动作迁移 / 短剧路线还要读 `references/agent-knowledge-use-protocol.md`；其他路线不必读）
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
