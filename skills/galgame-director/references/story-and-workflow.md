# 视觉小说导演 — story-and-workflow

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。



> **阶段推进（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 日常用 `python scripts/h3av.py task advance <项目根> --json`：自动检查 story-master、galgame.json 与 prompts 合同并返回 `stop_reason` 与 `task`；只有诊断或补读时才直接 `check --project <项目根> --stage <阶段>`。galgame 不使用 build/run。
> 检查含合同层（产物存在/schema/引用/禁用文件）与格式层（JSON/节点 ID/分支图/字段）。BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，`NOT_RUN` 是依赖缺失；PASS 才能宣布阶段完成，格式层单独 PASS 不算。
# Galgame Director｜小说/剧本 → 可游玩的视觉小说

## 阶段执行卡

先读「故事先行」「必须先读」与「转换流程」。从完整故事确定分支、角色和资产，先核对故事主稿，再写 galgame.json。按交付门检查结构与内容，实际启动验证后才能声称可玩。沿用 Galgame runtime。


> **上游边界**：本 Skill 接收已成立的小说/剧本/互动故事方案。用户只有一句话、人物或世界观时，先走 `skills/story-developer/SKILL.md`；故事层只设计玩家决定权、选择后果、路线弧与节点文本，`story-master.json` 与 `route_graph` 仍由本 Skill 写，不建第二份路线权威。

> **UI 边界（2026-12-12 定案）**：`0.21.0` 移除的是 **H3 桌面工程台 / 启动器控制台**，不是 Galgame 成品。Galgame runtime 的本地 Python 标准库服务 + 浏览器原生 HTML/CSS/JS 仍是本路线唯一允许的交付形态；它不是通用控制台，只服务 `galgame.json` 的游玩、存档与图片生成。不得把这个例外扩展成新的桌面 UI 层。

> 三条边界：创作阶段只读知识、自由改编，脚本不参与创意与艺术判断；设计/提示词阶段交付边界由 `task advance` 自动检查，格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成（galgame 不使用 build/run）。独立评审只跑一轮建议，不阻断（见仓库根 `REVIEW_POLICY.md`）。

## 故事先行（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`；产出后由 `task advance` 自动检查合同与格式，不把脚本检查当创作门槛。

创作单位是**完整剧情单元（章/弧）**，不是单个场景或单张 CG。开工前可直接写 `task/creative_context.json`（`route: galgame`、`unit: chapter NN`）作为上下文记录，不跑准入校验。一次性注入：导演/叙事/人物/美术/连续性各 Skill 原文、小说或剧本全文、全部角色与场景资产、分支设计意图、用户的改编授权、引擎能力；然后按下面「转换流程」做整体构思与联合修订，形成 `task/galgame/story-master.json`（galgame-story-master/v1：人物、地点、场景与节拍、路线图与分支/结局、资产计划；分支图内嵌在 `route_graph`，不另写第二份）。母版写齐即可继续拆 `prompts/sceneNN.md` 与节点资源，**不需要 CONTRACT_PASS，也不需要评审通过**；结构问题按格式报告修正。

## 评审分工（先读 `reviews/README.md`）

脚本 `tools/final_format.py` 只查格式：节点 ID 命名、引用字段、分支图结构、变量字段、结局字段、文件命名。故事是否成立、选择是否有意义、人物与台词是否一致、CG 与场景是否统一，归独立评审，维度见 `reviews/`（`narrative` / `branching` / `character` / `visual-consistency`）。评审只给建议，不打 80 分交付线；分支可达 ≠ 选择有意义，这一条尤其不能交给脚本。

节点文本、选项、对白与内心从初稿起按[去 AI 味写作规范](../../../references/writing-anti-ai-slop.md) §2 生成写法落笔：先定玩家此刻看到什么、能判断什么，再写对白与选项；不用旁白替玩家做价值判断，不写假金句选项、空泛抒情与总结式反馈；玩家决定权与分支因果不动。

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

1. 根目录 `SKILL.md`（`AGENT_START_HERE.md` 仅作兼容跳转）。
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

