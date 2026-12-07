---
name: drama-director
description: Plan how a short-drama scene should be shot before any H3 prompt is written - story causality, character objectives, performance beats, director questions with candidate comparison, shot design, time budgeting and Job splitting (Scene / Shot / Job). Mandatory for mode=drama: use after novel-to-assets and before h3-multimodal-prompt. Produces task/director_plan.json, never image storyboards.
---

# drama-director —— 短剧导演规划（剧作 → 表演 → 视听 → H3 之间）

> **核心原则：剧作优先、表演落地、技法可选、执行可追溯。**
> 不是让所有短剧拍成某一部作品，也不是让每个镜头强行出现拉片技巧。
> 拉片研究库是**技法候选库**，先理解当前故事，再决定是否调用某种技法；技法必须服务人物、戏剧和观众认知，不能反过来支配剧情。

它修的五个结构毛病：台词驱动分镜（一句台词 ≠ 一个镜头）；事件覆盖优先；运镜叠加；静态镜头不足（把停顿误判成没内容）；分段边界机械化（每 15s 强行一个小故事）。

> **矛盾诊断（编译前硬前置）**：写 H3 提示词前按 `references/contradiction-audit.md` 检查镜头语法 / 动作时间窗 / 运镜触发 / 参考图权限 / 段间承接 / 声音内容的冲突。
机器可判项交 checker，语义项交独立评审；任一 FAIL 未解决不得编译 final。

## 一、三个概念必须分开

| 概念 | 是什么 | 由什么决定 | 写在哪 |
|---|---|---|---|
| **Scene** 戏剧场景 | 一个完整的戏剧单元：一件事、一次情绪转折 | 剧情节点 | `director_plan.json` 的 `scenes[]` |
| **Shot** 镜头 | 一次真实的摄影机设置（一切即新镜头） | 导演决策 | `scenes[].shots[]` |
| **H3 Job** | 一次生成任务，≤15s | 生成容量 | `scenes[].jobs[]` = `project.json.scenes[]` |

- **15 秒是生成容量，不是剪辑指标。** 一个 22s 的连续镜头照样成立，只是在 Job 层拆成 15 + 7。
- **一个 Job 只承载一个真实 Shot。** 切点在装配层，不在提示词里写 `[Shot 2]`、`[Shot 3]`。唯一例外：工作流时长固定（`duration_capability.status=fixed`），Job 的 `exception_reason` 写明，最多 3 镜且每镜各有完整设计。
- `project.json.scenes[]` 是历史字段名，实际是 Job 层（Runner 契约不改）。计划里用 `jobs[].id` 对应。
- Scene id `SC01`，Shot id `SC01-SH01`，Job id `S01`（与 Runner 段一致）。

## 二、七阶段流程（D0–D6，顺序不可倒置）

产物：`task/director_plan.json`（结构见 `schemas/director-plan.schema.json`，v2 见 `schemas/director-plan-v2.schema.json`，v3 含共享时间轴见 `schemas/director-plan-v3.schema.json`；示例 `examples/drama/director-plan.example.json` / `director-plan-v3.example.json`）；**创作契约** `task/drama_contract.json`（`schemas/drama-contract.schema.json`，示例 `examples/drama/drama-contract.example.json`）。输入：`novel-to-assets` 的剧情节段与三类资产。

```text
用户输入 → D0 事实权责 → D1 剧作人物 → D2 场景节拍 → D3 表演
        → D4 拉片知识辅助视听 → D5 连续性/Shot/Job/H3 → D6 独立审核 → 生成 → 成片评估
```

**不能先挑一条拉片技巧再倒推剧情理由；不能先选镜头模板再强迫演员按模板行动。**

### D0 原文事实与资产权责

- 读取用户原文、明确改编忠实度、场景范围与用户约束；P0 第 5 问私有资料层；LoRA 未确认不得写进计划（`task/lora_decision.json` 必须 `status=approved` 且启用项 `user_confirmed=true`）。
- **建立创作契约** `task/drama_contract.json`：用户原话（verbatim_requests）、不可变条件、允许发挥范围、原文/参考图权责（authority vs reference）、人物 → Subject → 参考图槽映射与状态锁、验收标准（硬性要求/质量目标/建议/真正的失败条件）、**约束优先级**（用户要求 > 原文事实 > 工作流能力 > 导演设计 > 通用创作惯例）。契约是创作 AI、审核 AI 与校验器三方共享的唯一依据，后续 `build_drama_generation_context.py` 从它编译生成上下文。
- 解析角色、场景、道具和参考图权责，建立映射：
  `character_id → character asset → Subject ID → reference image slot(s)`；
  `speaker_id → character_id`；`prop_id → prop asset → holder/location/state`；`scene_id → scene asset → location/time/visual authority`。
- 输入是已有剧本/字幕/成片对白时，按 `references/script-craft.md` 诊断四个数（无对白占比、碎句率、直说交代、每分钟利害数）。自己写剧本时按 R1–R6、V1–V5。防三病：塌、碎、说。`adaptation_fidelity` 为 `strict`/`visual_only` 时只诊断不改台词。

### D1 剧作与人物关系导演

每个主要人物明确：**外在目标**、**真实需求/恐惧**、**策略**（试探/回避/讨好/欺骗/逼问/拖延/威胁/让步）、**底线**、**认知状态**（知道/误解/隐瞒/未知）、**关系状态**（信任/权力/亲密/亏欠/依赖/敌意如何变化）。

每个 Scene 明确：①开始时人物关系与信息状态；②谁想改变什么、谁阻止；③冲突通过什么**可见行为**发生（不是只靠台词）；④哪个刺激令人物换策略；⑤结束时谁的处境或认知变化；⑥若无变化，为何这场戏仍值得保留。

→ `scenes[].dramatic_objective` / `character_state` / `causal_chain`。

### D2 场景与戏剧节拍导演

逐场回答：发生了什么**事件**、**冲突**是什么、每方要什么、有无**情绪转折**、观众得知什么新**信息**、**权力关系**变没变。一场戏写不下一个完整转折就并场或拆场。

先于镜头画出空间（门窗台阶桌光源）、每人初始站位/朝向/视线、轴线、谁怎么移动及**每一步的含义**、前景与道具。人物位置是叙事语言，但**后退≠永远不信任、走近≠永远缓和**——每次移动都必须回到本场角色动机验证（见 `references/lapian-adaptation-rules.md`）。同时定本场美术基调（光线软硬/光比/色温/色彩/景深/质感/氛围时刻），写在 Scene 层，Job 层只承接。

→ `scenes[].beats[]` / `blocking` / `art_direction`。节拍写完过一遍 DC-23、DC-24。

### D3 演员与表演导演

每个关键 Beat 写成可执行行为，不只写"紧张/惊讶/愤怒/克制"：

```text
表演目标（dramatic_objective）：希望对方做什么/不做什么
当前策略（tactic）：用什么办法达成
外在表现（visible_action）：观众能看到的脸、眼神、呼吸、手部、身体方向、重心或步伐
潜台词（subtext）：没有直接说出的真实意思（可为空）
触发刺激（trigger）：哪句台词、哪件物品或对手哪个动作导致变化
对手反应（opponent_response）：如何接收、误读、抵抗或反制
表演结果：本 Beat 结束时人物发生什么变化
```

不要求每个微表情填满全部字段；只要求关键转折、重要对白和明显心理变化具备"刺激 → 行为 → 对手反应 → 状态变化"因果链。→ `beats[].performance`。

### D4 拉片知识辅助的视听导演

**每场戏强制七步（顺序不可变）**：

1. 先写 1–3 个**导演问题**（来自 D1–D3），不先搜镜头术语。例："观众应先看出谁在说谎？""这场谈判如何让权力转移？"
2. 写**基线方案**（不使用特殊技法时）：普通双人中景、常规正反打、固定机位、自然反应。基线不是低分方案，它用于检验特殊技法是否真有增益。
3. 用 `python tools/search_drama_knowledge.py rules|cases|blueprints <关键词>` 检索 **2–4 个候选**，允许包含"保持基线"（`none` / `not_used`）。
4. 逐个检查适配：原规则 IF 是否成立？观众多看到/感受到什么？人物有无相应动机？空间、道具、参考图、工作流能否执行？是否造成身份/服装/场景/光影冲突？有无更简单方案？会不会与其他镜头重复成套路？
5. 选择/改编/拒绝：每场默认最多 1 主技法 + 1 辅助；复杂场景可增加但须说明承担不同叙事功能。分级 `direct`/`adapted`/`inspiration_only`/`rejected`/`not_used`；**无原文定位不得标 direct**。`not_used` 不扣分。
6. 把技法翻译成当下场景的**可见动作**，只把执行结果写入 Shot 与 H3 正文；`DR-*`、卡片名、报告编号、研究解释**不进 H3**。
7. 记录来源、精确定位、候选、选择理由、改编方式、风险、落在哪个 Beat/Shot、审阅状态 → `knowledge_decisions[]`。

**迁移层**：`references/lapian-adaptation-rules.md` 是拉片知识进入当前短剧执行的唯一迁移规范；H3 字段结构与正文契约以 `skills/h3-multimodal-prompt/SKILL.md` 为准。研究案例和蓝图只提供可比较的证据，不直接作为通用镜头模板。完整口径见迁移规范的因果表与"不允许的全局默认"。

**导演语法**（四种，选一种并写下被否方案及原因 → `scenes[].grammar`）：A 一镜到底 / B 静与爆（HARD LOCK↔INSTANT BURST）/ C 快剪 / 对话戏。快剪不是低级、慢镜不是高级；切长是观察值不是通用标准。

每个 Shot 必填：`audience_purpose`、`visual_evidence`、`performance_direction`、`technique_refs`（无特殊技法为空数组）、`cut_in_reason`/`cut_out_reason`、戏剧动机与摄影机动机（一个主运镜动机或 `MOVEMENT: none`）、景别与机位物理路径（NO DEGREE LAW）、视点、音画关系、节奏类型（建立/持续/观察/强调/停顿）、删镜测试、`estimated_seconds`。机位沿用 `h3-camera-director` 五段写法。

### D5 连续性与 H3 生成导演

按真实耗时算时间，不先定 15s 再填：台词约 4 字/秒；关键反应停顿 1–2s；有动机的运镜 2–5s；调度位移 1.5–4s。默认预算（非死规则）：≤15s Scene 里 1 核心事件、1 情绪转折、2–3 镜、每镜 3–6s——**这些是描述性统计，不是合格线**：一场戏可以只有一个核心事件却有很多动作节拍；一镜到底、密集蒙太奇、长时间凝视、快速切换、固定机位都是合法设计，节奏偏好档位只作 AI 审核的参照系。

**v3 共享时间轴**（`schemas/director-plan-v3.schema.json`）：每个 Job 用 job 本地秒做统一时钟，六条轨道可真实重叠——actor（站位移动）/ performance（表情视线手势，含 `line_id` + `sync_mode`）/ dialogue（锁定台词的 in/out，唯一时间权威）/ reaction（对手反应，含触发）/ camera（`locked` 或 `moving`，移动必须有路径、动机或触发）/ composition（景别主体构图）。**边走边说、边说边动是常态，不要拆成互斥时段**；旧的 capacity 五项加法模型降级为描述性拆分（v1/v2 兼容保留，v3 不再要求）。固定机位是完整设计，不为了"有运镜"而硬加运动；摄影机运动必须由动作、信息揭示或空间变化触发。

排 Job：每镜一个 Job；超时在**戏剧节点**拆分，后段 `handoff_in` 逐字等于前段 `handoff_out`（人物状态/机位状态/运动方向）。**v3 计划用共享时间轴表达表演**：六条轨道可真实重叠，Job 时长由各轨道事件的时间窗决定，不存在"五项加总等于时长"的要求；只有 **v1/v2 旧版计划**才保留 capacity 五项（表演/动作/台词/运镜/反应）加总 = 时长的兼容检查（校验器里也只作描述性 warning）。装不下就拆段或推迟信息，**不加速动作、不缩短镜头、不凭空加切点**。

跨 Job 连续性除文字 handoff 外，按工作流能力选择**实际视觉参考策略**：上一段末帧 / `video_ref` 引导帧 / 首帧锚定 / 独立重建（舞蹈路线的引导帧 AddGuide 决策见 `h3-multimodal-prompt §6.1`）。文字 handoff 不是视觉连续的充分证明。

→ 编译 H3：逐 Job 写英文执行描述，遵守 `h3-multimodal-prompt` 官方模式字段；一镜一 Job，不写 `[Shot 2+]`；正文不出现任何编号、卡片名、规则原文或理论说明。

### D6 独立质量审核与成片评估

**三份报告绝不混分**：

| 报告 | 负责 | 结论名称 |
|---|---|---|
| 结构合规报告 | Python 硬校验（字段/时间/Job/资产/规则来源） | `PASS / FAIL` |
| 导演设计审阅 | 独立 Reviewer（剧情因果/表演/信息/技法适配/镜头表达） | `APPROVE / REVISE / BLOCKED` |
| 成片执行评估 | 实际视频抽帧与播放审阅 | `PASS / PARTIAL / FAIL / NOT_RUN` |

没有实际成片时第三份必须 `NOT_RUN`；生成计划的模型自评只能标 `self_review`，不能单独满足独立审阅门。审阅维度与红线见 `references/drama-scorecard.md`；三份审核报告统一落盘 `task/drama_review/`（`plan_review.json` / `prompt_review.json` / `final_film_review.json`），结构与 `review-check` 门见 `references/drama-review-protocol.md`。

执行顺序：先 `python tools/validate_drama_plan.py check task/director_plan.json` 过结构 → 再独立导演审阅（报告落 `task/drama_review/plan_review.json`）→ 才允许写最终 H3 → **写提示词前编译生成上下文**：`python tools/build_drama_generation_context.py task/director_plan.json task/drama_contract.json --out task/drama_generation_context`，并确认模型输入确实包含对应 Job 的上下文与验收标准 → 独立提示词审核（`prompt_review.json`，十个维度逐项 PASS/ISSUE/NOT_APPLICABLE，依据与正文分离）→ build 后联合校验 check `--project project.json` 与 `validate_prompts.py` → 成片后成片审核（`final_film_review.json`，无实际视频只能 `NOT_RUN`）。计划落盘后立即校验，不要等提示词写完（教训：五万字符计划漏一个花括号，13 段提示词全部返工）。

## 三、镜头预算五问

定镜头数前先问：观众此刻应该知道什么？人物正在隐藏什么？权力关系有没有变化？有无必要改变观看视点？摄影机能否通过运动完成原本需要剪辑的信息交接？

**镜头数由戏剧事件决定，不由剧本字数决定。** 不是每 15s 都要一个小高潮。

## 四、检索与有界阅读

规则库 `references/source-library/lapian-research/`（594 索引规则 + 57 蓝图 + 193/198 案例）。**不通读，不把规则粘进提示词。**

- 统一入口：`python tools/search_drama_knowledge.py rules|cases|blueprints|show|check`；每场按 D4 七步先问题后检索。
- 决策卡（24 张）是**诊断问题与候选入口**，不是必经模板或普遍语义；每张的适用条件、误用风险、替代方案见 `references/decision-cards.md`。不要把"后退=不信任"这类情境表达当人物动作通则。
- 每场选用规则不超过 6 条，编号与选择理由写进 `knowledge_decisions`；引用 `DR-*` 必须回到原文定位。
- 摘要只帮助定位；最终引用前必须打开原文对应段落。
- 索引由 `tools/build_drama_rule_index.py` 与 `tools/build_drama_knowledge_index.py` 生成；`--check` 检测原文漂移。
- 本文件被安装到其他技能目录时，路径相对于 `SKILLPACK_ROOT`。

## 五、硬规则

1. `mode=drama` 没有 `task/director_plan.json` 且结构校验与独立审阅未过，不得写最终 H3 提示词。
2. 一个 Job 一个真实镜头（固定时长例外须写明理由，≤3 镜）。
3. 不出图像分镜：不产宫格、关键帧图、视觉分镜图。
4. 每个 Job 一个主运镜动机；`MOVEMENT: none`（锁定机位）是完整设计，与运动同权；不写度数；不写"电影感""专业运镜"当要求。
5. 装不下就拆段或推迟信息，不压缩。
6. 规则原文、决策卡、`DR-*` 编号不进 H3 正文。
7. 节奏偏好由用户选项决定（`USER_INPUT_GUIDE.md` §6），不改变上述硬规则；节拍数、镜头数、镜长、停顿比、静默长度、台词形态由独立审核按上下文判断，校验器不设合格线。
8. 只要提示词不进执行路线的任务：固定目录 `<主题>_<变体>/prompts/segNN.md`，一 Job 一文件，文件含 `## H3 BODY (English only)` 分隔标记（前中文设计说明、后英文正文），不生成 project.json、不复制 Runner 与启动脚本（`PROJECT_SCAFFOLD.md §0`）。
9. 拉片技巧不得覆盖用户要求、参考图权责、资产事实或工作流能力；不得为套用技法新增原剧本没有的道具、人物、光影或场景。
10. 结构合规分不是导演分，更不是成片分；无成片不得宣称执行通过。

## 六、降级

- 拉片库或索引不可达：仍按 D0–D6 规划，但 `knowledge_status=unavailable`、`status` 只能是 `unverified_draft`，明确告知用户"未经导演决策规则校验"。不得声称"已按导演决策层规划"。
- 工作流时长能力未知：按可调、上限 15s 处理，并在 D5 提醒先做工作流分析。
- v1 计划迁移到 v2：旧计划无知识决策记录标 `legacy_untraced`，不自动伪造选择理由；旧 `review` 标 `self_review`。

## 七、相关文件

- 上游 `skills/novel-to-assets/SKILL.md`；下游 `skills/h3-multimodal-prompt/SKILL.md`（§9 逐 Job 编译）、`skills/h3-camera-director/SKILL.md`（五段机位块）。
- `references/film-type-state-machine.md`、`references/segment-continuity-and-handoff.md`、`references/visual-art-direction.md`、`references/script-craft.md`、`references/drama-scorecard.md`、`references/drama-review-protocol.md`（独立审核协议）。
- `references/lapian-adaptation-rules.md`（迁移层）、`references/decision-cards.md`、`references/rule-index.json` / `case-index.json` / `blueprint-index.json`。
- `tools/search_drama_knowledge.py`、`tools/build_drama_knowledge_index.py`、`tools/validate_drama_plan.py`（check / score / knowledge-check / review-check）、`tools/build_drama_generation_context.py`（生成上下文编译器）、`schemas/director-plan.schema.json` / `director-plan-v2.schema.json` / `director-plan-v3.schema.json`、`schemas/drama-contract.schema.json`、`schemas/drama-review.schema.json`。
