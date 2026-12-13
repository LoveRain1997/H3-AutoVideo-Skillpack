# 合同与配置门禁（Contract & Configuration Gates）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> v2.1（2026-12-08）· 执行者：`check_composition.py` · **本文件是说明，代码是权威**
>
> 门禁是**第一层**：只回答「这份编排方案在结构、引用、时间上是否合法」，不回答「好不好」。**代码为准**：规则集合、编号与严重度以 `check_composition.py` 为准，本文件若与代码不一致，以代码为准并回改本文件。

## 1. 三层验收

```
编排方案 + 分镜 ──► 合同门禁（脚本，确定性）──► 艺术审核（独立 AI，整片一次）──► 用户确认
```

- **合同门禁**由 `check_composition.py contract|check` 执行，三态：`CONTRACT_PASS` / `CONTRACT_BLOCKED` / `CONTRACT_NOT_RUN`。**NOT_RUN 不是 PASS。**
- **只有两级问题**：`ERROR`（确定性矛盾，阻断）与 `INFO`（事实，交评审判断）。**没有 WARN 层。**
- **艺术审核**写出 `task/art-review.md`：五问作答 + 一张待改清单，不评分。合同结论只作为它的事实依据。
- **最终验收**：合同 `CONTRACT_PASS` + 艺术审核无“不能往下走”的结论 + 用户确认。合同过不等于作品过。

### 1.1 脚本不判的事（v2 / v2.1 删除的越权规则）

以下判断是艺术选择，脚本不计数、不比较、不提示，判定归独立评审：

- **动作类别**：没有黑名单、必用配方或次数上限。转圈、大跳、一字马、地板动作、定格、拉远等都可用可不用；用户点名就照做。
- **数量预算**：旋转次数（`ROTATION-BUDGET`、`ROTATION-LOAD` 已删）、Hero 数量（`HERO-COUNT` 已删）、每段/每乐句动作条数（`DENSITY` 已删）。
- **重复与再现**：`CHAIN-REPEAT`、`REPRISE-CHAIN`、`REPRISE-VARIATION`、`REPRISE-REASON`、`REPRISE-CAP`、`FLOOR-UNDECLARED` 已删。同一动作链可在任意段重复；`reprise_of` 写了才查它指向真实动作。
- **创作许可**：`CUSTOM-NOT-ALLOWED`、`L2-NO-AUTH`、`L0-ADAPTATION`、`L1-CORE` 已删。L0/L1/L2 只是来源标记。
- **结构偏好**：`SECTION-ORDER`、`SECTION-HIGHLIGHT`、`SECTION-ROLE`、`ROUTINE-MISSING`、`LAYER-MISSING`、`SB-SINGLE-TAKE-REASON`、`HERO-LOCK-WINDOW`、`HERO-HIGH-RISK`、`SHOT-DENSE`、`SHOT-SHORT`、`WINDOW-TOO-SHORT`、`WINDOW-STRETCHED`、`EXPANSION-THIN` 已删。
- **单调 / 丰富度**：`MONOTONY-*`、`FOCUS-FLAT`、`RICHNESS`、`TOP-DOWN` 的审美部分、`ORBIT-NO-ROTATION`、`ANGLE-ADJECTIVE`、`CUT-OFF-BEAT/PHRASE` 已删或降为 INFO。
- **提示词层**：`tools/final_format.py` 的 `W_CHAIN_ID_MISSING`、`W_HERO_MECHANICS`、`W_DIVERSITY_ROTATION`、`W_CAMERA_NO_MOTIVE`、`W_CAMERA_LOCKED_RATIO` 已删；`tools/final_format.py` 的 `DANCE-CHOREO-REUSE` 已删。

## 2. 三条不可协商的原则

| 原则 | 含义 | 落在哪条门禁 |
|---|---|---|
| **编号必须真实** | 声明用了库动链，编号必须能在 motion-catalog 查到，行号与引句逐字来自库原文。库里没有的动作不写编号，用文字写清身体机制并标原创/改编。 | `CHAIN-*`、`SOURCE-*`、`SB-*-UNKNOWN`、`CAT-*` |
| **只写编号不算编排** | 每个动作必须有身体描述（`description` 或 legacy `expansion`）；「Use motion chain A13」式的写法不合规。 | `MOTION-DESCRIPTION` |
| **来源只是记录** | L0/L1/L2 与 `adaptations` / `custom` / `reprise_of` 描述动作从哪来，不决定能不能写。授权来自用户当前的创作要求。 | `PERM-LEVEL`、`ADAPTATION-FORM`、`CUSTOM-FORM`、`REPRISE-REF`（均为格式/引用检查） |

## 3. 编号规则

| 类型 | 谁给的编号 | 例子 | 能不能用 |
|---|---|---|---|
| **原编号** | 动链库自己用的编号 | `A1` `C8` `K167` `E1`–`E10` `I.0`–`I.25` `G0`–`G5` `HERO-01`…`08` `J0`–`J10` | 按各自用途使用 |
| **索引别名** | 本体系分配，给库里没有编号的内容 | `CAM-E2-01` `SHOT-FULL-BODY` `TR-DB-CUT` `HERO-CHAIN-C8` `HERO-G2-01` `ROUTINE-TPL-1` | 只在所属目录的层使用 |
| **档案内动作号** | 整片档案里的 `Dxxx-Ayy` | `D016-A3` | **不能作为动作编号**（`CHAIN-ARCHIVE-ID`） |

- 动作链 `chain` 只接受 motion-catalog 的**原编号**（`CHAIN-NOT-ORIGINAL`）。
- 查编号：`python dance-quality-system/check_composition.py find <关键词> [--catalog motion|hero|camera|shot|transition|routine]`，输出含库内行号，供 `source.heading_line` 使用。

## 4. 来源方式（`permission.level`，仅作元数据）

| 级别 | 含义 | 脚本查什么 |
|---|---|---|
| **L0**（缺省） | 以沿用库动链为主 | 不查任何东西 |
| **L1** | 含改编 | 同上 |
| **L2** | 含原创 | 同上；`authorization` 可选 |

任何级别下：普通改编、改动受力来源/进入路径/技术峰值、原创衔接动作、组合与变奏都合法。`custom.reason` 可选，不要求证明库里没有可用动作。

## 5. 门禁清单

级别：**E** = ERROR（不合规），**I** = INFO（事实，交评审）。

### 5.1 动作来源

| 编号 | 级别 | 查什么 |
|---|---|---|
| `CHAIN-UNKNOWN` | E | 声明的 `chain` 在 motion-catalog 里——不得发明编号 |
| `CHAIN-ARCHIVE-ID` / `CHAIN-NOT-ORIGINAL` | E | 不用 `Dxxx-Ayy`，不用别名当动链 |
| `CUSTOM-FORM` / `CUSTOM-CHAIN` | E | 原创动作写 `custom.name`（≥2 字），且不再填 `chain` |
| `REPRISE-REF` | E | 写了 `reprise_of` 时，它指向一个已登记的动作编号 |
| `MOTION-DESCRIPTION` | E | 每个动作有身体描述（`description` 非空，或 legacy `expansion` 有入出态且至少两项实质内容） |
| `SOURCE-READ` / `SOURCE-LINE` / `SOURCE-QUOTE` | E | 声明 `chain` 的动作：`read_status=full_entry`、`heading_line` 与库中标题行一致、`entry_quote` 逐字出自该条目 |
| `GAP-FORM` | E | 缺口登记写全 `layer / need / workaround` |
| `FLOOR-REASON` | I | 声明了 `floor_layer` 但没写 `reason` |

### 5.2 改编

| 编号 | 级别 | 查什么 |
|---|---|---|
| `ADAPTATION-FORM` | E | 每项改编写 `field / from / to / reason` |
| `PERM-LEVEL` | E | `permission.level` 若填写须为 L0 / L1 / L2 |

### 5.3 动作与时间窗

| 编号 | 级别 | 查什么 |
|---|---|---|
| `ROTATION-FORM` | E | `rotation.full_turns` / `partial_turns` 为非负整数（圈数多少不判） |
| `WINDOW-OVERLOAD` | E | 时长 ≥ 标题拍数 × 60 / BPM |
| `MOTION-RANGE` / `MOTION-OVERLAP` | E | 动作落在段内，互不重叠 |
| `MUSIC-UNVERIFIED` | I（定稿时 E） | 依赖拍点的设计而 `beat_verified` 不为 true |

### 5.4 状态衔接与静止

| 编号 | 级别 | 查什么 |
|---|---|---|
| `STATE-BREAK` | E | 相邻动作 / 静止段状态一致：优先比较 `state.in_id/out_id`，无 id 时记 `STATE-ID-MISSING`（I），文字是否承接交评审 |
| `HOLD-RANGE` / `HOLD-POSE` / `HOLD-OVERLAP` | E | 静止段落在段内、写明姿势、不重叠 |
| `GAP-UNCOVERED` | I | 段内既无动作也无静止声明的时间 |

### 5.5 Hero

| 编号 | 级别 | 查什么 |
|---|---|---|
| `HERO-MISSING` / `HERO-ROLE` | E | `role: hero` 与 `hero` 块同时存在 |
| `HERO-ID` / `HERO-MISMATCH` / `HERO-FAMILY` / `HERO-GRADE` / `HERO-TEMPLATE` | E | `hero_id` 合法并与本动作一致；技术族、实现度、模板取值合法 |
| `HERO-PEAK` / `HERO-PURPOSE` / `HERO-LOCK` | E | 音乐峰值落在动作内；有视觉目的；Lock 起止落在动作内 |

Hero 数量、位置、是否分布成起伏结构由编舞决定，不设配额。

### 5.6 整体结构

| 编号 | 级别 | 查什么 |
|---|---|---|
| `WORK-BPM` / `WORK-BPM-FAKE` / `WORK-DURATION` / `SEG-SECONDS` | E | 有 BPM；总时长 = 各段之和；单段 ≤ 锁定引擎上限（CF 15s；Tela single_pass 27.125s；Tela windowed_long_video 单 Job 可任意长（当前策略上限 600s）且必须声明 render_strategy） |
| `SECTION-ID` / `SECTION-ID-DUP` / `SECTION-SEGMENT` / `SECTION-COVERAGE` | E | 若写了 `sections`：节编号 `SECnn` 唯一、引用的段存在、每段有归属。不要求分节，不限顺序与高光数量 |
| `ROUTINE-UNKNOWN` / `ROUTINE-ROLE` / `ROUTINE-APPLIED` | E | 若写了 `routines`：编号真实、角色与 `how_applied` 合法。不要求完整舞蹈必须有 |
| `SECTION-ABSENT` / `LAYER-EMPTY` | I | 没有分节 / 没有持续层与微表情层描述——事实 |

### 5.7 分镜与剪辑

| 编号 | 级别 | 查什么 |
|---|---|---|
| `SB-SEGMENT-MISSING` / `SB-MISSING` | E | 每段都有分镜；定稿必须附分镜（`SB-NOT-GIVEN` 为 I） |
| `SB-COVERAGE` / `SB-SHOT-ID` / `SB-SHOT-RANGE` / `SB-SIZE` / `SB-SECONDS` | E | 镜头连续覆盖 `[0, seconds]`、编号顺序、起止、景别取值、时长一致 |
| `SB-FIELD` | E | 每个镜头的交付契约字段 |
| `SB-MOTION-REF` / `SB-MOTION-UNKNOWN` / `MOTION-UNCOVERED` | E | 镜头写明承载的动作；动作必须存在；每个动作至少被一个镜头承载 |
| `SB-SHOT-UNKNOWN` / `SB-VIEWPOINT` / `SB-CAMERA-UNKNOWN` / `CAMERA-LOCK-UNKNOWN` | E/I | 构图、视角、运镜、防简化锁编号在各自目录里——不得发明编号 |
| `CAMERA-FIELD` / `CAM-TRAJ-*` | E/I | 机位位置 / 几何 / 路径 / 终点写全；轨迹字段与窗口 |
| `CAMERA-TRIGGER` / `CAM-TRIGGER-*` / `CAM-FIXED-TRIGGER` | E/I | 运镜触发时间对上动作起点/止点；固定机位不得又写触发 |
| `SB-TRANSITION-*` / `SB-FIRST-TRANSITION` | E/I | 转场编号真实；除全片第一镜外每镜都有；写衔接说明 |
| `CUT-MID-MOTION` | E | 切点落在动作中途时，转场须是 `TR-MATCH-ACTION` 或 `TR-ROTATION-PHASE` |
| `SB-STATE-ENTRY` / `SB-STATE-BREAK` | E | 首镜起幅状态 = 首个动作的入态；切点两侧状态一致（换场类转场除外） |

固定机位、长镜头、俯拍、环绕的比例与数量不审；镜头是否恰当由评审判。

### 5.8 结构与格式类

`COMP-SCHEMA` / `COMP-STATUS` / `WORK-SCOPE` / `SEG-ID*` / `SEG-EMPTY` / `SEG-KIND*` / `SEG-ENTRY` / `SEG-RESET-REASON` / `MOTION-ID*` / `MOTION-ROLE` / `SB-SCHEMA` / `SB-SEGMENT-UNKNOWN` / `SB-EMPTY` / `SCHEMA`（jsonschema 校验）——只保证文件合乎契约。

### 5.9 目录溯源（`check_composition.py catalogs`）

`CAT-ANCHOR` / `CAT-QUOTE` / `CAT-ORIGINAL-TOKEN` / `CAT-ALIAS-COLLISION` / `CAT-COVERAGE` / `CAT-SHAPE` / `CAT-KIND` / `CAT-ID-DUP` / `CAT-MISSING` / `CAT-ROW-MISMATCH` / `CAT-PROV-*`（E），`CAT-FOOTER`（I）——目录每一行都能逐字追溯到库原文。

## 6. 机器不查的部分

以下判断留给独立 AI 评审，并且必须带可定位的证据：

- 动作**好不好看**、是否**忠实于原条目的意思**（机器只能查引句逐字存在）；
- 动作是否重复得**有意义**，旋转是否过多，是否该拉远、该定机、该俯拍；
- 丰富度是不是**有效变化**（见 [director-stand.md](../../core/quality/director-stand.md)）；
- 音乐契合的**实际听感**；
- Hero 的音乐峰值与视觉目的是否**成立**。

INFO 不是「可以忽略」，也不是缺陷：它是脚本看见的事实，艺术审核据此判断它是否影响作品。

## 7. 用法

```bash
# 1. 目录溯源（零伪造编号）
python dance-quality-system/check_composition.py catalogs

# 2. 查编号与库内行号
python dance-quality-system/check_composition.py find 平转 --catalog motion

# 3. 结构自检 + 事实，写出报告（不阻断写作）
python dance-quality-system/check_composition.py check task/dance-composition.json \
    --storyboard task/storyboard.json --gate-status task/gate_status.json
```

退出码：`0` 无结构错误；`1` 有结构错误；`2` 用法错误或输入读不了；`3` NOT_RUN（例如缺 `jsonschema`）。加 `--json` 得到机器可读结果。**状态文件只是报告，不是写作许可证，不得手写。**

