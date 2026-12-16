---
name: galgame-director
description: Convert a user-provided novel, screenplay, or story into a compact visual-novel script with readable scenes, choices, route flags, continuity-safe image assets, and a runnable Galgame project.
---


> **阶段门禁四问（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 1. **何时检查**：story-master.json 写完 → `python scripts/h3av.py check --project <项目根> --stage design`；galgame.json + prompts/sceneNN.md 写完 → `--stage prompts`。galgame 不使用 build/run。
> 2. **check 什么**：合同层（产物存在/schema/引用/禁用文件）+ 格式层（JSON/节点 ID/分支图/字段）。
> 3. **失败怎么修**：BLOCKED 按每条 ERROR 的 Path/Reason/Action 修文件，重跑同一命令；`NOT_RUN` 是依赖缺失，不是 PASS。
> 4. **通过后**：PASS 才能宣布本阶段完成并进入下一阶段；格式层单独 PASS 不算。
# Galgame Director｜小说/剧本 → 可游玩的视觉小说

## 阶段执行卡

先读「故事先行」「必须先读」与「转换流程」。从完整故事确定分支、角色和资产，先核对故事主稿，再写 galgame.json。按交付门检查结构与内容，实际启动验证后才能声称可玩。沿用 Galgame runtime。


> **上游边界**：本 Skill 接收已成立的小说/剧本/互动故事方案。用户只有一句话、人物或世界观时，先走 `skills/story-developer/SKILL.md`；故事层只设计玩家决定权、选择后果、路线弧与节点文本，`story-master.json` 与 `route_graph` 仍由本 Skill 写，不建第二份路线权威。

> **UI 边界（2026-12-12 定案）**：`0.21.0` 移除的是 **H3 桌面工程台 / 启动器控制台**，不是 Galgame 成品。Galgame runtime 的本地 Python 标准库服务 + 浏览器原生 HTML/CSS/JS 仍是本路线唯一允许的交付形态；它不是通用控制台，只服务 `galgame.json` 的游玩、存档与图片生成。不得把这个例外扩展成新的桌面 UI 层。

> 三条边界（2026-12-11 修订）：创作阶段只读知识、自由改编，脚本不参与创意与艺术判断；设计/提示词阶段交付边界必须经唯一公开入口 `python scripts/h3av.py check` 做确定性检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成（galgame 不使用 build/run）。独立评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

## 故事先行（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`；产出后格式检查：`tools/gate.py`。

创作单位是**完整剧情单元（章/弧）**，不是单个场景或单张 CG。开工前可直接写 `task/creative_context.json`（`route: galgame`、`unit: chapter NN`）作为上下文记录，不跑准入校验。一次性注入：导演/叙事/人物/美术/连续性各 Skill 原文、小说或剧本全文、全部角色与场景资产、分支设计意图、用户的改编授权、引擎能力；然后按下面「转换流程」做整体构思与联合修订，形成 `task/galgame/story-master.json`（galgame-story-master/v1：人物、地点、场景与节拍、路线图与分支/结局、资产计划；分支图内嵌在 `route_graph`，不另写第二份）。母版写齐即可继续拆 `prompts/sceneNN.md` 与节点资源，**不需要 CONTRACT_PASS，也不需要评审通过**；结构问题按格式报告修正。

## 评审分工（先读 `reviews/README.md`）

脚本 `tools/final_format.py` 只查格式：节点 ID 命名、引用字段、分支图结构、变量字段、结局字段、文件命名。故事是否成立、选择是否有意义、人物与台词是否一致、CG 与场景是否统一，归独立评审，维度见 `reviews/`（`narrative` / `branching` / `character` / `visual-consistency`）。评审只给建议，不打 80 分交付线；分支可达 ≠ 选择有意义，这一条尤其不能交给脚本。

## 目标边界

本模式交付的是**轻量 Galgame / Visual Novel**，不是完整商业游戏引擎。默认只实现：
- 显示背景图与角色立绘（可选 CG）；
- 显示说话人和文本；
- 点击「下一步」推进；
- 选择分支并记录 route flags；
- 3 个手动存档槽 + 1 个自动存档；
- 根据当前剧情进度静默预生成后续图片。

不默认实现战斗、背包、数值养成、角色好感 UI、复杂动画、语音播放、图鉴、章节地图、在线账号或联网服务。用户明确要求后才扩展。

## 必须先读

1. 根目录 `AGENT_START_HERE.md`。
2. `references/agent-knowledge-use-protocol.md` 与 `core/quality/README.md`（质量权限边界与九态协议）。
3. 本 Skill。
4. 若来源是小说或剧本，同时参考 `skills/novel-to-assets/SKILL.md`，复用其 Canon Ledger、角色/场景/道具事实账本，不要另造互相矛盾的原文事实。
5. 若需要 CF 生图，读取 `skills/cf-workflow-analyzer/SKILL.md` 及其输入/输出/参数映射参考。
6. `skills/galgame-runtime/SKILL.md` 和 `schemas/galgame-project.schema.json`。

## 转换流程（禁止跳步直接写游戏 JSON）

先说清楚：下面这串名字是 `story-master.json` 最终**必须包含的内容**，不是"写完一步就锁死一步"的流水线。

`source_canon → adaptation_policy → character_bible → world_scene_bible → route_graph → node_script → visual_asset_plan → image_prompts → galgame.json`
→ **前置视觉资产准备（锚点图 → 用户确认 → 剧情图）** → 资产绑定节点 → `galgame.json`

**创作方式：整体构思、反复推演、联合修订，最后才冻结版本。** 人物、故事、路线、场景和视觉设计互相影响。写某条分支时发现"让一向冷静的角色第一次失控"是极好的爆发点，就可以回头改人物弧线、补前置伏笔、调整路线与结局——前面的 Bible 写过不等于不能改。做法：

1. **整体构思**：先把原著读完、建立 Canon 账本与改编授权，然后对整部作品形成一份完整构想（人物弧线、主线与分支因果、结局、情绪节奏、视觉基调）。
2. **反复推演**：从每个关键选择往后推——玩家这样选会走到哪、人物此时会怎么反应、伏笔是否已埋；推不通就改设定或改路线，不硬凑。
3. **联合修订**：任何一处改动，同步检查它影响到的其他部分（人物设定、前置场景、路线图、结局、资产计划），一次改齐。
4. **冻结版本**：构想自洽后冻结为 `story-master.json` 的一个版本，过结构门、交独立评审。

冻结之后才拆 `prompts/sceneNN.md` 与节点资源：拆分只做继承与适配，不改剧情、动机和分支走向；评审提出需要改故事的意见，则回到联合修订、版本号加一。

### 0A. 前置视觉资产准备（强制硬流程，2026-12-03 用户定案）

**不是文字锚点复用，是图片锚定**——与短剧模式的角色/场景资产预制同构，只是消费端换成 Galgame。
Launcher 只消费已确认资产，**不在游戏运行时重新设计人物/场景**。生产由独立脚本
`galgame_assets.py` 完成（零第三方依赖）：

> **与通用补图流的关系（2026-12-05）**：互动小说**优先用下面这套自有锚点流程**（`galgame_assets.py` 的母版→确认→以图生图变体，带 `refs`/`state_key` 结构化引用链）。**生图工作流现在随包自带**（Qwen2.1，见 `GALGAME_MODE.md` §5 与 `IMAGE_GEN.md`）：`templates/qwen21-image/` 提供底料 + 已验证映射 `galgame-image-map.json`；锚点图用 `gen_image.py --export-txt2img` 派生文生图 API 到任务目录，剧情图用图生图底料注入母版图。**不再要求用户自己导出 API 工作流**——除非用户自带的生图工作流效果更好，那时按 §5 重新分析映射，示例/随包节点 ID 不可复用。先问用户同意才生成。

```
01 原著分析（角色/场景/路线/画风清单）
02A 角色锚点图：每个角色一张视觉母版（脸/发型/服装/体型/画风）
02B 场景锚点图：每个场景一张背景母版（空间/家具/门窗/材质/光源）
03 锚点审核定稿：用户确认后 --confirm，状态写 .galgame_assets_state.json
04 剧情图以图生图：变体引用锚点；CG 引用角色+场景锚点
05 资产绑定剧情节点（节点只引用 asset id）
```

**资产引用链（结构化，非文字描述）**：每个资产声明 `owner_id` / `is_canonical` /
`canonical_asset_id` / `variant_of` / `state_key` / `refs`。变体的 `refs[0]` 必须是母版图，
`make_workflow()` 会自动把母版图注入 `workflow_map.image_input`（以图生图）。
参考组合矩阵（`galgame_assets.py` 的 `REF_RULES`）：

| 目标图 | 必须引用 |
|---|---|
| 角色表情/姿势立绘 | 角色锚点 |
| 同场景昼夜/天气变化 | 场景锚点 |
| 双人剧情 CG | 两个角色锚点 + 场景锚点 |
| 新场景 CG | 角色锚点 + 新场景锚点 |

**生成模式**（`galgame_assets.py --phase story --scope`）：`all` 全量 / `count --n N` 指定数量 /
`chapter --chapter X` 指定章节 / `route --route R` 指定路线 / `ondemand` 边玩边生成（launcher 滚动队列）。
数量按**去重后的资产数量**算，不是剧情节点数；先盘点（`--plan`）显示分类数量（角色锚点/场景锚点/表情立绘/场景变体/CG）再生成。

**硬门**：① 阶段2 在锚点未 `--confirm` 时阻断；② 变体母版图未落盘时跳过等待；③ `workflow_map`
无 `image_input` 但存在变体时报错；④ `--check` / `--check-filled` 校验背景只引背景、立绘只引角色、
同角色同 owner_id、变体有母版引用；⑤ 锚点审核需人工确认，禁止只凭文件存在就定稿。

### 0B. 已有 Ren'Py 项目：先导入再补设计（标准格式入口）

Ren'Py 是开源视觉小说的通用格式。已有现成项目（`game/script.rpy`）时，不要手工抄剧情，先导入成设计合同：

```bash
python tools/import_renpy_story.py <项目目录或 script.rpy> --out task/galgame/story-master.json --title "<作品名>"
python scripts/h3av.py check --project . --stage design   # 母版结构门等全部校验，一次报全
```

导入只搬结构：`define … Character` → 人物，`scene` 标签 → 地点，label → 场景与节点，menu + jump → 选择与路线，`return` → 结局，`default` → flag；**不导入**身份锚点、场景锚点、画风、资产 prompt、canon ledger（输出里 `import_notes` 如实声明）。导入后必须补齐这些设计字段再过 G11；导入通过只证明结构可映射，不证明故事成立。导入器不解析 `image` 定义与 screens 文本，遇到 `<speaker> "…"` 之外的写法按缺口记录。

### 0. 模板起步（强制，2026-12-03 用户定案）

`examples/galgame/galgame.json` 是**唯一的模板项目**——所有文本值都是 `【模板占位：…】`，
已通过 `--check` 全部结构校验。AI 生成 galgame.json 时：

- **从模板结构出发**：project / settings / image_generation / assets / nodes 五段齐全，
  字段名与嵌套关系与模板一致，禁止另造格式或增删顶层段；
- **占位即待填**：每个 `【模板占位：…】` 替换为按上述流水线推导的真实内容；
  没有对应原文依据的占位不许瞎编，如实标缺口；
- **演示剧情不是知识来源**：任何旧示例里的具体剧情（人名/台词/路线）都不是模板内容，
  禁止把演示残留复制进新项目；
- **交付门（两道，2026-12-03 定案）**：`--check`（结构门：孤儿节点/悬空分支/缺失资产 = 退回重填）+ `--check --check-filled`（**生成门**：占位残留/缺 speaker/缺 text/label/资产缺 prompt/未改 id 标题一律拦截并退出码 1）；两道全过 + 实际启动过一次，才可声称可玩。

### 1. Source Canon

把内容区分为：
- `source_fact`：原文明确事实，附章节/段落/原句锚点；
- `safe_inference`：理解事件因果必需且不与原文冲突的推断；
- `adaptation_proposal`：为了交互性、节奏、人物弧线或视觉表现提出的改编。

**原著知识层是帮助 AI 理解和创作的材料，不是创作权限的上限。** 唯一不可协商的是诚实：不得把推断或提案写成原文事实。人物关系、动机、关键事件结果、对白含义、结局**能不能改**，由下面 §2 的改编授权决定，默认不改，用户逐项打开。

### 2. 改编授权

改编尺度由用户选择；用户没说时默认「轻度视觉小说化」，并在开工前告诉用户。

**改编策略（`source.adaptation_policy`，决定作品形态）**：
- `strict`: 严格原文，只做交互化排版，不增加剧情分支；
- `light_vn`（默认）: 轻度视觉小说化，保留主线因果，可增加不改变主线的选择；
- `branching_routes`: 多路线叙事。不只是"多加几个分支"——每条路线有自己的因果链、人物发展方向和结局；其中改动原著的关系、动机、关键事件、结局与人物命运，需要用户在 `adaptation_rights` 里逐项打开；
- `demo_slice`: 只做一个可玩的短章节/试片。

**改编权限（`source.adaptation_rights`，可选，逐项写明哪些能改）**。原则是**默认保守、逐项打开**：下表之外的项目一律不改，用户同意哪项就在 `adaptation_rights` 里把哪项写成 `true`。

| 权限 | strict | light_vn | branching_routes |
|---|---|---|---|
| 增加不改变主线因果的选择 | 否 | 是 | 是 |
| 设计原著没有的分支路线 | 否 | 否 | 是 |
| 改变人物关系 | 否 | 否 | 需用户打开 |
| 改写人物动机 | 否 | 否 | 需用户打开 |
| 改变关键事件结果 | 否 | 否 | 需用户打开 |
| 设计原著没有的结局 | 否 | 否 | 需用户打开 |
| 改写人物命运 | 否 | 否 | 需用户打开 |
| 新增核心事件 | 否 | 否 | 需用户打开 |
| 保留人物内核、重构故事 | 否 | 否 | 需用户打开 |
| 改写对白 | 仅排版 | 轻微口语化 | 轻微口语化；重写需用户打开 |

没写进 `adaptation_rights` 的项，在任何策略下都按"不改"处理。一个边界说明：新路线走到自己的结局，属于"设计新分支路线"的一部分；而改掉或替换原著主线的结局、关键事件，属于"设计原著没有的结局 / 改变关键事件结果"，要用户打开。创作中觉得某个改动会让作品更好，而它超出当前授权，**先把设想作为提案告诉用户，用户同意后写进 `adaptation_rights` 再改**，不要自己默默改，也不要因为授权没写就放弃好想法。`strict` 下用户也可以单独打开某一项，同样以用户明确同意为准。

所有原创分支、新增结局、改动过的关系都标为 `adaptation_proposal` 并写明与原文主线的关系，不假装来自原著。

### 3. 路线图与节点设计

每个节点必须有稳定唯一 ID。节点类型只用：
- `dialogue`: 角色对白；
- `narration`: 旁白/叙述；
- `choice`: 玩家选择；
- `end`: 结局。

最小节点字段：`id`, `type`, `text`, `next` 或 `choices`。角色发言使用 `speaker`。分支使用 `choices[]`，每项包含 `id`, `label`, `target`，可选 `set_flags` 与 `requires`。

分支原则：
- 选择必须表达玩家能理解的意图，不用「选 A / 选 B」等技术占位；
- 每个 choice 的目标节点必须存在；
- 影响后续内容的选择写入 `set_flags`；
- 条件分支用简单 flag 等值判断，不设计脚本表达式或任意代码；
- 每条路线必须可达，并最终能到达 `end`；
- 可汇合的路线应显式汇合，不复制整份公共剧情；
- 未经用户要求，不要为了“有分支”而制造虚假选择。

### 4. Galgame 节奏

默认单屏文字量以易读为准：一个节点承载一个说话动作、一个叙述意图或一个清楚的情绪/信息单元。长段落拆成多个可点击节点，但不能机械地一句一节点导致碎片化。

对话应有说话人；旁白 speaker 可用空字符串或「旁白」。保留原文中有辨识度的表达。不要擅自把小说改成舞台剧式旁白，也不要把所有动作都转成台词。

### 5. 视觉资产计划

每个节点只引用资产 ID，不把绝对路径或 ComfyUI 节点 ID写进剧情。资产类别建议：
- `background`: 场景背景；
- `character`: 角色立绘/表情姿态；
- `cg`: 关键剧情插图。

优先复用同一场景背景和角色基础立绘，避免每个对话节点都生成一张新图。只有情绪、姿势、服装或剧情状态发生明显变化时，才新增角色立绘变体。CG 只分配给重要剧情节点。

资产 prompt 必须包含可执行的构图、角色外观、场景、画风、画幅建议；同一角色的外观设定应引用 `story-master.json` 里同一个 `characters[].id` 的锚点。原著或用户授权之外的人物、服装、道具、场景事实不凭空出现；授权范围内的原创内容标为 `adaptation_proposal` 并在 bible 里登记后再出图。

**图片一致性约束（生成图片时必须逐条满足）**——要分清三层：**身份**与**空间**保持锚定；**镜头的艺术表达**（光线、色调、构图、画风变体）由导演按剧情设计。

1. **单一事实源**：`story-master.json` 的 `characters[].identity_anchor` 与 `locations[].scene_anchor` 是角色与场景的唯一权威；
   每个资产 prompt 都必须能追溯到这两处条目，禁止凭印象另写外貌/空间描述。
2. **角色锚点链**：同一角色的所有立绘/CG 共享固定锚点（脸型、发色瞳色、体型、标志性特征），
   逐字复用 `identity_anchor` 里的身份部分，保证是同一个人。**服装、发型、妆造可以随剧情变化**——换装、受伤、成长后的形象作为已登记的变体（`costume_variants` 或资产 `variant_of`）引用同一个身份锚点出图，不是身份漂移。
   有参考图时把该图作为该角色的 `refs[0]`（身份锚点图），全流程一致。
3. **场景锚点链**：同一场景的所有背景复用同一 `scene_anchor` 的**空间结构、陈设位置与材质**，保证是同一个地方。**时间、天气、光线方向与色温可以按剧情变化**：昼夜、雨天、停电、黄昏都作为场景变体（`time_variants`）引用锚点出图；有戏剧目的的光线变化（一线光、烛光、霓虹）由导演设计并写在该场景的 `lighting` 里，不需要 Canon 账本记载。
4. **画风**：`constraints.visual_style` 是全项目的默认画风，常规资产沿用同一句画风声明。梦境、回忆、主观意识、插图式 CG 等可以用不同的画风表现，前提是在 `constraints.style_variants` 里登记（用途与画风），并在对应场景的 `style_variant` 引用；这是有意的导演设计，不是画风漂移。
5. **配色**：常规资产的主色关系服从 bible 记录；有参考图时默认沿用参考图色系。导演为了剧情需要（梦、幻觉、情绪转折）可以使用参考图之外的光影与色彩，写进场景 `lighting` 或 `style_variants`。
6. **生成后核对**：每张图完成后按锚点做人工或 AI 复核（角色是否还是同一个人、场景是否还是同一个地方、画风是否符合该资产的声明——默认画风或登记过的变体）；身份或空间漂移的图重生成，不直接交付。

#### 5.1 场景背景 prompt 写法（复用优先，区别于单张成图）

背景图不是独立海报或剧照：同一地点要被多个对话节点复用，并在前方叠加角色立绘。写法与"单张电影场景图"有四点不同：

- **给立绘留站位区**：画面下方约 1/4–1/3 与左右两侧预留干净站位空间，背景主体、家具、关键陈设不压在人物会站的位置；提示词写明底部前景留空、供角色立绘叠加。
- **锚点中立可复用**：场景锚点母版写稳定的空间布局、家具陈设、材质、主光源方向与色温；不把母版锁死在单一戏剧性天气、黄昏或雨夜等临时状态，临时状态交给变体节点。
- **机位平稳、环境展示为主**：用平视或轻微俯仰的稳定机位交代空间关系；弱化强前景遮挡、歪斜手持感和把主体怼到镜头前的戏剧化构图。
- **画幅适配 galgame**：背景默认 16:9 横版（4:3 仅在明确要求时用），不用 21:9 电影宽幕；角色立绘单独出透明底，不画进背景。

下面六个维度是写背景提示词时的**检查清单**，不是每张图都要填的固定模板。按画面目的决定怎么组织：空教室可以只写空间、光线和安静；宫殿可以从轴线与纵深写起；梦境森林可以以光线和雾为主导，不写家具与站位。该写的维度写清，不适用的不写。

1. **总述与机位**：地点、空间用途、机位高度与角度、场景主体在画面的位置、视线如何落到主体上。
2. **远景与环境**：墙体/门窗/地形/天空，背景在空气透视中如何逐层变淡。
3. **主体空间**：核心家具/建筑结构/陈设的位置、体量、材质与表面细节。
4. **中景路径与道具**：地面、通道、散落物件及其做旧状态。
5. **站位区**：需要叠加立绘的背景，左右/中部可站位区域的地面与背景状况；背景本身不画固定人物（无人时写"场景内空无一人"）。
6. **光线与色彩**：主光源方向与软硬、前中远景明度层次、主色调与点缀色、整体氛围——这一段是导演按剧情设计的部分。

**锚点与变体分工**：
- 场景锚点（`scene_anchor`）：空间布局、结构、材质、陈设位置；用中性常规光线出母版。
- 场景变体（`background`，昼夜/天气/剧情光线）：引用锚点，保留空间结构与陈设位置，按剧情改写光线、天气、色调与必要的状态细节（雨、烛光、停电、夕阳）。

写法纪律：只写看得见的东西；方位写明确（左/右/中景/背景中）；指代前后一致；不写空泛质量词（8K、极致细节）；bible 未记载的人物、道具、陈设不混进背景。

**通道边界**：纯文生图通道（无参考图输入）只适合出场景锚点母版候选；场景变体、角色立绘、双人/单人 CG 必须走带参考图的图生图链路，以对应锚点为 `refs[0]`，不能用纯文生图替代一致性生产。

### 6. 预生成策略

每个剧情节点通过 `background`、`cg`、`characters[].sprite` 引用图片资产。启动器按当前节点的可达路径收集未来图片：
- 开局先预生成第一批；
- 普通 next 后重新计算后续可达节点；
- 进入 choice 前可预生成各个分支的近期首批；
- 玩家作出选择后，优先补选中路线的后续资产；
- 只在后台排队，不阻塞下一步/选择；
- 对相同资产 ID 去重；已生成且指纹未变化的文件跳过；
- 不可达的远期分支不提前无限生成；
- 图片尚未完成时允许先阅读，显示占位画面，生成完成后自动出现。

### 7. 最终交付

你写的只有这些：
- `task/galgame/story-master.json`（galgame-story-master/v1；这是唯一设计源——角色 `identity_anchor`、场景 `scene_anchor`、分支图 `route_graph`、资产计划 `asset_plan` 全在这一份）
- `task/story-master.md`（上面 JSON 的直译母稿，只写场景顺序与分支，不新增设定；两者不是同一份东西）
- 原文事实账本一份（`canon/v1`，`entries` 不得为空——空账本合规但什么都没证明。用共享 Core 的项目放 `task/common/canon.json`，也可以放项目内其他路径，由 `story-master.json` 的 `source.canon_ledger` 指向。路径必须相对项目根，不许绝对路径、不许 `..` 越界；结构校验器与评审投喂包都只按这个引用定位，指向的文件不存在就报错，不回退默认位置。若 `task/creative_project.json` 也登记了 `authorities.canon`，两处必须指同一份文件。**Ren'Py 导入只搬结构、不代写账本：导入后建议把真实原文事实写进账本，报告才不会提醒**）
- `galgame.json`
- `prompts/sceneNN.md`
- 评审会话写 `task/art-review.md`
- 若启用 CF：`workflows/image.api.json`、`workflows/image_map.json`
- `assets/` 目标目录（未生成的图片如实标记 pending）

**不再另写**：`character_bible.md`、`world_scene_bible.md`、`route_graph.md` / `route_graph.json`、`visual_asset_plan.md`、`task/knowledge_trace.json`（galgame 的知识证据就是 `story-master.json`）。这些内容各有唯一的家，复制一份只会让两份打架。
- 根目录 `galgame_launcher.py`

必须先验证 JSON 和所有节点/分支/资产引用，再交付。未经实际启动测试，不要声称 UI 已在用户电脑运行。

## 质量门

- G0 原文事实账本可追溯；
- G1 改编策略与改编权限明确（用户选定或已告知默认值；超授权的改动已征得同意）；
- G2 角色与场景连续性定义完成；
- G3 路线图无悬空目标、无不可达节点；
- G4 选择语义清楚且对后续有合理影响；
- G5 节点文字可读、不碎片化；
- G6 资产复用合理、每个 ID 都有定义；
- G7 / G11 格式检查：Galgame JSON 结构、launcher `--check` 的路径与引用、故事母版 `story-master.json` 的 schema、ID 命名唯一性、引用字段、路线图结构、场景资产字段、flag 字段。**不逐个调用脚本**：故事母版与 `prompts/sceneNN.md` 写完后跑 `python scripts/h3av.py check --project . --stage prompts`，按每条 ERROR 的 Path/Reason/Action 修正；**格式 PASS 不等于阶段 PASS，PASS 才算阶段完成**。生成前另跑 launcher `--check --check-filled`，报告占位残留/缺 speaker/缺 prompt，按位置修。
- G8 CF 图片工作流（如启用）映射真实且输出为图片节点；
- G9 导出质量门（2026-12-03）：导出 Ren'Py `script.rpy`（UI「导出 .rpy」按钮 / `GET /api/export`）必须通过 `renpy_export_selfcheck()`——label start 唯一、jump 无悬空、image 全部有 define、menu/return 数量与节点结构一致、无孤立 label；不通过返回 422 并列明问题，绝不交付半残脚本。
- G10 艺术自检（提示词成稿之后、提交之前）：投喂只有两样——`core/quality/director-stand.md` 的 `## 视觉小说导演台` + `prompts/sceneNN.md` 全部提示词，由 `python -I -X utf8 -B dance-quality-system\build_review_request.py --route galgame --project <项目目录> --write` 落成 `task/review-request.md`（单份自足、全文内嵌，不带 JSON、背景设定、资产清单）。交另一个 AI 会话一次读完、一次列全，回执固定 `task/art-review.md`，首行第几轮：只做艺术判断，不评分不编号不建字段；一行一条「哪个场景／原句／哪里不对／改成什么方向」；末句写能不能往下走。结构格式（G7/G11）无错不等于艺术通过。

## 能力交接（DICI）

Galgame 的路线节点、分支与演出计划仍由本 Skill 负责；需要背景图、角色立绘、场景变体或配音等能力时，写 `task/capability-requests.json` 并走 `python scripts/h3av.py capability resolve`。视觉小说不因调用 DICI 就强制进入 H3 视频工程，也不把 `project.json`、Tela/CF 节点或模型路线写进 `galgame.json`。

