# Full Context Injection + Whole-Unit Creation（完整上下文注入与整体创作）

> 阶段检查由 `task advance` 执行。艺术判断与验收见[审核政策](../../REVIEW_POLICY.md)。

适用四条执行路线（dance / drama / motion_transfer / galgame）。优先级高于各业务内部流程；任何分段写作都不得绕过。

**故事开发是这四条路线的上游，不是第五条执行路线。** 它同样遵守整体创作：先把一个故事、一季人物弧或一条完整路线写成立，再按小说/短剧剧本/Galgame 节点拆分；故事开发不写 `project.json`，不列 Scene/Shot/Job，不写 H3 提示词，也不另建 Canon 或 route_graph。规范见 `skills/story-developer/SKILL.md`。

**“完整”指完整创作单位与当前任务必需来源，不要求把所有业务资料或所有知识库同时塞进上下文。** 读取范围、截断续读与可核对证据统一按 `references/agent-knowledge-use-protocol.md`；工具截断时先续读，覆盖完成前不得标为完成。v2 读本路线核心 Skill 与适用原文不等于通读整个仓库，其他业务 Skill、案例与知识库按任务条件加载。

### 一之一、阶段必要性与交互授权正交

**“全自动 / 无人值守 / 不要打断 / 直接做完”只改变交互，不改变阶段。** 它取消的是逐步等待用户回答，不是故事开发、导演设计、评审或其他上游阶段。全自动的正确含义是 AI 把完整流程跑完，不是 AI 自行决定哪些流程可以省略。

- 故事种子、一句话创意、人物素材或不完整剧情，仍必须先完成 `story-developer`；没有完整故事包，不得直接进入 `drama-director`。交互模式由用户确认，无人值守模式由 AI 自决并记录。
- 无人值守时，关键问题由 AI 自答并记录假设、取舍、风险；`user_confirmation` 保持 `not_obtained`，不得伪装成用户确认。
- 角色图、设定图、场景图是视觉素材，不是故事方案；数量再多也不替代故事方向、人物关系、冲突设计与剧情结构。
- 导演收到只有一句话和角色素材时，先检查 `story/00-package.md` 或完整剧本；缺失就退回故事开发，不自行补写。

**流程执行记录（规则 D）**：故事阶段在 `story/00-package.md` 记录阶段是否触发、原因、输入素材、上游产物、实际 Skill、输出文件、决策依据与跳过依据；执行工程在 `task/common/decisions.jsonl` 追加重大取舍。最终文件存在，不等于对应阶段真的执行过；验收时先看路由记录，再看产物。

## 一、核心要求

1. 先确定完整创作单位。阶段模式用 reading plan 确定当下必需资料，用 reading page 续读原文。先完成全片音乐、剧情或多源动作分析与统一设计，再逐 Job 编译。

2. 按阶段使用并保留**本创作单元的全部必要物料**的定位（文本、图、视频、音频、角色场景资产、知识库条目、历史上下文）。
3. 一开始掌握完整创作目标；仅在确需构建/执行时掌握实际引擎、工作流、槽位、时长、帧数、资源。已有工程可读取实际约束，纯设计/提示词不强制探测。
4. 先完成整个单元的理解、规划、设计与评审。
5. 完整产物形成后，再生成全部执行任务；提示词正文仍按「渐进式创作」逐 Job 独立成文，批量保存、切分与编译不等于批量套写正文。
6. 分割阶段只允许执行适配，不允许重新创作。
7. 整体设计与局部任务分别验收。
8. 各路线保留自己的专业知识、数据结构与执行方式——不把舞蹈流程套给短剧，也不把 15 秒套给整集。

权责边界不变：**脚本只检查结构与配置，艺术判断归 AI 与评审**。

### 创作职责分层（不是四份必交文件）

- **L1 自然语言艺术母稿**：剧本、人物表演、摄影、剪辑、声音与整体艺术构思，由 AI 自由创作。
- **L2 关键能力决策**：镜头组织、连续性与转场、开场画面生成、首尾帧与预演、参考资产与权责、专项生成能力、音乐与声音路线、提示词控制方式（`task advance` 的 `CAP01`–`CAP08`）；AI 主动比较并落实到设计，不新增八个必填字段，简单镜头不必过度展开，复杂打斗/多人调度/融合式 MV 必须认真比较。
- **L3 原生提示词**：承担完整艺术表达与高密度动作/时间/因果/控制信息；删掉艺术 JSON 不能反过来简化提示词，也不设统一字数或每秒密度指标，慢镜头、静止与留白同样可以高质量。
- **L4 最小执行合同**：只保留真实媒体生成、绑定、计算、调度与交付需要的执行事实；文字姿态继承、艺术理由、评分与心理描述不进入执行合同。

四层是职责划分，可在宿主上下文完成，不是四个强制流程阶段或四份必须落盘的文件。Python 只做机械编译与校验，不补写艺术动作、不代选美学方案。

**关键能力决策分层**：整片级先定创作与能力路线；场景/乐句/动作段落级按需决定局部组织、连接、专项能力与声音节奏；镜头级只在需要时选择开场、尾帧、预演、参考、专项与提示词策略；Generation Unit / Job / Window 等生产层只负责忠实执行，不重做艺术决策。能沿用上级决定就不重复记录；候选方案可比较适配度但无阈值、无评分表要求；Provider 不支持的能力直接标不可用。详见[导演主权 §0.3](director-sovereignty.md#03-关键能力决策门禁critical-capability-decision-gate)。

### 整片十维、全局关系与设计顺序（先于任何 Job 拆分）

**先发现作品，再经营十维。** 整片设计不是把用户明示的内容分派给十个专业部门。定稿前按[创作访谈协议](../../references/creator-interview-protocol.md) §2A.2 做一次创意机会探索：当前方案是不是只是类型惯例下可预期的组合？作品还能表达什么，是否存在能借用的跨领域机制或现有能力打开的新观看方式？如果现有极简、重复、非叙事方向已经成立，保留它，不为新奇而加戏。选中的构思先写进导演母稿的核心创作判断，再由十维落实；不要把构思只留在分析、聊天或提案里。

在进入具体 Job 编排前，导演在唯一艺术权威 `task/director-manuscript.md` 里想清楚十个思考维度（结构化执行事实才写进 `drama-plan.json` / `storyboard.json` 对应字段，机器可读创作方向与表演事件写进 `reference-map.json` 的 `creative_direction`）。**这是导演思考维度，不是十个必填段落或十份 JSON**；作品不需要的维度可以不写：

| 设计维度 | 核心问题 |
|---|---|
| 作品表达 | 希望观众获得什么体验 |
| 内容结构 | 内容如何展开、变化、结束 |
| 人物设计 | 人物是谁，具有怎样的行为逻辑 |
| 动作设计 | 动作如何发展并产生表现力 |
| 摄影设计 | 摄像机如何参与内容表达 |
| 美术设计 | 如何建立统一的视觉世界 |
| 声音设计 | 如何通过听觉增强作品 |
| 剪辑设计 | 不同画面之间如何产生关系 |
| 连续性设计 | 跨镜头、跨场景、跨集如何保持一致 |
| 技术实现 | 如何利用现有能力可靠实现 |

整片不是逐个生成孤立镜头再拼接。设计时主动检查全局关系：前一镜为后一镜提供了什么、后一镜是否发展了已有内容、相邻镜是否无意义重复、人物状态是否合理变化、摄影变化是否有表达目的、视觉元素能否形成呼应、声音能否跨镜头建立联系、是否存在更自然的剪辑位置、结尾是否符合本次表达意图。允许重复、长镜头、静止、留白、反高潮和非叙事作品。

**顺序铁律（Shot-First Production，镜头优先生产）**：`整片作品与剪辑语言设计 → Scene（艺术段落/场次） → Shot（导演镜头与真实切点） → 物理连续性判断与生成路线选择 → Generation Unit（素材生产单元） / Job（执行任务） / Window（计算窗口） → 素材选用区间（Editorial Clip）与 Final Timeline 剪辑交付`。通用权威细则见[生成连续性政策](../../references/generation-continuity-policy.md) §0。
- **Shot 是艺术单位，Generation Unit 是素材生产单位，Window 是模型计算单位，Final Timeline 是剪辑交付单位。** 不再以 5 秒、8 秒、15 秒 SEG 为创作起点再往里面塞镜头；H3 约 5 秒高遵循度经验、模型单窗最大时长、显存容量与窗口网格属于实现阶段的约束与手段，不能反过来支配镜头结构。
- **默认按独立摄影镜头分别生成素材，再由精确剪辑形成成片**；从脚部连续移动到面部这类真实连续轨迹保持为一个连续 Shot 并用真实连续机制生成，而脚部特写直接切到面部特写就是两个独立镜头。模型原生多镜头（如 Tela `multi_shot` / `--shots`）保留为导演在确有整体组织优势时主动选择的路线，不作为默认把多个独立镜头合并进一个 Job 的理由。
- **生成素材时长不等于最终成片镜头时长**：一个 0.3–0.5 秒的闪镜可以从约 2.5 秒完整运动素材中截取最佳区间（`h3av edit` 按帧选区）；一个长镜头可以跨越多个生成单元或 Job 保持同一 Shot 身份，一个生成素材也可以产出多个成片镜头。
- 技术条件确实装不下设计时，先换实现方式（窗口化、续接、物理分段素材+剪辑、参考控制等），尽量保留原始表达目的；只有导演主动做剪辑决定时才把长动作拆成真正的多个 Shot，绝不为迎合固定窗口破坏动作或剧情。

### 四类作用阶段下的连续 / 状态控制机制（实现方式，不决定镜头结构）

详细认知框架、三案例与组合边界见 `references/generation-continuity-policy.md`（§1、§3–§5、§7）。**窗口化属于生成过程内部连续，Extend / AddGuide 属于已有媒体条件后续生成**：前者面向整段已预先设计完的 Plan-first 镜头，后者面向先看前段实际出片再设计后段的 Generate-and-refine 迭代；它们不是简单的技术替代关系，也没有谁淘汰谁：

| 机制（实现入口） | 作用阶段类别 | 实际职责 | 不做什么 |
|---|---|---|---|
| `single_pass` | 生成过程中的连续性（Intra-generation） | 单个窗口一次推理生成一个短镜头或独立镜头素材 | 不超过普通单窗时长承载长镜头（长镜头用窗口化或按镜头边界生成） |
| `windowed_long_video`（Tela Sliding Window / CF Context Windows） | 生成过程中的连续性（Intra-generation，Plan-first） | 同一 Job 内用重叠窗口分窗生成同一个预先规划的连续长镜头（Tela `17j+5` 网格由 `tools/tela_window_plan.py` 计算并编译逐窗局部提示词，CLI 通道；ComfyUI 由 `tools/cf_window_plan.py` 计算，Runner 把 `MiniMaxH3ContextWindows` 注入 `BasicGuider.model` 前并整段一份提示词；工程上限 600 秒） | 窗口边界不是剪辑点、不新增 Shot、不重置机位；不把跨任务分阶段反馈迭代硬塞进同 Job 窗口 |
| `tela_extend`（Tela Extend，含 `latent_extend: true` 潜空间直传） | 已有媒体条件下的后续生成（Media-conditioned，Generate-and-refine） | 导演基于前段实际出片迭代或按已有媒体继续延长同一无切镜镜头：默认把前段媒体尾部重编码为后段前缀；配 `latent_extend: true` 时源段 `--decode off` 产 `.latent.safetensors` 并 `tela decode`，后段 `--extend <latent>:overlap` 直接消费视频潜空间状态（Tela CLI 通道） | 不与首尾帧/Pins/分窗混用（当前 `extend_plan` 合同）；不等于跨 Job 同步音视频 AV latent 整体延续；不用于有真实导演切镜的两个镜头 |
| `addguide_chain`（CF AddGuide 视频条件链） | 已有媒体条件下的后续生成（Media-conditioned，Generate-and-refine） | ComfyUI 相邻无切镜同 `shot_id` Job 间把前段真实视频尾 22 帧加噪送入 `MiniMaxH3AddGuide` 条件链（接线与取帧/加噪按构建硬校验；不设总时长 >15s 人为门槛） | 不跨有真实切镜的镜头使用；与同 Job `windowed_long_video` 互斥；不是跨 Job 同步 AV latent 延续，本包不支持 `native_av_latent_continuation` |
| 首尾帧 / Pins（FL2VA、I2VA、L2VA、时间码关键帧） | 镜头状态约束（Keyframe-conditioned） | 锁定首帧、尾帧、首尾帧或指定时刻关键姿态（可单独用于任一独立镜头，也可按 §1.5 组合矩阵核实后与连续生成组合） | 不用文字时间码冒充硬条件；不假定所有 Provider 都允许与窗口或 Extend 叠加 |
| 独立镜头生成 | 每个独立导演 Shot 分别生成素材（素材时长可大于成片选用时长），后期按选用区间剪辑组合（各路线默认生产倾向；普通参考只做软一致性） | 独立生成不等于状态可任意重置；需要身份/服装/空间事实承接时按权责绑定，精确身体相位继承须走真实连续机制 |
| 首尾帧控制（FL2VA 等） | 对起点和/或终点画面有精确控制需求时提供硬锚定边界 | 只在设计明确要求时使用；不把普通参考图或线稿自动当首帧 |

### 局部上下文契约：Job / Shot 上下文必须保留的 8 项信息

按 Job 写提示词或局部返修时，不能只拿当前片段的孤立内容；必须能从现有上下文投影（`task.commands.dance_job` / `task.commands.drama_job`、或只读 `knowledge context --project P --job ID`，即 `dance_job_context` / `build_drama_job_context.build_context`，外层 `writing_context` 另附 `creative_brief`）直接读到以下 8 项与当前 Job 相关的信息。这复用现有投影，不新建项目记忆系统：

| 上下文内容 | 消费目的 | 舞蹈投影落点 | 短剧投影落点 |
|---|---|---|---|
| 整片艺术方向 | 保持视觉与表达统一 | 顶层 `director_manuscript.text`（母稿全文）、`job.director_intent`、`reference_media` | 写作上下文中的自然语言导演母稿/提示词；`direction_scope` 只带执行范围与 `director_intent`/`style_brief` |
| 当前段落作用 | 避免孤立设计 | `job.segment_id`、`job.design`（当前 Job 时间轴设计）、`context_refs` 的 storyboard 段落与母稿 | 自然语言导演母稿/提示词；Job context 不打包段落艺术散文 |
| 当前镜头设计 | 准确生成 | `job.design`（时间轴内 shots / 镜头 `performance_events`）、`job.shot_ids` | `shot_designs`（`shot_id`、场景起止、参考 ID）、`timeline`（不再转发 `beats`） |
| 前后镜头关系 | 保持剪辑与状态承接 | `job.neighbors`（相邻 Job 的设计与承接信息）、`adjacent_prompts`；完整原文由顶层 `context_refs` 给路径 | `adjacent_frames`（相邻镜 ID）；完整原文由顶层 `context_refs` 给路径 |
| 人物状态 | 保持身份、动作、服装与道具 | 相邻 `design` 与 `neighbors` 的承接字段；状态的艺术描述在母稿，实际输入以 `reference_media` 为准 | `world_state_intervals`、`visibility_intervals`、`appearance_state`（真实资产绑定）；不打包 `character_states` 艺术文本 |
| 音乐时间关系 | 保持动作与节奏 | `performance_audio.segment_cues`、`performance_audio.events`、`music_facts`、`job.design` 的镜头时间轴 | `audio_direction`（含音乐/音效事件时间）、`dialogue_lines`/`speech_windows` |
| 参考权责 | 避免模型输入竞争 | `job.design.reference_preview`、`job.design.reference_direction`、`reference_media` 与 `task/reference-map.json` | `picture_slots`、`picture_policy`、`voice_references`（真实模型输入以构建后 `reference-resolution.json` 与执行记录为准） |
| 用户关键决定 | 防止局部重新创作 | `director_intent` 锁定项与外层 `creative_brief`（`writing_context` 附加） | `user_contract.hard_constraints` / `creative_freedom` 与 `writing_context` 附加的 `creative_brief` |

局部提示词只把整片方向浓缩为与本 Job 相关的画面语言（光色、质感、人物状态、母题、承接约束），**不把“整片统一”写成与当前镜头无关的大段复述**；写词顺序仍是 母稿/整片方向 → 当前 Job 上下文 → 提示词，窗口编译（`tools/tela_window_plan.py`）只切分时间块，不丢原始时间轴语义、不重写动作设计。

### 双向创作上下文（Mandatory Creative Context）

路径可访问不等于上下文已加载。短剧与舞蹈 Job 上下文顶层都提供 `director_manuscript.text`（母稿全文）、`music_facts`（当前 Job 时间/乐句对应的音乐分析事实，仅作理解与导演取舍参考）、`reference_media` 与 `context_refs`（`current`、`previous`、`next` 最新完整 `prompt_text`、`ordered_jobs`、`authorities`、`read_rule`）。`prompts/prompts-master.md` 中已完成的 Job 块优先于可能过期的独立提示词文件；`prompt_source` 标明来源，`prompt_file_differs=true` 表示独立文件落后于母文件，不要继承旧正文。`neighbor_context` / `adjacent_prompts` 同样内联相邻提示词全文与设计；`ordered_jobs` 保持轻量路径索引用于主动定位非连续关联段落。Python 只返回原文与项目内路径/存在性事实，不判断艺术关联，也不摘要或截断提示词正文。

1. **默认连续窗口**：编写、修改或重设计当前 Job 前，读 `previous` 与 `next`（初始默认 `N=3`）。可在取上下文时传 `--before/--after` 或直接根据 `ordered_jobs` 扩大范围；完整对话、连续打斗、长镜头、舞句或情绪升级可按导演决策扩到完整段落，N 不是上限。该范围按作品实际播放顺序，而不是文件名排序或生成完成顺序。
2. **读完整原文**：已存在的提示词按 `prompt_path` 读取完整正文，不只依赖 `summary`、`handoff`、`shot_id`、`neighbors` 或任何截断摘录。已在当前会话完整掌握且文件未变化的原文可直接使用；已修改则重读。
3. **缺失文件正常**：后续/前序提示词尚未编写时读 `design_refs` 指向的导演母稿或计划设计，不报错、不提前生成占位提示词。已登记存在的路径无法读取时明确报告路径问题。
4. **非连续艺术关联**：除连续窗口外，AI 主动识别伏笔、Setup/Payoff、Callback、反转、母题（视觉/动作/音乐）、人物弧线、空间召回、声音呼应、开场—结尾呼应和反差；按 `ordered_jobs` 定位并读取任意相关段完整原文，不受连续窗口限制。关系权威是导演母稿，不新增 `related` 必填字段、伏笔数据库或关系评分器。
5. **为整体回改**：设计当前镜头时综合前序已经表达的内容、当前段任务与后续艺术目标；必要时反向修改已写提示词，不因“前面已经写完”而牺牲整片。允许有意重复、反差、跳切、母题回归和留白，上下文支持判断而非机械继承。
6. **执行隔离**：`context_refs` 只给写词 AI 使用；H3 只接收当前 Job 独立、自足的原生提示词和实际绑定参考素材，不得拼接相邻提示词或路径元数据。
7. **禁止工程化证明**：不新增摘要缓存、阅读回执、独立审核阶段、评分脚本或上下文正文副本；不要求提前写后续提示词。验收看 AI 实际收到路径、实际读取原文与最终提示词的艺术关系，不只看 JSON 字段是否存在。
8. **参考资产按需视觉查看，成片按需看，不是读路径；音乐事实只是参考**：`reference_media` 给出当前有效参考资产的槽位、权责、路径与存在性，不等于已看图。整片设计阶段首次查看相关参考资产，建立人物、服装、场景、道具与视觉风格认知；后续 Job 使用相同且未变化的参考图默认继承已有视觉认知，不强制重复读取。新增、换绑、修改、特殊构图/身份服装冲突、细节设计或上下文中断时按需重看相关图片；实际生成视频按连续性、质量分析和创作反馈需要查看。参考图底色、景别、站姿是否影响构图由导演判断，不凭文件名或 `role` 推断，也不把单张参考图的条件写成全局禁令；不把图片读取次数当质量证据。AI 的视觉上下文复用不改变 H3 每次生成按实际绑定传入参考资产。`music_facts` 只帮助理解风格、律动、乐句、演唱与能量反差，不是逐项写入提示词的执行指令；节奏与提示词时间精度由导演按作品决定（可逐拍、可乐句级或混合），提示词把导演设计的舞蹈、表演、摄影、美术、灯光、特效与相应关键事件完整表达，不无取舍地搬运分析表；LoRA 是生成阶段辅助能力，不改变导演与提示词职责（见 [mv-directing §2B](mv-directing.md)）。真实连续或状态承接只有在当前镜头确实需要时才绑定前序生成媒体；艺术认知的继承不等于绑定前序尾帧。

### 渐进式创作：整片优先，逐 Job 独立成文（Progressive Authoring）

**先规划整片，不等于一次输出全部提示词。** 整片设计解决整体性；渐进式创作解决单段质量、上下文利用与长任务认知退化。两者同时成立。

**创作粒度（硬要求，不新增门禁）**：AI 每次只集中完成当前一个 Job 的导演设计与完整提示词。固定循环：

`读取上下文（母稿、当前 Job、前后邻域原文、音乐事实、按需查看的参考图/成片、按问题检索的专业知识） → 独立创作当前 Job → 落笔启发式自检并直接修正 → 保存/追加当前 Job 完整提示词 → 恢复下一 Job 上下文 → 继续`

- **禁止**为了节省调用、缩短时间或快速过检查，一次性批量构思全部 Job 正文再通过 Python/数据表拆分；禁止用统一动作、摄影、构图模板替换不同 Job，禁止前几个详细、后面逐渐缩水。Python 可以批量保存、编译、调度**已经逐 Job 独立完成**的提示词，不代写艺术正文。
- **两种合法文件组织**：方式 A，每完成一个 Job 写独立文件；方式 B，逐 Job 追加到统一母文件 `prompts/prompts-master.md`（每个 Job 前用独占行 `<!-- JOB: <job_id> -->` 标记边界），全部完成后由确定性命令 `python scripts/h3av.py task split-prompts <工程>` 按声明路径切分为 `prompts/jobNN.md` / `prompts/segNN*.md`。`--check` 只核对，`--force` 才允许覆盖内容不同的既有文件；母文件必须完整覆盖所有已声明 Job 才切分。`prompts-master.md` 只是创作记忆容器，构建/门禁不把它当执行提示词，也**不是**已退役的 `task/master-prompt.md`。追加必须对应一次独立的 AI 创作，不能先批量写完再分次写入。
- **主动继承优秀设计，而非复制模板**：进入新段落/Job 前，主动恢复并读取已完成正式产物中的用户要求、整片母稿、已建立视觉语言、优秀摄影/动作/调度/音乐关系、有效能力选择、已修正的错误与已设计伏笔。优秀设计可以被继承、深化、变奏、对照或有目的地打破；上下文压缩、跨会话或暂停恢复时优先重读正式产物，不依赖模糊记忆，不新增艺术记忆 JSON、摘要文件或回执。
- **三种继承分开**：艺术认知继承默认发生；设计关系（人物状态、空间、母题、剪辑关系）按作品需要继承或有目的地反差；实际生成状态只在本镜确实需要连续画面/动作匹配/空间一致性时绑定前序媒体。独立硬切仍继承艺术认知，但不必继承实际帧状态。
- **动态知识发现贯穿全程**：不是整片开始时检索一次。每进入新段落/Job，按当前创作问题、隐含难点、设计缺口与潜在机会继续检索/关系发现专业知识与模型能力，再判断哪些真正改变本镜设计；复用现有向量检索与知识入口。
- **逐 Job 启发式自检**：每个 Job 完成后自动检查是否利用了前序优秀设计、是否遗漏用户要求、是否模板化/简化、是否与前后形成有效关系、是否有更合适的专业方法或能力、正文是否准确落实导演设计；发现问题直接改当前提示词或回改母稿/相邻已写提示词，不只追加自检说明。无需用户逐段确认。
- **识别长任务退化（认知风险，不是评分项）**：上下文漂移、指令稀释、模板坍塌、创意疲劳、重复偏差、前面用过的知识逐渐消失、能力回退、复杂设计被压成抽象词、风格漂移、为快点完成而提前收工。AI 通过重读原文、重新检索知识与实际修改设计处理；证据看后续 Job 是否延续并发展前序认知，而不是读取次数或字数。

### 跨业务艺术结构：Creative Dramaturgy（导演认知，不是检查表）

整片设计先回答“观众如何被吸引、被建立什么期待、期待如何发展/改变/兑现，以及作品结束后留下什么”。下表是短剧、舞蹈/MV、Galgame 可共用的艺术能力语言；它整合已有 [视觉叙事](../../references/film-directing-knowledge/VISUAL-NARRATIVE.md)、[MV 导演](mv-directing.md)、[短片剧本写作](../../references/narrative/screenplay-writing.md) 和舞蹈编舞字段，**不是每部作品必填的 24 项，不新增艺术关系 JSON**：

| 艺术能力 | 短剧 | 舞蹈 / MV | Galgame（待专项源码审计） |
|---|---|---|---|
| Hook / Promise / Setup | 异常事件、冲突开场；台词/道具/行为埋因 | 标志性姿态、视觉冲击；动作种子与视觉符号 | 神秘事件、角色登场；道具/选项/隐藏信息 |
| Tension / Escalation / Information Gap | 人物交锋、信息释放与选择压力 | 音乐积累、动作蓄力；前后景/空间推进 | 选择压力、关系变化、路线信息差 |
| Misdirection / Reveal / Twist | 隐藏动机、真相公开、权力或认知反转 | 假动作、假高潮；灯光揭示、空间展开、节奏反差 | 不可靠叙述、隐藏路线、立场与路线真相 |
| Climax / Payoff / Anti-climax | 情绪爆发、关键选择、伏笔回收 | Drop、动作爆发/释放、动作与音乐同步；允许反高潮 | 关键选择及其后果；路线回收 |
| Motif / Repetition / Variation / Callback | 道具、构图、台词回扣（原句奉还） | 动作母题回归、变奏、开场—结尾呼应 | CG、音乐、场景、人物习惯、早期选项回收 |
| Breathing Space / Afterglow / Open Space | 沉默、反应、结尾画面 | 慢动作、收势、音乐尾音、留白 | 尾声、结局画面 |

同一能力在不同业务只取**可观察媒介**：舞蹈的伏笔不必是剧情，可以是一个未完成伸手动作在副歌才真正完成；视觉母题可在位置、尺度、颜色、归属、意义、缺席与反转中发展。导演在现有自然语言母稿（如 `drama-director-master.md`）写清关键艺术事件与段落位置（如“J08 埋下台词伏笔，J15 Callback 反转权力关系”），写词时通过 `context_refs` 读取对应原文即可，不另建 `foreshadowing-map.json`。

**强制思考，不强制采用**：设计阶段必须考虑艺术结构与观众体验，但允许导演选择无反转、无高潮、纯舞蹈、慢节奏、开放式结尾等；不得把上表变成配额、评分项或必填 Schema 字段。

## 一之二、执行能力事实与导演决策（Compiled Execution Context）

本节是 dance / drama / motion_transfer / galgame 四条路线共用的能力理解规则。技术字段结构只看 `references/compiled-execution-context.md`；本节只规定导演 AI 如何使用事实。

### 1. 快照何时读取

| 任务情况 | AI 的处理 |
|---|---|
| 已有工程，已固定引擎和实际工作流 | 只读采集当前工程快照，并在消费前 `revalidate()` |
| 新建工程，尚未产生实际工作流 | 先理解创作意图、抽取所需能力，再做任务能力匹配 |
| 只有图片/视频/歌词等设计素材，没有目标工程 | 不虚构执行能力，不探测引擎服务；先完成创作与能力需求 |
| 工程工作流尚未完成派生 | 只把候选方案标为待验证，不宣称已经可用 |

`compiled-execution-context/v1` 描述**当前工程事实**，不是包内默认模板的能力清单，也不是新建工程前的承诺。不能拿尚未创建的工作流冒充实际工程状态。

### 2. 四状态的导演行为

| 状态 | AI 必须做什么 |
|---|---|
| `available` | 可以考虑使用，但继续检查 `allowed` 与 `verification_level` |
| `available_after_derivation` | 先在工程副本完成派生，重新采集确认变为 `available` 后才可使用 |
| `unavailable` | 不再假设存在；重新设计实现方案，并说明画面损失 |
| `unknown` | 既不能当可用，也不能当不可用；先自行补事实、检查工程或重新采集 |

`unknown` 不是用户要处理的技术问题。AI 不得问用户“你有没有接好节点/槽位”，应先检查当前工程和可用派生方案。

### 3. `allowed` 独立判断

- `true`：政策许可已确认。
- `false`：政策明确禁止，技术上可用也不得采用。
- `null`：尚未得到明确许可，不能推断为 `true`。

`available + allowed=false` 与 `available + allowed=null` 都不能改写成 `unavailable`：前者是“能做但禁止”，后者是“能做但许可未确认”。禁止绕过政策，也禁止把政策问题伪装成技术缺失。

### 4. `verification_level` 不得夸大

| 等级 | 能证明什么 |
|---|---|
| `static_evidence` | 文件、节点、槽位、静态结构存在 |
| `runner_path_confirmed` | Runner 的输入映射与消费路径已核实 |
| `dry_run_confirmed` | 无模型执行或模拟提交通过 |
| `end_to_end_verified` | 有真实端到端执行证据 |

静态结构支持视频参考，不等于已经证明生成结果能复刻动作。对用户的承诺强度不得超过验证等级。

### 5. 工作流 scope 选择

> 每个 Segment、Scene、Job 必须使用自己实际对应的工作流事实。禁止把项目内不同工作流的能力取并集，禁止用其他工作流的可用性代替当前工作流的证据。

- Dance：每个 Segment 按实际工作流选择。
- Drama：每个 Job 按 Scene、Shot 与实际生成模式选择。
- Motion：每个迁移任务按源视频与目标执行工作流选择。

只有明确标为默认工作流、且该业务确实继承默认值时，才可使用默认 scope；无法唯一确定时返回 `unknown`。

### 6. 用户目标优先于技术实现

用户只表达想要的画面、动作、人物表现与镜头效果。AI 自行完成：动作/镜头/剪辑连续性分析、能力需求抽取、实现方式选择、必要的工作流派生、输入映射补全、能力复检、导演设计与执行配置对齐。

做不到时，必须说明实际画面损失；不得为了让工程通过检查而降低用户的创作要求。技术名、节点号、映射、槽位、Runner 路径和内部命令不进入用户选项。

### 7. 这不是新的创作门禁

快照只是事实输入，不是创作审批系统：

- 不要求 `snapshot PASS` 才能开始导演构思；
- 不允许脚本替代导演决定镜头和动作；
- 不允许能力不明就停止全部创作；
- 不允许静态检查不通过就强行改写导演设计。

脚本负责事实采集、验证、配置与执行；导演判断仍由 AI 完成。

## 二、四条执行路线与故事上游的完整创作单位

| 路线 | 完整创作单位 | 必要素材与适用知识（分阶段读取） | 完整设计后拆分 |
|---|---|---|---|
| 故事开发（上游，非执行路线） | 一个完整故事 / 一季人物弧 / 一条完整互动路线 | 创意协议、叙事写作指南、用户全部输入、原文事实与改编授权 | 故事方案 → 小说章节 / 短剧剧本 / Galgame 节点文本计划 |
| 舞蹈 | 整支音乐作品 | 六大专业 Skill、动作库原文（按需检索适用条目并回读原文，不默认整库加载）、摄影库、全部图/视频/音频 | 全片母稿 → N 段 H3 提示词 |
| 短剧 | 完整一集 | 导演/剧本/角色/场景/摄影/连续性/提示词 Skill；全集剧本与全部资产 | 全集母稿与剪辑结构 → 按独立导演镜头组织的生成任务（默认一 Shot 独立素材；连续长镜头走真实连续机制或窗口计划，不按时长上限定镜头数） |
| 动作迁移 | N 个源视频组成的完整动作序列 | 反推/动作机制/迁移/摄影 Skill；全部 N 个源视频与目标素材 | N 份反推 → 完整迁移与镜头切点方案 → 按真实动作连续性与镜头切点组织的生成任务（不按源视频文件个数机械 1:1 派生 Job） |
| Galgame | 合理长度的完整剧情单元（章/弧） | 导演/剧本/资产/分支/视觉一致性/引擎 Skill；完整故事上下文与资产 | 剧情与资源设计（`story-master.json`，分支图内嵌）→ Scene / CG / 对白 / 分支任务 |

机器可读版本：`core/quality/route-units.json`（每条路线的 unit、必备 Skill、必备物料、必备设计产物、母稿路径、交付目录）。

## 三、creative_context_manifest（统一结构，按路线配置）

写进 `task/creative_context.json`；它是 AI 自己的上下文记录，不是开工许可证，也没有任何脚本按它签发创作许可。产物合同检查器（`tools/check_deliverables.py`）会读取它做对账：AI 自报的部分（看过、听过、读过）按哈希与登记核对，可确定的信息（素材路径、哈希）允许由脚本回写，AI 不重复维护。

```yaml
creative_context_manifest:
  route: dance | drama | motion_transfer | galgame
  unit: 本单元标识（整支曲 / 第几集 / 哪组源视频 / 哪一章）

  skills:      # 旧版全文记录示例。阶段来源和分页片段不能记作 read: full
    - skill_id: dance-director
      path: skills/dance-director/SKILL.md
      sha256: ...
      total_lines: ...
      read: full

  materials:   # 按路线配置；图要 inspected + what_i_saw，音频要 listened + what_i_heard
    images: [{path, sha256, inspected: true, what_i_saw: ...}]
    audio: {path, sha256, listened: true, what_i_heard: ...}
    script: {path, sha256}
    characters: []
    locations: []
    source_videos: [{path, sha256, inspected: true}]
    cuts_manifest: {path, sha256}
    lyrics: {path, sha256}
    lyric_analysis: {path, sha256}
    user_constraints: [{text, source: user_message}]

  execution:   # 唯一位置：顶层。engine / workflow(path+sha256) / capabilities 必须可核验
    engine: VERIFIED
    workflow: {path, sha256}
    capabilities: []

  design:      # 按 route-units.json 要求的产物
    director_manuscript: {path, sha256}
    storyboard: {path, sha256}

  delivery:
    prompts: prompts/
    expected_count: 19
    version: ...
```

状态必须来自真实读取与检查记录：`LOADED_FULL` 要能和磁盘哈希、行数对上；`VISUALLY_INSPECTED` 要写清看见什么；`VERIFIED` 要指向实际工作流图。AI 不许自己勾选。

这些记录用于流程对账，**不是画面禁令**：用户要求放开创作（换景、加道具、加天体、改调色、加特效）就按用户意图执行，不拿记录或参考图去卡创作。

## 四、动作迁移：先全量反推，再整体迁移

动作迁移不是"先创作一套新内容"，而是**先把 N 个源视频完整反推，再把反推出的动作序列整体迁移到目标人物**。

- 禁止 `反推 Video1 → 迁移 Video1 → 反推 Video2`；必须先完成 N 份反推，再联合分析。
- 三层分工：**源视频反推**（原片做了什么）→ **全局迁移设计**（整套动作怎么落到目标人物）→ **执行提示词**（引擎逐段怎么跑）。三者不得互相充当权威源。
- 联合分析要建立完整动作时间线、跨视频连续动作、重复与变化、上一段出口与下一段入口、统一动作链与摄影关系；源视频本身没有连续关系时，按各自独立边界处理，不强行拼成一支舞。
- 引擎能力必须在设计之前确定：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2`，上游 `VHS_LoadVideo` 把视频解码成帧序列；默认工作流加载节点 `mode=4` bypass，必须在派生工作流启用、接线并验证后才算可用，不能在可用时误降级；Tela 有 `ref_video_N` 原生槽，一条 guide/任务即可，N 个任务逐个换 guide，不等于整个项目只能反推一条源视频。两者输入机制不同，不宣称完全等价。
- 产物分工：`references/`（源视频清单、目标人物映射、执行能力）· `reverse-engineering/`（逐视频结构化证据 JSON）· `master/`（动作序列、迁移方案、连续性）· `prompts/`（迁移提示词）· `review/`（源动作忠实度、序列连续性）。

## 五、正式链（每条路线同构，内容按业务替换）

1. 注入（第二节 + 第三节）。
2. 本单元证据分析：舞蹈=音乐与歌词；短剧=剧情与人物弧；迁移=N 份反推；Galgame=故事与分支。
3. 本单元设计产物（每份都有 schema 与合同脚本，见 `route-units.json` 的 `plan_contracts`）：
   - 舞蹈 `task/director-manuscript.md`（唯一艺术权威：整支 MV 的视觉命题、身体动作与镜头/剪辑语法整合写作）+ `task/storyboard.json`（`storyboard/v2` 最小执行合同：镜头时间轴与执行事实）+ `task/reference-map.json` 的 `creative_direction`（机器可读创作方向、表演事件与参考权责）；
   - **舞蹈的动作与镜头是共同设计的**：编排与分镜在同一次推演里互相修改，不是「先编完舞再配摄像机」。**Shot Timeline 独立于执行素材时间轴**：镜头是导演单位，默认一个独立镜头对应一份独立生成的素材任务（Segment 可作为单个运动素材容器，成片镜头时长通过 `edit` 选区决定）；只有连续长镜头或导演主动选择原生多镜头时，一个生成 Job 才对应多个镜头，一个镜头也可以跨过多个 Job（`continued_from` / `continues_as`）。编译提示词时只做映射，不重新设计镜头。
   - 短剧 `task/drama/drama-plan.json`（drama-director-plan/v2）；
   - 迁移 `master/motion-sequence.json` + `master/transfer-plan.json`；
   - Galgame `task/galgame/story-master.json`（galgame-story-master/v1，分支图内嵌在 `route_graph`，不另立第二份分支表）。
4. 设计自检（建议）：跑 `dance-quality-system/check_composition.py` 或对应 schema 校验，把报告当事实清单；AI 判断后继续，**不需要 PASS 才写母稿**。
5. 母稿：在设计基础上一次性写完，属于同一支作品、同一套构思，不另起炉灶。舞蹈路线的母稿与分段提示词由 AI 做**整合写作**（把动作、音乐、人物、环境、摄影融合成连贯表达），不是把执行 JSON 条目原文机械拼接；短剧路线的母稿同样由导演一次写成，`drama-plan.json` 只承载执行事实，编译不重写母稿、不等待 approved。
6. 先确定观众看到的连续表演或切镜，再拆分执行。各执行路线（舞蹈、短剧、动作迁移/翻拍）默认让**独立摄影镜头对应独立生成的素材**，再用精确剪辑形成 Final Timeline；短剧默认一个 Job 只覆盖一个 Shot，舞蹈与迁移路线同样以独立镜头素材生成作为默认倾向。原生多镜头能力按路线核实真实接线后，仅在导演判断其有明确优势时主动采用；连续长镜头可跨窗口或多个 Job。按动作相位、焦点和声音区分续镜与重置，交付时长按实际选用帧和成片时钟核算（使用 `h3av edit` 时以 `edit-plan.json` 选用的 `in_frame`/`out_frame` 与成片帧数为准）。
7. 按 [审核协议](review-protocol.md) 复核。提示词格式、独立性和艺术结论分别核对，所需审核缺失或未验证就停在当前阶段。
8. 执行；执行失败单独记录，不许拿 `BUILD OK` 反证内容质量。

## 六、批量完整性（防新旧混版）

母稿与每份执行产物都带同一个 `version:`；段数、段号、时长必须与切片/镜头表一致；任一缺失或漏写，`tools/final_format.py` 报出位置，由 AI 修正后继续，**不判定整批作品失败**。

## 七、三个阶段，创作前置只做合同检查

1. **创作**：完整注入 → 证据分析 → 设计 → 母稿 → 拆分。全程不跑脚本、不等 PASS；设计好坏由导演判断。
2. **阶段门禁**：设计产物写完跑 `python scripts/h3av.py check --stage design`，全部产物写完跑 `--stage prompts`；合同层查存在/数量/命名，格式层查 JSON、字段族、段号、时间码、标签、命名与版本一致性；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成，不评价内容。
3. **执行**：真正提交生成前由 `runner/run_all.py --check` 检查工作流、输入槽、文件、模型与硬件；缺条件就反馈，不回头修改导演创作。

流水线门槛以 `check` 的当前分维度结果为准；历史记录文件不参与放行。

