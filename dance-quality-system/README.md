# 舞蹈编排与质量评价体系（Dance Composition & Review System）

> **状态：v2.0（2026-12-08）。** 合同门禁只证明生产流程正确，作品好不好由艺术审核判断。本目录的版本与动作库 Rev.1.14 **独立**。

## 1. 它要解决什么

| 问题 | 表现 | 本体系的回答 |
|---|---|---|
| **编号不可追溯** | 提示词写「用 A13」，没人能确认 A13 是什么、是否真在库里 | 七个目录文件，每个编号登记原文锚点与逐字引句（`catalogs/provenance.json`）；`check_composition.py catalogs` 逐行核对 |
| **只写编号不算编排** | 「Use motion chain A13」交差，模型不知道人怎么动 | 每个动作必须有身体描述：`description` 按设计写清支撑、重心、发力、路径、惯性或持续/静止状态，峰值与回收按导演设计记录，或展开度足够的 legacy `expansion`。**十栏不是配额**，写清一段白话也算 |
| **机器替人判作品** | 用动作条数、旋转次数、景别变化次数当质量结论 | 脚本只查结构、id、引用、时间与确定性矛盾；艺术判断全部交独立评审 |

## 2. 六层组件

| 层 | 目录 | 条数 | 内容 | 编号类型 |
|---|---|---|---|---|
| 01 MOTION | `catalogs/motion-catalog.md` | 115 | A 宅舞 / B 抖舞 / C 古风 / D 多人 / N 跨舞种原创复合动作；数量由 `build_catalogs.py` 从源库动态解析（以 `--check` 为准） | 全部**原编号** |
| 01K MOTION（K 章） | `catalogs/motion-catalog.k.md` | 324 | K 章反推扩展链（K1–K324），按 K000–K099 / K100–K199 / K200–K299 / K300–K399 分节 | 全部**原编号** |
| 02 HERO | `catalogs/hero-catalog.md` | 33 | G0–G5、HERO-01…08（原编号）；各舞种 Hero 清单、Hero Lock 写法、Hero 候选链（别名） | 原编号 + 别名 |
| 03 CAMERA | `catalogs/camera-catalog.md` | 73 | I.0–I.25 视角物理定义、E1–E10 运镜章（原编号）；E 章逐条纪律与动作→运镜映射 `CAM-Ex-nn`（别名） | 原编号 + 别名 |
| 04 SHOT | `catalogs/shot-catalog.md` | 19 | 景别与构图（库里没有独立景别编号，全部是别名，每条指向支撑它的原文） | 别名 |
| 05 TRANSITION | `catalogs/transition-catalog.md` | 23 | 切点与转场（取自 E3 / E6 / E1 / E4 / E7 / E9 / E10 与拼舞模板） | 别名 |
| 06 ROUTINE | `catalogs/routine-catalog.md` | 98 | 拼舞模板七步、同曲异构纪律五条（别名）；J0–J10、L1–L3、整片档案 D016–D077（原编号）；13 支成品范本（别名） | 原编号 + 别名 |

目录总量由生成器和各表尾部动态统计。全部由 `build_catalogs.py` 从 `references/source-library/dance-motion-chain-h3-Rev1.14.md` 生成，不手改。

**目录文件只放「给人看」的四列**（编号 / 类型 / 名称 / 要点）并按族分节；原文锚点与逐字引句放在 `provenance.json`，由校验器逐条比对。检索目录不必把引句整段读进上下文，校验强度不变。

**K 章单独成文件**：324 条混在主目录里会让每次检索都把两倍文本读进上下文。逻辑上 K 章仍属动作链库（`LOGICAL_CATALOG` 映射），`find --catalog motion` 与错误信息照旧按「动作链库」处理。

## 3. 编号规则

- **原编号**是动链库自己的编号，照常用。**索引别名**是本体系给「库里没有编号的内容」分配的，只在所属层使用，绝不冒充原研究编号。
- 校验器拒绝两类伪造：把库里没有的编号标成原编号；让别名与库内已有编号重合。
- 动作链 `chain` 只接受 motion-catalog 的**原编号**。`HERO-CHAIN-C8`、`HERO-02` 是选型编号，不是可展开的动链。
- 整片档案里的动作号 `Dxxx-Ayy` **不能作为动作编号**：全文在源仓库 `reports/`，包内不可检索。
- **库里没有的东西登记缺口，不得发明**：`gaps[]` 写 `layer / need / workaround`。
- 查编号：`python dance-quality-system/check_composition.py find <关键词> [--catalog motion]`。创作检索优先 `h3av knowledge search --motion`，跨族查询动作机制；可用 `--exclude-motion N1` 暂避已用动作寻找新方案。分类不限制风格，编号去重不等于身体机制去重。

## 4. 三个产物

| 产物 | schema | 谁写 | 内容 |
|---|---|---|---|
| 编排方案 | `schemas/dance-composition.schema.json` | 导演 AI | AI 综合编舞后的真实结果：一支完整的舞；每个动作的身体描述与来源方式（沿用库 / 改编 / 原创）；Hero；静止段；可选的分节说明 |
| 分镜计划 | `schemas/storyboard.schema.json` | 导演 AI | 每段的文字镜头设计母稿（Shot Timeline）：必写 `id`/`start`/`end`/`size`/`camera`/`motion_refs`（非舞蹈镜可空数组）；`music_event`/`music_interval`、动作与状态细节、转场编号与 `transition_note`、机位 `path`/`end_position` 等按作品与镜头需要选写。`check_composition.py` 只对结构/引用/镜头时间覆盖与 `E_SHOT_*` 类事实报错，转场说明、未写的描述性字段与可选机位段均只作 NOTE 交导演/评审核对 |
| 艺术审核 | 无 schema，评审结论返回会话或结构化证据 | 审核者（独立会话） | 整部作品五问作答 + 一张待改清单；不评分、不编号；不默认落盘 `task/art-review.md` |

模板在 `templates/`，一套填好的单段示例在 `examples/`。

## 5. 来源方式（`permission.level` 只是元数据，不是许可门）

动作库是供 AI 阅读、理解、选择、组合、改编和创作的知识来源，不是动作白名单。授权来自用户当前的创作要求，不来自这个字段。

| 级别 | 含义 | 脚本查什么 |
|---|---|---|
| **L0**（缺省） | 以沿用库动链为主 | 不查 |
| **L1** | 含改编 | 不查（`adaptations[]` 若写，每项有 `field / from / to / reason`） |
| **L2** | 含原创 | 不查；原创动作写 `custom.name` 与身体描述即可，`authorization` 可选 |

任何级别都允许改编、组合、变奏与原创衔接；不要求每段都有库编号，只有声明 `chain` 的动作必须真实溯源。

## 6. 两道门，不是三级评分

```
第一层  合同检查    脚本    CONTRACT_PASS / BLOCKED / NOT_RUN
第二层  艺术审核    独立评审    结构化证据 / 会话返回（不默认写 task/art-review.md）
```

- **合同过不代表作品成立**；艺术审核说不行，就是不行。
- 艺术审核**不评分、不编号、不写字段**：只说明哪里不成立、改成什么方向。
- **没有 WARN 层。** 只有 ERROR（确定性矛盾）与 INFO（事实，交审核判断）。
- **`CONTRACT_NOT_RUN` 永远不等于 PASS**：检查没跑完就不能冒充通过。
- 审核一次看完全片：五问各作答一次，待改点一次列全，由写提示词的一方改完。
- 判断归人：动作是否成立、是否在拍上、镜头是否服务动作、画面是否分层、有没有记忆点。
细则：[合同门禁](evaluation/compliance-gates.md) · [导演台](../core/quality/director-stand.md) · [审核题与投喂包](../core/quality/review-prompt.md)。

## 7. 三个角色

| 角色 | 谁 | 做什么 | 不做什么 |
|---|---|---|---|
| 导演 AI | 编舞的会话 | 写编排方案与分镜，按返修建议修改 | 不给自己的方案打分 |
| 合同检查器 | `check_composition.py` | 查 schema、编号、引用、权限、时间、连续性 id | 不评价好坏，不按条数/标签给结论 |
| 独立评审 AI | 没有参与编舞的另一个会话 | 对照库原文、真实素材与创作目标逐维打分，写证据与返修建议 | 不改方案 |

**AI 不允许自己给自己打分。** 检查器只核对声明（评审 id ≠ 编舞者 id、`involved_in_choreography: false`），核对不了会话是否真的独立——这条纪律靠流程保证。

## 8. 试用

**自检是 合同检查 的前置，不是绕过 写提示词。** 开发阶段也走正常 合同检查 → 写提示词；改规则、补测试、换示例时先跑确定性自检，失败不进入合同检查。

```bash
# 快速：目录溯源 + 示例三件套 + schema
python -I -X utf8 -B dance-quality-system/selfcheck.py --quick

# 完整：再加全部门禁测试
python -I -X utf8 -B dance-quality-system/selfcheck.py
```

```bash
# 目录溯源：零伪造编号
python dance-quality-system/check_composition.py catalogs

# 重新生成目录（动链库更新后）
python dance-quality-system/build_catalogs.py && python dance-quality-system/build_catalogs.py --check

# 查编号与库内行号
python dance-quality-system/check_composition.py find 平转 --catalog motion

# 结构自检：schema + 编号 + 引用 + 时间 + 连续性
python dance-quality-system/check_composition.py contract dance-quality-system/examples/segment-01.composition.json \
    --storyboard dance-quality-system/examples/segment-01.storyboard.json

# 结构 + 事实，并写出机器生成的报告
python dance-quality-system/check_composition.py check dance-quality-system/examples/segment-01.composition.json \
    --storyboard dance-quality-system/examples/segment-01.storyboard.json \
    --gate-status task/gate_status.json

# 整包轻量冒烟（实际编排仍用上面的 contract/check）
python scripts/h3av.py test
```

时长上限按引擎：不传 `--engine` 时，从最近的 `project.json` / `task/build-config.json` 自动读取；没有工程事实按 ComfyUI 15 秒。Tela 项目可显式传 `--engine tela`：只对普通短片段（≤124 帧）用 `single_pass`；超过即必须走统一长镜头能力 `video.continuity.long_shot` 的连续窗口生成 `render_strategy=windowed_long_video`（单 Job 当前策略上限 600 秒），跨 Job 用 `tela_extend`；不提供单窗长视频。

除 `jsonschema` 外只用标准库；`contract` 与 `check` 的结构检查在缺 `jsonschema` 时返回 `CONTRACT_NOT_RUN`（fail closed，不冒充通过）。退出码：`0` 无结构错误；`1` 有结构错误；`2` 用法错误；`3` NOT_RUN。加 `--json` 得到机器可读结果。**这些状态只用于报告，不阻断提示词写作。**

示例是一段 15 秒的古风慢板：C1 提沉起势 → C2 云手 → C5 拧倾亮相 → 静止一小节 → C8 连环平转 Hero，四个镜头。

## 9. 目录

```
dance-quality-system/
├── README.md
├── build_catalogs.py          # 从动链库生成七个目录文件 + provenance.json；--check 防漂移
├── check_composition.py       # catalogs / find / contract / check 四个命令
├── catalogs/                  # 生成物（7 个 .md + provenance.json），不要手改
├── schemas/                   # dance-composition / storyboard
├── evaluation/                # 合同门禁（唯一的细则文档）
├── templates/                 # 两份骨架（编排方案 / 分镜）
└── examples/                  # 单段示例两件套（编排方案 + 分镜）
```

## 10. 脚本查什么，不查什么

**查**：schema 是否合法；编号是否真实；权限级别是否被遵守；动作是否有身体描述；range 是否落在段内、动作之间是否重叠；时间窗装不装得下（标题拍数 × 60 / BPM）；相邻动作与跨段的 `state.out_id` / `state.in_id` 是否一致（只比 id，不比文字）；动链是否重复；镜头是否连续覆盖；切点落在动作中途时有没有 match-on-action；运镜起脚是否引用动作时间码；视角 id 是否在禁用集合内。

**不查**（留给独立评审，且必须带证据）：动作好不好看、展开是否忠实于原条目的意思、变化是不是有效变化、艺术表现力、音乐的实际听感、Hero 的峰值与目的成不成立、俯拍是否合适、镜头是否单调。

**GQ1**：描述标签、数量统计、格式完整度或代理指标**不得**直接当艺术质量结论。改名测试是回归原则：只改标签不改作品，机械检查的结论就不该变。

## 11. 已知局限

1. **拍点实测不在本体系内。** 依赖拍点的设计（Hero 峰值、切点）在 `beat_verified` 为 false 时只是推算；定稿前必须对真实音频做 onset 实测。
2. **标签是自报的，且已降级为自由文本。** `tags`（动作类型 / 身体部位 / 高度层 / 力度）由编舞者填，脚本不再按枚举判合法性，也不据标签给结论；评审核对原文。

4. **库里的缺口。** 没有独立的「焦点转移」条目；普通全身景是成品范本的别名。遇到新缺口登记 `gaps[]`，不要发明编号。
5. **目录是生成物。** `build_catalogs.py --check` 与 `catalogs` 任一失败，都说明目录与库不一致。
