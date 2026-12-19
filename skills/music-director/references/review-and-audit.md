# 音乐自检与证据核对（L0–L3 + 实际听感）

> 适用：每次音乐交付前（歌词、设计、提示词、生成候选、配乐交接）。继承 `core/quality/director-intent.md` 的四层动态自检；**不新增审核轮次、评分表或关键词门禁**。脚本只验事实，艺术质量由 AI 自检与用户/具备音频理解能力的评审判断。

## 1. 四层自检 + 实际听感

| 层级 | 音乐审核内容 | 审核主体 | 说明 |
|---|---|---|---|
| **L0 事实** | 字符限制（caption + 歌词 ≤ 4096）、文件存在与可解码、时长、格式/采样率、授权与生成回执、音频绑定哈希 | 脚本 | 只做机械核对；PASS 只代表事实成立 |
| **L1 专业** | 作词（韵律/倒字/叙事/Hook/角色口吻）、作曲（动机/和声/曲式/能量曲线）、编曲（分工/频段/动态/避让）、演唱设计（声线/咬字/气息/对唱）的合理性 | AI | 对照六篇知识与当前任务判断，不按固定模板扣分 |
| **L2 风格** | 是否符合总导演声明的 `director_intent`：风格、节奏、情绪、业务用途、验收关注点 | AI | 先读解析出的 `director_intent`；`declared=false` 时指出缺少总导演决策，不补默认风格。配乐时同时读 `inherited`：上游 `upstream_undeclared` 不代选默认；`stale_pin` / `recheck_required=true` 先判断上游变化是否真的影响这份音乐设计（不自动要求重生成）；`serves.relationship` 记录了总导演/用户授权的反差（如 `counterpoint`）时，不得把授权反差判为意图丢失；用户明示的风格要求优先于上游默认，不得视为违背上游。审核依据用 `audit-basis --route music`：比对 `intent_sha256`（音乐自身设计）与 `intent_dependency_sha256`（上游继承依赖）；上游导演意图变化会使旧审核依据失效、要求重新判断音乐是否仍适用，但不会改写音乐自身设计指纹，也不强制重新生成 |
| **L3 专项** | 角色设定、多语填词、对唱分工、循环接缝、舞蹈卡点交接、对白避让、已有母带绑定等本任务特有要求 | AI | 从 `review_focus`、`serves.scope` 与当前风险动态生成检查点 |
| **实际听感** | 旋律好不好听、演唱是否动人、混音是否舒服、情绪是否兑现 | 用户，或具备实际音频理解能力的评审模型 | **未执行时如实写 `UNVERIFIED` / 未验证**，不得用文本审核代替 |

按需加载：只读当前任务类型与当前意图相关的检查，不每次注入全部文档。

### 音乐 L1 思考方向（不是评分指标）

| 维度 | 歌词/歌曲 | 纯器乐 / 配乐 |
|---|---|---|
| 时间组织 | 句读、气口、段落推进 | 曲式、段落边界、cue 进出点 |
| 旋律/动机 | 可唱性、记忆点、发展 | 动机可识别、变奏有逻辑 |
| 和声与调性 | 是否服务情绪、有无中心 | 色彩与张力梯度 |
| 编曲/制作 | 层次、频段、留白 | 功能对齐（对白避让/循环/卡点） |
| 演唱/声线 | 声线与角色/语气匹配、咬字清晰 | —（或人声采样/吟唱的功能） |
| 风格兑现 | 曲风语义是否与技术手段一致，用户自定义混合曲风是否被保留 | 同左 |

## 2. 设计意图 → 模型输入 → 生成事实

审核必须分层对账，**不得把上层当下层事实**：

| 层 | 要写清什么 | 核对方式 |
|---|---|---|
| 第一层：创作目标 | 音乐导演/总导演希望音乐怎样：曲式、段落能量、动机、配器、声线、情绪弧线、使用场景，以及候选生成时 `music-request.json.music_control` 记录的目标字段与优先级（`required` / `preferred`） | 读当前 `music-plan.json` / `director_intent` 解析与候选 `music_control`；用 `python scripts/h3av.py audio music-review --project P --candidate KEY` 查看 `layers.director_target` |
| 第二层：实际提交 | 适配层实际传给 ACE 的字段与文本（`ace_plan.fields`、`ace_controls`、`ace-plan.txt`、`score.abc`、`reference-audio.*`、`whole_song` 等） | `layers.submitted`（来自 `music-request.json` 与实际提交文件哈希）；`ace-plan.txt` 是提交文件，不是模型内部计划 |
| 第三层：模型内部计划 / Score 产物 | 模型实际改写/生成的内部计划（候选目录捕获的 `model-plan.json`，需在 `result.json.model_plan` 登记哈希）与模型输出 `score_output` 产物；未捕获时如实写 `captured: false`，不能把提交的 plan 当模型内部计划 | `layers.model_plan` 同时核对 `captured` 与 `receipt_registered`；`score_output` 有输入乐谱时核对 `provenance`（与输入字节完全一致只能说明来源是输入乐谱，不能当模型独立生成），且均不证明音频遵循度 |
| 第四层：生成事实 | 实际输出实现了什么：真实时长、实测 BPM、响度、真峰值、是否唱出全部歌词、段落 cue 与留白是否兑现 | 绑定当前 `audio_sha256` 的 `analysis.json`（现有分析脚本估算 BPM，标 `ESTIMATED`；ffmpeg ebur128 测响度）与实际试听；`layers.generation_facts`。**只写测到的** |

检查示例（必须靠实测，不靠提示词推断）：
- 提示词写了 "128 BPM" → ACE plan 可能被模型改写；必须实测 BPM 并区分提交值/模型计划（若捕获）/实测值。
- 历史实测样本：导演目标 104 / 模型计划 103 / 实际音频 102（偏差 −1.92%）。**不存在全局 BPM 合格阈值**：同样偏差在独立流行、舞蹈卡点、短剧配乐、循环 BGM、指定旋律演奏中意义不同；只有项目母稿用 `acceptance_criteria.tempo.max_abs_percent` 明确声明容差且实测绑定当前音频时，脚本才判定 `WITHIN/OUTSIDE_PROJECT_TOLERANCE`，否则 `required` 项保持 `UNVERIFIED`（`required_satisfied: null`），由音乐导演按业务判断是否返修。
- 提示词写了 "bridge 抽空到纯钢琴" → 听/测得 bridge 段是否真的抽空；未听未测写"未验证"，不写"已完成"。
- 歌词写了 50 行 → 转写/听写核对每行是否唱出、顺序是否正确、有无遗漏或重复。
- 生成时长/响度/真峰值 → 以文件实测为准；ACE 输出通常 48 kHz 立体声、约 −16 LUFS（见 `references/ace-music.md`）。
- 自动 BPM/音高分析可能有误差：记录分析方法、`bpm_candidates`、`tested_half_double` 与可信度说明，不把估算值当绝对事实。实测中同一材料可能同时出现 90 与 181 这类倍速/半速候选；偏差超容差时先确认估算语义，再判断是否返修。
- 生成后 Skill 从 ACE 运行日志捕获 `Plan: {...}` 写 `model-plan.json` 并登记到回执；`receipt_registered: false` 只能当目录中有未登记文件，不能作为正式模型计划证据。旧候选没有捕获时保持 `captured: false`。
- `score_output` 与输入乐谱同时存在时核对 `matches_input_score` 与 `provenance`：字节一致说明它只是输入乐谱的副本，不是模型生成的乐谱；字节不同也仍不能证明音频遵循该乐谱。
- Retake 是否保留前缀要用解码 PCM 对比验证：即使前缀相关系数接近 1，也可能只是“重建/重新编码后基本保留”而非逐样本相同；同时检查切点附近差异与后段重生成，衔接听感未试听时标 `UNVERIFIED`。

## 3. 常见问题归类：意图丢失 / 异化 / 空转

- **意图丢失**：总导演要求"克制告别"，产出却是通用煽情钢琴；或用户要求保留自定义混合曲风，结果被平台默认流行覆盖。
- **意图异化**：把"强节奏"做成全程密鼓无留白；把"古风"做成古筝刮奏堆砌；把"对白段落"写成抢频的满编副歌。
- **意图空转**：字段或提示词写了策略（"抽空""纯钢琴桥段""五声音阶"），但歌词、结构、编曲或实际生成里都没有对应体现。
- 定位具体位置（设计文档哪条、prompt 哪句、音频哪个时间段），指出是设计问题还是执行问题：设计错误回母稿，模型输入错误改适配层输入，生成事实与意图不符记录为"未兑现/未验证"。

## 4. 生成候选的评审与采用记录

- 候选回执沿用现有 `result.json` 与候选目录（`audio/candidates/<key>/`：`original.flac`、`music-request.json`、`result.json`、按需生成的 `analysis.json`），不新建第二套候选管理系统。
- 记录：候选文件、seed、请求文本、实测技术证据（时长/BPM/响度/歌词核对）、试听反馈摘要、采用/淘汰/返修决策与原因。更换 seed 生成新候选，不覆盖旧候选。
- 命令行入口（均不改写旧回执顶层字段、不启动模型/服务）：`audio music-analyze`（复用现有分析脚本与 ffmpeg，绑定音频 SHA256）、`audio music-feedback`（时间区间反馈）、`audio music-decision`（采用/保留/返修/放弃）、`audio music-review`（四层对账与意图复核提示）、`audio music-compare`（多候选事实比较）。完整字段见根 `references/ace-music.md` Batch D 章节。
- 试听反馈要具体：哪一段、什么现象（如 "1:53–1:56 抽空未兑现"），用 `--start/--end` 记录时间区间与观察；`--capability audio_capable` 仅用于确已实际试听的人或具备音频理解能力的评审；只能读写文字/元数据时标 `text_only` / `metadata_only` / `unknown`，听感状态保持 `UNVERIFIED`。音频变化后旧分析、旧反馈、旧决策自动失效（`STALE`），不能继承为当前版本证据。
- 返修决策：`audio music-decision --decision retake --at <秒>` 必须写明 Retake 是“保留前 `--at` 秒前缀、重生成后段”，不是任意区间精确编辑；时间轴反馈只用于定位问题与选择切点，若反馈区间跨越切点会被标为 `spans_cut_boundary`，不能宣称只改了反馈区间。`audio retake --parent-candidate <key>` 产出的子候选保留父子来源与哈希，可追溯且不覆盖父候选。
- 导演意图变化：`music-review` 首次记录 `intent_baseline`；之后母稿或上游继承依赖变更会提示 `recheck_required: true`（需复核是否仍适用，不强制重新生成），人工确认后用 `--ack-intent` 更新基线。`required` 控制项未测得/无项目明确容差时保持 `UNVERIFIED`，不能因生成成功判为满足。
- **单次反馈不升格为全局规则**：一条候选的问题修当前作品；确认为可迁移的规律时，才写入对应知识文档或适配卡（说明证据来源与适用范围）。

## 5. 交付前人工核对清单

- [ ] 交付终点正确：只要歌词/设计/提示词时没有启动模型或建视频工程。
- [ ] 角色/业务意图读取正确；配乐未擅改上游情绪节奏或人物设定。
- [ ] 歌词：段落标签、Hook、韵脚与倒字已自查；副歌需要出现几次就写全几遍。
- [ ] 设计/提示词：写的是可听描述与具体决策，不是空泛形容词和同义词堆叠。
- [ ] 模型输入：只用了适配卡证据支持能传的字段；没有把 Suno 规范当 ACE 规范。
- [ ] 生成事实：时长、BPM、响度、歌词完整性、段落/ cue 执行有实测或有"未验证"标记。
- [ ] 授权记录：用户授权后才执行生成；未擅自停止/卸载外部服务或占用 GPU 影响其他任务。
- [ ] 交接包齐全（舞蹈：母带 + 实测分析；短剧：配乐对象 + 避让说明与时间轴混音证据；Galgame：WAV + 循环接缝客观检查与实际播放行为说明；动作迁移：原声保留/替换音乐后视频流与动作时间轴核对）。Galgame 的 10 秒生成 cue 往往不是天然无缝循环（首尾振幅不连续），不能只凭文件登记就称循环已验证。

## 6. 禁止项

- 用脚本关键词计数、词表、固定审美评分或全局统一 BPM 阈值判断音乐质量。
- 用"提示词写了"或"提交参数写了"代替"生成实现"；把未执行的试听写成已通过，或把文本/元数据审核当作已试听；把与输入字节相同的 `score_output` 说成模型独立生成乐谱；把单次 `CONTROL_OBSERVED` 说成稳定精确控制；把 `ps --json` 的 GPU 可用误判为任务资源充足。
- 把一次评审意见固化为新的全局规则或审美模板。
- 为自检新增额外门禁轮次或重复回执体系（`music-decision` 只记录决定，不阻止采用/淘汰）。

## 7. 相关入口

- 跨任务顶层意图与 L0–L3：`core/quality/director-intent.md`
- 提示词自审制度（视频）：`core/quality/prompt-self-audit.md`
- 模型适配卡与实测证据：根 `references/ace-music.md`
- 知识原文：本目录六篇（`songwriting.md`、`composition.md`、`arrangement-production.md`、`vocal-direction.md`、`genre-playbook.md`、`media-scoring.md`）