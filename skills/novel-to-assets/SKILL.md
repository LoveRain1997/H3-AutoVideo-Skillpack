---
name: novel-to-assets
description: Extract characters, scenes and props from a novel into generation-ready assets plus drama segments (the dramatic content units that drama-director turns into shots). Use when the user supplies a novel/script for short-drama video generation. When the user supplies a character image library (e.g. character design sheets) and asks to index it and cast roles into the current novel, first build a reusable library index and cast map and extract selected characters into the project. Produces no image storyboards and no shot design - that is drama-director's job.
---

# novel-to-assets —— 小说 → 角色/场景/道具 + 剧情节段（镜头设计交给 drama-director）

本 skill 处理小说正文：可选的 **P0 角色图库选角**（仅当用户提供现成角色图库并要求采用时），以及正文五步（P1–P5，执行方法就写在这里，不另引外部文档）：

- **P0 角色图库选角（可选）**：先给整个角色图库建立可复用的标记索引，再从与小说同题材/同时代的角色池中为小说角色选角，输出首选/备选、置信度、贴合点与缺口，并把候选图复制到当前工程。详细流程、字段、索引与命名规范见 [references/character-library-casting.md](references/character-library-casting.md)。图库卡（含标题、三视图分格、信息条、灰棚）就是标准 `character_sheet` 角色设定板：用户确认选角后可直接登记为身份参考（参考加载用），H3 提示词 Look Block 必须写清障句；需要单一干净视角时再由图生图改出干净单图。选角是初步映射，用户确认前不改 `task/reference-map.json` 或 `project.json`。
- **P1 拆章取爽点**：通读全文，按剧情节点切出完整的戏剧事件；标出每章的情绪高点、揭示与反转。
- **P2 叙述转媒介**：小说里的心理、议论、概括性叙述要换成短剧能承载的媒介，**按内容选媒介，不是全部改成动作**——可用人物行动及其后果、对白、旁白、主观视角镜头、环境意象、沉默、声音。只有"心理活动导致了可见的选择或后果"时才转成行动；细腻的内心活动可以保留为旁白或意象，不为视觉化把心理全改写成动作。
- **P3 人物场景合并**：同功能的次要人物、同类场景可合并，减少资产与转场成本；合并记为改编决定。
- **P4 单集化切分与卡点**：把事件排进集/段，每段结尾落在钩子上。
- **P5 台词口语化**：书面叙述转成能说的台词，程度按用户选的改编忠实度。

本 skill 的产物是**资产与剧情节段**：只决定「演什么」，不决定「怎么拍」。镜头怎么拍是 `skills/drama-director/SKILL.md` 的事，本 skill 不出任何分镜，也不写运镜。

> **输入边界**：本 Skill 只接收**已经成立的小说或剧本文本**。如果用户只有一句话、人物概念、世界观、片段，或还没有完整故事，先走 `skills/story-developer/SKILL.md` 把故事写成立，再回到这里做资产与剧情节段。不要用资产清单、人物设定或“先出几张图”替代故事开发。

## 用户选项（先过 USER_INPUT_GUIDE.md）

- **改编范围**：完整文本 / 当前章节 / 指定剧情 / 先做一集试片（推荐首次）/ 按集数时长。没有文本时请上传 TXT/DOCX/Markdown 或粘贴正文；不要让用户输入 P1–P5 流程参数。
- **改编忠实度（写 `project.json.user_options.adaptation_fidelity`）**：这是用户选择的**创作权限**，四档含义不同，AI 不替用户猜：
  - `strict` 严格忠于原文：事件顺序、人物关系、对白含义、结局都不改，只做媒介转换；
  - `light` 轻度短剧化：保留事件、关系与结局，可轻微口语化台词、增删过场、调整叙述顺序；
  - `fast` 强节奏改编：可重排、合并、压缩事件，可新增原创过场与视觉元素，核心设定与人物内核不变；
  - `free` 自由再创作：保留人物内核与世界观，故事结构、关系、结局可以重新设计。
  **未明确时默认 `light`，并在开工前告诉用户"按轻度改编做，要更忠于原文或更自由请说一声"**；用户明确说了就按用户说的。`visual_only` 不是忠实度档位，而是"只做视觉化、文字不动"的工作范围，可与任一档并列。
- **时长/节奏**：只问成片范围（30–60 秒 / 1–3 分钟推荐 / 3–5 分钟 / 完整故事 / 自定义）与节奏偏好（快冲突 / 标准有铺垫推荐 / 慢氛围 / 自动）。节奏偏好原样交给 drama-director 在选片型与排时间预算时使用；拆段只按剧情节点，服从工作流单段上限。这些是体验预设，不是 H3 保证规格。
- **资产策略**：已有图锁定（推荐）/ 从角色图库选角 / 部分图+缺失补齐 / 全部生成 / 只出角色设定图。用户给的是**角色图库**（一批角色设计卡/设定图）时，先按 P0 建全库索引与选角映射，选角确认前不写入参考绑定；确认后把选定卡按 `character_sheet` 设定板登记为身份参考（H3 写清障句），需要单一干净视角的消费端再用图生图改出干净单图。AI 先给资产清单与合并建议，同一角色不得因场景不同重复建身份；用户只确认名称、重要形象差异和关键道具。**缺图时走图片生成流**：选「部分图+缺失补齐 / 全部生成 / 只出角色设定图」或用户没提供资产图时，按 `IMAGE_GEN.md` 提议用 Qwen2.1 文生图（角色/场景设定图）或图生图（基于已有图做变体）——先问用户同意才生成，产出的图登记为图1 权威，并同时回填 `task/reference-map.json`、`project.json.assets[]` 的 `file` / `sha256` 与 Runner 读取的 `ref_files` / `ref_assets`。
- **声音/口型**：保留原音原对白 / 生成角色对白（**仅工作流确有音频生成能力时开放，提示词请求不等于工作流能力**）/ 旁白 / 无对白环境声 / 先无声后配音；口型=全部同步（推荐正面镜头）/ 指定角色台词 / 旁白不需要 / 不做。语言默认沿用原文或用户明确指定，方言口音须明确，不按角色姓名猜测；音色默认「自动匹配角色（推荐）」。
短剧输出无字幕母版。字幕只在用户明确要求时按 USAGE.md 的独立字幕流程处理。

## 硬规则

1. **只产三类资产**：character（角色，含身份/服装/体貌）、scene（场景，含时间/光线/空间）、prop（道具，含材质/持物关系）。每项写一条完整、自包含、可直接送生图工作流的英文 prompt（身份/空间/光线/风格锁定，不写「同上」）。
2. **参考图职责**：角色图=身份与服装；场景图=世界与光线；道具图=可争夺证据。角色身份底图默认出 `character_sheet` 角色设定板（左大特写 + 正/侧/背全身三视图 + 可选底部信息条，中性灰棚，供参考加载）；需要单一干净视角时再出 `character` 干净单图：无文字、无排版条、无边框、无分镜格。场景图是空镜，不站人、不带字幕；道具图单件、纯背景。不要拿角色图当场景图；设定板的灰棚/分格/标签/信息条不得继承进成片（H3 Look Block 写清障句，写法见 `skills/asset-art-director/references/character-design-sheet.md`）。
3. **剧情节段**来自 P4 的分集地图：每段记 `{id, 事件, 冲突, 各方目标, 情绪转折, 揭示的信息, 权力变化, 时长上限, ref_assets[]}`。一段对应一个完整的戏剧事件；「时长上限」只是容量提示，不是剪辑指标。节段**只定戏剧内容，不定镜头**——镜头数、景别、运镜、切点全部由 drama-director 按戏剧事件决定（一个节段可能拆成多个 Job，也可能并入同一场戏）。本 skill 的产物里不出现运镜、切镜或 `[Shot N]`。
4. **P2 按内容选媒介**：心理与叙述的转换见上面 P2；行动后果、可争夺证据只是其中一种媒介，旁白、主观视角、意象、沉默、声音同样可用。禁止的是没有信息量的假运动，不是心理描写本身。
5. **台词与原文**：可见文字/歌词一律逐字保留不编造；对白按用户选定的 `adaptation_fidelity` 执行——`strict` 逐字不改，`light` 仅轻微口语化，`fast` 可压缩，`free` 可重写；范围含 `visual_only` 时只诊断、不改台词。
6. **角色图库边界**：图库里的角色设定卡（含标题文字、三视图分格、边框、排版条或灰底）就是标准 `character_sheet` 角色设定板。建立初步标记与选角映射时不得修改原图库图片、不得先把候选图写入 `task/reference-map.json` / `project.json`；**用户确认选角后**，选定卡可直接登记为角色身份参考（`role: character_sheet`，权威只含身份、服装、体型比例与配色），但 H3 提示词 Look Block 必须写清障句（灰棚、分格、标签与信息条不继承，见 `skills/asset-art-director/references/character-design-sheet.md`）；只有消费端需要单一干净视角（Galgame 立绘、表情差分、派生首帧底稿）时，才以选定卡作参考图生图改出无文字、无排版条、无边框、无分镜格的干净单人角色图并验证身份与服装。选角只从同题材/同时代池筛选；没有合适候选时明确写「无」，不硬凑，置信度低的候选标注需改设项。

## 输出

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
