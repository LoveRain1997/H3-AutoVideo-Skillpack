# Drama Scorecard —— 短剧定稿前强制评分门禁

> **定位**：与 `DANCE_PROMPT_COMPLIANCE_AUDIT.md` 对等的 drama 审核层。`director_plan.json` 过结构校验后，用本评分卡在定稿前打分；任何硬门禁不过，不得写最终 H3 提示词。
> **强制时机**：`mode=drama`，SD6 评审通过、`validate_drama_plan.py check` 无 error 之后，写 `scenes[].prompt` 之前。
> **机器实现**：`python tools/validate_drama_plan.py score task/director_plan.json [--project project.json] [--json]`，产物 `task/drama_score.json`。

## 一、两层结构：硬门禁 → 百分制评分

硬门禁 **fail-closed**：任一不过即否决，不进入计分。

| 门禁 | 检查内容 | 关联校验码 |
|---|---|---|
| G1 计划与知识状态 | 计划存在、schema 正确；`final` 须 `knowledge_status=available`，规则库不可达只能 `unverified_draft`；评审项 verdict 须 `pass` | PLAN-SCHEMA / KNOWLEDGE / SCENE-EMPTY / REVIEW- |
| G2 一镜一 Job | 一个 Job 一个真实镜头；固定时长工作流例外须 `exception_reason`，≤3 镜 | JOB-MULTI-SHOT |
| G3 容量与时长 | Job 0.5–15s；capacity 五项加总 = 时长（±0.5s），不靠压缩塞入 | JOB-SECONDS / JOB-CAPACITY |
| G4 交接连续性 | 跨 Job 交接三字段逐字一致；拆镜 `split_reason` 非空；延伸状态不重置 | HANDOFF-* |
| G5 规则可溯源 | 引用的 `DR-*` rule_id 全部可解析；H3 正文无规则编号/中文规划注记/度数标签 | RULE-ID |
| G6 对白可追溯 | 有台词的 Job，台词表含 speaker / language / verbatim 文本；台词不超对白容量；禁止即兴加词 | JOB-LINE / DIALOGUE-OVERLOAD |

## 二、评分维度（100 分）

| 维度 | 权重 | 考核点 | 量化标尺 |
|---|---:|---|---|
| **D1 戏剧因果与节拍** | 20 | 一场一事一转折；beats 成链（欲望→阻碍→策略→反应→翻转）；无并列流水账；密度合理 | 15s 段 5–10 拍；单拍 1.5–6s；事件数 / 转折数不超默认（无 `budget_note` 时） |
| **D2 开场钩子与结尾卡点** | 15 | 前 3–5s 进入冲突 / 异常 / 关键台词；段尾落在反应或悬置，不拖抒情；非终段留 continuation state | 首镜 `cut_in_reason` 非纯建立空镜；首 beat 带 `hook`；末镜 `cut_out_reason` 为落点 / 余韵；终段外 `handoff_out` 非空 |
| **D3 人物目标与认知状态** | 15 | 各方目标 / 动机 / 已知 / 误解明确；情绪变化有触发；不提前表现未知信息；交接带认知 / 道具 / 情绪状态 | 每 beat 有 `goals`；跨 Job 交接含 `knowledge_state` / `prop_state` / `emotional_state` |
| **D4 调度与权力关系** | 12 | 每步移动有含义；机位高度 / 带机方向编码强弱；守轴，越轴带语义；光色质感服务本场情绪且跨 Job 连续 | `blocking.movements` 每条有 `meaning`；`axis` 已建立；越轴镜头有动机说明；`art_direction` 跨 Job 不漂移 |
| **D5 镜头动机与删镜测试** | 12 | 每镜答得上去掉它失去什么；切点有目的；无装饰运镜；静止写死 | `delete_test.verdict=keep` 且 answer 具体；`camera_motivation` 单一或 `MOVEMENT: none` |
| **D6 时间预算与节奏呼吸** | 13 | 台词字数 ÷ 语速 ≤ dialogue 容量；反应停顿留足；快慢相间；快切后有缓冲；节奏偏好与档位一致 | 中文 4 字/秒（西语 2.5 词/秒）；pause 占比 10–25%；连续 emphasize 后接 observe/pause；偏好档位匹配；无对白段有可见事件；台词无碎句连篇、不替画面交代地点 |
| **D7 对白口型与声音分层** | 8 | 说话人归属正确；说话者面部可读；听者不抢口型；对白前景，环境声 / 配乐让位；无未分配旁白 | 台词表 speaker 与可见面镜头对应；`<d>` 语言标签齐全；台词 Job 标 `face_visible` |
| **D8 连续性与资产锁定** | 5 | 场景 / 身份 / 道具 / 屏幕方向跨 Job 承接；参考图职责不串 | handoff 一致；`ref_assets` 均已定义；无身份漂移描述 |

## 三、放行门槛与分级

- **放行条件**：G1–G6 全过；总分 ≥ 80；关键项 D1 ≥ 12、D3 ≥ 9、D6 ≥ 8（各该项 60%）。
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

| 标尺 | 计算式 | 越界处理 |
|---|---|---|
| 节拍密度 | `len(beats) / scene_seconds × 15`（拍/15s）；单拍均值 = `scene_seconds / len(beats)` | 单拍 <1.5s 或 >6s：warning（过密=赶 / 过疏=慢） |
| 台词容量 | 所需秒 = 中文字数 ÷ 4 + 西语词数 ÷ 2.5；比对 `capacity.dialogue` | 超出 +0.5s：`DIALOGUE-OVERLOAD`（error，赶）；dialogue 容量 >0.5s 但无台词：`DIALOGUE-UNBUDGETED`（warning，慢 / 虚报） |
| 停顿配比 | pause 镜头总时长 ÷ 场景时长（A 型一镜到底豁免） | <10%：缺缓冲（赶）；>40%：拖沓（慢） |
| 开场钩子 | 首 beat 带 `hook`；首镜非纯建立空镜 | 无标记：D2 扣分 |
| 段尾卡点 | 末 Job `handoff_out` 三字段非空；非终段有悬置信息 | 空交接：error，D2 / D8 扣分 |
| 事件 / 转折 | `events_per_scene`、`turns_per_scene` 超默认且无 `budget_note` | warning |
| 交接完整度 | 跨 Job 新增 knowledge / prop / emotional 状态字段逐字一致 | 不一致：error；上一 Job 带出、下一 Job 丢失：warning |
| 段长推导 | Job 时长由表演/动作/台词/运镜/反应五项推导；15s 是上限不是目标 | 全部 Job 贴顶（≥14.5s）：`JOB-DURATION-PACKED`（warning，提示偏满、缺呼吸） |
| 评审证据质量 | notes 长度 ≥8 字符；evidence 对象类型与评审项维度匹配（机位/景别项引 shot/job，调度/信息项可引 scene） | notes 过短：`REVIEW-NOTES-WEAK`（warning）；证据类型与维度不相关：`REVIEW-EVIDENCE-WEAK`（warning，弱信号不否决） |
| 节奏档位匹配 | `rhythm_preference`（fast_conflict / standard / slow_mood / auto）下，节拍密度、平均镜长、停顿配比落在档位区间 | 偏离档位：`RHYTHM-PREFERENCE`（warning，换档或写 budget_note）；非法档位值：error |
| 伏笔台账 | 每条 `foreshadows` 链的 planted/payoff id 存在，且埋设早于回收 | 引用未知 id：`FORESHADOW-UNKNOWN`（error）；埋设晚于回收：`FORESHADOW-ORDER`（warning） |
| 无对白段 | 非停顿镜头无锁定台词且 Job ≥8s（镜头无 budget_note）：`RHY-LONG-SILENCE`；对白与动作预算为 0 而表演加反应 >4s：`RHY-NO-EVENT`（warning，D6 扣 2） | 无对白段必须有可见事件，呼吸口 2–4s（DC-23） |
| 台词形态 | 连续 ≥4 条不超过 4 字：`LINE-FRAGMENT-RUN`；同一 Job ≥2 条台词点了具体地点：`LINE-EXPOSITION`（warning，D6 扣 1） | 一句一事；地点时间交给画面（DC-24） |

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

- `skills/drama-director/SKILL.md` SD6：导演评审 10 项过后，跑 `score` 出 `drama_score.json`；`blocked` 或 `rework_*` 不得进入提示词组装。
- `skills/h3-multimodal-prompt/SKILL.md` §9：只接收 verdict 为 `approve` / `approve_with_notes` 的 Job。
- `tools/validate_prompts.py`：`mode=drama` 门禁链的一部分；提示词定稿前复核评分未被回退。
