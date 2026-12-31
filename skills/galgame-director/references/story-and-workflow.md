# 视觉小说导演 — story-and-workflow

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。



> **阶段推进（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 日常用 `python scripts/h3av.py task advance <项目根> --json`：自动检查 story-master、task/galgame/assets.json、game/*.rpy 与 prompts 合同并返回 `stop_reason` 与 `task`；只有诊断或补读时才直接 `check --project <项目根> --stage <阶段>`。galgame 不使用 build/run（运行与构建走 `h3av galgame lint/run/build`）。
> 检查含合同层（产物存在/schema/引用/禁用文件）与格式层（JSON/Ren'Py 静态读取/资产台账引用链）。BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，`NOT_RUN` 是依赖缺失；PASS 才能宣布阶段完成，格式层单独 PASS 不算。
# Galgame Director｜小说/剧本 → 可游玩的 Ren'Py 视觉小说

## 阶段执行卡

先读「故事先行」「必须先读」与「转换流程」。从完整故事确定分支、角色和资产，先核对故事主稿，再写 `task/galgame/assets.json` 与 Ren'Py 原生 `game/*.rpy`。按交付门检查结构与内容，实际 `h3av galgame lint` 通过并 `h3av galgame run` 启动验证后才能声称可玩。沿用 Galgame runtime（Ren'Py SDK）。


> **上游边界**：本 Skill 接收已成立的小说/剧本/互动故事方案。用户只有一句话、人物或世界观时，先走 `skills/story-developer/SKILL.md`；故事层只设计玩家决定权、选择后果、路线弧与节点文本，`story-master.json` 与 `route_graph` 仍由本 Skill 写，不建第二份路线权威。

> **工程形态（2026-12-31 用户定案）**：**Ren'Py 是 Galgame 的默认原生工程格式、运行引擎与最终交付标准**。交付物是 `game/*.rpy` 原生脚本 + `game/images/` 等资产 + `task/galgame/assets.json` 资产台账 + `prompts/sceneNN.md`；不再交付自研 launcher（`galgame_launcher.py`）、本地 Python HTTP 服务、单文件 HTML 播放器或 HTML 模板。运行/存档/UI/发行包/Web 构建由 Ren'Py SDK 完成（`h3av galgame lint/run/build/web-build`）。UI 自定义直接改工程里的 `game/screens.rpy`/`game/gui.rpy`（脚手架来自 Ren'Py 官方默认 GUI 模板）。

> 三条边界：创作阶段只读知识、自由改编，脚本不参与创意与艺术判断；设计/提示词阶段交付边界由 `task advance` 自动检查，格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成（galgame 不使用 build/run）。独立评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

## 故事先行（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`；产出后由 `task advance` 自动检查合同与格式，不把脚本检查当创作门槛。

创作单位是**完整剧情单元（章/弧）**，不是单个场景或单张 CG。开工前可直接写 `task/creative_context.json`（`route: galgame`、`unit: chapter NN`）作为上下文记录，不跑准入校验。一次性注入：导演/叙事/人物/美术/连续性各 Skill 原文、小说或剧本全文、全部角色与场景资产、分支设计意图、用户的改编授权、引擎能力；然后按下面「转换流程」做整体构思与联合修订，形成 `task/galgame/story-master.json`（galgame-story-master/v1：人物、地点、场景与节拍、路线图与分支/结局、资产计划；分支图内嵌在 `route_graph`，不另写第二份）。母版写齐即可继续拆 `prompts/sceneNN.md`、`task/galgame/assets.json` 与 `game/*.rpy`，结构问题按格式报告修正。

## 评审分工（先读 `reviews/README.md`）

脚本 `tools/final_format.py` 只查格式：节点 ID 命名、引用字段、分支图结构、变量字段、结局字段、文件命名。故事是否成立、选择是否有意义、人物与台词是否一致、CG 与场景是否统一，归独立评审，维度见 `reviews/`（`narrative` / `branching` / `character` / `visual-consistency`）。评审只给建议，不打 80 分交付线；分支可达 ≠ 选择有意义，这一条尤其不能交给脚本。

节点文本、选项、对白与内心从初稿起按[去 AI 味写作规范](../../../references/writing-anti-ai-slop.md) §2 生成写法落笔：先定玩家此刻看到什么、能判断什么，再写对白与选项；不用旁白替玩家做价值判断，不写假金句选项、空泛抒情与总结式反馈；玩家决定权与分支因果不动。

## 目标边界

本模式交付的是**轻量 Galgame / Visual Novel（Ren'Py 工程）**，不是完整商业游戏引擎。默认只实现：
- 显示背景图与角色立绘（可选 CG）；
- 显示说话人和文本；
- 点击/空格/回车推进；
- 选择分支并记录 route flags；
- 三个手动存档槽 + 自动存档（Ren'Py 引擎自带，并带回滚与历史）；
- 可选 `voice` 语音、`play music/sound` 音乐音效；
- 离线两阶段图片资产生产（`galgame_assets.py`）。

不默认实现战斗、背包、数值养成、角色好感 UI、复杂动画、图鉴、章节地图、在线账号或联网服务。用户明确要求后才扩展。

分支有配音时，从每个结局反查汇合前最后一句及汇合后第一句。story-master 决定谁在什么条件下说话，Ren’Py 的实际台词与紧邻的 voice 绑定决定配音输入。同一汇合节点可被多条路径到达，核对角色、听者知情范围与台词是否仍成立。删改台词时同步核对脚本与配音分配，单独的试音文稿不能证明已入戏。按需读 L2.performance_sound，沿用 audio galgame-voice。

## 必须先读

1. 根目录 `SKILL.md`（`AGENT_START_HERE.md` 仅作兼容跳转）。
2. `references/agent-knowledge-use-protocol.md` 与 `core/quality/README.md`（质量权限边界与九态协议）。
3. 本 Skill。
4. 若来源是小说或剧本，同时参考 `skills/novel-to-assets/SKILL.md`，复用其 Canon Ledger、角色/场景/道具事实账本，不要另造互相矛盾的原文事实。
5. 若需要 CF 生图，读取 `skills/cf-workflow-analyzer/SKILL.md` 及其输入/输出/参数映射参考。
6. `skills/galgame-runtime/SKILL.md` 和 `schemas/galgame-assets.schema.json`、`schemas/galgame-story-master-v1.schema.json`。

## 转换流程（禁止跳步直接写游戏脚本）

先说清楚：下面这串名字是 `story-master.json` 最终**必须包含的内容**，不是"写完一步就锁死一步"的流水线。

`source_canon → adaptation_policy → character_bible → world_scene_bible → route_graph → node_script → visual_asset_plan → image_prompts`
→ **前置视觉资产准备（锚点图 → 用户确认 → 剧情图）** → `task/galgame/assets.json` 资产台账 → `game/*.rpy` 原生脚本（scene/show/menu/jump/voice）→ `prompts/sceneNN.md`

**创作方式：整体构思、反复推演、联合修订，最后才冻结版本。** 人物、故事、路线、场景和视觉设计互相影响。写某条分支时发现"让一向冷静的角色第一次失控"是极好的爆发点，就可以回头改人物弧线、补前置伏笔、调整路线与结局——前面的 Bible 写过不等于不能改。做法：

1. **整体构思**：先把原著读完、建立 Canon 账本与改编授权，然后对整部作品形成一份完整构想（人物弧线、主线与分支因果、结局、情绪节奏、视觉基调）。
2. **反复推演**：从每个关键选择往后推——玩家这样选会走到哪、人物此时会怎么反应、伏笔是否已埋；推不通就改设定或改路线，不硬凑。
3. **联合修订**：任何一处改动，同步检查它影响到的其他部分（人物设定、前置场景、路线图、结局、资产计划、Ren'Py 脚本与资产台账），一次改齐。
4. **冻结版本**：构想自洽后冻结为 `story-master.json` 的一个版本，过结构门、交独立评审。

冻结之后才拆 `prompts/sceneNN.md`、`task/galgame/assets.json` 与 `game/*.rpy`：拆分只做继承与适配，不改剧情、动机和分支走向；评审提出需要改故事的意见，则回到联合修订、版本号加一。
