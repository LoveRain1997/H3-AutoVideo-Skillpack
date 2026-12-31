# 本地图片生成与分镜执行

## 图片生成总决策规则（默认关闭）

**H3-AutoVideo-Skillpack 是视频导演系统，不是图片生产流水线。没有明确视觉控制目的，不允许生成任何图片。**

1. **图片默认关闭**：普通镜头分镜、普通舞蹈动作、普通服装展示、已有角色参考图/场景参考图的镜头，不生成图片；直接复用已有资产并使用导演文字设计与 H3 提示词。
2. **唯一允许的图片需求与必要性闸门**：导演显式选定的关键帧（`lineart_keyframes`、`keyframe_shots`、`action_previsualization.status=required` 的 `moments`），以及确有缺失的角色/场景/道具资产。每种需求先回答：对应哪个具体镜头/时间/人物/场景？解决什么控制问题？为什么文字和已有参考不够？有没有可复用资产？答不清或已有素材足够就不生成。线稿尤其必须通过“特殊性、必要性、收益性”三项判断：存在普通镜头不具备的特殊视觉要求；仅靠文字和已有参考难以准确表达（并在条目写明 `why_text_insufficient`）；生成线稿能明显提高 H3 对构图、姿势、空间或机位的遵循度。**关键帧不等于线稿需求**，普通镜头、普通舞蹈动作、普通对白/表情/运镜和重要叙事时刻不自动生成线稿。
3. **区分四类图片**：角色/服装设计图（只在角色或服装设计需求触发时生成）、Cinematic Storyboard Lineart 多格专业导演分镜（只在导演显式 `lineart_keyframes` 且通过必要性判断时生成）、真实关键帧/Opening Hero/动作预演（只在显式 still/opening_hero/action 决策触发时生成）。四类不得互相冒充：服装概念图不能冒充分镜，白盒分镜不能冒充真实开场/真实关键帧，真实开场图也不能代替复杂调度分镜；不得因为不需要线稿而取消必要的真实关键帧、Opening Hero 或动作预演，也不得因为需要动作预演或真实开场就默认再生成一套线稿。四种机制的分工见 [Opening Hero](references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md) 与 [参考权责](core/quality/reference-authority.md)。
4. **线稿只由关键帧触发**：不允许每个 Shot 默认生成线稿；普通镜头没有“缺线稿”错误，也不要求线稿覆盖率。线稿的正式产物是**多格 Cinematic Storyboard**（至少两个 Panel），用于复杂镜头调度，不是单张姿势示意图，也不是首帧。详细规范见 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 与 [分镜母板](skills/storyboard-lineart/references/prompt.md)。
5. **只在本地已授权引擎执行**：禁止调用宿主云端生图能力、远程图片生成 API、子代理绕过本地限制；禁止本地引擎不可用时自动切换线上模型；禁止为补齐图片数量、证明做过视觉规划或让目录看起来完整而生成图片。默认使用本机 ComfyUI + Qwen2.1；用户确认可用的本机 Tela + H3-Image 路线按 [Tela 指南](TELA_SETUP_GUIDE.md) 核实后使用。引擎不可用就保留待执行/阻塞状态，不云端回退。
6. **执行入口统一把关**：生图前由当前 Skill 执行入口检查授权、用途、是否已有资产、用途类型与本地引擎可用性；不符合条件直接拒绝。**Cinematic Storyboard Lineart 的唯一内置绘制入口**是 `h3av image --project P lineart-render --prompt-dir <dir> --authorized`，它通过 `image_engine_adapter.require_authorized_local_image()` 在启动子进程前强制校验显式授权与已登记的本地引擎；未授权或本地引擎不可用直接返回停止状态，不存在云端回退。分镜预览/拼版命令本身不调用任何生图模型。

## 职责和权限

IMAGE_GEN 是导演意图到静帧图像的专业转译层（Director-to-Image Translation），不是独立导演、第二套分镜系统或单纯提示词扩写器。它消费导演已确定的画面意图与参考资产，把导演设计转成生图模型能够准确理解并执行的视觉描述；缺少角色状态、场景覆盖或镜头决策时返回所属业务导演。按 [图片权限](SKILL.md#定位与权限) 和 [交付范围](AGENT_ROUTE_GUIDE.md#执行范围与图片预演边界) 执行。默认只把本地文件路径交用户，用户指定读图的范围只适用于当次主窗口。

### 权责表

| 项目 | 导演 | IMAGE_GEN |
|---|---|---|
| 舞蹈动作选择、剧情与表演意图 | 决定 | 不得擅自改变 |
| 镜头数量、摄影创意、当前静帧时刻 | 决定（可授权协助选择时刻） | 忠实执行，不增加镜头或替换摄影方案 |
| 身体姿态细节、构图与透视实现 | 提出意图 | 专业细化成可见描述 |
| 参考图权责与继承范围 | 决定 | 检查实际绑定与模型输入 |
| 视觉转译与模型适配 | 提供目标与依据 | 负责转译、提示词编译和画面完整性检查 |
| 发现设计缺憾或单帧无法表达 | 共同讨论并由导演决定 | 提出建议与备选方案，不偷偷改设计 |

三个原则：**忠实性优先**（准确实现导演设计，不让提示词看起来比设计更专业）；**最小必要补充**（只补模型理解导演意图所必需的视觉信息，不重复扩写、不堆术语）；**专业能力增益**（能发现构图、姿态、透视和表达问题，但创意方向的修改交回导演决定）。

### 视觉能力职责矩阵

八种视觉能力各自解决一类不可替代的问题。先问「文字或已有素材是否已经解决」，再问「选哪一种」，不固定互斥也不默认叠加；普通文字足以表达的镜头直接走 H3 Direct Prompt，不调用本表任何图片能力。

| 视觉能力 | 必须解决的问题 | 什么时候不需要（避免滥用） | 进入模型的真实输入与权责 |
|---|---|---|---|
| 身份参考图 | 人物外观与身份（脸、发型、体型、基础服装识别） | 用户或工程已有所需身份图时不重画；纯空镜/无人物镜头不需要 | 登记 `assets/manifest.json`（`identity_costume`），经 `reference-map` 编译为软参考 `<Picture N>`；只锁身份/服装维度 |
| 多视角参考图 | 特殊视角下身份和结构（强侧/背面/俯仰角导致正面参考难以辨认，或场景反打/补充视角） | 正面/常规机位已有参考即可保持身份时不补；不每镜配一套三视图 | 角色/场景对应视角资产（场景带 `view_role: reverse/supplement` 与 `view_id`），Shot 在 `scene_views` 声明后由构建期注入对应槽位 |
| 场景参考图 | 环境与空间（空间结构、门窗/家具方位、材质与光向锚点） | 场景已有 `master` 参考且机位未超出其信息时不重复生成 | `scene_environment` 资产作为软参考注入对应 Job；换机位不冒充硬首帧，空间锚点同时写进正文 |
| Opening Hero Keyframe | 精确开场画面（第一瞬间构图、光色、人物位置与景别必须准确） | 开场允许自然运动进入、普通参考图已够引导时不生成 | 真实关键帧资产；按设计显式走原生首帧/`opening_hero_keyframe` 或普通软参考，不默认钉死首帧 |
| Cinematic Storyboard Lineart | 复杂调度与画面关系（多人换位、交错遮挡、运镜路线、跨格空间承接，文字讲不清） | 单人常规动作、普通对白、普通推拉跟拍、已有多格参考解决同一问题时不生成 | 显式写入 `reference-map.json` 后才作为软参考 `<Picture N>`（`camera_composition`/`staging_blocking`），固定声明线稿模板；**不是首帧** |
| 动作预演 | 动作过程和空间变化（复杂交锋接触、借力换位、机械展开等单帧静态图难表达的节点） | `action_previsualization` 为 `not_required` 或普通动作文字可写清时不出图 | `action_previsualization.status="required"` 的时刻静帧/宫格，登记 `action_storyboard` 软参考，不冒充身份权威或硬首帧 |
| 首尾帧控制 | 明确起止画面（转场精确衔接、指定收尾定格、导演明确锁死首/尾画面） | 导演未要求精确起止、普通软参考已足够时不启用硬首尾帧 | 原生 `first_frame`/`last_frame` 或 `frame_conditions`（由引擎能力与 Job `h3_mode` 支持），与普通软参考槽分开 |
| 运行时参考 | 真实跨段承接（上一段真实生成的尾帧、Tela 窗口重叠、AddGuide 链尾视频帧） | 独立新镜头、有意换场跳时不强行承接 | 由构建/连续生成策略派生（`runtime_ref` / `frame_conditions` / `addguide` 媒体链），须核对真实媒体文件与输入槽，不用文字冒充 |

### 参考绑定纵向链路（验收必须看到实际模型输入）

```
导演设计（Shot / Scene / reference-map 意图）
→ 参考用途决定（role + authority_dimensions + 适用 Job/Shot 范围）
→ 资产登记（assets/manifest.json：asset_id、路径、sha256、asset_kind）
→ Shot / Job 绑定（task/reference-map.json 的 runtime_refs / reference_ids / scene_views / frame_conditions）
→ 构建产物（templates/build.py 解析并写出 reference-resolution.json、project.json 的 ref_files 与提示词 <Picture N> 槽位）
→ 实际模型输入（runner/run_all.py 提交的图像输入与 runs/<run_id>/request_evidence/*.json）
→ 生成结果（成片画面与参考权责是否一致）
```

只证明 JSON 里存在 `reference_ids` 不算完成。工程内真实执行器与核验点：
- **构建期**：`templates/build.py` 把段级参考继承与 `reference-map` 展开为 `reference-resolution.json`（`segments[].references` 按序给出 Picture 槽与文件哈希）及 `project.json` 的 `ref_files`。
- **执行前**：`runner/run_all.py` 核对每段 `ref_files` 与 `reference-resolution.json` 清单一致，并复用 `storyboard_preview.action_binding_errors` 核对动作参考的 Job/Shot/Moment/control/sha256 绑定；`runner` 只消费构建产物，改参考须改 `task/reference-map.json` 后重新 build，不在运行时手工替换图片。
- **实际请求核验**：`tools/engine_request_evidence.py` 用每次运行保存的 `runs/<run_id>/request_evidence/<job>.json` 中记录的 `inputs[]`（实际送入引擎的 `<Picture N>` 标签、`sha256`、`control`）逐槽对照 `reference-resolution.json`——数量、槽位顺序和文件 sha256 必须一致，动作参考还必须以 `control="reference"`（软参考而非首帧硬钉）进入输入。
- **成片结果核验**：对照实际成片画面检查身份、空间和动作参考是否被正确消费（`REVIEW_POLICY.md` / R02 证据边界）。

`tools/storyboard_preview.py` 是可选视觉辅助链路而非默认流水线：`preview_enforced()` 只在导演显式声明了 `lineart_keyframes`、舞蹈 `keyframe_shots` 或 `action_previsualization.status="required"` 时启用预演门禁；普通纯文字设计不经过预演生图也能进入编译和生成（代码位置：`tools/storyboard_preview.py` `preview_enforced`、`tools/director_map.py` 消费处）。

### 转译流程

1. **读取导演原始设计**：`still_design`、`director_still_context`、`film_context`、相邻镜头及适用母稿。
2. **识别镜头目的**：这一帧让观众先看到什么、承担什么叙事/情绪/节奏功能。
3. **提取五类信息**：人物与关系、动作当前时刻、摄影方式与视角、空间与接触、情绪与视线。
4. **核对参考与继承状态**：按 `reference-map` 和编译出的实际参考确认身份、服装、场景、道具哪些必须继承、哪些是新增可见区域。
5. **判断静帧表达是否充分**：若导演要求的是连续过程或单帧会丢失关键信息，向导演反馈并给出选项（选最有表现力的动作关键状态、增加必要的动作状态静帧、改用动作宫格表现发展）；是否增加静帧或剪辑点由导演决定，IMAGE_GEN 不擅自扩镜。
6. **做专业视觉转译**：从下方六项能力中按需选用当前设计实际涉及的维度，把导演意图细化为可见、可生成的视觉事实，只补充实现意图所必需的信息。
7. **编译生图提示词并生成**：按实际参考顺序使用 `<image1>` 等，一个 packet 一段连续自然语言的静帧描述。
8. **对账并分类问题**：看片后按下方“看片对账与职责分工”的五类归因（设计问题、转译问题、模型能力问题、参考冲突、随机生成偏差）分别处理，不把所有偏离都当成设计问题或提示词问题。

### 六项视觉转译能力

六项能力是按需调用的专业转译能力，不是每张静帧的固定检查清单，仅处理当前导演设计实际涉及的维度：面部特写不必展开完整身体动力，空场镜头不必描写人物情绪，单人舞蹈不必强行描述双人空间关系，没有前序状态依赖的独立镜头不必扩写继承关系。

| 能力 | 导演原始要求示例 | IMAGE_GEN 的转译 |
|---|---|---|
| 动作视觉化 | 优雅旋转、回身摊手 | 写明支撑腿与重心、自由腿方向、躯干扭转、手臂轨迹当前姿态与接触点；只细化导演指定的动作，不换动作 |
| 摄影视觉化 | 低机位侧后方跟随、缓慢推近 | 转化为可生成的机位角度、透视关系、主体占比、景别与构图；不因“好看”替换机位 |
| 情绪视觉化 | 期待、压住怒意 | 转为眼神落点、眉眼状态、嘴角、下颌与身体张力等可见细节 |
| 空间视觉化 | 两人对峙、一人靠近 | 明确左右前后位置、距离、视线、遮挡与接触关系 |
| 连续性视觉化 | 承接上一镜的姿态或场景 | 判断哪些人物状态、服装、道具与空间事实需继承；新进入画面的衣袜、身体区域补充为明确外观事实 |
| 画面完整性 | 全身舞蹈、双人同框 | 检查画幅边界、肢体完整性、鞋袜与可见区域、是否误带字幕水印 |

## 引擎

默认使用本机 ComfyUI + Qwen2.1；已授权的人物、服装与场景物料可独立生成。分镜预演另按显式关键帧、真实静帧/动作预演或已获授权的 Cinematic Storyboard 多格分镜调用，缺物料不自动触发逐镜生图。视频引擎锁独立。图片适配器依据 DICI 的 `visual.image_generation` 和项目图片引擎解析实现，当前静帧执行只支持本机 Qwen。用户指定 Tela + H3-Image 时，仅按 [Tela 指南](TELA_SETUP_GUIDE.md) 核实可用的独立本机路线，不把模板存在当成分镜后端已接通。引擎不支持或不可用时保留待执行/阻塞状态，不切换、不回退；禁止调用宿主云端生图、远程图片生成 API 或通过子代理绕过本地限制。

## 输入

以 [参考权责](core/quality/reference-authority.md) 和编译出的局部参考为准。角色设定板、空间覆盖与状态设计查 [美术模块](skills/asset-art-director/SKILL.md)。角色、场景、关键帧的画幅由 `tools/asset_canvas.py` 按用途派生。图片默认 2.0MP，视频输出独立。文生图只提供文字，图生图按实际输入顺序说明各图的权责。**图生图默认按编辑语法工作**：以已有参考图为底，写清保留的维度（身份、服装、材质、配色、画风、光线与场景逻辑）和要改变的维度（姿态、支撑、机位、透视、构图、授权状态），不重新设计整张图、不引入覆盖参考风格的风格词；改变幅度大时按 `core/quality/reference-authority.md` 与 `references/entry-preparation.md` 比较参考条件与空 latent，再由导演实际看图确认。引擎适配器检查参考容量和接线。

## 资产与候选

纯文生图试排可以用 `image asset --prompt-file TEXT --asset-role shot_entry --aspect-ratio "9:16 (Portrait Widescreen)" --export-txt2img --out FILE` 只导出本地工作流。提示词和显式种子随图保存，不提交、不产生图片。图生图参考不能用此命令模拟。

命令均在仓库根执行。P 代表工程目录。仅在已获本地生图授权时执行。无参考时省略 `--image`，多个参考重复传参。候选数和种子按实际要求传入。

```text
python scripts/h3av.py image asset --prompt-file P/character.txt --asset-role character_sheet --image P/source.png --out-dir P/candidates --count 4 --seed 100
```

**缺失必要资产的自动补齐闭环**：进入 build / 生成前，或用户已明确授权本地补齐参考资产后，先检查当前已选能力真正需要的素材（`python scripts/h3av.py assets needs P` 推导缺失资产与状态，并核对已选 Job 的 `reference-map` / `scene_views` / `entry_preparation` 缺口）。对缺口按统一 `assets needs` → `assets produce` → `assets fulfill` 闭环处理，而不是把缺图错误丢回给用户反复手工准备。纯方案/提示词试排且未获生图授权时只推导缺口、写好生图提示词与 `--dry-run` 计划，并照常交付导演设计与 H3 提示词草稿（资产未闭合只阻断正式 `prompts/jobNN.md` 编译与 `build`/`run`，不阻断提示词草稿）：
1. **按权限自动产出**：进入已授权本地资产补齐或生成阶段后，出镜角色身份缺口与场景主视角/反打视角缺口默认视为已授权，直接生成（权威 `tools/asset_requirements.py::production_authorized_by_default`）；场景补充视角 `supplement`、道具与状态图在用户已授权本地生图后，由 AI 执行时直接带 `--authorized` 一次完成，不逐资产重复索要授权（未授权范围外只可 `--dry-run`）。命令为 `python scripts/h3av.py assets produce P --requirement <ID> --prompt-file <FILE> [--authorized]`，提示词写入 `asset_production` 返回的 `prompt_file` 对应内容；本地引擎不可用时不回退云端，按第 3 步报告阻塞。
2. **看图选定、自动登记与绑定**：AI 查看候选后选定符合设计的图，执行 `python scripts/h3av.py assets fulfill P --requirement <ID> --file <选定图> --approve`，由命令自动登记 `assets/manifest.json`、更新资产登记与参考权责并分配 `<Picture N>`，已有角色身份资产不重复生成；随后重新 build，使绑定进入 `reference-resolution.json` 与实际模型输入。只有用户明确要求亲自挑图时，才把候选路径与用途交给用户等待选定，再按 `assets add` 与 [参考映射](skills/reference-mapper/SKILL.md) 登记消费范围。
3. **无法自动补齐时报告真实阻塞**：素材缺失且未获生图授权、本地引擎/权重缺失或生成多次未达基本可用时，明确列出阻塞清单——缺哪项 `requirement`/`asset_id`、它服务哪个 Shot/Job 的哪项已选能力（身份/场景视角/关键帧/动作预演）、为什么文字或已有素材替代不了、解除条件是什么（用户一句授权、启动本地引擎或补一张外部素材）。不用占位图、删参考或手改回执放行，也不谎报已完成。
4. **不因能补图而滥补**：只为已选能力必需的缺口补齐；普通镜头不自动补关键帧、线稿或多视角图（见上方职责矩阵「什么时候不需要」列）。正式关键帧与动作预演必须经过对应能力路径。

场景环境资产按视角职责登记 `view_role`（`master` / `reverse` / `supplement`+`view_id`）并可带 `viewpoint`；反打/补充视角需求从同场景主视角参考派生，`fulfill` 自动记录 `derived_from`（来源资产 ID+哈希，仅依赖提示，不自动废弃）。Shot 在 `scene_views` 声明本镜使用的视角（省略=默认 `master`），Job 只注入其镜头声明的场景参考。已登记资产视角识别有误时用 `python scripts/h3av.py assets reclassify-view P --asset-id <ID> --view-role reverse [--view-id v1] [--viewpoint '<JSON>']` 显式纠正（保持 asset_id、文件与哈希不变；普通 `fulfill` 不改已登记资产的 `view_role`）。

手动登记本地已有图片用 `assets add --help`；正式关键帧必须经过对应能力路径。

## 分镜图片按需：Cinematic Storyboard 多格分镜 / 真实画面锚点 / 显式 H3 绑定

分镜图片按需开启：只有导演显式选中的多格分镜序列（`lineart_keyframes`）、真实静帧或动作预演才进入图片生产；普通镜头只需文字导演设计，没有需求就不生成，也不产生“缺稿”错误。先分清四种机制：普通动作/运镜/构图直接用 H3 Direct Prompt；真实特殊开场画面/第一瞬间视觉状态用 Opening Hero Keyframe；复杂镜头调度用 Cinematic Storyboard Lineart；复杂动作过程/接触/受力用 Action Previsualization。四者完全独立，不默认叠加，不得为同一问题重复生成真实开场图和白盒分镜。

**第一层：多格专业导演分镜（Cinematic Storyboard Lineart，仅显式选择且确有必要时，默认关闭）**
- 唯一触发入口是现有导演计划根级 `lineart_keyframes`：舞蹈/MV 写 `task/storyboard.json`，短剧写 `task/drama/drama-plan.json`。分镜是稀缺的可选视觉调度工具，不是常规分镜产物：只在文字/现有参考难以准确表达复杂镜头调度（多人站位/队形变化/交错换位、双人相对位置与接触、武打攻防与镜头跟随、群体调度、长镜头摄影机路线、追逐、多镜头蒙太奇衔接、复杂剧情调度、特殊机位透视等）且生成能明显改善 H3 遵循度时使用。普通单人宅舞、普通站立/行走/转身、普通近景/远景、普通推镜/跟拍、普通表情/对白、普通场景背景以及仅仅重要但视觉调度不复杂的镜头不生成。不设每镜/每段/整片数量或覆盖率，一个分镜序列可解决多个相关调度问题，已有参考足够时不重复生成；同一问题不得同时生成真实 Opening Hero 开场图和白盒分镜。
- 每条必须写 `id`、锚点 `shot_id`、`purpose`、`why_text_insufficient`、`subject`、`scene` 和 `panels[]`；没有条目、空数组或字段省略都表示不需要分镜；缺必要性理由、缺 `panels`、少于 2 格、引用未知 Shot、Panel 时间越界/重叠、同一 Shot 内倒退或跨 Job 混合均拒绝分镜计划。每条代表同一 Job 内的一个多格序列：`shot_id` 等于 `panels[0].shot_id`，全部 Panel 属于同一 Job，按 Shot 顺序与各自 Shot 本地时间轴递增。每个 Panel 必须写 `shot_id`、`time_start`/`time_end`（所属 Shot 本地秒数或 `MM:SS[.mmm]` / `HH:MM:SS[.mmm]` 时间码，`0..Shot 时长`，`time_end > time_start`）、`shot_size`、`camera_position`、`camera_movement`（`type` 区分 static/dolly_in/dolly_out/pan/tilt/tracking/orbit/crane/other，含 `direction`/`path`/`end_framing`）、`characters[]`（稳定编号 `label`、`position`/`orientation`/`action`）、`blocking`、`action`、`continuity`。分镜时间只作图片与 Panel 标注，不承诺 H3 在该时刻精确复现姿势；普通镜头、连续长镜头、普通舞蹈动作和纯文字可表达的镜头不生成。
- 产物是 **Cinematic Storyboard Lineart — 影视专业导演分镜规划图**：一张多格连续分镜（至少 2 格，典型 10～15 秒复杂调度窗口但非硬门槛，不固定六格/九格）表达人物（数量、A/B/C 编号、站位、朝向、相对距离、遮挡）、分镜（景别、构图、镜头切换、视觉焦点）、运镜（摄影机位置、运动方向/路径/推拉摇移/跟随/环绕/升降/落幅）、时间（动作、位置、姿态、构图随时间变化）、调度（多人同时行动、交错、换位、进出画面、互动）。人物为中性人体代理，只画必要场景几何；运镜/调度标注用红色实线/箭头=摄影机路径方向、蓝色箭头=人物路径、绿色=目标站位、虚线=遮挡/视线/空间关系，并明确区分 Dolly In/Out、Pan、Tilt、Tracking、Orbit、Crane、Static；这些颜色仅为导演标注，不代表成片色彩，也不能进入 H3 成片。禁止单张姿势图冒充分镜，禁止服装款式/裙摆袖口褶皱/鞋履设计/发型/面部美术/角色立绘/服装概念图/时装展示/装饰插画。规范见 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 与 [分镜母板](skills/storyboard-lineart/references/prompt.md)。
- 原创按导演计划与选中多格序列绘制；翻拍保留原始分辨率 `source-frames/`，只转换被选中的复杂调度序列为多格分镜；未选中的源帧不自动转分镜。默认 **960×540**（按画幅适配），多格可读性需要时提高分辨率，但不超分、不输出 2K/4K。
- 实际绘制走唯一受控入口：按分镜母板为每个选中条目写 `<prompt_dir>/<keyframe_id>.txt`（逐格填充 `panels[]`），用户明确授权后运行 `h3av image --project P lineart-render --prompt-dir <dir> --authorized`。缺少提示词返回 `WRITE_LINEART_PROMPTS`，未授权返回 `AWAIT_IMAGE_AUTHORIZATION`，本地引擎不可用返回 `BLOCKED_LOCAL_IMAGE`，均不调用任何图片模型且禁止云端/远程回退、子代理绕过和自动回退；成功后自动登记 `LINEART-<keyframe_id>`。手动 `h3av assets add P --file <分镜图> --kind storyboard_lineart --id LINEART-<keyframe_id>` 只能登记本地已生成文件，同样不得用 `LINEART-<shot_id>` 批量覆盖。
- `preview --source lineart --execute` 只校验已选多格分镜、拼纯图总览、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布，**不调用 Qwen/ComfyUI 生图**。`--source auto`（CLI 默认）在没有任何显式关键帧时返回 `NO_IMAGES_REQUIRED`；`--source lineart` 在未选关键帧时返回 `NO_LINEART_SELECTED`，都不要求补图。缺失的已选分镜返回 `REPAIR_LINEART` 和缺失 `keyframe_id`，不静默回退旧静帧流程。

```text
python scripts/h3av.py image --project P preview --source lineart --execute
```

- 线稿回执是正式预演产物：`asset_kind: storyboard_lineart`、`source: director_plan`；`shots[]` 逐条记录 `job/shot/keyframe_id/shot_id/asset_id/image/sha256/time_position/time_position_seconds/shot_duration/moment/purpose/why_text_insufficient/panels/panel_count/panels_sha256/content_fingerprint`（`moment` 为序列相对锚点 Shot 的 `entry/mid/exit` 标注）；`pages[]` 是顺序总览；`validation` 由机器检查签发，`checks` 必含 `lineart_assets`、`lineart_keyframes`。不要求覆盖所有计划 Shot，普通 Shot 缺分镜不是错误。回执字段不带 `review`，不伪造人工审核。内容指纹绑定导演计划而非提示词措辞：只改 H3 文字不会使已选分镜过期，计划/参考内容、Panel 时间/结构、purpose 或 why_text_insufficient 变化会使受影响分镜过期并需重画；修改分镜图或导演计划后用同一命令重新拼版并自动登记，不等待人工点击确认。线稿画布导出的返修用 `apply-selection` 导入，按关键帧与原图指纹返回导演。用户可随时打开 `previews/storyboard/review/storyboard-canvas.html` 查看、检查或提出修改意见；不查看也不阻塞推进。
- 多格分镜只作五类有限权责的软参考：Camera（机位/景别/透视/运镜方向与意图）、Blocking（多人站位/朝向/遮挡/空间调度）、Composition（跨格构图变化与焦点）、Temporal layout（Shot 顺序与 Panel 时间规划，不是硬时间轴）、Continuity（人物位置/动作与跨格承接）；不覆盖身份/脸部/发型/服装/鞋履、场景材质、灯光、道具外观，不当作首尾帧、Opening Hero 真实开场、动作预演或身份权威。正式提示词见 [references/prompt.md](skills/storyboard-lineart/references/prompt.md)。
- **分镜线稿不是 H3 硬控制、首帧或自动输入**：只有导演显式选中并写入 `task/reference-map.json` 的已登记多格分镜序列才进入 H3；禁止自动把所有分镜绑定到所有 Shot、禁止为每个 Shot 预留 Picture 槽。分镜不自动成为视频首帧或硬姿态控制，不得登记为 `opening_hero_keyframe`、`pose_structure`、进入 `pose_reference_shots` 或占用原生 first_frame/last_frame/pins。真实特殊开场画面走 Opening Hero Keyframe / 真实关键帧；复杂动作过程走动作预演，不因其中一种需求再生成另一种。H3 提示词若使用分镜，按 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)「H3 输入：显式选择才绑定」固定声明为 `cinematic multi-panel storyboard and camera-blocking reference only`，只读取宫格中的人物空间关系、镜头顺序与构图变化、摄影机运动方向与意图、人物调度与跨格承接；不继承线稿画风、分格、边框、编号、箭头与标注色；鞋服/身份/场景权威冲突时逐镜写正向覆盖句，不宣称 H3 按宫格精确切镜或按每格时间码执行。翻拍时源视频若用于运镜、剪辑节奏或时间结构，另以 `<Video N>` 声明其职责；需要真实画面锚点时使用未经线稿化的原始抽帧。除非用户明确要求最终视频本身就是线稿风格，否则目标画面仍按项目指定的成片介质生成。

**第二层：真实画面锚点（按需使用）**
- 包括原视频原始分辨率抽帧、人物身份参考、场景参考、真正需要的首尾帧与复杂动作时刻静帧；只在导演声明需要时使用，不再作为普通分镜审阅的默认产物，也不为每个 Shot 生成 hero still。
- 确需真实静帧/动作预演时显式运行 `preview --source still --execute`，沿用原有静帧文本包、候选、拼版与自动登记流程：`WRITE_STILL_PROMPTS` 给出 draft 和 missing，按每个 packet 与导演的 still_design 写同名 UTF-8 `.txt`，`--execute` 自动生图、拼版、机器检查和登记；`--invalidate KEY` 局部返修，自动流程不等待人工确认，`approve` 仍只是可选的显式看图记录，不是生成或构建门禁。舞蹈 MV 的 `keyframe_shots` / `pose_reference_shots` 只从这种真实静帧中选，绝不用线稿替代关键帧或姿态参考；有 `action_previsualization` 动作时刻时也走这一层，动作时刻不由单张线稿覆盖。明确声明动作时刻或关键帧时，默认调用返回 `REQUIRE_STILL` 和对应 ID，由已授权的本地真实静帧流程承接，不自动调用云端。动作时刻是否预演按 `action_previsualization.status` 显式三态记录（`required` / `not_required` / `unresolved`；`not_required` 可不写 `reason`，缺失字段即不预演），不设固定关键帧数量；`unresolved` 不得进入编译、构建或生成。
- 静帧流程的候选数、--moment、--workers、--max-new、OOM 重试与局部恢复规则保持不变；默认串行提交，实测有提速时才 `--workers 2`。机器检查失败按错误码局部修复重跑，复用未受影响静帧。

**看片对账与职责分工**：分镜线稿与静帧不是交差或只供通过的凭证。看片时先问四件事：第一眼读到什么、和这一镜的导演功能是否一致；人物动作/表演/关系是否忠实于设计；相邻静帧之间是否有导演想要的状态或视觉推进；摄影位置/景别是否来自导演决策。诊断时按五类归因，不混为一谈：
- **设计问题**：原始构思存在缺陷，或设计本身无法被单帧成立、需要改动作/调度/机位/母题——向导演反馈，由导演修改母稿后再用 `--invalidate KEY` 只重做受影响镜头。
- **转译问题**：视觉描述没有准确表达设计——重写该镜视觉描述并局部重渲。
- **模型能力问题**：提示词正确，但模型无法可靠实现（如复杂手部动作）——不无限修改提示词，记录能力边界并向导演说明，改选模型可实现的替代表现或由导演调整设计。
- **参考冲突**：输入参考互相矛盾——回查参考权责与实际绑定，消除冲突后再重做。
- **随机生成偏差**：设计与输入均合理，本次结果偏离设计——保持参数重抽或换种子即可，不算设计或转译错误。

IMAGE_GEN 不越权改导演设计，也不用随机重抽或堆提示词掩盖设计、转译问题。

**把导演设计写成可画的静帧**：静帧提示词是对导演设计的视觉转译，不是重新导演。用正向、可见的物理描述替代“不看镜头”“不高于头顶”这类否定句；动作、摄影、情绪、空间与连续性等维度按上方能力按需细化到模型能理解的程度即可（不逐项填满），不再重复扩写导演已经定下的意图。承担叙事或母题功能的道具、服饰与标识写明当前构图中的位置、可见范围与外观依据；参考图中的世界内文字（门牌、招牌）用形状和方位锚定，不逐字重打。发丝、衣袖和裙摆的运动按身体动力、惯性、环境风向与摄影视角描述，不指定机械的屏幕方向。只写当前画面可见或会被带入后续的连续性事实，不逐镜复述无关道具与机位；双人同框写清当前空间关系、左右位置与动作方向，让模型不重新分配角色。鞋袜等会进入画面的外观事实必须清晰，跨镜保持一致。

**第三层：H3 视频输入（仅显式绑定）**
- 默认没有任何分镜进入 H3。只有导演对某个选中序列完成必要性确认并在 `task/reference-map.json` 显式写入绑定后，才把它记为 `role: camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]` 的软参考并限定到对应 Job；编译进实际 `<Picture N>` 槽位后，在 `prompts/job*.md` 的 `subject_definitions`、`retention_analysis` 与对应 `[Shot N]` 按 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)「H3 输入：显式选择才绑定」写齐固定声明块，写明 `cinematic multi-panel storyboard and camera-blocking reference only` 及实际 Picture 号：只取跨格人物空间关系、镜头顺序与构图变化、摄影机位置/运动方向与意图、人物调度与跨格承接，禁止继承黑白线稿画风、铅笔/墨线、纸张、分格、边框、编号、箭头与标注色；鞋履/服装/身份等与权威参考冲突时逐镜写覆盖句。实际镜头顺序、时间、运镜、动作与切镜复用导演 `panels[]` 与 Shot 时间轴编译进提示词，不另写冲突设计。未绑定的分镜只用于导演审阅，不占 Picture 槽。映射规则见 [h3-multimodal-prompt](skills/h3-multimodal-prompt/SKILL.md) 与 [reference-mapper](skills/reference-mapper/SKILL.md)。
- 原视频按职责绑定为 Video reference，真实关键帧单独绑定，二者不冒充线稿；最终 H3 请求的 Picture 顺序与用途必须能从 `reference-map.json` 和编译结果对上。Tela 生成的 `request_evidence` 必须能核对被显式绑定的线稿图片确已进入本次输入，不能只看目录里存在线稿；未绑定任何线稿时不得凭空声明线稿参考。

## 无限画布、交互选图与局部返修

`canvas` 从当前 `project.json`、预演包、候选图和最新 `pack.json` 生成一份自包含本地 HTML，不调用模型、不改工程状态、不签发任何回执，也不承担流程控制；它只是只读查看与反馈入口。打开后可按 Segment/Job 查看全部计划镜头（缺图镜头也保留占位），拖动画布平移、滚轮缩放、点击卡片在右侧查看镜头时间/状态/提示词锚点/对账问题，比较同一镜头的多个候选图并选择，标记局部返修并填写意见；顶部导出 `storyboard-selection.json`。

```text
python scripts/h3av.py image --project P canvas
python scripts/h3av.py image --project P apply-selection --selection SELECTION.json
python scripts/h3av.py image --project P preview --source still --execute --invalidate SEG01-shot03
```

- `canvas` 默认写到 `P/previews/storyboard/review/storyboard-canvas.html`，可用 `--out`、`--pack` 指定。HTML 中的图片路径相对该 HTML 所在地解析，移动 HTML 后重新生成。
- `apply-selection` 只接受导出文件中 `decision=select|rework|keep` 的条目：`select` 校验候选文件名、渲染回执与图片哈希后更新对应 `preview-run.json` 的 `selected_candidate`；`rework` 把镜头键与备注写入 `P/previews/storyboard/review/rework.json`；`keep` 跳过。候选被删除、路径越界或哈希不符会报错，不修改回执。
- 选完候选后重新运行 `preview --source still --execute` 以拼版新板；标记返修的镜头按返回的 `rerender_hint` 将键传给 `preview --source still --execute --invalidate KEY`（可重复）局部重渲、自动拼版并重新登记。局部返修不重置其他有效静帧，机器检查通过后自动更新回执，不等待人工确认；用户随时可查看新拼版，未提出修改时继续使用当前有效设计。`rework.json` 只是待返修记录，不参与机器检查或最终验收。

## 局部恢复

同一来源重入 preview 复用有效静帧。改分页用 `--per-page`，要看接缝加 `--continuity-board`。旧版或自定义目录仍支持逐步执行，D、R、B 为 P/previews/storyboard 下的草稿、渲染、拼版目录。prepare 和 pack 使用新目录。

```text
python scripts/h3av.py image --project P --out-dir D prepare --shot all --moment hero
python scripts/h3av.py image --project P --out-dir R render-all --draft D --dry-run --resume
python scripts/h3av.py image --project P --out-dir R render-all --draft D --resume
python scripts/h3av.py image --project P --out-dir B pack --draft D --renders R
```

按需用 render-all 的 `--jobs`、`--include-dependencies`、`--invalidate`。单帧精调查 render，离线排版查 grid，手工拼图不能替代工程机器检查与自动登记。

## 异常

环境或节点缺失查 [ComfyUI 安装](COMFYUI_SETUP_GUIDE.md)。容量冲突回查实际参考权责；回执过期先定位源数据再恢复。保留失败诊断，不能用占位图、删参考或手改回执放行。
