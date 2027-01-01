# 短剧导演 — episode-workflow

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。短剧正式视觉资产按 `IMAGE_GEN.md` 与 `AGENT_ROUTE_GUIDE.md` 的 scope 边界执行，不替代计划或批准，也不自动升格为视频输入；创作确认与生成授权分开。


# drama-director —— AI 原生短剧导演（AI-Native Drama Director）

## 分集交付

建项传 `--episodes N` 自动写入 project.manifest.json 的 series.episode_count，可用 episode_range 指定全剧内的连续范围。task/common/series-bible.json 统一人物关系、服装版本、场景布局与道具来源。全剧共享一个 task/drama/drama-plan.json，各 Scene 写 episode_id（EP01、EP02…），Scene 和 Job 编号全剧唯一。相邻集的知情、承诺等剧情事实连续写进自然语言导演母稿和提示词；不再用 `ending_state.continuity` / `starting_state.continuity` 等 JSON 字段对账，也不写 `discontinuity_reason` 艺术理由字段。跨集与跨场的剧情、伤势、服装、道具归属和知情状态连续写进自然语言导演母稿与 H3 原生提示词；只有需要真实视觉状态参考图时，才在最小 `blocking.state_timeline` 快照里登记稳定状态资产 id。跳时/换景由 Job 的 `continuity_mode` 表达真实执行边界。

### 跨场状态

**先沿剧情安排变化，再沿放映顺序设计镜头。** 先从剧本找出哪件事改变了谁、哪件东西，变化影响哪次行动，什么时候才解除。没写明的创作取舍由导演在分镜前决定，不能为了下一镜好拍就重置。角色和道具的固定特征、可用版本沿用系列圣经与资产库，发生时间和结果只落在现有场次里。

例如甲左臂被划伤、右手握断剑。先决定伤口在哪、能否抬臂、剑何时断、碎片落在哪。雨夜换衣只改变服装，下一场包扎时让甲避开左臂受力，乙从甲右手接过断剑。若交接关系是线索，切点让观众看清谁松手、谁接住；若刻意隐瞒，下一次揭示时仍由乙拿着断剑。提前准备破袖、换装后露出的绷带、断剑版本，决定各在哪一镜首次可见。伤势影响表演，即使这镜没拍到伤口也延续。无需为每项变化加特写。

**自然语言承载剧情与表演状态，JSON 只承载视觉资产绑定。** 角色伤势、服装、道具归属、信息差和情绪残留由导演写在母稿与对应原生提示词中，每镜开场与动作过程自己写清（动作按剧本级“人物做什么”写，不套动作链；持物必须写清随手动还是落到哪个支撑面/交给谁），不把位置/姿态/朝向/支撑/眼神/表情/持有关系改写成 `blocking.state_timeline` 文字快照，也没有 `inherit_persistent_state` 自动展开。

- 只有某个稳定视觉版本（伤妆、换装、断剑等）必须作为真实参考图进入模型时，才在资产库登记稳定状态资产，并在生效的 `blocking.state_timeline` 快照里写 `state_id`、`at`、角色 `appearance_state_asset_ids` 与道具 `visual_state_asset_id`。快照只定义资产生效时间窗，不读位置/姿态/事件理由。
- 需要模型看到的正式版本，按生效区间限定 reference-map 作用域，直接绑定版本图，或在真实关键帧的 `state_asset_ids` 中列出它确实呈现的版本。编译后看 Job 上下文 `appearance_state_bindings`，`unbound_asset_ids` 非空表示模型实际收不到该状态，必须补真实绑定或关键帧状态资产，不能用提示词或旧图代替。
- 动作宫格和上一镜截图不能替代正式状态版本；槽位不足时用真实合成关键帧或分开生成。独立 Job 没有真实续接机制时，由导演设计标准影视转场，下一段自足建立第一帧。
- 变更上游后沿同一实体复核到下一次明确变化，重做受影响的正式视觉资产和片段。看片对照变化前、变化瞬间、再出场首帧与动作完成帧，检查左右手、伤侧、血迹、破损、持有者及是否生成第二件道具。版本和槽位正确只证明输入，实际画面以回放为准。

正式分镜/关键帧对照首、中、尾的站位、手部、视线与道具，缺关键瞬间时补充正式关键帧；只有细分剧情的复杂动作过程或接触状态确需多时刻动作参考时，才由导演声明 `action_previsualization` 动作分解宫格，普通端碗/放碗/递物等日常持物不生成动作分解宫格。改完母稿后重新执行 task advance，核对变化的能力决策并重新提交，禁止手改摘要、派生配置或关闭尾音保护。全量生成按保留帧边界导出 output/EP01.mp4 等分集，局部运行只出预览。

在工程根执行 h3av film-review output/merged.mp4 --project . --route drama --export-visual-evidence，使用实际交付文件名。独立评审逐镜查看 1fps 联系表，回放切点、台词尾音和跨集开场，对照设计检查身份、轴线和动作。受影响的 Job 修正后重新合成。确认总片和每集均通过才用 review write 逐项传 --artifact，登记真实验收结论。最后执行 task advance，只有最终检查通过才交付。

## 阶段执行卡

先核对完整原剧情、人物资产和改编边界，再读全剧设计与验收规则。把人物意图、台词、反应与摄影调度落入 task/drama/drama-plan.json，按 Job 时间轴复核后交给 `task advance` 自动检查。


> **上游边界与故事核心（按作品交付目标分流）**：本 Skill 负责把故事/场景意图转成 Scene、Shot 与导演设计。
> - **用户给了完整剧本/定稿故事**：先复述并继承其人物、事件、关键对白、结局与交付级别，不擅改核心事件、人物或结局；发现剧本内部自相矛盾导致无法拍摄时，指出具体矛盾给出修订建议，确认后再改。
> - **一句话、人物设定、局部片段或开放创作委托**：当前导演直接从原话提炼最小故事核心（一句话命题、人物当下目标/动机、场景处境与变化、时长内因果或情绪闭环）写进导演稿/母稿，**直接进入 Scene/Shot 设计与提示词编写**。武打动作场面、情绪/微表情片段、光影机制、氛围 MV、运镜改稿等非叙事或局部体验请求本就不强造长对白与分集剧本。
> - **只有剧情、人物关系与因果反转本身需要从头发展**（例如明确的故事种子、多集连续剧从立意起步、用户点名先写故事）时才先交 `skills/story-developer/SKILL.md`；故事开发专注人物/因果/剧本，Scene/Shot/H3 仍由本 Skill 完成。`story/00-package.md` 已存在时直接继承，不重走故事层。

> **先理解再设计**　导演命题 → 故事与观众模型 → 表演、摄影与剪辑 → 编译核对 → 按授权执行。

落笔时核对站位、视线、对白对象、持物手与空间反应。独立文字评议按需调用，见[审核政策](../../../REVIEW_POLICY.md)。
> 拉片知识、决策卡、固定片型、100 分评分卡**不是活动流程**：它们退为可按问题读取的研究证据（§9），不决定镜头怎么拍。

## 镜头可见性

Shot 的 `composition.frame_subjects` 仅表示默认可见角色，允许空数组（环境、道具镜头）。同一 Shot 内人物入画、出画或遮挡时，可在现有 `scene_timeline.composition_events` 的对应时间区间写 `frame_subjects` 覆盖默认值；空数组表示该区间无可见人物，省略则继承 Shot。不要从对白、动作事件、世界状态或截图推断出镜。Job context 自动切分 `visibility_intervals`，导演按时间写入 H3 Shot 正文，身份与声音定义不要求角色出镜。没有视觉识别依赖，不新增时间轴。

## 短剧 Job 生成

按[短剧创作契约](../../../references/drama-creative-contract.md)将整集设计落实到每个 Job。

## 1. 工作方式：AI 做创作，交付交给自动推进

你的时间花在读懂故事、写计划、写母稿、写提示词上。创作全程不跑脚本、不等 PASS；阶段交付边界交给统一入口：

```text
python scripts/h3av.py task advance . --json
```

设计提交与正文完成后用 `task advance` 继续推进。单项诊断用 `check --project . --stage <阶段>`。

| 你写什么 | 脚本核什么 | 谁来判断内容 |
|---|---|---|
| `task/creative_context.json`（`route: drama`、`unit: episode NN`、已读 Skill 列表、物料、`execution.engine`） | 不核 | 你自己开工前对照本 Skill |
| 整集 `task/drama/drama-plan.json` | JSON 是否合法、字段族与 Schema 结构、编号引用是否指向真实 Shot、时间码与 `continuity_mode` 字段是否成形；**不检查合同/Canon 文件是否存在，不读能力状态** | 计划是否符合 schema、编号引用、时间轴、交接是否衔接，由你按 schema 写全，评审核对 |
| 独立文字意见 | 按[审核政策](../../../REVIEW_POLICY.md)处理 | 用户明确要求先审后生成时保留该条件 |
| `task/drama/drama-plan.json` 与 `prompts/jobNN.md` | 格式：编号顺序与数量、时长与版本、字段族、时间码、标签角色、图片引擎字段；entry/outgoing 两句只报 note | 剧作、表演、镜头与剪辑归评审 |
| `project.json` 与工作流 | 不核；环境自检属于执行流程，由 `runner/run_all.py --check` 在提交前自动执行 | — |

- **失败处理**：报告里有格式错误，按文件与字段位置修改；没有创作问题就不必改。不要为了让脚本变绿去改创作判断。
- **脚本不替你把关计划内容，也不签发批准。** JSON 写错会在编译 Job 上下文时报错；字段缺失、交接是否成立，按 schema 写全并由评审核对。
- 编译 Job 上下文由 `task advance` 自动派生到 `task/generation/contexts/<JOB>.json`；需要单独重生成时再用 `python tools/build_drama_job_context.py task/drama/drama-plan.json --all-jobs`。它把能力状态如实写进上下文，不拦截。写词前按上下文顶层的 `context_refs` 读取连续前后段完整原文与缺失后段的 `design_refs`；需要更大连续范围时用 `knowledge context --project P --job <JOB> --before N --after N` 或从 `ordered_jobs` 定位非连续关联段。
- 艺术自检材料用 `python -I -X utf8 -B dance-quality-system/build_review_request.py --route drama --project <项目目录> --write` 生成一次（§11）。
- 报告代码速查：`E_DELIVERY_MISSING` → 计划已有、`prompts/jobNN.md` 未写；`E_NAME_SEQUENCE / E_COUNT_MISMATCH / E_VERSION_MIXED` → 修编号与版本，`N_DURATION_MISMATCH` 提醒核对实际时长；`E_SECTION_MISSING / E_TIMECODE / E_LABEL_ROLE` → 修格式；`N_*` 与 `NOTE` 是建议，不是失败。
- **构建后与视频生成前的按需正式视觉资产（按 scope）**：普通镜头、连续表演、普通走位与纯文字可表达的镜头直接使用导演文字设计与 H3 提示词，不生成分镜或静帧；先分清机制：普通表演直接写提示词；真实特殊开场画面优先复用已有参考，确需设计真实画面才走 Opening Hero/真实关键帧；复杂动作过程/接触状态只有在细分剧情（武打、舞蹈/舞台、特技、复杂多人肢体接触）且动作过程本身是观看对象时，才用 `action_previsualization` 动作分解宫格，普通日常持物不生成；只有确属文字与已有参考难以表达的复杂镜头调度（复杂多人站位/遮挡、多人舞/群体调度、复杂打斗/追逐、长镜头运镜、复杂人物-场景交互等），且生成能明显改善 H3 遵循度时，才由导演在 `task/drama/drama-plan.json` 根级 `lineart_keyframes` 显式选多格 **Cinematic Storyboard** 序列（`id`/锚点 `shot_id`/`purpose`/`why_text_insufficient`/`subject`/`scene`/同一 Job 至少 2 个有序 `panels[]`，每格 `shot_id`/`time_start`/`time_end`/`shot_size`/`camera_position`/`camera_movement`/`characters`/`blocking`/`action`/`continuity`；缺必要性理由、单格或 Panel 时间越界/重叠、跨 Job 直接视为设计错误）。所有正式资产统一经 `h3av assets needs → assets produce → assets fulfill` 生产和登记：多格分镜按 `storyboard_lineart:<keyframe_id>` / 资产 `LINEART-<keyframe_id>`、动作分解宫格按 `action_storyboard:<job_id>` / 资产 `ACTION-<job_id>`；首尾帧、中间关键帧、Opening Hero 与真实动作时刻图写在 `task/common/asset-registry.json` 的 `requests[]`（`kind=keyframe`，带 `shot_id`/`keyframe_order`/`temporal_role`/`keyframe_control`，可选 `time_position`）。导演/IMAGE_GEN 按 [IMAGE_GEN](../../../IMAGE_GEN.md) 写提示词，通用图片能力在本机已授权引擎生成本地候选，AI 看真实候选图做艺术判断后 `fulfill --approve` 登记并绑定；多格专业分镜为中性人体代理（红色实线/箭头摄影机路径方向、蓝色箭头人物路径、绿色目标站位、虚线遮挡/视线），默认 960×540，不画服装/发型/鞋履/时装稿或单张姿势图。多格分镜与动作分解宫格生成为正式资产后直接绑定，不二次拼版、不生成展示板、不写预览回执；普通对白、普通表演/表情特写、常规走位/正反打、普通推拉摇移/跟拍和普通场景背景不声明图片需求，不设每镜/每段/整片数量或覆盖率，已有参考足够时不重复生成，同一问题不同时生成真实开场图和白盒分镜。只有显式写入 `reference-map.json` 的分镜才进入 H3（不是首帧），提示词按 `cinematic multi-panel storyboard and camera-blocking reference only` 固定声明读取跨格人物空间关系、镜头顺序与构图变化、摄影机运动方向/意图、人物调度与跨格承接，不继承线稿画风、分格、编号、箭头与标注色，不宣称按宫格精确切镜或按时间码执行；实际镜头顺序、时间、运镜与动作复用导演 `panels[]` 与 Shot 时间轴编译，不另写冲突设计；普通镜头不预留 Picture 槽。首尾帧/中间关键帧/Opening Hero 登记后由构建器直接绑定 `first_frame`/`last_frame`/timed pins；动作参考由 `drama_binding.action_binding_errors` 核对真实文件哈希与编译输入槽。禁止云端生图/远程 API/子代理绕过/本地不可用自动回退；`design_only`/`prompts` 不强制生图、不启动引擎；用户不查看图片不影响推进。

## 2. 创作单位是整集（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`。

- **创作单位是整集**，不是某个固定秒数的片段。镜内事件按表演定时，独立 Job 按[短剧导演](../SKILL.md)的执行边界安排。执行层按已锁定引擎自动选择生成结构：ComfyUI 普通单窗 15 秒，预先规划的更长连续镜头优先同 Job `windowed_long_video`（`MiniMaxH3ContextWindows`，工程上限 600 秒，Runner 自动注入），需要看前段实际出片再设计后段的跨 Job 反馈迭代用真实接通 AddGuide 链（同 `shot_id` 无切镜，不限总秒数 >15）；Tela 普通短片段用 `single_pass`，预先规划的连续长镜头进入 `windowed_long_video`（构建期按 `17j+5` 网格分窗并编译逐窗提示词，工程防呆上限 600 秒），分阶段生成反馈迭代或基于前次媒体续接用相邻 Job `tela_extend`（媒体桥接或 `latent_extend` 潜空间直传）。不要手算窗口帧数，也不按秒数机械拆镜头；当执行能力确实无法自动承接某个设计时，由能力决策明确报告并选择可用引擎/结构，不把引擎秒数当艺术禁令。
- **同一不中断镜头超过普通短片段时的执行选择**：用户要 30 秒不剪切，先确认导演确实需要观众感觉不到中断。ComfyUI 下优先同一 Job `windowed_long_video`（`MiniMaxH3ContextWindows`，由 Runner 自动注入，旧版缺少可选字段时按 live `object_info` 降级），确需跨 Job 且满足当前 AddGuide 政策与真实工作流接线时，同 Shot 相邻 Job 后段才显式走 `MiniMaxH3AddGuide`（同段窗口化与 AddGuide 互斥）；Tela 下预先完整规划的一镜到底用同一 Job `windowed_long_video`（构建期按 `17j+5` 网格分窗），导演选择分阶段看实际出片再迭代时跨相邻同 `shot_id` Job 用 `tela_extend`（`extend_from` 读取前段媒体尾部桥接或加 `latent_extend: true` 走视频潜空间直传，核对重叠、音频前缀与裁切）；单窗内的短片段用 single_pass。普通换机位、换景别、反应镜头按普通参考图和剪辑设计完成，不默认续接。约 5 秒只是质量参考，不是拆分规则。判定见 `references/generation-continuity-policy.md`。同一 Shot 拆成多个生成单元/Job 时仍保持一个 `shot_id` 与 Scene 时钟。
- 开工时一次性注入：导演/剧作/人物/场景/摄影/连续性/提示词各 Skill 的**原文有效指令**、本集全部剧本与人物场景资产、对白与声音资料、上一集结尾帧、引擎能力。
- 一次性完成整集：剧情与戏剧结构、节奏与情绪曲线、人物行为变化、全集台词、场景与镜头调度、摄影与转场、服装道具环境连续性，写入 `task/drama/drama-plan.json`（结构化导演计划，承载从本集第一帧到最后一帧的连续剧情、台词、表演与分镜）；不另写 `task/episode-master.md`。
- 母稿完成后按镜头完整性与导演设计的 Job **逐 Job 渐进创作**提示词：每次读当前 Job 上下文（母稿全文、相邻原文、音乐事实、参考图/成片）→ 独立成文 → 落笔自检并修正 → 保存独立 `prompts/jobNN.md` 或追加到 `prompts/prompts-master.md` → 再进入下一 Job；全部完成后可 `python scripts/h3av.py task split-prompts <工程>` 切分。不等待评审批准，也不为省调用一次性套写全部 Job；执行窗口/窗口化/跨 Job 拼接由构建层按锁定引擎自动派生，不按固定秒数机械切割。计划层切分保持上一段出口的设计状态（位置/姿态/动作/服装/光线）、本段真实对白与时间位置、下一段入口，不重新编剧、改人物行为、重排镜头；但独立 H3 Job 不会因此精确复制上一段尾帧，画面起点按所选标准影视转场自足建立第一帧（或真实无缝机制绑定前段媒体）。
- 独立生成段之间默认按标准影视转场设计（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、声音桥等），下一段自足建立第一帧，不要求精确继承上一段支撑脚、重心、手位、衣摆或发丝余势。需要外观/动作相位辅助时，可用上一段实际生成帧作普通 `<Picture N>` 软参考：在 `reference-map.per_segment.<id>.runtime_refs` 显式截 `start` / `end` / `seconds` 或 `timeline_grid`，写清它只作近似外观/构图辅助、不锁姿态、不定义本段机位与构图、不保证精确复现，不得当作硬首尾帧或原生时间码关键帧。只有真正一镜到底且引擎支持时才走同 Job `windowed_long_video`、已验证 Tela `extend_from` 或真实接通的 ComfyUI `AddGuide`。
- 引擎装不下母稿设计时（例如工作流只吃图参考），在母稿阶段就改写并写明损失，不在切分时谎称无损。

## 3. 评审分工

写作按[落笔提示](../../../core/quality/prompt-self-audit.md)处理具体矛盾。按需独立评议与最终验收见[审核政策](../../../REVIEW_POLICY.md)。

CLI 查格式、时序、引用、对白绑定与交接字段。导演核对说话人是否入画、画外空间、动作和反应是否可信。画面效果以实际成片为准。

## 4. 权威链

```text
用户要求和完整故事 → task/creative_context.json 引用来源
  → task/drama/drama-plan.json（drama-director-plan/v2，本路线的设计合同）
  → 按交付范围检查视觉资产和参考绑定
  → 每个 Job 的上下文 task/generation/contexts/<JOB>.json
  → H3 提示词 prompts/jobNN.md → 按交付范围做能力检查和构建
```

- 四个概念分层：**戏剧场景（Scene）/ 镜头（Shot）/ 生成单元（Generation Unit）/ 生成任务（Job）**。一个短剧 Job 承载一个真实镜头（`shot_refs`）；同一 Shot 也可以跨多个 Job/窗口映射为多个生成单元（可选 `generation_units` 声明镜头内动作阶段），但 Shot id 与 Scene 时钟不变；执行层普通短片段（≤124 帧）用单次生成，超过即按引擎真实能力选择统一长镜头连续生成（窗口化/Extend/AddGuide，ComfyUI 普通单窗 15 秒、同 Job `windowed_long_video` 工程上限 600 秒；Tela `windowed_long_video` 单 Job 工程防呆上限 600 秒）；不把整条长镜头单次直出；这些秒数是执行能力而非艺术规则。
- **不变式**：用户原话、参考图逐维权威、Canon 事实、工作流真实能力永远优先于导演创意。要分清两件事：**原著事实不能冒充，创作提案可以新增**。小说没有写到的闪电、倒影、环境声、象征性道具、光影设计，只要服务于戏剧表达并且在用户选定的改编忠实度（`adaptation_fidelity`：`strict` 不新增剧情元素，`light` 可加视觉与过场，`fast` / `free` 可加原创内容）之内，就是正当的导演工作；把它们写进计划的导演决策并标明是新增，不写成原著事实。禁止的是无依据地乱加，以及超出用户授权范围。
- **七轨时间轴**（actor/performance/dialogue/reaction/camera/composition/sound）允许真实重叠——边推文件边说话、边走边说都是合法结构；不存在“五项容量加法”。**时钟只有一个权威源：`scene_timeline`（Scene 时钟）。** `job.timeline` 是编译器按 Job 窗口裁切换算出来的局部视图（`t_Job = t_Scene − t_JobStart`），导演不再手写第二套时间轴。
- **五个创作层级**（方法见 `references/short-drama-directing.md`）：系列（多集项目才启用）→ 单集 → 场景 → 镜头 → H3 执行。上层决定下层，下层不反过来改上层；单集短篇不强迫建立系列圣经。
- **Job 边界不等于剪辑边界（硬规则）。** 剪辑关系写在导演设计和 Shot 提示词里（不再写入 `edit_relation` JSON 字段，场景的第一个镜头是场景开场）。需要记录时可写 `continuity_mode`（可选）：`scene_opening` 没有前序状态；`same_shot_continuation` 记录姿态、动量、机位、构图、位置与道具的连续设计；`same_scene_new_angle` 记录空间位置、朝向、眼神、道具与表演状态；`time_jump` / `location_change` / `reaction_shot` 各按方法文件 §6 的表。**但这些字段是导演设计与审阅记录，不是独立 H3 自动精确复现的保证。** 视觉上按标准影视转场设计下一段第一帧（局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、硬切景别反差、声音桥等），下一段自足建立景别、视线和构图；可选用 `runtime_refs` 截帧作外观/动作相位软辅助，但不要求为了“保持身体状态”强行绑定，软参考不保证支撑脚/手位/衣摆精确复现。只有导演明确要求同一不中断镜头且需要跨单窗/跨 Job 时，才走真实续接路径——ComfyUI 核对 AddGuide 真实接线，Tela 在同一 Job 内声明 `windowed_long_video`，或相邻 Job 使用 `tela_extend` 媒体续接。完整规则见 `references/generation-continuity-policy.md`。
- **画幅有各自的摄影语法。** `episode_engine.format` 为 `vertical` 或 `horizontal`：竖屏用上下纵深组织人物、近景与局部保证手机可读；横屏用横向空间、双人同框、过肩与正反打。不设景别配额，不规定切镜频率。

## 局部返修
Scene 内 shot_id 标识镜头，顺序以时间轴为准。修改保号，插入新号，拆分时主体继承原号，合并保留主号，废号在返修说明中标记并停用。同步 shot_refs、可见区间、动作与声音交接、受影响的 Job 提示词和剪辑引用。jobNN 文件、局部说话人编号与成片 cut_id 各有用途。世界中存在不代表入画，未知声源不能提前揭露。未物化的资产留在设计中，进入 reference-map 前核对实际文件、登记身份与授权。

## 逐镜核对要求
1. 对照原文定位人物知道什么、何时得知、向谁隐瞒。对白区分原文、压缩、改编和新增，写入现有 source_ref，注明章节与可检索原句。核对改编边界和授权，不得用“改编自”掩盖虚构事实或提前揭露。无原文时按用户提供的剧本、设定和授权判断。
2. 写清心理转折的刺激、可见反应、掩饰行为及观众发现的差异。私人独白仅给观众，旁人不得因听见它而反应。可选静默、视线、动作、主观听觉或独白。主观视野不能同时拍到观察者自身眼球，除非明确反射或切换视点。
3. 先按动作与发声自然边界排镜，再确定 Job。原生台词不能跨生成切口，抢话明确标 overlap。全轨驱动允许跨切点，续段不再重说。不得把静默段当作丢失台词，或按固定秒数、镜头数量和运镜比例评分。
4. 对照场景原图核对门窗、家具、行走通道、主光方向、镜头轴线和遮挡。反打看不到的墙面按需补图或改机位，不推测完整三维空间。开场首帧跟随目标镜头。摄影机变化要指出观众新看见或失去什么；相同空间的视线、站坐、左右手和道具需要解释出口到入口变化。
5. 图槽以当前 Job 实际解析顺序为准。角色身份须登记 character_id，不能靠名字匹配。临时参考仅声明 runtime_refs 的来源时点、authority 与是否继承机位，不写手工路径。每张图同时在 subject_definitions 和 retention_analysis 说明职责。不要自动保留上一段全部人物。主体绑定写在同一主体定义中。
6. 主窗口按原著、计划、当前正文和编译槽表核对每镜，记录冲突和缺失事实。G2/G3 独立审稿只接收文字艺术审核包。视觉确认按根入口的图片权限执行。

## 画面继承与时刻选择

**跨镜头画面连续性（正式关键帧的依赖声明）**：正式关键帧以单张图为生成单位，永久资产每次重传，上游关键帧只按声明的维度被有限继承。是否声明由导演按画面连续性风险判断，写在 Shot 的 `visual_continuity` 上（`depends_on[{source: {scene_id?, shot_id, moment?}, inherit[]}]`，可配 `still_time` / `state_ref` 钉住这张关键帧的时刻与状态；只给某个动作时刻加上游时写在该 moment 的 `depends_on` 里）；脚本不按关键词推断，构建器只做寻址换算与维度收窄。发生换装、受伤、换武器、换场景、时间跳跃之后，旧关键帧不再是画面锚点——连续性交给 `blocking.state_timeline` 与状态资产，必要时先生成事件之后状态的正式状态关键帧。

| 情形 | 是否声明图片依赖 | 写法要点 |
|---|---|---|
| 同一动作跨镜延续（上一镜的动作在本镜继续） | 声明 | 上游是动作镜头时用 `moment: action:<id>` 指到具体时刻；`inherit` 写 `pose` / `blocking` |
| 受伤、换装、换武器之后的第一镜 | 只借姿态 / 机位 | 持续维度由状态时间轴与状态资产给出；上游早于事件时，编译器会剔除已被改变的维度并记录原因 |
| 同一 Scene 内回到此前的场景或机位 | 按需声明 | 通常 `environment` / `camera`；位置与道具以当前状态快照为准 |
| 借用另一个 Scene 的上游静帧 | 谨慎 | 跨 Scene 只能借 `pose` / `camera`；伤痕、装备、环境由本 Scene 的时间轴与状态资产承载 |
| 换机位、反应镜头、同场景新角度 | 不声明 | 姿态与位置来自同一世界状态快照，构图由本镜设计，不继承上游裁切 |
| 硬切、时间跳跃、换场景 | 不声明 | 断开图片依赖、保留世界状态，由状态时间轴与新场景资产接管 |
| 倒叙 / 闪回的制作依赖 | 允许 | 依赖只要求无环，不要求故事时间先后；上游晚于下游也可以 |
| 镜头级关键帧需要一个明确的代表性时刻 | 写 `still_time` 或 `state_ref` | hero 未钉住时刻时世界状态记为未解析，不会自动借用镜头起点的状态 |

普通镜头每个 Shot 只有一张镜头级关键帧（若导演声明需要）；不写 `moment` 就是它，`entry / hero / exit` 没有图可指。声明了 `depends_on` 的动作镜头，镜头级的 `pose / blocking / camera` 只到达它最早的动作时刻。
