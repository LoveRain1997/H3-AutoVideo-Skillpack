# 视觉小说导演 — asset-preparation

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。

### 0A. 前置视觉资产准备（强制硬流程，2026-12-03 用户定案）

**不是文字锚点复用，是图片锚定**——与短剧模式的角色/场景资产预制同构，只是消费端换成 Galgame（Ren'Py）。
Ren'Py 只消费已登记资产，**不在游戏运行时重新设计人物/场景**。生产由独立脚本
`galgame_assets.py` 完成（零第三方依赖，读 `task/galgame/assets.json`）：

> **与通用补图流的关系（2026-12-05）**：互动小说**优先用下面这套自有锚点流程**（`galgame_assets.py` 的母版→确认→以图生图变体，带 `refs`/`state_key` 结构化引用链）。**生图工作流现在随包自带**（Qwen2.1，见 `GALGAME_MODE.md` §6 与 `IMAGE_GEN.md`）：`templates/qwen21-image/` 提供底料 + 已验证映射 `galgame-image-map.json`；锚点图用 `gen_image.py --export-txt2img` 派生文生图 API 到任务目录，剧情图用图生图底料注入母版图。用户自带的生图工作流效果更好时，可按 §5 重新分析映射，示例/随包节点 ID 不可复用。先问用户同意才生成。

```
01 原著分析（角色/场景/路线/画风清单）
02A 角色锚点图：有用户原图则直接登记母版，无图才生成（脸/发型/服装/体型/画风）
02B 场景锚点图：有原图直接登记，无图才生成背景母版（空间/家具/门窗/材质/光源）
03 锚点审核定稿：用户确认后 --confirm，状态写 task/galgame/.assets-state.json
04 剧情图以图生图：新状态先从母版派生；后续立绘/CG 继承有效状态，CG 引用角色+场景有效参考
05 资产写入 task/galgame/assets.json（file 默认 game/images/<文件名>.png，也是 Ren'Py 图像名来源），
   Ren'Py 脚本只引用图像名/scene/show（文件名下划线=空格）
```

**资产引用链（结构化，非文字描述）**：每个资产声明 `owner_id` / `is_canonical` /
`canonical_asset_id` / `variant_of` / `state_key` / `refs`。变体的 `refs[0]` 必须是母版图（或母版资产 ID），
`make_workflow()` 会自动把母版图注入 `workflow_map.image_input`（以图生图）。
参考组合矩阵（`galgame_assets.py` 的 `REF_RULES`）：

| 目标图 | 必须引用 |
|---|---|
| 角色表情/姿势立绘 | 角色锚点 |
| 同场景昼夜/天气变化 | 场景锚点 |
| 双人剧情 CG | 两个角色锚点 + 场景锚点 |
| 新场景 CG | 角色锚点 + 新场景锚点 |

**生成模式**（`galgame_assets.py --phase story --scope`）：`all` 全量 / `count --n N` 指定数量 /
`chapter --chapter X` 指定章节（story-master scenes[].id）/ `route --route R` 指定路线（scenes[].route）/ `ondemand` 不预生成。
数量按**去重后的资产数量**算，不是剧情节点数；先盘点（`--plan`）显示分类数量（角色锚点/场景锚点/表情立绘/场景变体/CG）再生成。

**硬门**：① 阶段2 在锚点未 `--confirm` 时阻断；② 变体母版图缺失或已变更时停止，按 [生图与复核](../../../GALGAME_MODE.md#指纹与状态) 处理；③ `workflow_map`
无 `image_input` 但存在变体时报错；④ `h3av galgame check` / `--filled` 校验场景只引 background/cg、立绘只引 character/character_anchor、
同角色同 owner_id、变体有母版引用；⑤ 锚点审核需人工确认，禁止只凭文件存在就定稿。

### 0B. 已有 Ren'Py 项目：先导入再补设计（标准格式入口）

Ren'Py 是开源视觉小说的通用格式（`.rpy` 脚本 + `game/` 目录）。已有现成项目（`game/script.rpy`）时，不要手工抄剧情，先导入成设计母稿：

```bash
python tools/import_renpy_story.py <项目目录或 script.rpy> --out task/galgame/story-master.json --title "<作品名>"
python scripts/h3av.py check --project . --stage design   # 母版结构门等全部校验，一次报全
```

导入只搬结构：`define … Character` → 人物，`scene` 标签 → 地点，label → 场景与节点，menu + jump → 选择与路线，`return` → 结局，`default` → flag；**不导入**身份锚点、场景锚点、画风、资产 prompt、canon ledger（输出里 `import_notes` 如实声明）。导入后必须补齐这些设计字段再过 G11；导入通过只证明结构可映射，不证明故事成立。导入器不解析 `image` 定义与 screens 文本，遇到 `<speaker> "…"` 之外的写法按缺口记录。

导入稿回到原生工程的路径：补 `task/galgame/assets.json` → `h3av galgame init --project <工程>`（复制 Ren'Py 默认 GUI 模板并按 story-master 生成 `characters.rpy` 与初始 `script.rpy`）→ 导演改写 `game/*.rpy` 演出与对白 → `h3av galgame check` → `h3av galgame lint` → `h3av galgame run`。完整示例流程见 `examples/galgame/renpy-import.md`。

### 0. 模板起步（强制，2026-12-03 用户定案）

`examples/galgame/` 是**唯一的模板项目**（`task/galgame/assets.json` + `game/script.rpy`，所有文本值都是 `【模板占位：…】`，已通过 `h3av galgame check` 结构校验）。AI 生成项目时：

- **从模板结构出发**：`task/galgame/story-master.json`（设计母稿，`galgame-story-master/v1`）、`task/galgame/assets.json`（资产台账，`galgame-assets/v1`：schema_version / project / image_generation / assets）与 `game/*.rpy`（Ren'Py 原生脚本，`label start` 入口、`menu`/`jump`、`scene`/`show`）三段齐全，字段名与嵌套关系与模板一致，禁止另造格式或增删顶层段；
- **占位即待填**：每个 `【模板占位：…】` 替换为按上述流水线推导的真实内容；
  没有对应原文依据的占位不许瞎编，如实标缺口；
- **演示剧情不是知识来源**：任何旧示例里的具体剧情（人名/台词/路线）都不是模板内容，
  禁止把演示残留复制进新项目；
- **交付门（两道，2026-12-03 定案）**：`h3av galgame check`（结构门：label start、悬空 jump/call、未登记图像、menu 选项、资产引用链 = 退回重填）+ `h3av galgame check --filled`（**生成门**：占位残留/缺 prompt/未改 project.id 与标题/图片未生成或无效一律拦截并退出码 1），并须 `h3av galgame lint` 退出码 0 + 实际 `h3av galgame run` 启动过一次，才可声称可玩。
