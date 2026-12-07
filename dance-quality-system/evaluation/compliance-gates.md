# 合同与配置门禁（Contract & Configuration Gates）

> v2.0（2026-12-08）· 执行者：`check_composition.py` · **本文件是说明，代码是权威**
>
> 门禁是**第一层**：只回答「这份编排方案在结构、引用、时间上是否合法」，不回答「好不好」。**代码为准**：规则集合、编号与严重度以 `check_composition.py` 为准，本文件若与代码不一致，以代码为准并回改本文件。

## 1. 三层验收

```
编排方案 + 分镜 + 评分 ──► 合同门禁（脚本，确定性）──► 独立评审（艺术判断）──► 最终验收（三把锁）
```

- **合同门禁**由 `check_composition.py contract|check` 执行，三态：`CONTRACT_PASS` / `CONTRACT_BLOCKED` / `CONTRACT_NOT_RUN`。**NOT_RUN 不是 PASS。**
- **只有两级问题**：`ERROR`（确定性矛盾，阻断）与 `INFO`（事实，交评审判断）。**没有 WARN 层。**
- **独立评审**出具 `dance-score.json`，见 [scoring-rules.md](scoring-rules.md)。评分里的 `compliance.passed` 必须与合同结论一致。
- **最终验收**需要三把锁：`CONTRACT_PASS` + 无 BLOCKER + 评分 ≥ 80；缺分只能记 `UNSCORED / REVIEW_REQUIRED`，不得记作通过。

### 1.1 v2 删掉的越权规则

以下规则曾由脚本以 WARN/ERROR 输出，实际是艺术判断，已删除或降级为 `INFO`；判定归评审：

- 数量与配额类：`DENSITY`、`ROTATION-BUDGET`、`HERO-COUNT`、`HERO-LOCK-WINDOW`、`HERO-HIGH-RISK`、`SHOT-DENSE`、`SHOT-SHORT`、`WINDOW-TOO-SHORT`、`WINDOW-STRETCHED`、`EXPANSION-THIN`。
- 单调 / 丰富度类：`MONOTONY-DYNAMICS`、`MONOTONY-CAMERA`、`MONOTONY-STATIC`、`FOCUS-FLAT`、`RICHNESS`（含 `richness()` 指标）。
- 标签语义类：`TAGS-TYPES`、`TAGS-PARTS`、`TAGS-LEVEL`、`TAGS-DYNAMICS`、`TAG-TITLE`、`ROT-AXIS`、`ROTATION-AXIS`、`JUMP-ABSORB`、`ANGLE-ADJECTIVE`、`ORBIT-NO-ROTATION`。
- 结构偏好类：`SECTION-ORDER`、`SECTION-HIGHLIGHT`、`SECTION-ROLE`、`ROUTINE-MISSING`、`LAYER-MISSING`、`SB-SINGLE-TAKE-REASON`。
- 文字比对类：`CUT-OFF-BEAT`、`CUT-OFF-PHRASE`；相邻状态由**文字逐字一致**改为**只比 `state.out_id` / `state.in_id`**，文字差异只记 `STATE-PROSE-DIFF`。

`CAM-FIXED-PATH` 也已删除：`movement=null` + `trigger_time` 这种**自相矛盾**改由 `CAM-FIXED-TRIGGER`（ERROR）拦；固定机位本身合法。

`TOP-DOWN` 保留在脚本层，但范围收窄：只查「视角 id 是否在禁用集合 `I.7–I.10`」，`concept_shot: true` 可豁免；俯拍是否合适由评审判。

## 2. 三条不可协商的原则

| 原则 | 含义 | 落在哪条门禁 |
|---|---|---|
| **编号必须真实** | 动作 / 视角 / 运镜 / 构图 / 转场 / Hero / 组合方案全部用编号，编号必须能在目录里查到，且目录里的每一行都能逐字追溯到动链库原文。库里没有的，登记到 `gaps[]`，不得发明。 | `CHAIN-*`、`SB-*-UNKNOWN`、`CAT-*` |
| **只写编号不算编排** | 每个动作必须按库 0 章规则 6 的**十要素**完整展开；「Use motion chain A13」式的写法直接不合规。 | `EXPANSION-*`、`SOURCE-*` |
| **权限默认最严** | L0 严格组合是缺省值：只用库里的动链，零改编、零自创。升到 L1 / L2 必须有理由或授权。 | `L0-*`、`L1-*`、`L2-*`、`CUSTOM-*` |

## 3. 编号规则

| 类型 | 谁给的编号 | 例子 | 能不能用 |
|---|---|---|---|
| **原编号** | 动链库自己用的编号 | `A1` `C8` `K167` `E1`–`E10` `E6 附` `I.0`–`I.25` `G0`–`G5` `HERO-01`…`08` `J0`–`J10` `L1`–`L3` `D016`–`D072` | 按各自用途使用 |
| **索引别名** | 本体系分配，给库里没有编号的内容 | `CAM-E2-01` `SHOT-FULL-BODY` `TR-DB-CUT` `HERO-CHAIN-C8` `HERO-G2-01` `ROUTINE-TPL-1` `ROUTINE-DUAL-1` `H-01` | 只在所属目录的层使用 |
| **档案内动作号** | 整片档案里的 `Dxxx-Ayy` | `D016-A3` | **不能作为动作编号**：全文在源仓库 `reports/`，包内不可检索（`CHAIN-ARCHIVE-ID`） |

- 索引别名不是原研究编号，绝不冒充。`check_composition.py catalogs` 会拒绝「标成原编号但库里找不到」的行（`CAT-ORIGINAL-TOKEN`）与「和库内编号重合」的别名（`CAT-ALIAS-COLLISION`）。
- 动作链 `chain` 只接受 motion-catalog 的**原编号**：`HERO-CHAIN-C8`、`HERO-02` 都不是可展开的动链（`CHAIN-NOT-ORIGINAL`）。
- 查编号：`python dance-quality-system/check_composition.py find <关键词> [--catalog motion|hero|camera|shot|transition|routine]`，输出含库内行号，供 `source.heading_line` 使用。

## 4. 权限级别

| 级别 | 名称 | 允许 | 条件 |
|---|---|---|---|
| **L0**（缺省） | 严格组合 | 只用库里的动链，原样展开 | `adaptations` 必须为空；不得有 `custom` |
| **L1** | 受控改编 | 改编十要素中的非核心项（状态、逐拍动力、惯性、回收、服装物理、镜头几何、音乐触发）及幅度 / 速度 / 方向 / 朝向 / 范围 | 每项改编写 `field / from / to / reason`；**核心机制不得改**：受力来源、进入路径、技术峰值 |
| **L2** | 自由创作 | 自创动作 | 必须有用户的明确授权记录 `permission.authorization{granted: true, by: "user", note}`；自创动作同样写全十要素并说明库里为何没有可用的 |

## 5. 门禁清单

级别：**E** = ERROR（不合规），**W** = WARN（合规但有疑点，评审须回应）。「依据」列是动链库里的出处。

### 5.1 编号与来源

| 编号 | 级别 | 查什么 | 依据 |
|---|---|---|---|
| `CHAIN-MISSING` | E | 每个动作都有 `chain`（自创动作除外） | 硬规则 1 |
| `CHAIN-UNKNOWN` | E | 动链编号在 motion-catalog 里 | 不得发明编号 |
| `CHAIN-ARCHIVE-ID` | E | `Dxxx-Ayy` 不作为动作编号 | 0 章规则 10 |
| `CHAIN-NOT-ORIGINAL` | E | 动链必须是库的原编号，不能是别名 | 编号规则 |
| `CHAIN-REPEAT` | E | 同一动链全片只用一次（`floor_layer` 底层重复层除外）；主题再现必须写 `reprise_of` + `variation` + `reprise_reason` | 反重复 / 主题再现 |
| `REPRISE-REF` / `REPRISE-CHAIN` / `REPRISE-VARIATION` / `REPRISE-REASON` / `REPRISE-CAP` | E | reprise 必须指向已登记动作、同一条链、至少两个变化维度、写明理由；同一主题最多再现 2 次 | 主题再现纪律 |
| `FLOOR-UNDECLARED` | E | `role: floor` 必须先在 `floor_layer` 声明 | 反重复 |
| `SOURCE-READ` | E | `read_status` 为 `full_entry`——读过原文条目 | 三层阅读纪律 |
| `SOURCE-LINE` | E | `heading_line` 等于该动链标题在库中的行号 | 同上 |
| `SOURCE-QUOTE` | E | `entry_quote` 是该条目里的逐字引句（≥6 字） | 同上 |
| `ROUTINE-UNKNOWN` | E | 组合方案编号在 routine-catalog 里 | 硬规则 1 |
| `GAP-FORM` | E | 缺口登记写全 `layer / need / workaround` | 不得发明编号 |

### 5.2 权限

| 编号 | 级别 | 查什么 |
|---|---|---|
| `PERM-LEVEL` | E | `level` 为 L0 / L1 / L2；缺省按 L0 |
| `L2-NO-AUTH` | E | L2 必须有用户授权记录 |
| `CUSTOM-NOT-ALLOWED` | E | L0 / L1 不得自创动作 |
| `CUSTOM-FORM` / `CUSTOM-CHAIN` | E | 自创动作写 `name / reason`，且不再填 `chain` |
| `ADAPTATION-FORM` | E | 每项改编写 `field / from / to / reason` |
| `L0-ADAPTATION` | E | L0 不允许任何改编 |
| `L1-CORE` | E | L1 不得改编受力来源 / 进入路径 / 技术峰值 |

### 5.3 动作展开与时间窗

| 编号 | 级别 | 查什么 | 依据 |
|---|---|---|---|
| `EXPANSION-MISSING` | E | 十要素①动作状态的入态与出态都写了 | 0 章规则 6 |
| `EXPANSION-THIN` | E | 其余九要素每项 ≥ 8 字——只写编号或形容词不算展开 | 0 章规则 6 |
| `ROT-AXIS` | W | 含旋转的链：十要素里要有轴线 / 角动量 / 支撑脚 / 轴心 | 0 章规则 6 |
| `JUMP-ABSORB` | W | 含跳跃的链：十要素里要有起跳蹬地 / 落地吸收 | 0 章规则 6 |
| `WINDOW-TOO-SHORT` | E | 动作时长 ≥ 0.6s（自创短重拍 ≥ 0.3s） | 0 章规则 9 容量表 |
| `WINDOW-OVERLOAD` | E | 时长 ≥ 标题拍数 × 60 / BPM：8 拍的链在 96 BPM 下至少 5.00s | 0 章规则 9：时间决定动作容量 |
| `WINDOW-STRETCHED` | W | 时长明显超过标题拍数——小心原地重复或拖延 | 0 章规则 9 |
| `MOTION-RANGE` / `MOTION-OVERLAP` | E | 动作落在段内，互不重叠 | — |
| `DENSITY` | — | 已删除。密度不是合规门禁；G5 只查时间轴覆盖，密度是否合理由 G6 按当前作品判断 | — |
| `ROTATION-BUDGET` | — | 已删除。标题含旋转的动链条数不等于圈数，不能作为预算 | — |
| `ROTATION-FORM` / `ROTATION-AXIS` | E/W | `rotation.full_turns` / `partial_turns` 为非负整数；必须写支撑轴 | 旋转按实际圈数计 |
| `ROTATION-LOAD` | INFO | 任意 30 秒窗口内旋转超过 4 圈时只提示负荷，不判失败；是否合适交 G6 | 旋转技术风险提示 |

### 5.4 状态衔接与静止

同一时刻只能有一个状态描述：上一动作的出态 = 下一动作的入态，两边**逐字一致**。

| 编号 | 级别 | 查什么 | 依据 |
|---|---|---|---|
| `STATE-BREAK` | E | 相邻动作 / 静止段状态一致：优先比较 `state.in_id/out_id`，无 id 时才逐字比较；非舞蹈段与换场转场跳过 | 0 章规则 2、拼舞模板第 3 步 |
| `HOLD-RANGE` / `HOLD-POSE` | E | 静止段落在段内并写明姿势 | 0 章规则 4：静止必须明写 |
| `HOLD-OVERLAP` | E | 静止段不与动作或其他静止段重叠（动作内部的定格写在该动作的十要素里） | — |
| `GAP-UNCOVERED` | W | 段内既无动作也无静止声明的时间 | 0 章规则 4 |

### 5.5 Hero

| 编号 | 级别 | 查什么 | 依据 |
|---|---|---|---|
| `HERO-MISSING` / `HERO-ROLE` | E | `role: hero` 与 `hero` 块必须同时存在 | 硬规则 3 |
| `HERO-ID` | E | `hero_id` 须是 `HERO-01…08` 模板、`HERO-G2-xx` 选型项、`HERO-CHAIN-xx` 或本动作的动链编号；G0–G3、G5 与 `HERO-G3/G5` 是分级与写法纪律，不可选用 | G 章 |
| `HERO-MISMATCH` | E | `hero_id` 指向的动链与本动作一致 | — |
| `HERO-FAMILY` / `HERO-GRADE` / `HERO-TEMPLATE` | E | 技术族、实现度分级、G4 模板取值合法 | G0 / G1 / G4 |
| `HERO-PEAK` | E | **Hero 必须有音乐峰值**：`music_peak.time` 落在动作内并写清是哪个重拍 | 硬规则 3 |
| `HERO-PURPOSE` | E | **Hero 必须有视觉目的** | 硬规则 3 |
| `HERO-LOCK` | E | Hero Lock 的起止落在动作内 | G3 |
| `HERO-LOCK-WINDOW` | W | Lock 时长 0.2–0.4s（G3 实例 0.22–0.35s） | G3 |
| `HERO-HIGH-RISK` | W | C / S 级或 FLIP 族：真实性风险最高，评审须单独说明 | G0 / G5 |
| `HERO-COUNT` | W | 完整舞蹈 Hero 2–4 处 | G5 |

### 5.6 整体结构

| 编号 | 级别 | 查什么 | 依据 |
|---|---|---|---|
| `WORK-BPM` / `WORK-DURATION` / `SEG-SECONDS` | E | 有 BPM；总时长 = 各段之和；单段 ≤ 15s | H3 单段上限 |
| `LAYER-MISSING` | E | 持续层与微表情层明写 | 0 章规则 1 |
| `ROUTINE-MISSING` | E | **完整舞蹈必须有组合方案编号** | 硬规则 1 |
| `SECTION-MISSING` / `SECTION-ORDER` / `SECTION-HIGHLIGHT` / `SECTION-COVERAGE` | E | 完整舞蹈按拼舞弧线分节，只能向前，高光节唯一，每段有归属 | 拼舞模板第 1 步 |
| `MUSIC-UNVERIFIED` | W（定稿时 E） | 依赖拍点的设计（Hero 峰值、切点）而 `beat_verified` 不为 true：拍位是推算值，不得冒充已验证 | 0 章规则 9 逐窗验收「音乐时序」 |

### 5.7 分镜与剪辑

**每段必须有分镜计划和 CAMERA 编号**（硬规则 2）。

| 编号 | 级别 | 查什么 | 依据 |
|---|---|---|---|
| `SB-SEGMENT-MISSING` / `SB-MISSING` | E | 每段都有分镜；定稿必须附分镜 | 硬规则 2 |
| `SB-NOT-GIVEN` | W | 草稿阶段未提供分镜 | — |
| `SB-COVERAGE` / `SB-SHOT-ID` / `SB-SECONDS` | E | 镜头连续覆盖 `[0, seconds]`、不留缝不重叠；按时间顺序编号；时长与编排一致 | — |
| `SB-SINGLE-TAKE-REASON` | E | 一段只有一个镜头（长镜头）时必须写艺术理由 | 方案约定 |
| `SB-FIELD` | E | 每个镜头的交付契约：音乐事件、动作执行细节、画面主体、视觉目标、起止状态、交接点 | 方案约定 |
| `SB-MOTION-REF` / `SB-MOTION-UNKNOWN` / `MOTION-UNCOVERED` | E | 镜头写明承载的动作；动作必须存在；每个动作至少被一个镜头承载 | — |
| `SB-SHOT-UNKNOWN` | E | 构图编号在 shot-catalog 里（库里没有 → `gaps[]` 登记 SHOT 缺口） | 不得发明编号 |
| `SB-VIEWPOINT` | E | `camera.viewpoint` 是 I 章 I.1–I.21 的视角编号 | **CAMERA 编号**；E6 附：视角一律按 I 章 |
| `SB-CAMERA-UNKNOWN` | E | 有运镜时，运镜编号在 camera-catalog 里 | **CAMERA 编号**；不得发明 |
| `CAMERA-FIELD` | E | 机位位置 / 几何 / 路径 / 终点四段写全（各 ≥ 8 字） | 五段机位块 |
| `CAMERA-TRIGGER` | E | 运镜起脚时间等于触发动作（或静止）的起点 / 止点 | 0 章规则 7：一套时间码 |
| `SB-TRANSITION-UNKNOWN` / `SB-TRANSITION-KIND` / `SB-TRANSITION-MISSING` / `SB-FIRST-TRANSITION` | E | 转场编号在 transition-catalog 里；除全片第一镜外每镜都有；写衔接说明 | 不得发明编号 |
| `CUT-MID-MOTION` | E | 切点落在动作中途时，转场必须是 `TR-MATCH-ACTION` 或 `TR-ROTATION-PHASE` | 0 章规则 5 |
| `CUT-OFF-BEAT` / `CUT-OFF-PHRASE` | W | 切点在拍点上、落乐句收点 | E6 第 1 条；0 章规则 5 |
| `SB-STATE-ENTRY` / `SB-STATE-BREAK` | E | 首镜起幅状态 = 首个动作的入态；切点两侧状态逐字一致（换场类转场除外） | 同一时刻一个状态 |
| `ANGLE-ADJECTIVE` | W | 机位文字不出现角度形容词与倾斜度数——写产生效果的现实条件 | I.25、E6 附 |
| `TOP-DOWN` | W | 俯拍只给倒影 / 漂浮等概念镜头 | E1 第 10 条、E6 第 6 条 |
| `ORBIT-NO-ROTATION` | W | orbit 环绕只用于旋转镜头 | E6 第 10 条 |
| `SHOT-SHORT` | W | 普通镜头 ≥ 1.5s；只有细节插片 / solo 呼吸口 / 快闪可以更短 | E1 第 2 条、E6 第 7 条 |

### 5.8 丰富度与单调性提示（只提示，不打分）

| 编号 | 级别 | 提示什么 |
|---|---|---|
| `TAGS-TYPES` / `TAGS-PARTS` / `TAGS-LEVEL` / `TAGS-DYNAMICS` | E | 结构化标签取值合法（动作类型 / 身体部位 / 高度层 / 力度） |
| `TAG-TITLE` | W | 标题含某类动作而标签未标 |
| `MONOTONY-CAMERA` | W | 连续 ≥3 镜同视角、同运镜、同景别 |
| `MONOTONY-STATIC` | W | 连续 ≥4 镜固定同机位同景别（E10 型原位换装跳切除外） |
| `MONOTONY-DYNAMICS` | W | 连续 ≥4 个动作高度层与力度完全相同 |
| `FOCUS-FLAT` | W | 全片有 Hero/记忆点，但 0 个镜头写焦点变化：至少应在最强记忆点给一次前后景或焦点引导 |
| `SHOT-DENSE` | W | 平均镜长 < 1.2s：丰富度不等于无休止地增加镜头 |

### 5.9 评分复核

| 编号 | 级别 | 查什么 |
|---|---|---|
| `REVIEWER-ROLE` / `REVIEWER-INDEPENDENT` / `SELF-REVIEW` | E | 评审是独立评审，未参与编舞，不是编舞者本人——**AI 不允许自己给自己打分** |
| `SCORE-DIMENSION-*` / `SCORE-RANGE` | E | 八个维度各一项，得分不超满分 |
| `SCORE-ARITHMETIC` / `SCORE-DEDUCTION-FORM` | E | 满分 − 得分 = 逐条扣分之和 |
| `SCORE-EVIDENCE` / `SCORE-REF` / `SCORE-EVIDENCE-NOTE` | E | 每个维度都有证据，证据引用能定位到段 / 镜头 / 动作 |
| `SCORE-EVIDENCE-LAYER` | W | 证据落在该维度对应的层 |
| `SCORE-ARTISTRY-PART` / `SCORE-ARTISTRY-SUM` | E | 艺术表现力四项各 0–2.5，合计等于得分 |
| `SCORE-TOTAL` / `SCORE-BAND` / `SCORE-DECISION` | E | 总分、档位、结论与重算一致 |
| `SCORE-COMPLIANCE-MASK` | E | 门禁仍报错，评分却写合规通过——**合规不过不得被高分掩盖** |
| `SCORE-COMPLIANCE-STALE` | E | 门禁已过，评分仍写不合规 |
| `FINAL-NOT-APPROVED` / `FINAL-WITHOUT-SCORE` | E | `status: final` 只在合规通过且 ≥80 分时成立，且必须有评分 |

### 5.10 目录溯源（`check_composition.py catalogs`）

| 编号 | 级别 | 查什么 |
|---|---|---|
| `CAT-ANCHOR` / `CAT-QUOTE` | E | 每行的锚点是库中唯一标题，引句是该节正文的逐字原文 |
| `CAT-ORIGINAL-TOKEN` | E | 原编号逐字存在于库中——不得伪造原始编号 |
| `CAT-ALIAS-COLLISION` | E | 索引别名不与库内任何编号重合 |
| `CAT-COVERAGE` | E | 库内每个原编号都登记在目录里（不得删行逃避校验） |
| `CAT-SHAPE` / `CAT-KIND` / `CAT-ID-DUP` / `CAT-MISSING` | E | 目录表格结构与编号唯一性 |
| `CAT-FOOTER` | W | 目录末行的条数统计与实际行数相符 |

### 5.11 结构与格式类门禁

这些门禁不涉及舞蹈判断，只保证文件本身合乎契约（多数与 `schemas/` 的结构校验重合，校验器在 schema 之外再查一遍，是为了不依赖第三方库）。

| 编号 | 查什么 |
|---|---|
| `COMP-SCHEMA` / `COMP-STATUS` / `WORK-SCOPE` | `schema` 标识；`status` 为 draft / review / final；`scope` 为 full / excerpt |
| `SEG-ID` / `SEG-ID-DUP` / `SEG-EMPTY` | 段编号为 `SEGnn` 且唯一；`kind=dance` 段至少一个动作，非舞蹈段允许 `motions=[]` |
| `SEG-KIND` / `SEG-KIND-FIELD` | `kind` 为 dance / insert / establishing；非舞蹈段必须写 `visual_subject` / `visual_event` / `shot_purpose` |
| `SEG-ENTRY` / `SEG-RESET-REASON` | `entry` 为 continue / reset；reset 必须写理由 |
| `MOTION-ID` / `MOTION-ID-DUP` / `MOTION-ROLE` | 动作编号为 `Mnn` 且全片唯一；`role` 为 main / link / floor / hero |
| `FLOOR-REASON` | 声明底层重复层必须写 `reason` |
| `ROUTINE-ROLE` / `ROUTINE-APPLIED` | 组合方案的 `role` 取值合法，并写 `how_applied` |
| `SECTION-ID` / `SECTION-ID-DUP` / `SECTION-ROLE` / `SECTION-SEGMENT` | 节编号为 `SECnn` 且唯一；`role` 取自拼舞弧线；引用的段存在 |
| `SB-SCHEMA` / `SB-SEGMENT-UNKNOWN` / `SB-EMPTY` | 分镜是 JSON 对象且 `schema` 正确；段在编排方案里；段内有镜头 |
| `SB-SHOT-RANGE` / `SB-SIZE` / `SB-TRANSITION-NOTE` / `CAMERA-LOCK-UNKNOWN` | 镜头 start < end；景别取值合法；有转场必写衔接说明；防简化锁编号在 camera-catalog 里 |
| `SCORE-SCHEMA` / `REVIEWER-DATE` | 评分是 JSON 对象且 `schema` 正确；写了评审日期 |
| `SCORE-COMPLIANCE-FIELD` / `SCORE-DIMENSION-UNKNOWN` / `SCORE-DIMENSION-DUP` / `SCORE-DIMENSION-MISSING` | `compliance.passed` 为布尔；八个维度各一项、不重不漏 |
| `SCORE-SUGGESTION-FORM` | 返修建议写 `problem` 与 `fix` |

## 6. 机器不查的部分

以下判断留给独立评审，并且必须带可定位的证据：

- 动作**好不好看**、展开是否**忠实于原条目的意思**（机器只能查引句逐字存在，查不了语义）；
- 丰富度是不是**有效变化**（见 [richness-rubric.md](richness-rubric.md)）；
- 艺术表现力（见 [artistry-rubric.md](artistry-rubric.md)）；
- 音乐契合的**实际听感**（机器只查拍点是否实测、切点是否在推算拍位上）；
- Hero 的音乐峰值与视觉目的是否**成立**，而不只是有没有写。

INFO 不是「可以忽略」，也不是缺陷：它是脚本看见的事实，评审需要在证据或返修建议里决定它是否影响作品。

## 7. 用法

```bash
# 1. 目录溯源（零伪造编号）
python dance-quality-system/check_composition.py catalogs

# 2. 查编号与库内行号
python dance-quality-system/check_composition.py find 平转 --catalog motion

# 3. 合同门禁 + 评分自洽 + 写出机器生成的门禁状态
python dance-quality-system/check_composition.py check task/dance-composition.json \
    --storyboard task/storyboard.json --score task/dance-score.json --gate-status task/gate_status.json
```

退出码：`0` 合同 PASS；`1` 合同 BLOCKED；`2` 用法错误或输入读不了；`3` NOT_RUN（例如缺 `jsonschema`）。加 `--json` 得到机器可读结果。**状态文件由工具生成，不得手写。**
