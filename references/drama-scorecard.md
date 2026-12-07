# Drama Scorecard —— 结构合规报告（不是导演质量分，也不是成片分）

> **三份报告绝不混分**：
>
> | 报告 | 负责对象 | 自动化程度 | 结论名称 |
> |---|---|---|---|
> | **本文件 + `validate_drama_plan.py check/score`** | JSON、字段、时间、Job、镜头覆盖、资产引用、规则来源 | Python 硬校验 + 启发式计分 | `PASS / FAIL` |
> | 导演设计审阅（独立 Reviewer + 必要人工裁决） | 剧情因果、人物策略、表演、信息释放、技法适配、镜头表达 | 独立审阅，参见下方审阅维度 | `APPROVE / REVISE / BLOCKED` |
> | 成片执行评估（实际视频抽帧与播放审阅） | 生成画面是否实现计划、人物/服装/道具/空间连续性、表演与节奏 | 实片审阅 | `PASS / PARTIAL / FAIL / NOT_RUN` |
>
> 没有实际成片时第三份必须写 `NOT_RUN`；生成计划的模型自评只能标 `self_review`，不能单独满足独立审阅门。结构 100 分**不能**称为导演 100 分，也不能冒充成片通过。
>
> **强制时机**：`mode=drama`，D6 结构校验（`validate_drama_plan.py check`）无 error 之后、写 `scenes[].prompt` 之前，先过本结构门禁，再做独立导演审阅。
> **机器实现**：`python tools/validate_drama_plan.py score task/director_plan.json [--project project.json] [--json]`，产物 `task/drama_score.json`（结构报告）。

## 导演设计审阅维度（100 分，独立 Reviewer 用）

| 维度 | 分值 | 核心判断 |
|---|---:|---|
| 戏剧因果与场景目的 | 20 | 每场戏是否改变局面，行为是否由前因触发 |
| 人物目标与策略 | 15 | 人物是否在行动，而非只说台词或被动站立 |
| 演员表演与潜台词 | 20 | 能否转化为可执行动作、反应、节奏与对手关系 |
| 观众信息与情绪曲线 | 15 | 信息何时释放、观众比角色多知道或少知道什么 |
| 拉片技法适配 | 10 | 技法是否适合当前情境，有无过度套用、是否比较过基线 |
| 镜头与剪辑表达 | 15 | 景别、构图、运镜和切点是否真正增加叙事价值 |
| 连续性与可执行性 | 5 | 资产锚点、道具状态、Shot/Job 和 H3 是否可执行 |

审阅必须引用具体 Scene / Beat / Shot 证据，不得只写"很好""电影感强"。**不能直接 Approve 的情况**：人物策略改变但无触发刺激；重要反应无对手行为或台词触发；规则引用有效但不适用或未解释迁移了什么；关键镜头唯一理由是"电影感"；为展示技巧新增原剧本没有的道具/人物/光影；镜头语言改变角色身份或观众已知事实；一个 Job 出现第二个真实镜头且未走固定时长例外；没有成片却宣称执行通过。

## 一、两层结构：硬门禁 → 百分制评分

硬门禁 **fail-closed**：任一不过即否决，不进入计分。

| 门禁 | 检查内容 | 关联校验码 |
|---|---|---|
| G1 数据完整性 | 计划存在、schema 版本可分派（v1/v2/v3）；`final` 须 `knowledge_status=available`；评审项 verdict 须 `pass`；ID 唯一、节拍/镜头/Job 结构齐全、删镜测试、计划与 project.json 对齐、规则可溯源 | PLAN-SCHEMA / KNOWLEDGE / SCENE-EMPTY / REVIEW- / *-ID-DUP / BEAT- / GRAMMAR- / JOB-SPAN / SHOT-COVERAGE / SHOT-UNCOVERED / DELETE-TEST / PROJECT / RULE-ID |
| G2 技术执行能力 | Job 0.5–15s（或固定时长能力）；一镜一 Job（固定时长例外 ≤3 镜） | JOB-SECONDS / JOB-MULTI-SHOT |
| G3 时间轴完整性 | 全部时间窗合法且不超 Job 时长（v3 时间轴与台词窗；v1/v2 台词窗存在时同样检查） | TL-WINDOW / JOB-LINE-WINDOW / JOB-LINE-TIME / JOB-LINE-ID |
| G4 事件引用 | `line_id` / `trigger_event_id` / Beat / Shot 引用存在 | TL-REF |
| G5 台词同步 | 同步模式与实际时间窗相符（overlap / line_leads / action_leads / after_action）；台词逐字、不超物理口型容量 | TL-SYNC / DIALOGUE-OVERLOAD / JOB-LINE |
| G6 镜头连续性 | Job 起止状态、Shot 覆盖、交接状态一致 | HANDOFF-* |
| G7 摄影机调度结构 | 有移动必须有路径、动机或触发与结束状态；固定机位明确记录（合法设计，不扣分） | CAM-EVENT |
| G8 人物—摄影机联合完整性 | 运动触发可追踪：trigger 存在且时间关系成立；结束构图可对照 | CAM-REF |

> **G8 的边界**：G8 检查的是"结构上能否证明两条轨道已关联"，不是让 Python 判断摄影机拍得是否漂亮。摄影机运动引用不存在的动作 ID = 确定失败；该不该绕到人物背后 = AI 导演判断。

## 二、评分维度（100 分）

| 维度 | 权重 | 考核点 | 量化标尺 |
|---|---:|---|---|
| **D1 戏剧因果与节拍** | 20 | 一场一事一转折；beats 成链（欲望→阻碍→策略→反应→翻转）；无并列流水账 | 节拍数量与密度是**描述性统计**：一场一个核心事件可以有很多动作节拍；密度参照 `rhythm_preference` 档位由 AI 审核解读 |
| **D2 开场钩子与结尾卡点** | 15 | 前 3–5s 进入冲突 / 异常 / 关键台词；段尾落在反应或悬置，不拖抒情；非终段留 continuation state | 首镜 `cut_in_reason` 非纯建立空镜；首 beat 带 `hook`；末镜 `cut_out_reason` 为落点 / 余韵；终段外 `handoff_out` 非空 |
| **D3 人物目标与认知状态** | 15 | 各方目标 / 动机 / 已知 / 误解明确；情绪变化有触发；不提前表现未知信息；交接带认知 / 道具 / 情绪状态 | 每 beat 有 `goals`；跨 Job 交接含 `knowledge_state` / `prop_state` / `emotional_state` |
| **D4 调度与权力关系** | 12 | 每步移动有含义；机位高度 / 带机方向编码强弱；守轴，越轴带语义；光色质感服务本场情绪且跨 Job 连续 | `blocking.movements` 每条有 `meaning`；`axis` 已建立；越轴镜头有动机说明；`art_direction` 跨 Job 不漂移 |
| **D5 镜头动机与删镜测试** | 12 | 每镜答得上去掉它失去什么；切点有目的；无装饰运镜；静止写死 | `delete_test.verdict=keep` 且 answer 具体；`camera_motivation` 单一或 `MOVEMENT: none` |
| **D6 时间预算与节奏呼吸** | 13 | 台词字数 ÷ 语速在物理窗口内；停顿与节奏由导演语法和内容决定 | 中文 4 字/秒（西语 2.5 词/秒）是物理口径；pause 占比、镜长、静默长度是**描述性统计**，交给 AI 审核判断戏剧价值 |
| **D7 对白口型与声音分层** | 8 | 说话人归属正确；说话者面部可读；听者不抢口型；对白前景，环境声 / 配乐让位；无未分配旁白 | 台词表 speaker 与可见面镜头对应；`<d>` 语言标签齐全；台词 Job 标 `face_visible` |
| **D8 连续性与资产锁定** | 5 | 场景 / 身份 / 道具 / 屏幕方向跨 Job 承接；参考图职责不串 | handoff 一致；`ref_assets` 均已定义；无身份漂移描述 |

## 三、放行门槛与分级

- **放行条件**：G1–G8 全过；**任何未解决的结构错误都不得得到 `approve`**（门禁清单只覆盖已知错误族，`check` 报出的任何 error 都阻断计分放行）；总分 ≥ 80；关键项 D1 ≥ 12、D3 ≥ 9、D6 ≥ 8（各该项 60%）。
- **退出码**：`blocked` / `rework_pacing` / `rework_beats` 一律返回非零退出码，自动化流程不得把它们当成通过；只有 `approve` / `approve_with_notes` 返回 0。
- **分级**：

| 总分 | verdict | 处置 |
|---:|---|---|
| 90–100 | `approve` | 可定稿 |
| 80–89 | `approve_with_notes` | 放行，备注遗留问题 |
| 70–79 | `rework_pacing` | 退回节奏 / 镜头层返工（D5 / D6） |
| < 70 | `rework_beats` | 退回节拍重排（D1 / D2 / D3） |
| 任一门禁 fail | `blocked` | 不进入计分，先修硬伤 |

- **降级规则**：规则库不可达时，评分仅作参考，计划最高标 `unverified_draft`，不得落 `final`。

## 四、机器可算标尺（validator 实现）

> **口径**：下表中的节拍密度、停顿配比、事件/转折数、台词形态、无对白段长度都是**描述性统计**，validator 只计算并在 `drama_score.json` 里报告，**不作合格判定**；是否"过密/过疏/空转"由独立 AI 审核按创作契约与上下文判断（见 `references/drama-review-protocol.md`）。机器只否决物理不可行与结构损坏。

| 标尺 | 计算式 | 越界处理 |
|---|---|---|
| 节拍密度 | `len(beats) / scene_seconds × 15`（拍/15s）；单拍均值 = `scene_seconds / len(beats)` | **描述性统计**：密度本身不触发 warning；解读归 AI 审核 |
| 台词容量 | 所需秒 = 中文字数 ÷ 4 + 西语词数 ÷ 2.5；v1/v2 比对 `capacity.dialogue`；v3 比对台词自身时间窗 | 超出 +0.5s：`DIALOGUE-OVERLOAD`（error，物理不可行）；dialogue 容量 >0.5s 但无台词：`DIALOGUE-UNBUDGETED`（warning，慢 / 虚报） |
| 开场钩子 | 首 beat 带 `hook`；首镜非纯建立空镜 | 无标记：D2 扣分 |
| 段尾卡点 | 末 Job `handoff_out` 三字段非空；非终段有悬置信息 | 空交接：error，D2 / D8 扣分 |
| 交接完整度 | 跨 Job 新增 knowledge / prop / emotional 状态字段逐字一致 | 不一致：error；上一 Job 带出、下一 Job 丢失：warning |
| 段长推导 | Job 时长由内容推导；15s 是上限不是目标 | 全部 Job 贴顶（≥14.5s）：`JOB-DURATION-PACKED`（warning，提示偏满、缺呼吸） |
| 容量拆分（遗留） | v1/v2 的 capacity 五项是描述性拆分，轨道在真实表演中可重叠 | 加总 ≠ 时长：`JOB-CAPACITY-DESCRIPTOR`（warning，不再是 error） |
| 评审证据质量 | notes 长度 ≥8 字符；evidence 对象类型与评审项维度匹配 | notes 过短：`REVIEW-NOTES-WEAK`（warning）；证据类型与维度不相关：`REVIEW-EVIDENCE-WEAK`（warning，弱信号不否决） |
| 伏笔台账 | 每条 `foreshadows` 链的 planted/payoff id 存在，且埋设早于回收 | 引用未知 id：`FORESHADOW-UNKNOWN`（error）；埋设晚于回收：`FORESHADOW-ORDER`（warning） |
| 时间轴（v3） | 六轨道窗口合法、引用存在、同步模式与窗口相符、摄影机结构完整、触发时间可追踪 | 窗口越界：`TL-WINDOW`（error）；引用不存在：`TL-REF`（error）；同步不符：`TL-SYNC`（error）；移动缺路径/动机：`CAM-EVENT`（error）；触发时间倒挂：`CAM-REF`（error） |

## 五、评分产物 `task/drama_score.json`

```json
{
  "gates": {"G1": "pass", "G2": "pass", "G3": "pass", "G4": "pass", "G5": "pass", "G6": "pass"},
  "dimensions": {
    "D1": {"name": "戏剧因果与节拍", "score": 18, "max": 20, "deductions": []},
    "D2": {"name": "开场钩子与结尾卡点", "score": 13, "max": 15, "deductions": []},
    "D3": {"name": "人物目标与认知状态", "score": 14, "max": 15, "deductions": []},
    "D4": {"name": "调度与权力关系", "score": 11, "max": 12, "deductions": []},
    "D5": {"name": "镜头动机与删镜测试", "score": 11, "max": 12, "deductions": []},
    "D6": {"name": "时间预算与节奏呼吸", "score": 11, "max": 13, "deductions": []},
    "D7": {"name": "对白口型与声音分层", "score": 7,  "max": 8,  "deductions": []},
    "D8": {"name": "连续性与资产锁定", "score": 5,  "max": 5,  "deductions": []}
  },
  "total": 90,
  "verdict": "approve",
  "blocking": [],
  "warnings": [],
  "downgrade": null
}
```

## 六、接入点

- `skills/drama-director/SKILL.md` D6：导演评审过后跑 `score` 出 `drama_score.json`；`blocked` / `rework_*` 不得进入提示词组装（三者退出码均非零）。
- `skills/h3-multimodal-prompt/SKILL.md` §9：只接收 verdict 为 `approve` / `approve_with_notes` 的 Job；编译前必须先由 `tools/build_drama_generation_context.py` 产出并把对应 Job 的上下文传给模型。
- 独立审核报告（`task/drama_review/`）结构与一致性门：`python tools/validate_drama_plan.py review-check <report.json> [--plan ...]`；协议见 `references/drama-review-protocol.md`。
- `tools/validate_prompts.py`：`mode=drama` 门禁链的一部分；提示词定稿前复核评分未被回退。
