# 舞蹈编排与质量评价体系（Dance Composition & Evaluation System）

> **状态：v0.2，已接入舞蹈导演主流程（G0–G8）。** 编舞方案（`dance-composition.json`）、分镜（`storyboard.json`）、机器检查（`check_composition.py`）与独立评分（`dance-score.json`）是 H3 提示词编译前的正式中间层；详细接入点见 `skills/dance-director/SKILL.md`。本目录的版本与动作库 Rev.1.14 **独立**，不要把两者混为一谈。示例评分只示范格式，不是实测成绩。

## 1. 它要解决什么

现有舞蹈路线能产出可执行的提示词，但缺少三层保证：

| 问题 | 表现 | 本体系的回答 |
|---|---|---|
| **编号不可追溯** | 提示词里写「用 A13」，没人能确认 A13 是什么、是否真在库里，还是编出来的 | 七个目录文件，每个编号都登记原文锚点与逐字引句（机器专用的 `catalogs/provenance.json`）；`check_composition.py catalogs` 对着动链库逐行核对 |
| **只写编号不算编排** | 「Use motion chain A13」交差，模型不知道人是怎么动起来的 | 每个动作必须按库 0 章规则 6 的**十要素**完整展开，缺一项即不合规 |
| **AI 给自己打分** | 同一个会话编舞又评分，分数必然偏高 | 合规由确定性检查器判，分由独立评审打；评审与编舞者不得是同一个 |

## 2. 六层组件

| 层 | 目录 | 条数 | 内容 | 编号类型 |
|---|---|---|---|---|
| 01 MOTION | `catalogs/motion-catalog.md` | 112 | A 宅舞 / B 抖舞 / C 古风 / D 多人（A1–D22）基础动作链；数量由 `build_catalogs.py` 从源库动态解析 | 全部**原编号** |
| 01K MOTION（K 章） | `catalogs/motion-catalog.k.md` | 324 | K 章反推扩展链（K1–K324），按 K000–K099 / K100–K199 / K200–K299 / K300–K399 分节；数量同样动态解析 | 全部**原编号** |
| 02 HERO | `catalogs/hero-catalog.md` | 31 | G0–G5、HERO-01…08（原编号）；各舞种 Hero 清单、Hero Lock 写法、Hero 候选链（别名） | 原编号 + 别名 |
| 03 CAMERA | `catalogs/camera-catalog.md` | 73 | I.0–I.25 视角物理定义、E1–E10 运镜章（原编号）；E 章逐条纪律与动作→运镜映射 `CAM-Ex-nn`（别名） | 原编号 + 别名 |
| 04 SHOT | `catalogs/shot-catalog.md` | 19 | 景别与构图（库里没有独立景别编号，全部是别名，每条指向支撑它的原文） | 别名 |
| 05 TRANSITION | `catalogs/transition-catalog.md` | 23 | 切点与转场（取自 E3 / E6 / E1 / E4 / E7 / E9 / E10 与拼舞模板） | 别名 |
| 06 ROUTINE | `catalogs/routine-catalog.md` | 98 | 拼舞模板七步、同曲异构纪律五条（别名）；J0–J10、L1–L3、整片档案 D016–D077（原编号，含 D076/D077 双人舞逐片档案与合并卷）；13 支成品范本（别名） | 原编号 + 别名 |

合计 680 个编号（原编号 558、索引别名 122）。全部由 `build_catalogs.py` 从 `references/source-library/dance-motion-chain-h3-Rev1.14.md` 生成，不手改。

**目录文件只放「给人看」的四列**（编号 / 类型 / 名称 / 要点）并按族分节；原文锚点与逐字引句放在同目录的机器专用 `provenance.json`，由校验器逐条比对。检索目录不必把引句整段读进上下文，校验强度不变。

**K 章单独成文件**：K 章反推扩展链有 324 条，混在主目录里会让每次检索都把两倍文本读进上下文。逻辑上 K 章仍属动作链库（`LOGICAL_CATALOG` 映射），所以 `find --catalog motion`、错误信息与既有断言都照旧按「动作链库」处理。

## 3. 编号规则

- **原编号**是动链库自己的编号，照常用。**索引别名**是本体系给「库里没有编号的内容」分配的，只在所属层使用，绝不冒充原研究编号。
- 校验器会拒绝两类伪造：把库里没有的编号标成原编号；让别名与库内已有编号重合。
- 动作链 `chain` 只接受 motion-catalog 的**原编号**。`HERO-CHAIN-C8`、`HERO-02` 是选型用的编号，不是可展开的动链。
- 整片档案里的动作号 `Dxxx-Ayy` **不能作为动作编号**：全文在源仓库 `reports/`，包内不可检索。
- **库里没有的东西登记缺口，不得发明**：编排方案的 `gaps[]` 写 `layer / need / workaround`。
- 查编号：`python dance-quality-system/check_composition.py find <关键词> [--catalog motion]`。

## 4. 三个产物

| 产物 | schema | 谁写 | 内容 |
|---|---|---|---|
| 编排方案 | `schemas/dance-composition.schema.json` | 导演 AI | 这支舞由哪些有编号的动作链组成；每个动作的十要素展开；权限级别；Hero；静止段；拼舞弧线分节 |
| 分镜计划 | `schemas/storyboard.schema.json` | 导演 AI | 每段的镜头表：起止与音乐事件、动作编号与执行细节、构图编号、机位五段块、转场编号与衔接、起止状态与交接点 |
| 评分 | `schemas/dance-score.schema.json` | 独立评审 | 合规结论 + 八维打分（扣分逐条、证据可定位）+ 档位 + 返修建议 |

模板在 `templates/`，一套填好的单段示例在 `examples/`。

## 5. 权限级别

| 级别 | 名称 | 允许 | 条件 |
|---|---|---|---|
| **L0**（缺省） | 严格组合 | 只用库里的动链，原样展开 | 零改编、零自创 |
| **L1** | 受控改编 | 改编十要素里的非核心项与幅度 / 速度 / 方向 | 每项写 `field / from / to / reason`；受力来源、进入路径、技术峰值不得改 |
| **L2** | 自由创作 | 自创动作 | 必须有用户的明确授权记录；自创动作同样写全十要素 |

## 6. 评价体系

```
第一层  合规门禁   机器，确定性         合规 / 不合规
第二层  质量评分   独立评审，100 分制    八个维度
```

- **合规不过，评分无效**，不能被高分掩盖。
- 八维与分值：动作来源与组合完整性 15 · 编舞丰富度 20 · 音乐契合度 10 · 运镜设计 15 · 分镜与剪辑设计 15 · 视觉丰富度 10 · 艺术表现力 10 · H3 可执行性 5。
- 档位：90–100 电影级设计目标 / 80–89.9 可进入生成 / 70–79.9 需要修改 / 60–69.9 需要重新设计 / 60 以下 不予通过。
- 丰富度评的是**有效变化**：五个连续环绕等于单调；丰富度不等于无休止地增加镜头和动作。
- 艺术表现力与丰富度分开打：视觉主题 / 情绪发展 / 动作动机 / 视觉记忆点，各 0–2.5。

细则：[合规门禁](evaluation/compliance-gates.md) · [评分规则](evaluation/scoring-rules.md) · [丰富度](evaluation/richness-rubric.md) · [艺术度](evaluation/artistry-rubric.md)。

## 7. 三个角色

| 角色 | 谁 | 做什么 | 不做什么 |
|---|---|---|---|
| 导演 AI | 编舞的会话 | 写编排方案与分镜，按返修建议修改 | 不给自己的方案打分 |
| 合规检查器 | `check_composition.py` | 查编号、权限、展开、时间窗、衔接、覆盖、算术 | 不评价好坏 |
| 独立评审 AI | 没有参与编舞的另一个会话 | 运行检查器、对照库原文、逐维打分、写证据与返修建议 | 不改方案 |

**AI 不允许自己给自己打分。** 检查器只核对声明（评审 id ≠ 编舞者 id、`involved_in_choreography: false`），核对不了会话是否真的独立——这条纪律靠流程保证。

## 8. 试用

```bash
# 目录溯源：零伪造编号
python dance-quality-system/check_composition.py catalogs

# 重新生成目录（动链库更新后）
python dance-quality-system/build_catalogs.py && python dance-quality-system/build_catalogs.py --check

# 查编号与库内行号
python dance-quality-system/check_composition.py find 平转 --catalog motion

# 示例：合规门禁 + 丰富度指标 + 评分复核
python dance-quality-system/check_composition.py check dance-quality-system/examples/segment-01.composition.json \
    --storyboard dance-quality-system/examples/segment-01.storyboard.json \
    --score    dance-quality-system/examples/segment-01.score.json

# 测试（每条门禁都有变异测试；整模块运行时还会核对没有未覆盖的门禁）
python -I -X utf8 -B -m unittest discover -s dance-quality-system/tests
```

只用标准库。退出码：`0` 无 ERROR（允许 WARN）；`1` 有 ERROR；`2` 用法错误或输入读不了。加 `--json` 得到机器可读结果。

示例是一段 15 秒的古风慢板：C1 提沉起势 → C2 云手 → C5 拧倾亮相 → 静止一小节 → C8 连环平转 Hero，四个镜头。它的评分文件只说明格式与校验规则，**不是一次真实评审的记录**。

## 9. 目录

```
dance-quality-system/
├── README.md
├── build_catalogs.py          # 从动链库生成七个目录文件 + provenance.json；--check 防漂移
├── check_composition.py       # catalogs / find / check 三个命令
├── catalogs/                  # 生成物（7 个 .md + provenance.json），不要手改
├── schemas/                   # dance-composition / storyboard / dance-score
├── evaluation/                # 合规门禁、评分规则、丰富度、艺术度
├── templates/                 # 三份骨架
├── examples/                  # 单段示例三件套
└── tests/
```

## 10. 机器查什么，不查什么

**查**：编号是否真实；权限级别是否被遵守；十要素是否齐全；时间窗装不装得下（标题拍数 × 60 / BPM）；相邻动作、静止段、切点两侧的状态是否逐字一致；动链是否重复；镜头是否连续覆盖；切点落在动作中途时有没有 match-on-action；运镜起脚是否引用动作时间码；俯拍、orbit、角度形容词是否用对地方；评分的算术、证据引用与结论是否一致。

**不查**（留给独立评审，且必须带证据）：动作好不好看、展开是否忠实于原条目的意思、变化是不是有效变化、艺术表现力、音乐的实际听感、Hero 的峰值与目的成不成立。

门禁里的每一条 WARN 都需要评审回应，不是可以忽略的提示。

## 11. 已知局限与待你决定的事

1. **接入点未定。** 现有舞蹈路线没有改。若要接入，建议的位置是在编排设计之后、提示词编译之前，但这需要你决定，并涉及 G0–G8 的变更。
2. **拍点实测不在本体系内。** 依赖拍点的设计（Hero 峰值、切点）在 `beat_verified` 为 false 时只是推算；定稿前必须对真实音频做 onset 实测。
3. **标签是自报的。** `tags`（动作类型 / 身体部位 / 高度层 / 力度）由编舞者填，检查器只查取值合法并对照标题给提示；评审核对原文。
4. **细则是设计稿。** 八维的分值来自方案；丰富度各子项的分值、运镜 / 分镜 / 视觉三个维度怎样分摊「摄影丰富度」五项，是本稿的取舍，可调。
5. **库里的缺口。** 没有独立的「焦点转移」条目（最近的是前后景换人）；普通全身景是从成品范本里取的别名。遇到新的缺口，登记到 `gaps[]`，不要发明编号。
6. **库更新后要重跑生成器。** 目录是生成物；`build_catalogs.py --check` 与 `check_composition.py catalogs` 任一失败，都说明目录与库不一致。
