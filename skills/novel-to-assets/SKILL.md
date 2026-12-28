---
name: novel-to-assets
description: Extract characters, scenes and props from a novel into generation-ready assets plus drama segments (the dramatic content units that drama-director turns into shots). Use when the user supplies a novel/script for short-drama video generation. When the user supplies a character image library (e.g. character design sheets) and asks to index it and cast roles into the current novel, first build a reusable library index and cast map and extract selected characters into the project. Produces no image storyboards and no shot design - that is drama-director's job.
---

# 小说事实与资产提取

输入为成立的小说或剧本。记录原文事件、人物关系、对白、地点、道具、状态变化和来源位置。只提取事实及已确认的改编结果。只交改编剧本走 story-developer；视频改编由 drama-director 统一决定。已有剧本保留其角色、场次和台词。

- **P0 角色图库选角（可选）**：按用户给出的标签和已有索引选角，缺少视觉事实时请求用户补充，读图按根权限，再从与小说同题材/同时代的角色池中为小说角色选角，输出首选/备选、置信度、贴合点与缺口，并把候选图复制到当前工程。详细流程、字段、索引与命名规范见 [references/character-library-casting.md](references/character-library-casting.md)。图库卡（含标题、三视图分格、信息条、灰棚）就是标准 `character_sheet` 角色设定板：用户确认选角后可直接登记为身份参考（参考加载用），H3 提示词 Look Block 必须写清障句；需要单一干净视角时再由图生图改出干净单图。选角是初步映射，用户确认前不改 `task/reference-map.json` 或 `project.json`。

## 交接

按用户合同传递改编忠实度、节奏意图和素材锁定。原话与改编建议分列。节段保留 source_segment_refs 可回查的原文 ID，时间上限仅作容量提示。

1. **只产三类资产**：character（角色，含身份/服装/体貌）、scene（场景，含时间/光线/空间）、prop（道具，含材质/持物关系）。每项写一条完整、自包含、可直接送生图工作流的英文 prompt（身份/空间/光线/风格锁定，不写「同上」）。
2. **参考图职责**：角色图=身份与服装；场景图=世界与光线；道具图=可争夺证据。角色身份底图默认出 `character_sheet` 角色设定板（左大特写 + 正/侧/背全身三视图 + 可选底部信息条，中性灰棚，供参考加载）；需要单一干净视角时再出 `character` 干净单图：无文字、无排版条、无边框、无分镜格。场景图是空镜，不站人、不带字幕；道具图单件、纯背景。不要拿角色图当场景图；设定板的灰棚/分格/标签/信息条不得继承进成片（H3 Look Block 写清障句，写法见 `skills/asset-art-director/references/character-design-sheet.md`）。
3. **剧情节段**按原文事件和已有分集地图提取：每段记 `{id, 事件, 冲突, 各方目标, 情绪转折, 揭示的信息, 权力变化, 时长上限, ref_assets[]}`。一段对应一个完整的戏剧事件；「时长上限」只是容量提示，不是剪辑指标。节段**只定戏剧内容，不定镜头**——镜头数、景别、运镜、切点全部由 drama-director 按戏剧事件决定（一个节段可能拆成多个 Job，也可能并入同一场戏）。本 skill 的产物里不出现运镜、切镜或 `[Shot N]`。
4. **台词与原文**：可见文字/歌词一律逐字保留不编造；对白按用户选定的 `adaptation_fidelity` 执行——`strict` 逐字不改，`light` 仅轻微口语化，`fast` 可压缩，`free` 可重写；范围含 `visual_only` 时只诊断、不改台词。
5. **角色图库边界**：图库里的角色设定卡（含标题文字、三视图分格、边框、排版条或灰底）就是标准 `character_sheet` 角色设定板。建立初步标记与选角映射时不得修改原图库图片、不得先把候选图写入 `task/reference-map.json` / `project.json`；**用户确认选角后**，选定卡可直接登记为角色身份参考（`role: character_sheet`，权威只含身份、服装、体型比例与配色），但 H3 提示词 Look Block 必须写清障句（灰棚、分格、标签与信息条不继承，见 `skills/asset-art-director/references/character-design-sheet.md`）；只有消费端需要单一干净视角（Galgame 立绘、表情差分、派生首帧底稿）时，才以选定卡作参考图生图改出无文字、无排版条、无边框、无分镜格的干净单人角色图并验证身份与服装。选角只从同题材/同时代池筛选；没有合适候选时明确写「无」，不硬凑，置信度低的候选标注需改设项。

## 输出

按[写作指引](../../references/writing-anti-ai-slop.md) §1 区分原文摘录、概述与推测。摘录逐字保留，摘要不把人物自述升级为客观事实，不为增加画面感补造资产细节。

- 资产写进 `project.json` 的 `assets[]`（schema 见 `schemas/project.schema.json`）。`assets[]` 是资产清单，不是每次都要重生成的队列：已有图的资产写 `file` / `sha256`，并在 `reference-map.json` / `ref_files`（或段级 `ref_assets`）登记为执行输入；只有缺图且用户同意时才把该资产留给图片生成流。
- 角色图库选角产物落在当前工程 `charNN/`（`charNN` 为图库批次或目录代号）：`charNN-index.md` / `.csv` / `.json`（图库总索引，同时复制一份到图库根目录方便复用）、`charNN-cast-map.md` / `.json`（小说角色 → 候选映射）、`selected/`（候选图副本）。这些是初步选角材料，不是执行参考登记；具体字段、置信度与命名见 [references/character-library-casting.md](references/character-library-casting.md)。
- 剧情节段交给 `skills/drama-director/SKILL.md`：节段 id 记入 `task/drama/drama-plan.json` 各场的 `source_segment_refs`，戏剧内容展开为各场戏的 `beats`。
- `project.json.scenes[]`（段 id、`seconds`、`ref_assets`、`prompt`）在 drama-director 之后才产生：每项是一个 Job，与计划里的 `jobs[]` 一一对应，提示词由 `skills/h3-multimodal-prompt/SKILL.md` 逐 Job 编写。每段 `ref_assets` 只能引用已定义的资产 id，否则 run_all.py 会指名报错。

## DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `creative.story_to_assets`、`visual.asset_inventory` |
| input_contract | `story_text` |
| output_contract | `asset_inventory`、`drama_segments` |
| does_not_own | 镜头设计、图像生成、模型运行时选择、付费授权 |

资产清单是能力请求的输入，不是能力请求本身。需要成组角色/场景/道具或开场关键帧时，交给 `asset-art-director`；需要把某张图变成硬首帧或普通软参考时，写进 `capability-requests.json` 由 `reference-mapper` 登记，不在本 Skill 里直接写执行槽位。
