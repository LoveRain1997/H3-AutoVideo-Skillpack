---
name: drama-director
description: Plan how a short-drama scene should be shot before any H3 prompt is written - dramatic beats, blocking, film type, shot design, time budgeting and Job splitting (Scene / Shot / Job), grounded in retrievable director decision rules. Mandatory for mode=drama: use after novel-to-assets and before h3-multimodal-prompt. Produces task/director_plan.json, never image storyboards.
---

# drama-director —— 短剧摄影与剪辑规划（剧本分析 → 镜头生成之间）

> **P0 规则：电影感优先于镜头密度，叙事完整性优先于信息覆盖率。**

短剧片段「赶」，不是提示词措辞问题，是少了这一层：资产和剧情节段出来后直接写 H3，没人先回答「这场戏该怎么拍、要几个镜头、每个镜头为什么存在」。本 skill 就是回答这些问题的地方。

它修的五个结构毛病：台词驱动分镜（一句台词 ≠ 一个镜头，一个动作 ≠ 一个镜头）；事件覆盖优先；运镜叠加；静态镜头不足（把停顿误判成没内容）；分段边界机械化（每 15s 强行一个小故事）。

## 一、三个概念必须分开

| 概念 | 是什么 | 由什么决定 | 写在哪 |
|---|---|---|---|
| **Scene** 戏剧场景 | 一个完整的戏剧单元：一件事、一次情绪转折 | 剧情节点 | `director_plan.json` 的 `scenes[]` |
| **Shot** 镜头 | 一次真实的摄影机设置（一切即新镜头） | 导演决策 | `scenes[].shots[]` |
| **H3 Job** | 一次生成任务，≤15s | 生成容量 | `scenes[].jobs[]` = `project.json.scenes[]` |

- **15 秒是生成容量，不是剪辑指标。** 一个 22s 的连续镜头照样成立，只是在 Job 层拆成 15 + 7。
- **一个 Job 只承载一个真实 Shot。** 切点在装配层（Runner 把各段拼起来），不在提示词里写 `[Shot 2]`、`[Shot 3]`。唯一例外：工作流时长固定（如只能出 10s）——在 `duration_capability.status` 写 `fixed`，在 Job 的 `exception_reason` 写明，一个 Job 最多 3 镜，每镜仍各有完整设计。
- **命名提醒**：`project.json.scenes[]` 是历史字段名，它其实是 Job 层（Runner 契约，不改）。计划里用 `jobs[].id` 与之对应。
- Scene 的 id 用 `SC01`，Shot 用 `SC01-SH01`，Job 用 `S01`（与 Runner 段 id 一致）。

## 二、六阶段流程（顺序不可跳）

产物只有一个文件：`task/director_plan.json`（结构见 `schemas/director-plan.schema.json`，示例见 `examples/drama/director-plan.example.json`）。输入是 `novel-to-assets` 的剧情节段与三类资产。

**SD0 前置门（进入 SD1 之前）**：P0 第 5 问是否已问私有资料层；如启用按 `PRIVATE_LAYER.md` 加载 drama 方向条目。涉及 LoRA 时 `task/lora_decision.json` 必须 `status=approved` 且启用项 `user_confirmed=true`（`LORA_DECISION.md`：从同名 json 读用途/触发词/强度）；未确认不得把 LoRA 风格或触发词写进导演计划。导演计划写完再返工改 LoRA 会全片重做。

**SD0.5 剧本节奏与画面感（写节拍之前）**：输入是已有剧本、字幕或成片对白时，先按 `references/script-craft.md` 的诊断方法量一遍（脚本与原始剧本留在会话工作区，不进仓库），看四个数：无对白占比与长段、碎句率与连续游程、直说与交代占比、每分钟利害数。自己写剧本时按 `references/script-craft.md` 的 R1–R6、V1–V5 写。要防的三个病：塌（无对白段没有可见事件）、碎（台词不成句）、说（台词替画面交代地点时间）。`adaptation_fidelity` 为 `strict` / `visual_only` 时只诊断、不改台词。

### SD1 戏剧节拍分析
逐个剧情节段回答：发生了什么**事件**；**冲突**是什么；每方要什么（目标）；有没有**情绪转折**；观众此刻得知了什么新**信息**；**权力关系**变没变。
→ `scenes[].beats[]`。一场戏写不下一个完整转折，就并到上一场或拆成两场——不要在一个 Scene 里塞两个转折。节拍写完过一遍 DC-23、DC-24：每个无对白段有没有改变状态的可见事件；锁定台词是否一句一事、有没有替画面交代地点时间。

### SD2 空间与人物调度
先于任何镜头：画出空间（门、窗、台阶、桌、光源在哪）；每个人的初始站位、朝向、视线；两人之间的**轴线**；谁会怎么移动，**每一步的含义**；前景和道具有什么、承担什么。
→ `scenes[].blocking`。
人物位置本身就是叙事语言：后退 = 不信任；横移 = 陈述或试探；转身正对 = 袒露内心；保持侧面 = 观望；走近 = 缓和；跨过两人之间的界线 = 关系转折。物件、前景、环境可以承担表演（火盆入画→出画→压顶）。
与调度同时定本场**美术基调**：光线软硬与光比、色温冷暖、色彩情绪、景深、镜头质感、氛围时刻（见 `references/visual-art-direction.md`）。基调写在 Scene 层，Job 层只承接，不另起一套。

### SD3 导演语法选择
在四种语法里选一种，并写下被否掉的方案及原因 → `scenes[].grammar`：

| 语法 | 用在 | 要点 |
|---|---|---|
| **A 一镜到底** | 情绪交换、视线、关系变化、主观视点、连续动作 | 一条基线机位 + 有动机的连续运动；新信息不自动触发切镜；转折瞬间才允许切 |
| **B 静与爆** | 隐忍、惊讶、心理挣扎、突然反击 | HARD LOCK（绝对静止）↔ INSTANT BURST（只在指定短窗内动），两态互斥 |
| **C 快剪** | 斗法、追逐、突袭、多人交锋 | 每个切点必须有战局/动作/信息目的；从容时守轴，被打懵才越轴 |
| **对话戏** | 谈判、对峙、交心 | 正反打要带信息：内反拍单人 = 观点输出，过肩 = 说给对面；或改用调度重构代替正反打 |

快剪不是低级，慢镜也不是高级；`03_H3风格复刻指南` 里的 2–5s 切长是 C 型的观察值，不是通用标准。节奏是对比：该快则快，该慢则慢。

### SD4 摄影与剪辑设计
每个镜头一条记录 → `scenes[].shots[]`，必填：
- **戏剧动机**（这一镜解决什么）与**摄影机动机**（一个主运镜动机，或 `MOVEMENT: none`）。一个镜头跨多个 Job 时，每个 Job 各一个主运镜，且每次运动都必须由人物动作或空间关系的变化触发。不要把推、环绕、横移、低角度、后拉堆在一起。
- 景别、机位（物理位置，NO DEGREE LAW）、焦距、摄影机物理路径、画面内的调度与重构、视点（客观/主观）、音画关系。
- **入切理由**与**出切理由**；第一镜写「开场」，最后一镜写「收束/余韵」。
- **镜头节奏类型**：建立 / 持续 / 观察 / 强调 / 停顿。停顿镜头是正当的，不要为了「有内容」给它加运动。
- **无对白镜头**：呼吸口 2–4 秒；更长的无对白在 `blocking` 里写明这段时间里改变状态的可见事件（人物状态、道具位置、有人进出画），只做呼吸的标成 `pause` 并写 `budget_note`（DC-23）。
- **删镜测试**：如果删掉这个镜头，观众会失去什么信息或情绪体验？答不上来就标 `cut`。
- `rule_ids`：用到的决策卡或规则编号（见第四节）。
- 预估时长 `estimated_seconds`；偏离默认预算时写 `budget_note`。

机位沿用 `skills/h3-camera-director/SKILL.md` 的五段写法：CAMERA POSITION / GEOMETRY / MOVEMENT / MOVEMENT TRIGGER / END POSITION。

### SD5 时间预算与 15 秒分段
按真实耗时给每个镜头算时间，而不是先定 15s 再往里填：
- **15s 是模型一次性生成的硬上限，不是每段的目标时长。** 一段多长由表演、动作、台词、运镜、反应五项的真实需要推导：短的反应/停顿段可以 3–6s，交换段 8–12s，不必每段都顶到 15s；也不要为了"凑满 15s"往里加事件、台词或空镜。
- 台词约 4 字/秒（含气口的保守估算；有成片配音或口型工作流时以其实际时长为准）；
- 关键反应停顿 1–2s；一次有动机的运镜 2–5s 走完并落定；一次调度位移 1.5–4s。

然后排 Job → `scenes[].jobs[]`：
- 每镜一个 Job；镜头超过生成容量时在**戏剧节点**处拆成多个 Job，后一个 Job 的 `handoff_in` 逐字等于前一个的 `handoff_out`（人物状态 / 机位状态 / 运动方向）。
- `capacity` 五项（表演/动作/台词/运镜/反应）之和必须等于 Job 时长。装不下时：保留最重要的戏剧动作和情绪变化，把次要信息推迟到下一段；或把 Scene 拆开。**不加速动作、不缩短镜头、不凭空加切点。**
- 默认预算（是默认值，不是死规则；动作段可以超出，但要有动作因果并写 `budget_note`）：一个 ≤15s 的 Scene 里 1 个核心事件、1 次情绪转折、2–3 个镜头、每镜 3–6s、停顿镜头 1–2s。

### SD6 H3 执行与连续性检查
1. 做导演评审（第五节），10 项全过且每项有证据。评审按「先找会删哪个」的反向顺序过，并如实说明它是自查而不是独立复审。
2. **计划落盘后立即校验**，不要等到写完提示词或跑构建：`python tools/validate_drama_plan.py check task/director_plan.json`（此时 project.json 尚不存在，不带 `--project`）。校验通过前 `status` 只能写 `review`；通过后用 `--finalize` 把它落为 `final`，不许没跑校验就手写 `final`。教训：五万字符的计划手写漏了一个花括号，13 段提示词全部写完跑构建时才暴露。校验器同时给剧本层的软警告：`RHY-LONG-SILENCE`、`RHY-NO-EVENT`（无对白段没有事件）、`LINE-FRAGMENT-RUN`、`LINE-EXPOSITION`（碎句、替画面交代），按 `references/script-craft.md` 改。
3. **评分门禁**：check 无 error 后跑 `python tools/validate_drama_plan.py score task/director_plan.json`，按 `references/drama-scorecard.md` 的 G1–G6 硬门禁 + D1–D8 百分制打分，产物 `task/drama_score.json`。`blocked` 或 `rework_*` 不得进入提示词组装；`approve` / `approve_with_notes` 才放行。
4. 校验通过后把计划交给 `skills/h3-multimodal-prompt/SKILL.md` 逐 Job 写提示词：正文只有英文执行描述，**不出现任何编号、卡片名、规则原文**；段内时钟从 0 起；首句复述 `handoff_in`；一镜一 Job，不写 `[Shot 2+]`；越轴写在后一个 Job 里并带动机。
5. 提示词写完、`task/build.py` 产出 project.json 后再跑联合校验：`python tools/validate_drama_plan.py check task/director_plan.json --project project.json` 与 `python tools/validate_prompts.py project.json`（`mode=drama` 时会自动找 `task/director_plan.json`）。

## 三、镜头预算五问

定镜头数之前先问：观众此刻应该知道什么？人物此刻正在隐藏什么？权力关系有没有变化？有没有必要改变观看视点？摄影机能否通过运动完成原本需要剪辑完成的信息交接？

**镜头数由戏剧事件决定，不由剧本字数决定。** 不是每 15s 都要一个小高潮。「不要把每个剧情描述都转化成一个镜头。」

## 四、检索流程（有界阅读，不灌提示词）

规则库是 `references/source-library/lapian-research/`（558 条 IF-THEN 规则 + 57 个场景蓝图）。**不要通读，更不要把规则粘进提示词。**

1. **必读**：`skills/drama-director/references/decision-cards.md`（24 张决策卡）。
2. 由 SD1 得出本场 1–3 个**导演意图**（要权力落差 / 要心理外化 / 要节奏控制……）。卡片已命中就直接用卡上的 `rule_id`；没命中再按卡片末尾的「意图分组速查」只读总纲对应分组的行段。
3. 需要更多候选时用检索：`python tools/validate_drama_plan.py find 谈判 站位 --group POW`。每场选用的规则不超过 6 条，并把编号与选择理由写进计划。
4. 场景类型命中蓝图（谈判 / 斗法 / 出场 / 追逃……）时，只读那**一个**蓝图看它怎么分配镜头与时长——当结构参考，不当模板抄。
5. 计划里只记 `rule_id` + 理由；H3 正文只写执行后的英文调度。

本文件被安装到其他技能目录时，以上路径都相对于 `SKILLPACK_ROOT`（安装脚本写入的同名标记文件）。

## 五、导演评审（10 项，逐项留证据）

| # | 评审项 | 问什么 |
|---|---|---|
| 1 | 戏剧动机 | 每个镜头都回答了「这一镜解决什么」？删镜测试答得上来？ |
| 2 | 摄影机动机 | 每个 Job 只有一个主运镜动机，且由人物动作或空间变化触发？静止镜头写明了 `MOVEMENT: none`？ |
| 3 | 人物调度 | 每一步移动都有含义？摄影机跟着强势方？ |
| 4 | 信息层次 | 观众此刻该知道什么、不该知道什么？信息是分级释放还是一次倒完？ |
| 5 | 景别变化 | 景别跟着心理距离走，还是平均分配？ |
| 6 | 剪辑语义 | 每个切点有目的？越轴带语义？转场有桥？ |
| 7 | 动作连续性 | 动作起止完整？交接状态可复述？ |
| 8 | 节奏呼吸 | 快慢相间？连续快切后有没有缓冲？停顿镜头在吗？ |
| 9 | 时间预算 | 容量五项加总等于时长？有没有靠压缩塞进去的内容？ |
| 10 | 分段连续性 | Job 边界落在戏剧节点？`handoff_out` = 下一段 `handoff_in`？ |

评审人不能是刚写完计划的同一个思路——按「先找会删哪个镜头」的反向顺序过一遍。任何一项不过，退回对应阶段。

## 六、硬规则

1. `mode=drama` 没有 `task/director_plan.json` 且评审未全过，不得写最终 H3 提示词。
2. 一个 Job 一个真实镜头（固定时长工作流例外须写明理由，≤3 镜）。
3. 不出图像分镜：不产宫格、关键帧图、视觉分镜图。镜头设计只以文字存在于计划里。
4. 每个 Job 一个主运镜动机；不写度数；不写「电影感」「专业运镜」这类形容词当要求——用调度和机位实现它。
5. 装不下就拆段或推迟信息，不压缩。
6. 规则原文、决策卡、`DR-*` 编号不进 H3 正文。
7. 节奏偏好由用户选项决定（`USER_INPUT_GUIDE.md` §6：快冲突 / 标准 / 慢氛围 / 自动），SD3 与 SD5 据此调整快慢比例，但不改变上面的硬规则。
8. 只要提示词、不进入执行路线的任务，也用固定任务目录与文件名：`<主题>_<变体>/prompts/segNN.md`，一个 Job 一个文件，NN 就是 Job 序号（S01 → seg01.md）；每个文件含 `## H3 BODY (English only)` 分隔标记，标记之前放中文设计说明，标记之后才是英文正文。不生成 project.json、不复制 Runner 与启动脚本（`PROJECT_SCAFFOLD.md §0`）。教训：第一版落在自由命名的目录、按集合并成 `EP01.md`、没有分隔标记，进入执行路线时只能另建任务目录并全部重新拆分。

## 七、降级

- 拉片库或决策卡不可达（例如只装了本文件）：仍按 SD1–SD6 做规划与评审，但 `knowledge_status` 写 `unavailable`、`status` 只能是 `unverified_draft`，并明确告知用户「未经导演决策规则校验」。不得声称「已按导演决策层规划」。
- 工作流时长能力未知：按可调、上限 15s 处理，并在 SD6 提醒先做工作流分析。

## 八、相关文件

- `skills/novel-to-assets/SKILL.md`（上游：资产与剧情节段）、`skills/h3-multimodal-prompt/SKILL.md`（下游：逐 Job 提示词）、`skills/h3-camera-director/SKILL.md`（五段机位块）。
- `references/film-type-state-machine.md`（A/B/C 定义）、`references/segment-continuity-and-handoff.md`（交接状态写法）、`references/visual-art-direction.md`（光线/色温/色彩/景深/质感/氛围对齐）。
- `references/source-library/lapian-research/`（规则与蓝图原文）、`skills/drama-director/references/rule-index.json`（索引，`tools/build_drama_rule_index.py` 生成）。
- `tools/validate_drama_plan.py`（检索 + 硬校验；`check --finalize` 在通过后把 status 落为 final）、`schemas/director-plan.schema.json`。
- `PROJECT_SCAFFOLD.md §0`（只要提示词时的最小骨架）。
- `references/script-craft.md`（剧本层：节奏与画面感规则、改写四步、DC-23/DC-24 的展开、诊断方法；诊断脚本与原始剧本是任务资料，留在会话工作区，不进仓库）。
