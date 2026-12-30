# 视觉小说导演 — visual-assets-and-delivery

G10 自检（会话内）：主导演在成稿后、提交前按共通台与视觉小说台做会话内艺术与合理性自查；不要求写入 `task/art-review.md` 或任何报告 Markdown。独立评议仅在用户明确要求或项目需要时用 `python scripts/h3av.py review audit --project P --route galgame --native CREATOR_SESSION` 或 `build_review_request.py --route galgame --project P` 动态进行，结果留在会话或结构化证据中。


**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。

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
   继承 `identity_anchor` 及对应实际图片的身份权责，不要求文字逐字重复。**服装、发型、妆造只按授权的剧情状态变化**——换装、受伤、成长后的形象作为已登记的变体（`costume_variants` 或资产 `variant_of`）引用同一个身份锚点出图，不是身份漂移。
   已有参考图时沿用角色母版与当前有效状态；生成新状态必须图生图，后续表情、姿势和 CG 的 refs 明确包含当前有效服装/妆发状态图。保持既有实际槽位顺序，按映射限定母版的身份职责，不能用旧服装覆盖新状态。
3. **场景锚点链**：同一场景的所有背景复用同一 `scene_anchor` 的**空间结构、陈设位置与材质**，保证是同一个地方。**时间、天气、光线方向与色温只按授权剧情变化**：昼夜、雨天、停电、黄昏都作为场景变体（`time_variants`）引用锚点出图；有戏剧目的的光线变化（一线光、烛光、霓虹）由导演设计并写在该场景的 `lighting` 里，明确其生效的剧情节点/路线与授权；无现成状态图时先由原场景图图生图。
4. **画风**：`constraints.visual_style` 是全项目的默认画风，常规资产继承同一画风设定，不要求逐字相同。梦境、回忆、主观意识、插图式 CG 等可以用不同的画风表现，前提是在 `constraints.style_variants` 里登记（用途与画风），并在对应场景的 `style_variant` 引用；这是有意的导演设计，不是画风漂移。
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

### 6. 预生成策略（离线两阶段，不进入引擎）

每个剧情节点通过 Ren'Py `scene`/`show` 引用 `game/images/` 图像（与 `task/galgame/assets.json` 的资产 `file` 一一对应，文件名下划线=空格）。图片不在 Ren'Py 运行时由引擎生成，而是离线准备：

- 阶段 1 锚点图 → 用户 `--confirm` 定稿；
- 阶段 2 以锚点为参考图生图剧情变体（表情立绘/场景变体/CG），按 `--scope all|count|chapter|route` 分批；
- 按实际剧情可达节点与 `refs`/`state_key` 去重；对相同资产 ID 去重；已生成且指纹未变化的文件跳过；
- 不可达的远期分支不提前无限生成；
- 生成由 `galgame_assets.py` 驱动，不阻塞脚本编写；缺图时可先 `h3av galgame mock-images` 占位跑通界面，`h3av galgame check --filled` 会以真实图片拦缺。

### 7. 最终交付

你写的只有这些：
- `task/galgame/story-master.json`（galgame-story-master/v1；这是唯一设计母稿——角色 `identity_anchor`、场景 `scene_anchor`、分支图 `route_graph`、资产计划 `asset_plan` 全在这一份）
- 原文事实账本一份（`canon/v1`，`entries` 不得为空——空账本合规但什么都没证明。用共享 Core 的项目放 `task/common/canon.json`，也可以放项目内其他路径，由 `story-master.json` 的 `source.canon_ledger` 指向。路径必须相对项目根，不许绝对路径、不许 `..` 越界；结构校验器与评审投喂包都只按这个引用定位，指向的文件不存在就报错，不回退默认位置。若 `task/creative_project.json` 也登记了 `authorities.canon`，两处必须指同一份文件。**Ren'Py 导入只搬结构、不代写账本：导入后建议把真实原文事实写进账本，报告才不会提醒**）
- `task/galgame/assets.json`（`galgame-assets/v1`：资产 ID、`kind`、`owner_id`、`file`（默认 `game/images/<文件名>.png`）、`prompt`、母版/变体链、`image_generation` 配置）
- Ren'Py 原生工程：`game/script.rpy` 等 `game/*.rpy`（Ren'Py 默认 `options.rpy`/`gui.rpy`/`screens.rpy`/`guisupport.rpy` 由 `h3av galgame init` 从 `templates/galgame-renpy/` 生成；`game/characters.rpy` 定义 `Character(...)`）
- `prompts/sceneNN.md`
- 独立评议（可选）结果直接返回当前会话 / 结构化审核响应；不写 `task/art-review.md`
- 若启用 CF：`workflows/image.api.json`、`workflows/image_map.json`
- `game/images/`（及其他 `game/` 资产目录；未生成的图片如实标记 pending）

**唯一故事母稿**：`task/galgame/story-master.json` 承载角色、世界/场景、路线图与视觉资产计划（galgame 的知识证据也在 `story-master.json`）；任务里只保留这一份权威，不另写平行 Markdown 账本或路线图 JSON。**不再交付 `galgame.json`、`galgame_launcher.py`、`galgame.html`。**

必须先通过 `h3av galgame check --filled` 与 `h3av galgame lint`（Ren'Py SDK `lint --error-code`），再实际 `h3av galgame run` 启动验证；未经实际启动测试，不要声称已在用户电脑运行。

## 质量门

- G0 原文事实账本可追溯；
- G1 改编策略与改编权限明确（用户选定或已告知默认值；超授权的改动已征得同意）；
- G2 角色与场景连续性定义完成；
- G3 路线图无悬空目标、无不可达节点；
- G4 选择语义清楚且对后续有合理影响；
- G5 节点文字可读、不碎片化；
- G6 资产复用合理、每个 ID 都有定义；
- G7 / G11 格式检查：`task/galgame/assets.json` 的 schema 与引用链、Ren'Py 工程 `game/*.rpy` 静态读取（label start、悬空 jump/call、未登记图像、menu 选项）、故事母版 `story-master.json` 的 schema、ID 命名唯一性、路线图结构、场景资产字段、flag 字段。**不逐个调用脚本**：故事母版、资产台账、`game/script.rpy` 与 `prompts/sceneNN.md` 写完后跑 `python scripts/h3av.py check --project . --stage prompts`（或 `h3av galgame check`），按每条 ERROR 的 Path/Reason/Action 修正；**格式 PASS 不等于阶段 PASS，PASS 才算阶段完成**。生成前另跑 `h3av galgame check --filled`，报告占位残留/缺 prompt/缺图/未改标题，按位置修。
- G8 CF 图片工作流（如启用）映射真实且输出为图片节点；
- G9 Ren'Py 语法与导出质量门（2026-12-31）：以 Ren'Py SDK `h3av galgame lint`（`renpy.py <basedir> lint --error-code`，退出码 0）为语法权威；`h3av galgame check --filled` 在进入 lint 前拦截悬空 jump/call、未定义图像、menu 空选项与不可填充资产。发行包 `h3av galgame build`、Web 版 `h3av galgame web-build` 由 SDK 执行，未实际 lint/运行/构建不得声称已通过。
- G10 艺术与合理性自检（成稿后、提交前）：用 `python -I -X utf8 -B dance-quality-system\build_review_request.py --route galgame --project <项目目录>` 动态输出投喂包到 stdout（不写 `task/review-request.md`），内容包含共通合理性台、视觉小说台、story-master、原文事实账本、资产清单、全部分支提示词及已有实际节点绑定；优先使用宿主原生独立子代理/独立会话，结果直接返回当前会话，不生成 `task/art-review.md`。

