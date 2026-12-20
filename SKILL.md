---
name: h3-autovideo-skillpack
description: 开发故事、编排舞蹈 MV、导演短剧、迁移动作、制作 Galgame 与图片预演。按用户目标交付设计、H3 提示词或可执行的 ComfyUI / Tela 工程，支持已有工程检查与恢复。
---

# H3 AutoVideo

**图片权限**　所有生图、重绘和分镜预演只走本机 ComfyUI 或本机 Tela 的已支持路线。禁止在线生图、宿主自带云生图工具、远程 API、代理转发及云端回退。本地不可用就保留提示词和待执行状态，不上传素材。默认由用户查看本地图并反馈；AI 不打开、预览、反推或识别图片，也不委派其他模型看图。仅用户明确要求 AI 查看时，主窗口按指定图片和目的读取。提供路径、授权生成、要求自检或授权一次读图均不代表授权其他读图。脚本本地校验格式、哈希、拼版和授权生成的素材输入照常执行。提示词独立审核始终只读文字。

先确定用户想看到的结果、已有素材和本轮交付终点。让 AI 处理技术选择，只向用户确认影响结果的关键歧义、素材身份和授权。
工程开发、代码测试按修改范围工作。以下流程用于创作和执行。

## 首屏执行指引（先做，再按需查细节）

**AI 审核不可省略**：舞蹈/短剧/动作迁移实际 G1→G2 批次→G3；Galgame G10。`audit-basis` 返回待审范围与指纹，实际审核后才登记覆盖与证据。`task next` 如提示 PERFORM_SEMANTIC_REVIEW 必须真正审查、修复再复核；不得只补 PASS 或刷新哈希。Build/Runner 正式执行核对当前回执，详见 `core/quality/prompt-self-audit.md`。

- **先导演后编译**：舞蹈与短剧先从观众体验、人物特质、音乐或剧情支点发现艺术机会，按需比较真正不同的实现并推演可见效果；用 `knowledge browse` 发现未想到的专业机制与完整案例，读实际采用的原文。把选定方案落实到原有母稿，G1 质疑母稿本身，G2 查艺术表达有没有被压平，G3 查全片是否形成整体。方法见 `references/film-directing-knowledge/DIRECTING.md`；不是新增阶段、评分或候选数量门槛。
- **顶层导演意图与决策权**：用户需求 → 顶层总导演（风格、叙事节奏、情绪曲线、表演/摄影/声音策略）→ 专业导演（专业实现）→ 提示词编译 → 分类审核。下层可提返修建议，但不得静默改变创作方向。统一契约 `director-intent/v1` 复用现有权威母稿嵌入（短剧 drama-plan、舞蹈 art-direction、动作迁移 transfer-plan/motion-sequence、Galgame story-master、音乐 `music-plan.json` / `task/music/music-plan.json`；不强制新增独立文件，见 `schemas/director-intent-v1.schema.json`）。专业层为上游业务配乐时用可选字段 `serves` 声明服务对象（音乐配乐继承短剧/舞蹈/Galgame 的总导演意图，不擅改上游情绪节奏）。程序不代选默认审美：慢/快、静/动、固定/运动、有/无配乐本身不是缺陷，未经总导演决策擅自套用才是问题；审核按 L0 事实 / L1 任务 / L2 风格 / L3 项目动态加载，详见 `core/quality/director-intent.md`。

- 已有工程先 inspect；创作/恢复先 `task next P --json`，直接看开头 `agent_head`：当前 action、产物、必读原文、工程恢复与可执行查询。先核对用户要求和原始素材，再按当前阶段操作。仅查看、设计或提示词不越权生成。
- **不要只看文件前80行就宣布已读。** 输出截断时用首屏 section_queries 单独取 recovery / sources / repair / capabilities / review；原文用 `reading page --path PATH --text --max-lines 60` 并按 next_cursor 续读，保留同一 project/stage（outline 续读保留 --outline）。先读当前核心，按 focus_sources 读取当前路线直接适用条款，再按专业问题检索其他知识。来源登记不证明阅读、理解或审核。
- **已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。
- **首帧准备（dance / drama 必做）**：先设计每个生成 Job 的第一张可见画面，再选择 `reuse_reference`、`inherit_state`、`inline_recomposition` 或 `derived_keyframe`。首帧决策必做，不等于每段重构或生图。舞蹈通常只在全片开场重点建立首帧空间；后续优先继承前段动作与镜头交接。短剧同样先继承剧情/表演/空间状态。后续仍可重构、派生图或直接复用，但必须权衡上一段落幅、下一段起幅及剪辑意图，记录 `boundary_tradeoff`；换景别不等于重置姿态。舞蹈写 storyboard.segments[].entry_preparation；短剧写 scenes[].jobs[].entry_preparation。按 [首帧准备合同](references/entry-preparation.md) 执行；复杂图生图使用现有 IMAGE_GEN.md，不得跳过实际图片与参考绑定。
- 整片先设计，再切段；导演负责创作，脚本负责事实、能力与执行。禁止脚本按固定词句、词数、审美分类或转场白名单拦截创作，也禁止编译器自动追加 H3 创作正文；真实绑定信息由 AI 读取后自行写入，按原样提交审核后的正文。写前 G1、逐批 G2、全片 G3；实际执行才走 DICI、锁定引擎与生成授权。技术 PASS 不等于成片验收。
- 短剧按 Scene 世界状态、Shot 可见性和 Job 局部时间编译；原图身份与场景权责优先，不重绘。普通截图只作需要的暂态补充，默认禁止 AI 看图、不硬锁下一段；单帧或 MAX 9 宫格按缺失信息选择。声音、独白和歌词不自行改变人物/场景状态。

## 定位与恢复

1. 当前目录有 `AGENT_START_HERE.md` 和 `runner/run_all.py` 时以这里为仓库根。DSH 根入口和各子 Skill 安装副本均读同目录 `SKILLPACK_ROOT` 标记（旧副本回查根 Skill 的标记）。以标记指向的完整源仓库为权威；子 Skill 的相对原文路径从源仓库 skills/对应目录解析。路径失效或安装冲突先恢复正确来源，不使用旧副本代替。
2. 首次使用执行 `python scripts/h3av.py status`，未初始化时用 `init`。后文命令均接在 `python scripts/h3av.py` 之后，P 代表用户工程路径。
3. 已有工程先 `inspect --project P`，核对路线、阶段、配置、输入和产物。阶段建议须经实际检查验证。仅查看到此停止。
4. 新项目按 `PROJECT_WORKSPACE.md` 识别工作区。确认工程和素材归属后再分析。私人资料按 `PRIVATE_LAYER.md` 单独处理，工程素材、补丁和临时文件留在用户工作区。

首次使用或旧版用户收到私人库未初始化提示时，用 `private init` 补建空库并告知一次可保存经验。按 `private status` 的授权范围读取。遇到可复用经验可建议保存，用户明确同意后才写入。私人库不可用时继续创作。

## 选择业务

读 `skills/intent-router/SKILL.md`，只加载命中分支。无视频工程可用 `reading plan --skill story-developer`（也支持 intent-router、galgame-director、asset-art-director、creative-orchestrator、music-director）查专业原文清单，再 `reading page --skill story-developer --path PATH --outline` 定位；省略 --path 时读取核心入口。音乐路线可用 `reading plan --route music`（等价 `--skill music-director`）、`knowledge browse --route music` 与 `knowledge search --library music "术语"`。用户的画面、台词、连续性与身份硬要求优先于可选技法。

| 输入或交付 | 进入方式 |
|---|---|
| 已有小说，交付改编剧本或剧本正文 | 先走 story-developer 的改编与剧本交付。只要剧本时在此结束，不选引擎；明确要求继续视频才交给短剧导演 |
| 一句话、人物或故事片段 | `skills/story-developer/SKILL.md`。形成完整故事和带路由记录的 story/00-package.md 后再按目标交接。纯写作在此结束 |
| 写歌、作词、作曲、编曲、配乐、BGM、角色歌、先作曲再编舞、看图配乐 | **音乐任务统一进入 `skills/music-director/SKILL.md`**（专业音乐创作层，先判交付终点：只要歌词/填词/纯音乐设计/Suno 或 ACE 提示词时交付即止，不启动模型、不建视频工程）。需要生成时由适配层调用 ACE（见 [ACE 适配卡](references/ace-music.md)），须用户授权。已有音乐分析走 `music-analysis`，已有母带交接不重新生成。 |
| 舞蹈 MV | dance，完整分析音乐、参考权责与全片编舞，再分段 |
| 短剧配音、音效、环境声或配乐 | 先读 [声音导演](skills/drama-director/references/audio-direction.md) 与 [短剧声音](USAGE.md#短剧声音)。沿用同一场景时间轴，先核对角色试音与声音来源。配乐/主题曲/角色歌的音乐创作由音乐导演专业实现（总导演定情绪节奏与用途）；仅检查时用 `audio doctor`，生成须单独授权。 |
| 短剧分镜预演（按 scope） | `IMAGE_GEN.md`（执行范围见 `AGENT_ROUTE_GUIDE.md`）。`generate` 短剧在提示词复核通过并 `h3av build` 后，经已注册图片适配层完成全部计划镜头真实预演、纯图宫格、用户看图确认并 `approve` 签发 `task/storyboard-preview.json`；`design_only`/`prompts` 不强制且不启动引擎。缺失/过期/丢镜/占位/未确认由合同阻断；`h3av storyboard` 仅辅助，不能替代真实图片宫格。 |
| 短剧视频 | 由总导演按 [节奏与兑现](skills/drama-director/references/short-drama-directing.md#节奏与兑现) 结合剧情、受众与原作决定风格并写入导演计划。drama，按全集因果、表演、时钟、声音与调度设计，Job 从 Scene 切片 |
| 动作迁移 | motion_transfer，逐一分析全部源视频，再做统一迁移方案 |
| 互动小说 | galgame，交付 galgame.json 和 galgame_launcher.py，按 `GALGAME_MODE.md` 执行 |
| 图片与分镜预演 | `IMAGE_GEN.md`。执行范围见 `AGENT_ROUTE_GUIDE.md`（`generate` 短剧按预演合同强制；`design_only`/`prompts` 不强制且不启动引擎；舞蹈按需）；预演图转首帧需明确选择和验证 |
| 跨领域项目 | `skills/creative-orchestrator/SKILL.md`。共享用户合同、Canon、参考和资产登记 |

仅设计、反推或写提示词时，止于用户要求的产物。无需启动引擎、安装模型或运行平台探针。
全自动允许 AI 记录假设并继续，保留故事开发、授权和交付检查。沉默不能记作确认。

## 视频工程按阶段读取

创建视频工程：`project create P --template dance --scope prompts`（按实际路线与范围替换）。遇到 BLOCKED 或 NOT_RUN，按 `task next` 的 `repair_context` 定位真实产物、字段、原文及重检；NOT_RUN 不得推进，不可通过改审查结论或刷新哈希代替实际修复。执行 `task next P --json`：直接读取返回的 `stage_context.source_pages`（本阶段原文），按 `continue_command` 续读未完成核心资料，再按专业问题选择 reference_materials；执行 commands 中的来源登记及产物核查，完成本阶段后重查。恢复会话也从该入口取当前上下文，不手猜阶段。先核对 `recovery_context` 中原样工程要求、素材职责、历史确认和决定，按 required_reads 及母稿路径补读；旧确认不授权新执行。未登记的用户硬要求在原有 creative_context.user_requirements 中据实补齐，保留原句证据；无证据不猜测，不将用户偏好自动升格为硬要求。

- 交付范围在 project.manifest.json 声明，已有 creative_context 须一致。design_only / prompts / build / generate；--scope 只缩小查询范围。扩大范围、素材身份冲突及授权须用户确认。
- INSPECT_RUNNING_TASK：先查 task status/logs，不自动清除、修改或重复启动。CONFIRM_ENGINE：未选引擎的创作工程经用户明确选择可用 `project engine confirm P --engine comfyui` 或 `--engine tela` 首次锁定；已有选择只确认同一引擎。
- 当前只支持阶段来源及 engine-lock/v2；不支持旧全文回执、旧锁迁移或 Runner 临时放行。静态预检不是实时平台验证或生成授权。实际执行入口检查交付范围；重跑先核对范围及构建条件再归档旧产物。

```text
reading plan --project P --stage design
reading page --project P --stage design --path 路线清单中的路径 --max-bytes 8192
reading open --project P --stage design
reading verify --project P --stage design
```

- task next 默认附阶段原文包（最多 32 KiB 原文，非 JSON 总长度），优先专业执行卡。首屏 focus_sources 是适用专业规则导航，不是新增门禁。PARTIAL 必须按同路径和 cursor 续读当前核心资料；长篇专业详情/案例按需用 page --outline 和范围读取，不默认全文注入。plan 给出 current、deferred、on_demand、excluded。--metadata-only 只用于状态查询，不代替阅读。
- open 默认登记来源：首次进入阶段返回精简执行卡（核心专业卡正文 ≤4 KiB + 完整来源索引），已登记阶段再次 open 只返回变化来源与恢复摘要，不重复正文；`--context` 显式获取限预算阶段正文包（32 KiB），`--content` 兼容完整核心正文，`--metadata-only` 只登记。上下文压缩后用 `reading status` / `reading resume` 恢复任务状态、来源状态与变化项，不重读全部文档。按需资料仅绑定来源身份；若 task next 已返回相同 SHA256 的正文，不必重复读。verify 返回逐阶段变化来源；仅其他路线合同变化时本路线无需重登，本路线来源变化需重登记。不证明理解或审核。合同版本变化用 `reading open --project P --stage intake --reset` 重登记，不改产物。
- 工程合同自取：写产物前用 `inspect --project P --contracts` 或 `--artifact ID`（等价 `contract describe --artifact ID`）查路径、类型、必填字段、枚举、依赖与可用动作库 ID；`contract scaffold --artifact ID [--write]` 只填工程已有的确定性事实并列出 `missing_facts`，不编造 BPM、动作库 ID、编舞描述或审核结论。写入一个产物或单段提示词后立即 `check --project P --artifact ID` / `--file prompts/segXX.md`；少量修改用 `check --project P --changed`（可选 `--parallel`）。局部检查只读、不写 gate-status.json，不签发阶段 PASS，最终仍跑完整阶段 check。
- 派生工程文件用 `compile --project P` 编译（dance/motion_transfer 的 segment-plan、drama job contexts、galgame visual-plan）：输入快照→校验→临时写入→输入变化拒绝提交→原子替换；同输入重复运行不重写，创作母稿不被修改。`audit-basis --project P --route R --sync` 在审计文件缺失时按模板生成技术外壳，并在提示词新增/删除/重命名时自动调整审核批次：新批次和受影响批次一律 `NOT_RUN`，旧 PASS 不转移。`metrics --project P` 可查看读取量、耗时与返工摘要。
- 专业能力发现：design/prompts/capability 的 task next 附 director_opportunities，从现有能力目录显示路线专业能力、跨域机会及执行候选、依赖与请求范围。先按作品需要比较，再把实际取舍写入原有计划和 DICI；不要求逐项打卡或强制使用。登记不是验证，锁定引擎不因导航变更。
- 创作知识（L0–L3 分层、四态、默认隔离）：先读 `references/KNOWLEDGE_INDEX.md`（索引只给能力/适用条件/排除条件/文件入口，不展开正文），再看 task next / reading plan 返回的 knowledge_navigation（或 `knowledge browse --route R [--project P]`，音乐路线用 `--route music`）。L1 按路线默认；L2 按镜头需求在项目 `task/creative_context.json` 的 `knowledge_policy.select` 选择；L3 风格与案例默认隔离，只有明确需要并写入 `select` 后才可检索。镜头级只注入本镜 `knowledge_refs` 声明且项目已授权的 L2/L3（`knowledge context --project P` 查看）；未授权/被排除的风格不得加载。已知问题用 `knowledge search --library all "动作或摄影机制" [--project P]` 或指定现有库（含 `--library music`、`--library combat`），动作编号用 `knowledge search --motion C8`；`--project` 下 excluded 命中会被跳过。命中只定位，实际采用须回读完整适用原文。不编造来源、字段或知识；`knowledge check --repo` / `--project P` 只做事实检查（索引/文件/路由兼容/依赖/排除/镜头授权），不判断艺术质量。优先级：用户要求与禁止项 ＞ 参考图权责 ＞ 当前镜头导演意图 ＞ 已选 L3 风格 ＞ 已选 L2 技法 ＞ 历史案例。适用知识按 `references/agent-knowledge-use-protocol.md`，全片设计按 `core/quality/whole-work-first.md`。
- 跨路线按需发现：`knowledge browse` 的默认 `libraries` 只含本路线 L1 库，其他路线库列在 `cross_route_libraries`（默认不加载、可跨路线检索），L2 列在 `conditional_techniques`，L3 列在 `isolated`（默认 isolated/excluded，仅索引级元数据）；舞蹈/短剧/Galgame/动作迁移的 `director_opportunities.cross_domain` 会显示 `creative.music_direction` 等跨域创作能力。需要时加载对应专业 Skill，不改变当前工程主业务路线。

| 阅读阶段 | 本阶段任务与边界 |
|---|---|
| intake | 确定交付范围，登记来源和限制 |
| design | 完成当前路线整体设计。用 `check --project P --stage design` 核对 |
| prompts | 保持主窗口创作主权，按模式编译 H3 正文，核对创作母稿和跨段衔接 |
| capability | 仅视频工程。按每个 Job 的需求发现候选、比较和选择实现 |
| build | 按任务实际配置编译、校验映射，保留真实能力回执 |
| preflight | 核对锁定引擎、参数与执行条件，按授权运行 |

## 质量与证据

提示词写作前做 G1，逐批做 G2，最后做全片 G3。主窗口亲自完成 G1、设计、写作、修复与复核；G2/G3（Galgame 为 G10）优先且必须使用当前宿主已提供的原生独立子代理或独立会话，按 task next 的 semantic_review 执行。直接调用宿主原生能力，无须 reviewer-command；同一模型即可。舞蹈/短剧的 G2/G3 不允许 SELF_REVIEW 放行。其他路线仅当原生能力不可用或调用失败且无其他已授权独立路径时，才实际自审并标明 SELF_REVIEW，在现有回执正文记录具体降级原因；不得冒充独立评审。除非用户明确选定并授权外部适配器，不调用、探测、安装或登录任何其他 AI/CLI，不读其配置、模型缓存或凭据，不以外部 AI 可用性阻断普通创作。文字审核不签成片回执。按 `core/quality/prompt-self-audit.md`、`core/quality/h3-prompt-integrity.md`、`core/quality/director-sovereignty.md` 与 `core/quality/director-intent.md` 执行。审核先读从现有母稿解析的 `director_intent`，按其 `review_focus` 与任务/风格动态加载 L1–L3 检查；`declared=false` 时指出缺少总导演决策，不套默认风格。
按 `templates/prompt-audit.template.md` 写 task/prompt-audit.md，绑定当前提示词集合摘要与应用位置。BLOCK/FIX 先修复再复核。未执行、部分完成、未验证或明确豁免，分别记录 NOT_RUN、PARTIAL、UNVERIFIED、WAIVED。
运行 `check --project P --stage prompts`。任何阶段失败，按返回的文件与错误码修复并复查。不得以格式成功替代阶段通过。
艺术质量由独立语义审核与用户裁决。仅凭文件存在、节点名或审查分数不能证明实际视觉效果。

用户提供外部 ComfyUI 视频工作流时，用 `workflow 源文件 --intake 新目录` 按 [统一接入步骤](USAGE.md#接入外部-comfyui-视频工作流) 解析。只分析时止于报告。视频提示词以审核后的原文为准，不接入 T8 或其他提示词优化插件。不得把候选图或插件目录当作运行证明。

## 执行权限和能力选择

确定镜头意图和草案工作流后、写视频提示词前，运行 `python scripts/h3av.py capability render-plan --project P`。先读 output_contract 核对所选模板可用画幅、有效尺寸或像素预算。未确认先查工作流，冲突先处理再写词。核对参考图原构图、目标裁切边界和情绪可读性，见 [写词前决策](references/generation-strategy-guide.md#写词前决策)。再读 director 的镜头边界与 compare_continuity，再决定保留分段或合并同镜头。同镜头拆段时核对 [Extend 与 AddGuide](references/generation-continuity-policy.md#跨-job-执行)，依据 extend_candidate 或实际接线选择，不能把两者当作跨任务 latent 传递。审核时按最新 required_comparisons.continuity 在 continuity.comparisons 逐项写取舍。Tela CLI 新草案用同命令加 `--write` 填充未指定的单镜头策略，按返回的 prompt_windows 逐窗编写动作和机位，共享区 repeat_frames 保持同一动作阶段，仅在 advance_start_s 到 action_end_s 推进表演。已有决定、硬切、多镜头、设备未知或缺少执行证据时先核对逐 Job 的 render_advice。CF 用 capability platform 的实际设备和接线证据。详见 [主机与窗口规划](references/generation-continuity-policy.md#主机与窗口规划)。

首次在 16GB Blackwell 上评估 Tela 画质时，先复用已有样片，按 `references/generation-strategy-guide.md` 的首次画质探测运行 `quality-probe --project P`。探测与授权生成分开，普通任务不强制跑样。

1. **先设计，再选择能力。** 未知 ID 用 `capability list`、`capability list --id ID` 查真实定义、实现和依赖。设计阶段按 `references/generation-continuity-policy.md` 及 `LORA_DECISION.md` 决定状态承接与 LoRA；非彻底硬切先设计世界状态承接，再判断是否需要时间轴软参考；不要机械尾帧链，换机位不重置身体状态。普通 Ref2VA 软参考、原生首尾帧、时间码 pins、CF AddGuide 和 Tela 窗口化不可互相冒充；单窗足够不自动窗口化。音频条件不等于后期混音；唱歌口型需要干声驱动与成片混音分离时，按 [双音轨音频](references/dual-track-audio.md) 使用两个 `LoadAudio`、同采样网格双 WAV 切片与 `audio_driver_file`，并在 `selected` 唱句镜头上准备专用 lip-sync 后处理。LoRA 查同名资料、明确授权后才采用，不扫描无关权重。
2. **实际执行必须完整 DICI。** 锁定引擎，准备实际 Job 计划、草案 build-config 与能力请求，按 [core/abstraction/README.md](core/abstraction/README.md#mandatory-video-decision-loop-dici-p0) 运行 `capability context --project P`（全工程）再 `--job JOB` 核对每个 Job，使用同一最新 discovery_sha256；上游设计/素材/模型改变后用 `capability sync --project P --generate-config` 自动刷新发现与组合求解、让真正受影响的旧决策失效，仅在仍有效时重派生配置，不让 AI 手动记忆多条命令。`task/model-plan.json` 正式支持 `registered_profile`、`workflow_native`、`custom_model` 三条模型路线：未登记模型不要求伪造 profile，按真实工作流 checkpoint/loader 绑定核对，且禁止自动替换用户模型。遇到门禁阻塞先运行 `diagnose --project P --stage build` 查看根因、配置漂移和合法修复入口，不逐条猜门禁源码。八轴（工作流、模型、采样、参考、音频、连续性、LoRA、后处理）及 required_comparisons 不得省略。严格首尾帧、时间码、参考音频、AddGuide、窗口化使用已注册的具体 ID。查看 execution_conditions、lora_review；按 `references/generation-strategy-guide.md` 和 strategy_review 比较耦合的模型、Sigma、LoRA、采样候选，不能以名称猜视觉效果。其余适用模型与引擎条款按 capability 阶段的 on_demand 查。动作迁移的 `task/segment-plan.json` 由 `master/transfer-plan.json` 自动派生，素材与参考用 `assets/manifest.json` 的 `asset_id` 贯通；`motion_reference_policy` 约束源背景风险，缺少可用净化能力时如实报缺失。
3. **验证后编译。** 实际生成前运行 `capability platform --project P`（CF 可加 --base-url），blocked 先修，unknown 不称可用；不更换锁定引擎、不自动下载、不降低硬要求。context 只读，目录与静态图不证明真机。按真实 API/模板及段映射执行 `config generate P --write`、`build --project P`；`delivery_scope=generate` 短剧按 `IMAGE_GEN.md` 与 `AGENT_ROUTE_GUIDE.md` 完成真实分镜预演合同并通过 `check --project P --stage build`、`run --project P --preflight-only`。Tela 单窗优先，显存估算只提示风险不自动分窗；`postprocess.trim_to_target` 将交付时长裁到目标帧，审片与交付以裁切后成片为准。实际参数查询 `params show --project P --job S01`；修改先 `config set P 参数名 值 --preview`。build 产生实际执行回执，run 复核；纯创作不要求。首次执行环境准备用正常 `run`（自动 prepare）或显式 `--prepare-only`，不要先把只读 preflight 的“尚未准备”当成 GPU/模型不可用。
4. **授权与实际交付。** 报告有效工作流、模型、参考、音频、分段、提示词与未验证项，获得明确生成授权才 `project run P`（已编译可加 --generate-only）。安装、下载、覆盖也须明确确认。停止按 FIXED_PIPELINE.md P7 同时停止 Runner 与相应引擎任务。出片后核查实际文件和审片证据，`check --project P --stage final`。按事实报告已交付、未验证、阻塞，不伪造授权、调用或视觉通过。

## 需要细节时

- 业务触发条件、素材与路线检查见 `AGENT_ROUTE_GUIDE.md` 对应章节；以本入口与实际阶段合同为准。
- 安装、版本、CLI、跨引擎操作、参数与运行维护见 `SKILL_OPERATIONS.md` 相应章节。
- 仅涉及安装或部署时打开 `COMFYUI_SETUP_GUIDE.md`、`TELA_SETUP_GUIDE.md` 或 `references/HOST_ADAPTERS.md` 中对应内容。

## 摄影与短剧持续状态（现行）

短剧和动作迁移设计阶段也使用共享 `skills/h3-camera-director/SKILL.md`。短剧的 `blocking.state_timeline`、actor_event.state_after 与 Job continuity_anchor 使用现有 Scene 时钟和 DICI，规则见 generation-continuity-policy。设计完成后以 `task next` 推进，不让独立 Job 重置人物世界状态。真实源段依赖按导演预先选择的源 Job 时间轴截帧，只补充目标状态时选单帧或 runtime_refs.capture={mode:timeline_grid,points:[...]}（最多9个点，Python/FFmpeg 自动合成一张普通软参考）；截图不覆盖导演计划，不锁下一段姿态、构图或人物可见性，按既有软参考机制处理，不要求 AI 逐张打开。短剧在 `delivery_scope=generate` 下的真实图片分镜预演属于另一项产物合同，按 `IMAGE_GEN.md` 交用户本地查看纯图宫格并确认，只有用户明确授权才由主窗口读图；两类图片用途不同，规则各自适用。除执行合同要求的检查外，不为软参考寻找其他 AI；技术检查继续运行，实际视觉效果标未验证，可由用户自行查看。不是引擎切换或生成授权。
