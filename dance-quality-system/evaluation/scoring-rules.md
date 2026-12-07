# 评分规则（Scoring Rules）

> v2.1（2026-12-08）· rubric 版本 `dance-review/v2.1`（与 `core/quality/quality-bar.json` 一致）· 执行者：独立评审 AI · 复核：`check_composition.py check --review <review-report/v2>`（只核对算术、schema、哈希与声明，不打分）

## 1. 两层，顺序不可颠倒

```
第一层  合同门禁        PASS / BLOCKED / NOT_RUN   脚本，确定性
第二层  创作评审        100 分制，八个维度          独立评审
```

1. **先过合同门禁。** 合同不是 PASS 的方案不进入正式评分；评分文件里 `compliance.passed` 必须与 `check_composition.py` 的结论一致。
2. **合同不过时，评分无效。** 总分再高也是「不予通过」——合同是门禁，不能被高分掩盖（`SCORE-COMPLIANCE-MASK`）。
3. **INFO 是事实，不是缺陷。** 每条 INFO 是否影响作品，由评审在证据或返修建议里决定。
4. **没有评分就是 UNSCORED。** 中间迭代可以不打分，但不得把「还没评」写成通过或 80+。

## 2. 八个维度，合计 100

| 维度 | `key` | 分值 | 评什么 | 证据应落在 | 细则 |
|---|---|---|---|---|---|
| 动作来源与组合完整性 | `source_integrity` | 15 | 编号是否真实、动作链组合是否成立、Hero 与整支舞的关系是否清楚 | 动作、段 | 本文 §4 |
| 编舞丰富度 | `choreography_richness` | 20 | 动作类型 / 身体参与 / 空间变化 / 动态变化 / 组合变化的**有效变化** | 动作、段 | [richness-rubric.md](richness-rubric.md) |
| 音乐契合度 | `music_fit` | 10 | 动作峰值、Hero 峰值、切点与音乐事件的关系 | 动作、段、镜头 | 本文 §5 |
| 运镜设计 | `camera_design` | 15 | 机位语言 / 内部调度 / 焦点变化 / 运镜动机与同步；固定机位与移动机位都可高分，只看是否服务作品 | 镜头 | [richness-rubric.md](richness-rubric.md) |
| 分镜与剪辑设计 | `storyboard_editing` | 15 | 景别变化 / 转场变化 / 切点逻辑 / 连续性与交接 | 镜头 | [richness-rubric.md](richness-rubric.md) |
| 视觉丰富度 | `visual_richness` | 10 | 画面主体的层次、概念镜头的点缀、服装与环境承载的视觉信息 | 动作、段、镜头 | [richness-rubric.md](richness-rubric.md) |
| 艺术表现力 | `artistry` | 10 | 视觉主题 / 情绪发展 / 动作动机 / 视觉记忆点（四项各 2.5） | 动作、段、镜头 | [artistry-rubric.md](artistry-rubric.md) |
| H3 可执行性 | `h3_executability` | 5 | 生成可行性：实现度分级、时间窗负荷、机位写法 | 镜头 | 本文 §6 |

> 方案里的「摄影丰富度」五项（景别 / 机位 / 运镜 / 焦点 / 转场）在这份细则里拆进了运镜设计、分镜与剪辑设计、视觉丰富度三个维度——这是本设计稿的取舍，可调。

## 3. 档位与结论

| 总分 | 档位 `band` | 结论 `decision` | 含义 |
|---|---|---|---|
| 90–100 | 电影级设计目标 | `approve` | 设计目标；仍须合规通过才成立 |
| 80–89.9 | 可进入生成 | `approve` | 可以去写 H3 提示词 |
| 70–79.9 | 需要修改 | `repair` | 导演返修后重评 |
| 60–69.9 | 需要重新设计 | `redesign` | 编排方案重做 |
| 60 以下 | 不予通过 | `reject` | — |
| 任意 | — | `reject` | **合规不过**，无论总分多少 |

结论只由两件事决定：`compliance.passed` 与总分。编排方案标 `status: final` 的条件：合规通过 + 总数 ≥ 80 + 附分镜与评分。

## 4. 动作来源与组合完整性（15）

合规门禁已经保证编号真实、十要素齐全、衔接一致。这一维评的是门禁查不了的部分：

| 看什么 | 扣多少 |
|---|---|
| 选链理由（`source.reason`）是否成立：为什么是这条链、为什么不选候选 | 理由空泛或与音乐 / 情绪无关，每处扣 1–2 |
| 展开是否忠实于原条目：十要素有没有把原条目的分解写走样 | 走样每处扣 2–3 |
| 相邻动链是不是**因果衔接**（上一链的出态自然产生下链的起始动力），还是简单并排 | 并排衔接每处扣 1–2 |
| Hero 与整支舞的关系：是「舞蹈动力链的终点和下一条动力链的起点」，还是插进去的杂技 | 孤立的 Hero 扣 3–5 |
| 拼舞弧线是否成立（完整舞蹈）：建立 / 发展 / 扩展 / 高光 / 呼吸 / 收束有没有各自的内容 | 缺节每处扣 2 |

## 5. 音乐契合度（10）

| 看什么 | 扣多少 |
|---|---|
| 拍点是否实测（`work.music.beat_verified`）：未实测时，依赖拍点的设计都只能算推算 | 未实测扣 2–4 |
| 每个动作的唯一主要重拍是否落在真实的音乐重音上 | 对不上每处扣 1–2 |
| Hero 的音乐峰值是不是音乐里真实存在的高点（而不只是拍面上的一拍） | 不是扣 2–3 |
| 切点与乐句：切在乐句收点 / 造型高点，还是切在乐句中间 | 切错每处扣 1 |
| 静止与呼吸是否踩在音乐的留白上 | 无理由的静止扣 1 |

## 6. H3 可执行性（5）

| 看什么 | 扣多少 |
|---|---|
| Hero 实现度（G0）：A 稳；B 要前后链加固；C / S 真实性风险最高 | B 未加固扣 1；C / S 无特别说明扣 2–3 |
| 时间窗负荷（0 章规则 9）：窗口里的动作数量与难度是否装得下 | 窗口过载每处扣 1–2 |
| 机位写法：是否写成物理条件而不是命名效果（I.25） | 命名效果每处扣 0.5 |
| 动作与运镜是否共用同一套时间码（0 章规则 7） | 不同步每处扣 0.5 |

## 7. 证据与扣分的写法

评分文件（`dance-score.schema.json`）对每个维度的硬要求：

- **扣分逐条列**：`deductions[]` 每项 `points`（正数）、`reason`、可选 `ref`。**满分 − 得分必须等于扣分合计**（`SCORE-ARITHMETIC`）。
- **证据可定位**：`evidence[]` 至少一条，每条 `ref`（段 `SEG01` / 镜头 `SEG01-SH01` / 动作 `M01` / 节 / 组合方案编号 / `work`）与 `note`（在这里看到了什么）。引用无法定位即错（`SCORE-REF`）。
- **艺术度单独拆**：`artistry.parts` 四项各 0–2.5，步长 0.5，合计等于该维度得分。
- **返修建议**：`repair_suggestions[]` 每条 `ref / problem / fix`。
- **总分、档位、结论不采信自报值**：校验器重算（`SCORE-TOTAL` / `SCORE-BAND` / `SCORE-DECISION`）。

## 8. 三个角色

| 角色 | 谁 | 做什么 | 不做什么 |
|---|---|---|---|
| 导演 AI | 编舞的会话 | 写编排方案与分镜；按返修建议修改 | 不给自己的方案打分 |
| 合规检查器 | `check_composition.py` | 查编号、权限、展开、时间窗、衔接、覆盖、算术 | 不评价好坏 |
| 独立评审 AI | **没有参与编舞的另一个会话** | 运行检查器、对照库原文、逐维打分、写证据与返修建议 | 不改方案 |

**AI 不允许自己给自己打分。** 评分文件的 `reviewer.id` 不得等于编排方案的 `author.id`，且 `involved_in_choreography` 必须为 `false`。做不到独立（例如只有一个会话可用）时，诚实的做法是让方案停在 `review`，而不是伪造一个评审身份——检查器只核对声明，核对不了会话是否真的独立，这条纪律靠流程保证。

**用户主动跳过不是评审。** 用户可以对某个版本明确说“跳过 G6 独立评审”；此时写 `task/g6-waiver.json`（`g6-waiver/v1`，`authorized_by: user`，`accepted_risk: true`），检查器用 `--waiver` 接受无评分的 `final`，但只输出 `WARN [G6-WAIVED-BY-USER]`。不得把 G6 写成 PASS，不得补造 `dance-score.json`，交付物必须标注“未经独立评审”。同一版本既 waiver 又提交评分会被 `WAIVER-SCORE-CONFLICT` 拒绝。

## 9. 评审流程

1. 运行 `check_composition.py check <编排> --storyboard <分镜>`。有 ERROR → 写 `compliance.passed: false`、`decision: reject`，列出要改的编号即可，不必打质量分。
2. 无 ERROR → 对照 INFO 的定位（INFO 只陈述事实，不预设结论），打开 `catalogs/` 与库原文核对每个动作的 `entry_quote` 所在条目。
3. 读 `check_composition.py` 打印的 facts（段/动作/静止/镜/Hero/圈数/时长）与合同事实行，按 [richness-rubric.md](richness-rubric.md) 自己判断三个丰富度相关维度；facts 不是分数，按 [artistry-rubric.md](artistry-rubric.md) 评艺术度。
4. 写评分文件（从 `templates/evaluation.template.json` 起），每个维度扣分逐条、证据可定位。
5. 再跑一次 `check … --score <评分>`，直到评分文件自身无 ERROR。
6. 结论为 `repair` / `redesign` 时，把 `repair_suggestions` 交回导演 AI；返修后重跑第 1 步。
