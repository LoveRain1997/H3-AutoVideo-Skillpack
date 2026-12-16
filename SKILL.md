---
name: h3-autovideo-skillpack
description: 开发故事、编排舞蹈 MV、导演短剧、迁移动作、制作 Galgame 与图片预演。按用户目标交付设计、H3 提示词或可执行的 ComfyUI / Tela 工程，支持已有工程检查与恢复。
---

# H3 AutoVideo

先确定用户想看到的结果、已有素材和本轮交付终点。让 AI 处理技术选择，只向用户确认影响结果的关键歧义、素材身份和授权。
工程开发、代码测试按修改范围工作。以下流程用于创作和执行。

## 定位与恢复

1. 当前目录有 `AGENT_START_HERE.md` 和 `runner/run_all.py` 时以这里为仓库根。DSH 根入口和各子 Skill 安装副本均读同目录 `SKILLPACK_ROOT` 标记（旧副本回查根 Skill 的标记）。以标记指向的完整源仓库为权威；子 Skill 的相对原文路径从源仓库 skills/对应目录解析。路径失效或安装冲突先恢复正确来源，不使用旧副本代替。
2. 首次使用执行 `python scripts/h3av.py status`，未初始化时用 `init`。后文命令均接在 `python scripts/h3av.py` 之后，P 代表用户工程路径。
3. 已有工程先 `inspect --project P`，核对路线、阶段、配置、输入和产物。阶段建议须经实际检查验证。仅查看到此停止。
4. 新项目按 `PROJECT_WORKSPACE.md` 识别工作区。确认工程和素材归属后再分析。私人资料按 `PRIVATE_LAYER.md` 单独处理，工程素材、补丁和临时文件留在用户工作区。

## 选择业务

读 `skills/intent-router/SKILL.md`，只加载命中分支。无视频工程可用 `reading plan --skill story-developer`（也支持 intent-router、galgame-director、asset-art-director、creative-orchestrator）查专业原文清单，再 `reading page --skill story-developer --path PATH --outline` 定位；省略 --path 时读取核心入口。用户的画面、台词、连续性与身份硬要求优先于可选技法。

| 输入或交付 | 进入方式 |
|---|---|
| 一句话、人物或故事片段 | `skills/story-developer/SKILL.md`。形成完整故事和带路由记录的 story/00-package.md 后再按目标交接。纯写作在此结束 |
| 舞蹈 MV | dance，完整分析音乐、参考权责与全片编舞，再分段 |
| 短剧 | drama，按全集因果、表演、时钟、声音与调度设计，Job 从 Scene 切片 |
| 动作迁移 | motion_transfer，逐一分析全部源视频，再做统一迁移方案 |
| 互动小说 | galgame，交付 galgame.json 和 galgame_launcher.py，按 `GALGAME_MODE.md` 执行 |
| 图片与分镜预演 | `IMAGE_GEN.md`。按需启用，预演图转首帧需明确选择和验证 |
| 跨领域项目 | `skills/creative-orchestrator/SKILL.md`。共享用户合同、Canon、参考和资产登记 |

仅设计、反推或写提示词时，止于用户要求的产物。无需启动引擎、安装模型或运行平台探针。
全自动允许 AI 记录假设并继续，保留故事开发、授权和交付检查。沉默不能记作确认。

## 视频工程按阶段读取

创建视频工程用 `project create P --template dance --scope prompts`（路线与范围按用户目标替换；默认 prompts），需要执行才明确选择引擎。用 `task next P --json` 查询下一步，修复后重查。工程须先在 `project.manifest.json` 的 `delivery_scope` 声明 design_only、prompts、build、generate（已有 creative_context 对应声明须一致）；--scope 只能缩小本次查询，不能扩大工程范围。声明缺失、冲突或需扩大时先确认用户目标并同步现有声明。查询不授予生成权限。`task next` 的 commands 提供当前阶段实际入口；INSPECT_RUNNING_TASK 先查 task status/logs，不自动清除状态或重复启动。CONFIRM_ENGINE 时先核对原引擎；从未选引擎的创作工程经用户确认可用 `project engine confirm P --engine comfyui` 或 `--engine tela` 首次锁定，已有选择只能确认同一引擎，不能用 refresh 改选。当前执行统一 engine-lock/v2；不支持旧锁迁移或 Runner 临时放行参数。静态阶段检查通过仍需显式 `run --project P --preflight-only` 核对实际执行配置；该命令不证明实时服务、显存或生成成功，真实平台检查和生成授权仍须完成。build/run、后台任务及直接执行项目脚本均检查当前声明的交付范围。重跑先核对范围与编译条件，再归档旧产物。从 intake 开始按阶段取材，沿用同一份全片设计。

```text
reading plan --project P --stage design
reading page --project P --stage design --path 路线清单中的路径 --max-bytes 8192
reading open --project P --stage design
reading verify --project P --stage design
```

- plan 返回 current、deferred、on_demand、excluded。引擎未知或有冲突时保留两端参考。只读查询不产生回执。
- page 先读执行卡，长文加 --outline 查标题和原文行号，再去掉 --outline 用 --start 和 --end 读对应规则与技法。目录分页时保留 --outline。返回 next_cursor 时用同一路径和 --cursor 继续，省略行范围。正文截断时补读，资料变更则重新定位。
- open 固定阶段来源版本，可加 --content 获取核心正文；on_demand 中的权威字段文档/专业原文只绑定身份，不自动注入。verify 累计核对到指定阶段。来源登记只证明材料身份。实际应用看设计、提示词、来源定位与独立审核。
- intake 只先掌握交付目标、素材身份、授权与结构参数。遇到具体用户选项查 USER_INPUT_GUIDE.md；写短剧计划时按实际字段查 schemas/drama-plan-v2.schema.json，构建时按映射查 build-config.md。完整 schema 仍由现有脚本校验；不得只凭执行卡编造字段。
- 专业知识使用 `knowledge search --library camera "低机位" "视线"`、`--library performance`（表演与微表情）、`--library drama`（短剧）、`--library dance`（身体与编舞技法）、`--library continuity`（连续性）；真实动作条目仍用 `knowledge search --motion C8`。返回原文路径、行范围、哈希及匹配依据，再用 reading page 回查完整适用条款；未命中可换词、按标题浏览或直接阅读，不能编造来源。
- 只有阶段来源合同。当前来源合同身份变化时用 `reading open --project P --stage intake --reset` 重登记；不修改设计或生成产物。不支持旧全文回执。
- 版本、引用和原文回查按 `references/agent-knowledge-use-protocol.md`。应用规则见 `core/quality/whole-work-first.md`。保留全作品观察与设计，允许对相关原文多次检索。

| 阅读阶段 | 本阶段任务与边界 |
|---|---|
| intake | 确定交付范围，登记来源和限制 |
| design | 完成当前路线整体设计。用 `check --project P --stage design` 核对 |
| prompts | 保持主窗口创作主权，按模式编译 H3 正文，核对创作母稿和跨段衔接 |
| capability | 仅视频工程。按每个 Job 的需求发现候选、比较和选择实现 |
| build | 按任务实际配置编译、校验映射，保留真实能力回执 |
| preflight | 核对锁定引擎、参数与执行条件，按授权运行 |

## 质量与证据

提示词写作前做 G1 设计检查，逐批做独立 G2，最后做全片 G3。按 `core/quality/prompt-self-audit.md`、`core/quality/h3-prompt-integrity.md` 与 `core/quality/director-sovereignty.md` 执行。
按 `templates/prompt-audit.template.md` 写 task/prompt-audit.md，绑定当前提示词集合摘要与应用位置。BLOCK/FIX 先修复再复核。未执行、部分完成、未验证或明确豁免，分别记录 NOT_RUN、PARTIAL、UNVERIFIED、WAIVED。
运行 `check --project P --stage prompts`。任何阶段失败，按返回的文件与错误码修复并复查。不得以格式成功替代阶段通过。
艺术质量由独立语义审核与用户裁决。仅凭文件存在、节点名或审查分数不能证明实际视觉效果。

## 执行权限和能力选择

设计时先按画面、表演、参考、声音与交付目标识别功能需求。未知能力 ID 用 `capability list` 查目录，随后 `capability list --id 实际ID`（可重复 --id）或 `--category reference` 查看实际实现、依赖、输入/输出及授权条件。目录状态不是本机可用性；不要编造 ID。音频与连续性仍须核对真实 Job/工作流和八轴。严格原生首帧/末帧/时间码及外部参考音频分别查询 video.condition.first_frame、video.condition.last_frame、video.condition.timed_keyframe、video.condition.audio_reference；实际需要时按 Job 提出请求，不能把普通参考或后期混音冒充条件。真正连续镜头分别查询 video.continuity.addguide_chain（CF 后续 Job）或 video.continuity.windowed_long_video（Tela 同一 Job）；实际作用域的接线、前序源、镜头时长、窗口数与逐窗正文必须成立。LoRA 查看每 Job 的 lora_review（实际生效权重、已有授权匹配），不把目录状态或任意 LoRA 槽当授权；正式文件验证仍走原合同。再在整体设计及真实 Job 计划基础上，准备锁定引擎、草案 build-config 和能力请求。用 `capability context --project P` 查看全部 Job 与跨 Job 阻塞；再逐个加 `--job Job编号` 比较实际绑定、候选和依赖。所有 Job 必须覆盖，使用同一最新 discovery_sha256；其它模式/拒绝候选的摘要用于定位完整 inventory，不能直接改模式。可附 `--platform-report 路径` 读取匹配的 platform --out 快照。缺快照为 unknown，执行前须复核。context 是只读投影，不代替完整 discover/resolve/decisions-check。

> **视频执行强制决策门（DICI P0）**：dance/drama/motion_transfer 在整体导演设计后、实际构建前，必须按 [core/abstraction/README.md](core/abstraction/README.md#mandatory-video-decision-loop-dici-p0) 运行 capability discover、resolve、decisions-check，逐 Job 审查工作流、模型、采样、参考、音频、连续性、LoRA、后处理。禁止跳过、凭节点名称推断能力、伪造授权或拿旧解析结果继续执行。build 生成能力执行回执，run 校验回执。纯设计与提示词不要求执行回执。准备真实生成时，在草案能力发现后必须运行 `capability platform --project PROJECT`（CF 可指定 `--base-url`），筛选当前目标环境的可行组合；blocked 修复或重新选择，unknown 不得宣称已可运行。不准因此改变锁定引擎、自动下载或降低硬要求。平台报告不替代最终 Runner 检查。在最终技术选择前读取 `references/generation-strategy-guide.md` 与每 Job 的 `strategy_review`，按 `required_comparisons` 在现有 model/sampling 决策轴填写真实候选 ID 与取舍理由；不把未实测的动态/静态画风、步数或 LoRA 名称当视觉证据。

- 先读 `references/model-selection-policy.md`，核对引擎锁和逐 Job 模型计划。模型、Adapter、LoRA、采样与 Sigma 的依赖按实际绑定验证。
- LoRA 必须在影响提示词的设计阶段按 `LORA_DECISION.md` 查同名资料并获得真实授权，后续能力阶段复核，不把授权拖到出片前。无需 LoRA 时记录真实不使用理由，不扫描无关模型目录。素材身份、安装、下载、覆盖和生成授权按用户明确决定执行。无法兑现硬要求时报告缺口与可行替代。
- capability 阶段先取生成策略指南和实际 Job 上下文，再按问题回查 DICI、模型、连续性、LoRA 及锁定平台的完整权威条款。详细资料按需加载不减少必须完成的八轴及候选比较。ComfyUI 使用用户工作流或真实包内派生图，按实际 API 图映射。Tela 使用对应模式的模板。按段换工作流须同步改映射。连续性和长镜头按 `references/generation-continuity-policy.md` 及引擎实际能力判断。非彻底硬切默认设计状态关键帧承接：按实际身体状态选上一段尾帧或本段开场锚点，与身份/场景参考分别绑定；有意换机位不等于重置动作。原生首尾帧、Ref2VA 软参考、原生时间码 pins 与真正不中断长镜头分别选型，不能互相冒充。单窗足够时不为连续性而自动窗口化或 AddGuide。
- 用 `config generate P --write` 生成配置，保持工程模板原样。用 `build --project P` 编译，`check --project P --stage build` 核对。仅预检用 `run --project P --preflight-only`。
- 用 `params show --project P --job S01` 核对值、来源及实际工作流。修改先用 `config set P 参数名 值 --preview`。启动覆盖和操作示例见 `USAGE.md`。
- 生成前报告实际 API、模型、参考文件、音频、分段、提示词路径，获得明确确认后才能用 `project run P`。已编译工程可加 --generate-only。
- 用户要求停止时按 `FIXED_PIPELINE.md` P7 同时停止 Runner 和对应引擎任务。出片后检查实际文件与审核证据，运行 `check --project P --stage final`。
- 汇报实际完成范围、产物路径、未验证项和阻塞。禁止伪造授权、调用、回执或成片通过。

## 需要细节时

- 业务触发条件、素材与路线检查见 `AGENT_ROUTE_GUIDE.md` 对应章节；以本入口与实际阶段合同为准。
- 安装、版本、CLI、跨引擎操作、参数与运行维护见 `SKILL_OPERATIONS.md` 相应章节。
- 仅涉及安装或部署时打开 `COMFYUI_SETUP_GUIDE.md`、`TELA_SETUP_GUIDE.md` 或 `references/HOST_ADAPTERS.md` 中对应内容。
