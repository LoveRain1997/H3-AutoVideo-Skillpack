---
name: galgame-director
description: Convert a user-provided novel, screenplay, or story into a compact visual-novel script with readable scenes, choices, route flags, continuity-safe image assets, and a runnable Galgame project.
---

# Galgame Director｜小说/剧本 → 可游玩的视觉小说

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
2. `references/agent-knowledge-use-protocol.md` 与 `references/quality-gates.md`。
3. 本 Skill。
4. 若来源是小说或剧本，同时参考 `skills/novel-to-assets/SKILL.md`，复用其 Canon Ledger、角色/场景/道具事实账本，不要另造互相矛盾的原文事实。
5. 若需要 CF 生图，读取 `skills/cf-workflow-analyzer/SKILL.md` 及其输入/输出/参数映射参考。
6. `skills/galgame-runtime/SKILL.md` 和 `schemas/galgame-project.schema.json`。

## 转换流程（禁止跳步直接写游戏 JSON）

`source_canon → adaptation_policy → character_bible → world_scene_bible → route_graph → node_script → visual_asset_plan → image_prompts → galgame.json`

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
- `adaptation_proposal`：为了交互性、节奏或视觉表现提出的改编。

不得把推断写成原文事实，不得擅自修改人物关系、动机、关键事件结果和对白含义。

### 2. 改编尺度

用户未指定时默认「轻度视觉小说化」：保留主要事件、人物关系和关键对白，压缩重复叙述，将叙述转成可读场景与角色对白；只在有真实决策意义的位置添加分支。

可选策略：
- `strict`: 严格原文，只做交互化排版，不增加剧情分支；
- `light_vn`（默认）: 轻度视觉小说化，可增加不改变主线因果的选择；
- `branching_routes`: 明确设计多路线，必须给每条路线建立完整因果与结局；
- `demo_slice`: 只做一个可玩的短章节/试片。

如果加入原创分支，必须标为 `adaptation_proposal`，列出与原文主线的关系，不要假装它来自原著。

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

资产 prompt 必须包含可执行的构图、角色外观、场景、画风、画幅建议；同一角色的外观设定应引用同一份 character bible。不能凭空添加人物、服装、道具或场景事实。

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

输出：
- `canon_ledger.md`
- `character_bible.md`
- `route_graph.md` 或 `route_graph.json`
- `visual_asset_plan.md`
- `galgame.json`
- `task/knowledge_trace.json`（可参考 `templates/galgame-knowledge-trace.template.json`）
- 若启用 CF：`workflows/image.api.json`、`workflows/image_map.json`
- `assets/` 目标目录（未生成的图片如实标记 pending）
- 根目录 `galgame_launcher.py`

必须先验证 JSON 和所有节点/分支/资产引用，再交付。未经实际启动测试，不要声称 UI 已在用户电脑运行。

## 质量门

- G0 原文事实账本可追溯；
- G1 改编尺度明确；
- G2 角色与场景连续性定义完成；
- G3 路线图无悬空目标、无不可达节点；
- G4 选择语义清楚且对后续有合理影响；
- G5 节点文字可读、不碎片化；
- G6 资产复用合理、每个 ID 都有定义；
- G7 Galgame JSON 通过 schema 和 launcher `--check`（结构门）+ `--check --check-filled`（生成门：占位残留/缺 speaker/缺 prompt 拦截）；
- G8 CF 图片工作流（如启用）映射真实且输出为图片节点；
- G9 导出质量门（2026-12-03）：导出 Ren'Py `script.rpy`（UI「导出 .rpy」按钮 / `GET /api/export`）必须通过 `renpy_export_selfcheck()`——label start 唯一、jump 无悬空、image 全部有 define、menu/return 数量与节点结构一致、无孤立 label；不通过返回 422 并列明问题，绝不交付半残脚本。
