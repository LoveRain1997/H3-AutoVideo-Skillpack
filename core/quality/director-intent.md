# 顶层导演意图与动态分类审核（跨任务）

本文件统一创作流程、决策权责与质量保障机制，**不统一艺术风格、节奏或审美判断**。适用于短剧、舞蹈、动作迁移、Galgame 与音乐（独立歌曲及配乐）。

## 1. 决策权与继承链

```text
用户创作需求（题材、受众、审美、素材、硬约束）
  → 顶层总导演：风格、叙事节奏、情绪曲线、表演策略、摄影语言、声音策略与取舍
    → 专业导演：剧情/编舞/交互、调度、摄影、剪辑、声音的专业实现
      → 提示词编译：继承总导演决策，不擅自替换风格
        → G1/G2/G3 或 G10 分类自审 → 独立评审 → 生成执行与成片验收
```

- 总导演拥有创作决策权；下层导演拥有专业实现权；脚本只验证事实与执行绑定。
- 下层发现设计不可执行或存在艺术问题，可提出返修建议，但**不得静默修改创作方向**；错误设计回到母稿，表达丢失回到提示词。
- **禁止未经决策的默认审美**：程序、模板、专业方法和编译阶段不得自动替导演选择快/慢、静/动、固定/运动、有配乐/无配乐或某种电影节风格。
- 用户明确选择优先；用户未指定时由总导演结合作品、受众与原作自主决定并写明理由。
- **音乐导演的两种模式**：独立歌曲创作时音乐导演兼总导演（风格、曲式、能量曲线、歌词、编曲、演唱自决并写明依据）；为舞蹈、短剧、Galgame、动作迁移配乐时，总导演确定作品意图（情绪节奏、业务用途、人物设定），音乐导演负责专业实现，**不得擅自改变短剧情绪节奏或角色设定**，上游也不替音乐导演规定具体编曲手法。配乐任务在音乐意图的 `serves` 字段声明上游路线与范围，由解析器核对继承关系。

## 2. 统一意图契约：复用现有创作母稿

不新增强制项目文件。可选契约 `director-intent/v1` 嵌入各路线现有权威母稿：

| 路线 | 权威母稿 | 契约位置 |
|---|---|---|
| 短剧 | `task/drama/drama-plan.json` | 顶层 `director_intent`（兼容旧 `episode_engine.rhythm_preference` / `style_brief`） |
| 舞蹈 | `task/art-direction.json` | 顶层 `director_intent`（兼容旧艺术构思字段） |
| 动作迁移 | `master/transfer-plan.json`（或 `master/motion-sequence.json`） | 顶层 `director_intent`（兼容旧 `motion-sequence.authority/mode` 与 `transfer-plan.segments[].claim`） |
| Galgame | `task/galgame/story-master.json` | 顶层 `director_intent`（兼容旧画风/改编策略字段） |
| 音乐 | `music-plan.json`（独立音乐工作区）或 `task/music/music-plan.json`（工程内） | 顶层 `director_intent`（兼容旧的 `creative_goal/goal/brief`、`style/genre/mood/instrumentation/vocal/bpm/tempo/key/...` 与 `sections/form/arrangement/production/mix_intent` 等已声明字段）；不强制新文件，只要词/设计/提示词时也可只在设计文本中声明 |

同一路线存在多个候选母稿时（动作迁移的 `transfer-plan.json` / `motion-sequence.json`，音乐的工程内 / 工作区计划），**显式 `director_intent/v1` 优先于另一文件的旧字段推导**，不按文件遍历顺序决定创作权威；同一优先级（两者都显式，或都仅旧字段）才按上表母稿顺序取权威。任何候选母稿损坏仍直接报错，不被其他文件掩盖。

Schema 见 `schemas/director-intent-v1.schema.json`。核心字段（都可描述性扩展，**不是封闭枚举**）：

- `task_type`：任务类型/子类型；允许自定义子类型，但必须归属当前业务路线：等于路线名，或以 `路线/`、`路线:`、`路线-`、`路线.` 开头（如 `drama/suspense`）。路线不一致直接报错，避免加载错审核视角。
- `creative_goal`：受众与体验目标，字符串或开放对象。
- `style_brief`：视觉、表演、叙事风格，字符串或开放对象；允许新风格、混合风格。
- `rhythm`：`strategy` 为开放式字符串，`rationale`、`progression`、`intentional_pauses` 说明节拍如何随场景/段落变化。
- `creative_mode`（舞蹈路线）：`original` = 不依赖参考视频自主编舞；`reference_assisted` = 参考视频仅作为可选分析证据，不是导演权威或固定模板。参考视频的分析产物只写 `task/reference-analysis.json` 一个可选容器文件（`references[]` 可容纳多个参考），不新建多套平行母稿。
- `dance_intent`（舞蹈路线）：`primary_style` / `secondary_styles` / `artistic_thesis` / `performance_character`，开放描述，不封闭风格枚举。
- `rhythmic_direction`（舞蹈路线）：`density_development` / `body_language_priorities` / `contrast_strategy`，要求导演说明动作密度如何随音乐发展、身体语言优先级与快慢/停顿/爆发反差；它是创作判断，不是动作数量配额或硬门禁。
- `visual_direction`：`camera_language` / `editing_language` / `shot_rhythm`，指导摄影与剪辑节奏；镜头运动不替代身体动作。
- `reference_inputs`（可选）：参考输入及授权边界数组。每项至少 `reference_id`、`source_type`，可写 `authority_scope`、`applicable_targets`、`confidence`、`adaptation_status`、`adopted_reason`、`rejected_reason`；未授权维度不得自动采用参考规则。
- `execution_intent`：表演、摄影、剪辑、声音如何承载风格（描述性）。
- `creative_priorities`、`review_focus`：本片优先级与项目专项审核关注点。
- `scoped_exceptions`（可选）：导演批准的局部例外数组。每项必须写 `scope`（受影响的段/镜/场景 ID 数组）、`override`（在该范围内允许或改变什么）、`authority`（谁授权）和 `source`（可追溯的母稿章节/用户指令位置）。它只携带到审核请求与 `audit-basis`，不得改写全局创意目标；审核在声明 scope 内按例外判断，scope 外仍按全局意图。没有可追溯授权来源的例外不得写入。
- `serves`（可选，业务继承）：专业层为上游业务配乐/服务时声明 `{"route": "drama|dance|galgame|motion_transfer", "scope": "交付范围", "intent_sha256": "可选固定上游意图指纹", "relationship": "可选：follow / counterpoint / contrast 等开放描述", "authorization": "可选：谁授权了该关系"}`。`resolve_for_project("music")` 解析时会把上游路线的声明结果附在 `inherited`（含 `status`：`inherited` / `pinned` / `stale_pin` / `upstream_undeclared` / `unsupported_upstream_route`，以及 `relationship`、`authorization`、`recheck_required`），下游适配层与评审据此读取继承意图；上游未声明如实报告，不代选默认。
  - 继承边界：①上游正常声明 → 继承其创作目标、情绪节奏与业务用途；②上游变化 → 解析结果随之更新；若音乐计划在设计时存了 `intent_sha256` 固定，则给出 `stale_pin` + `recheck_required=true`，**提示重新判断受影响的音乐设计是否适用，不自动强制重新生成**；③`upstream_undeclared` → 不补默认审美；④独立音乐创作不写 `serves`，不要求存在上游工程；⑤用户明确指定的音乐风格/语言/反差要求优先，写入音乐自身意图并注明来源，`serves` 只约束业务用途、情绪节奏与角色设定，不覆盖用户明示；⑥音乐与画面有意形成反差时，在 `serves.relationship`（如 `counterpoint`）与 `serves.authorization` 记录总导演或用户授权，L2 审核不得把授权反差判为意图丢失。

- **指纹分层**：音乐导演解析结果保留音乐自身创作意图的 `intent_sha256`（定义不变），另输出审核依赖指纹 `intent_dependency_sha256`，把 `serves` 上游路线的状态与实际指纹（或独立创作时的无继承状态）纳入。上游短剧/舞蹈等修改创作意图而音乐设计不变时，音乐自身 `intent_sha256` 不变，但依赖指纹变化：旧解析/旧审核失效（`E_DIRECTOR_INTENT_STALE`），要求音乐导演重新判断现有音乐是否仍适用，**不强制重新生成**。`audit-basis --route music` 同时暴露两个指纹；篡改依赖指纹按 `E_RESOLUTION_TAMPERED` 拒绝。
- **生成来源绑定**：Runner 提交/完成生成时把当时解析的导演意图来源（路线、母稿、`intent_sha256`、音乐依赖指纹）写入 `.run_state.json` 条目的 `director_intent` 字段。成片审片带 `--project` 时除核对当前母稿外，还读取该来源记录：当前母稿与生成时记录不一致则拒绝并标记 `generation_intent.state=MISMATCH`（旧视频不能证明按新意图生成）；旧工程无记录如实标 `NOT_RECORDED`，不伪造一致。

旧母稿没有显式契约时，代码仅从已声明字段推导（如短剧 `rhythm_preference`/`style_brief`、舞蹈 `art-direction` 全文、动作迁移 `authority`/`mode` 或分段 `claim`、Galgame `visual_style`/`adaptation_policy`、音乐 `music-plan` 的 goal/style/tempo 等字段）；**母稿有效但没有任何声明则返回 `declared=false` / `strategy=undecided`，不补默认风格**。母稿存在但无法读取、JSON 损坏或顶层非对象时返回结构化错误（`E_MASTER_UNREADABLE` / `E_MASTER_INVALID`），不会被伪装成 `undecided`。完全找不到母稿时解析器仍可返回 `declared=false`（创作早期合法）；提示词审核、生成与最终验收等阶段是否必须存在母稿，由既有阶段合同判断，不在解析器中全局禁止。

运行时结构校验与 Schema 一一对应（必填字段、字符串/对象类型、数组项、`rhythm` 与 `execution_intent` 对象类型、非空白内容）。编辑器修改节奏时：存在显式 `director_intent` 就只改其中的权威 `rhythm.strategy`，不改旧的 `episode_engine.rhythm_preference`；保存后重新解析并返回新的 `intent_sha256`。

成片审片证据需内嵌并校验 `director_intent` 与 `intent_sha256`：解析结果文件会重算指纹并拒绝伪造/篡改；传 `--project --route` 时还会与当前母稿重新解析的指纹核对，过期解析直接拒绝。最终阶段若存在 `review/film-review.json`，要求绑定状态为 `VERIFIED_AGAINST_MASTER` 且指纹等于当前母稿；`director_intent_binding.generation_intent` 区分生成来源一致（`MATCH` / `PARTIAL`）、不一致（`MISMATCH`，审片拒绝）与旧工程未记录（`NOT_RECORDED`）。

## 3. 风格与节奏自由组合

路线参考方向只作为知识库示例，不是封闭选项，也不限制导演定义新风格、混合风格或在不同段落改变节奏：

| 任务类型 | 参考方向示例（非全部） |
|---|---|
| 短剧 | 商业爽剧、悬疑、电影正剧、轻喜剧、情感剧、动作剧 |
| 舞蹈 | 快节奏编舞、古典舞、抒情舞、爵士、走秀式编舞 |
| Galgame | 日常互动、情感沉浸、悬疑探索、喜剧互动 |
| 动作迁移 | 忠实复现、风格迁移、镜头复现、创意融合 |
| 音乐 | 流行、摇滚、国风/民乐、电子、爵士、古典、说唱、影视感、用户自定义混合曲风；曲式（有无副歌、有无 Drop）由歌曲与用途决定 |

**不是禁止慢节奏，而是禁止未经导演决策产生的慢节奏。** 同样，选择快节奏也不等于机械堆切镜、运镜、对白或反转。音乐同理：高燃不等于战鼓，煽情不等于钢琴独奏，古风不等于古筝，舞曲不等于 128 BPM，所有歌不必有副歌——**不是禁止这些选择，而是禁止未经导演决策的默认套用**。

## 4. 四层动态提示词自检（在现有 G1/G2/G3 内执行，不新增轮次）

| 层 | 作用 | 检查内容 |
|---|---|---|
| **L0 通用事实** | 所有任务共享 | 时间轴合法性、参考图引用与权责、身份/服装连续、音频绑定、生成能力与参数一致 |
| **L1 任务类型** | 按 dance / drama / galgame / motion_transfer / music 加载 | 该任务的专业创作要求（见下表） |
| **L2 风格适配** | 从 `director_intent` 动态生成 | 提示词是否表达所选风格、节奏、摄影语言、表演与声音策略；检查意图丢失/异化/空转 |
| **L3 项目专项** | 从 `review_focus` 与当前风险生成 | 特殊转场、指定镜头、复杂动作、参考素材权责、特定剧情状态等 |

**按需加载**：评审请求只注入当前业务路线的审核问题（`review_io_contract` 的 route_questions）、当前路线导演台段落、声明的 `director_intent` JSON 与 L0–L3 协议；不再整份注入通用自检手册或其他任务/风格检查。

音乐交付（歌词、音乐设计、平台提示词、经授权的生成候选、配乐交接）沿用同一 L0–L3 分层，操作卡见 `skills/music-director/references/review-and-audit.md`：L0 事实由脚本核对（字符限制、文件、时长、格式、授权、音频绑定）；L1 专业、L2 风格、L3 专项由 AI 自检；**实际听感由用户或具备实际音频理解能力的评审确认，未执行标 `UNVERIFIED`**。必须区分**设计意图 / 模型输入 / 生成事实**：提示词写了 BPM、五声音阶或纯钢琴桥段，不等于生成结果满足；未测量写"未验证"。音乐配乐任务另需核对 `serves` 继承的上游意图是否被遵守（情绪节奏、角色设定未被擅改）。

### 任务类型检查重点（思考方向，不是评分指标）

| 维度 | 短剧 | 舞蹈 | Galgame | 动作迁移 | 音乐 |
|---|---|---|---|---|---|
| 时间组织 | 戏剧节拍 | 音乐乐句 | 交互节点 | 原始动作时间轴 | 乐句、拍位、段落与能量曲线 |
| 人物表现 | 表演与动机 | 编舞与身体表现 | 角色性格 | 动作还原 | 演唱声线、咬字与叙述者口吻（角色词） |
| 摄影 | 叙事与人物关系 | 动作展示与构图 | 沉浸感与视角 | 原始镜头关系 | —（不适用；媒介约束改看"功能对齐"） |
| 声音 | 对白、音效、配乐 | 音乐与动作同步 | 配音、交互音效 | 原音频同步 | 词曲编唱、音色织体、动态与响度、对白避让 |
| 连续性 | 剧情状态 | 姿态与动作链 | 分支状态 | 动作轨迹 | 动机/主题与和声的延续、调性/音色一致性 |
| 核心质量 | 叙事感染力 | 编舞艺术性 | 互动体验 | 迁移忠实度 | 听觉体验与风格兑现（旋律、演唱、混音、情绪） |

### 同任务不同风格的差异（示例）

短剧：

| 检查内容 | 商业爽剧 | 电影正剧 | 悬疑剧 |
|---|---|---|---|
| 长时间沉默 | 检查是否拖沓 | 检查表演与潜台词 | 检查悬念是否累积 |
| 固定机位 | 检查信息表达效率 | 检查构图与表演 | 检查压迫感 |
| 快速切镜 | 检查冲突与信息兑现 | 检查是否破坏情绪 | 检查信息揭露顺序 |
| 慢速对白 | 检查是否削弱张力 | 检查人物真实性 | 检查是否制造紧张感 |

舞蹈：

| 检查内容 | 快节奏编舞 | 古典舞 | 抒情舞 |
|---|---|---|---|
| 动作密度 | 检查音乐重音与动作变化 | 检查身韵与动作层次 | 检查情绪表达 |
| 长动作弧线 | 检查是否拖拍 | 检查圆润与连贯 | 检查呼吸感 |
| 旋转 | 检查节奏和视觉效果 | 检查重心与技术 | 检查情绪动机 |
| 局部特写 | 检查是否强化动作 | 检查手眼身法表达 | 检查情绪细节 |
| 镜头运动 | 检查动势配合 | 检查身体线条 | 检查情感表达 |

音乐：

| 检查内容 | 流行舞曲 | 抒情叙事歌 | 用户自定义混合曲风（如后摇×国风） |
|---|---|---|---|
| 前奏长度 | 检查是否快速进入律动 | 检查是否建立了叙事气氛 | 检查是否按渐强结构铺垫 |
| 副歌/释放段 | 检查 Hook 与律动是否兑现 | 检查情绪命题与可跟唱性 | 不要求传统副歌，检查高潮崩发是否成立 |
| 配器密度 | 检查四踩推进与层次变化 | 检查留白与单件乐器是否到位 | 检查笛/箫与电吉他铺底的融合是否清晰 |
| 自定义风格命名 | 不适用 | 不适用 | 检查是否被平台默认风格覆盖；未被授权改变即视为意图丢失 |

这些是评审思考方向，不是机械评分指标；具体风格未列及时，评审从 `director_intent` 推导关注点，不得硬套表格。

## 5. 意图传递链与三类失败

```text
导演意图（母稿 director_intent 或兼容字段）
  → 任务专业设计（剧情/编舞/交互/音乐设计：词曲编唱配）
    → Scene / Shot / Segment（表演、摄影、节奏、声音）或音乐 cue/歌词/结构
      → Prompt Compilation（视频模型提示词或音乐模型输入：caption + 歌词 + 实际可传参数）
        → G1/G2/G3 分类自检（含 L0–L3）
          → 独立评审（按任务与风格判断艺术质量）
            → 生成与成片/成品验收（对照实际成片或实际音频与导演意图）
```

音乐路线还要单独对账三层，不得把上层当下层事实：**设计意图**（希望音乐怎样）→ **模型输入**（适配层实际能传的字段，如 ACE 的 caption/lyrics/duration/seed）→ **生成事实**（实测时长、BPM、响度、实际演唱歌词、段落 cue 遵循度）。配乐任务（`serves`）的验收还要看上游导演意图是否被保持。

审核必须定位具体场景/提示词/意图项，重点识别：

- **意图丢失**：总导演要某风格，下层却套用无关模板。
- **意图异化**：把“强节奏”执行成每秒切镜、人物无意义乱动。
- **意图空转**：字段写了策略，但实际对白、动作、摄影、声音与剪辑没有体现。

## 6. 职责边界与禁止项

| 检查项目 | 负责方 |
|---|---|
| 导演意图是否存在、结构合法、路线匹配、母稿是否损坏 | 脚本 |
| 任务类型与评审配置是否匹配 | 脚本（路线交叉校验 + 按需加载当前路线问题） |
| 提示词/上下文绑定最新导演意图版本 | 脚本（指纹；编辑权威字段后重算） |
| 修改导演意图后旧评审失效 | 脚本（audit-basis 重算；成片证据 `--project` 母稿指纹核对） |
| 是否执行必要独立评审 | 脚本检查回执；AI 实际审查 |
| 节奏是否拖沓、舞蹈艺术性、摄影是否符合风格 | AI 独立评审 |
| 风格选择是否合理、创作取舍 | 用户 / 总导演 |

禁止重新引入：固定切镜次数、固定动作密度、审美关键词黑名单、固定运镜数量、强制所有短剧 `payoff`、强制所有舞蹈 fast choreography、按关键词次数判艺术质量、用脚本代替独立 AI 评审。

## 7. 武打、特效与特摄的导演声明边界（drama / motion_transfer）

高阶动作与特效能力不新增母稿、独立门禁或资产库，全部落在现有权威文件：

| 导演决定 | 落点 | 说明 |
|---|---|---|
| 世界规则（轻功/魔导/机甲惯性/特摄爆炸、能量代价、惯性规则） | `director_intent.execution_intent`（开放描述字段，如 `world_rules`） | 不套默认牛顿物理；规则一旦声明，跨镜、跨 Job 保持一致，变更须显式改声明 |
| 攻防动作链 | `drama-plan.json` 的 `scenes[].combat_events`（Scene 时钟） | 由导演按动作复杂度声明；普通文戏不写，脚本不按关键词判断 |
| 特效表现与因果 | `scenes[].vfx_events`（`trigger_ref` 指向真实触发事件，`layer` L1–L6） | 无触发源的特效不写；与动作阶段耦合，遵守已声明的世界规则 |
| 兵器/关键实体与战损 | `blocking.prop_states` + `asset-registry` 状态版本（`variant_of`/`state_key`/`effective_scope`）+ `state_timeline` | 不另建机甲/武器资产库；兵器与挂载数量按镜守恒 |
| 冲击帧/顿帧/变速 | 导演层设计记录与成片后编辑路线 | H3 可请求近似物理观感但不保证精确帧级；精确帧级只在成片审核后编辑，不默认与模型生成叠加 |
| 战斗声音派生 | `scene_timeline.sound_events`（`trigger_ref` → `CBT-*`/`VFX-*`） | 对白清晰优先；H3 原生对白与拟音分轨按项目实际音频能力选择，不强制统一引擎 |

- **权限不变**：动作复杂度、是否使用精确帧级效果、是否启用动作预演均由导演决定并留理由；不设固定动作数量、特效数量、顿帧帧数或速度倍率配额。
- **脚本边界不变**：脚本只校验结构、Scene 时钟算术与引用存在性（`drama_timeline.py`）；动作好不好看、特效是否符合世界规则由独立 AI/导演评审判断。
- **知识按需**：需要时用 `knowledge search --library combat` 检索武打动作链、特效层次与风格包，读原文后落实到现有母稿，不把术语或数值直接写进 H3 正文。
## 8. 全业务视觉状态与动作预演判断（v2 增量）

- **三层分离**：专业知识是横向能力（按当前问题检索），业务路线是纵向任务所有者（dance / drama / motion_transfer / galgame），引擎能力是执行事实；三者不可混用。武打、特效、特摄、机甲只是专业导演路线，不另建平行 Runner、母稿或状态计划。
- **业务适配**：Dance/MV 沿用唯一源链，MV 是 Dance 的复合导演意图（允许叙事、亮相、情绪段、道具与特效），歌词/音乐只驱动节奏与表演，不自动改场景昼夜或生成魔法；Drama 复杂动作事件关联既有 blocking/camera/sound 轨，场景母图与镜头构图分离；Motion Transfer 的源视频按源时间抽帧、保留源→目标时间映射，优先复用真实抽帧，不把抽帧宫格冒充精确姿态控制；Galgame 状态按事件/分支作用域登记，不把未选分支状态带进当前分支，静态立绘不强制动作分镜。
- **Hero 与动作风险独立**：Hero 是叙事/表演记忆点，不等于高难动作，也不等于预演采样模式 `hero`；视觉重要性、动作风险、参考控制需求分别判断。动作时刻是否必须预演复用现有 `action_previsualization` 的显式三态：`status: "required"`（写 `reason`、最小充分 `moments[]` 与 `delivery`）、`status: "not_required"`（写 `reason`，不得带 `moments`/`delivery`）、`status: "unresolved"`（尚未决定，阻断正式编译/生成；必须先改成 required 或 not_required）。不写该字段表示导演未声明动作预演，不等同于 `not_required`。不设固定关键帧或宫格数量；`keyframe_shots` 独立决定哪些静帧升级为 H3 参考。
- **动作预演计划**：`action_previsualization.moments[]` 可含 `state_ref`（Scene 状态快照）、`camera_ref`（Scene 相机事件）与 `depends_on[{moment_id, inherit[]}]`。依赖拒绝循环/未来依赖/未知 ID；`inherit` 只列动态维度（pose / blocking / equipment / damage / environment / camera），永久身份锚点每次单独传入。景别与镜头运动由现有摄影导演负责；脚本只验结构、时间与引用，不按关键词判复杂度。
- **失效传播按依赖**：上游选图或某节点状态变化只使依赖它的后继及相关 Job 失效，不要求整片重生成；已批准动作参考仍是软参考，不承诺模型逐格复现，精确帧级顿帧/冲击帧只在成片后编辑。
