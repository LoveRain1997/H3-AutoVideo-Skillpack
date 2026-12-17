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

首次使用或旧版用户收到私人库未初始化提示时，用 `private init` 补建空库并告知一次可保存经验。按 `private status` 的授权范围读取。遇到可复用经验可建议保存，用户明确同意后才写入。私人库不可用时继续创作。CF 私人工作流按需用 `private workflow` 列出、`--name NAME` 分析，或在具体 Job 的 `capability context` 加 `--private-workflow NAME`；按 PRIVATE_LAYER.md 选择并显式接入，复用原有映射与执行门禁，禁止自动启用。生成后如有可复用技术经验，优先用 `private inspect-run --project P --run-id ID --job JOB` 核实已绑定的 Run，用户明确同意后 `private save-run`；未绑定旧 Run 不猜测配方；有 transport_observation 时区分实际传输参数、缓存平台探针和引擎内部未知事实，不把客户端耗时当 GPU 推理时间；失败和视觉结论仍按现有摘要授权流程保存。需要私人技术候选时，按授权使用 `capability context --project P --job JOB --private-term TERM`（可重复词或 `--private-lora NAME`）；仅当前任务读取，实际平台/LoRA 授权与现有门禁仍独立。用户明确要求长期默认引擎时，用 `private engine-preference --engine tela|comfyui|auto --confirmed`，不改官方默认配置。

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

创建视频工程：`project create P --template dance --scope prompts`（按实际路线与范围替换）。执行 `task next P --json`，使用返回的 commands、materials、reference_materials；完成本阶段后重查，不手猜下一步。

- 交付范围在 project.manifest.json 声明，已有 creative_context 须一致。design_only / prompts / build / generate；--scope 只缩小查询范围。扩大范围、素材身份冲突及授权须用户确认。
- INSPECT_RUNNING_TASK：先查 task status/logs，不自动清除、修改或重复启动。CONFIRM_ENGINE：未选引擎的创作工程经用户明确选择可用 `project engine confirm P --engine comfyui` 或 `--engine tela` 首次锁定；已有选择只确认同一引擎。
- 当前只支持阶段来源及 engine-lock/v2；不支持旧全文回执、旧锁迁移或 Runner 临时放行。静态预检不是实时平台验证或生成授权。实际执行入口检查交付范围；重跑先核对范围及构建条件再归档旧产物。

```text
reading plan --project P --stage design
reading page --project P --stage design --path 路线清单中的路径 --max-bytes 8192
reading open --project P --stage design
reading verify --project P --stage design
```

- plan 给出 current、deferred、on_demand、excluded。先读当前执行卡；长文用 page --outline 定位，再用 --start/--end 取原文。next_cursor 用同路径及 --cursor 续读（目录保留 --outline）；正文截断必须补读。
- open 登记当前来源版本，--content 输出核心正文；按需资料仅绑定来源身份。verify 累计核对，不证明理解或审核。合同版本变化用 `reading open --project P --stage intake --reset` 重登记，不改产物。
- 创作知识：先看 task next / reading plan 返回的 knowledge_navigation（也可直接 `knowledge browse`，无需关键词）。从身体、摄影、表演、环境、剪辑与完整案例发现可用技法，再按当前导演问题选读原文；不按风格锁类别，不强制全读或逐库打卡。已知问题用 `knowledge search --library all "动作或摄影机制"` 或指定现有库，动作编号用 `knowledge search --motion C8`。命中只定位，实际采用须回读完整适用原文。不编造来源、字段或知识。Schema 由脚本校验。适用知识按 `references/agent-knowledge-use-protocol.md`，全片设计按 `core/quality/whole-work-first.md`。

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
艺术质量由独立语义审核与用户裁决。仅凭文件存在、节点名或审查分数不能证明实际视觉效果。 提示词定稿后运行 `review prepare --project P --route ROUTE`，用宿主真实独立会话读取完整投喂并返回评审正文，再 `review write --request-sha256 HASH_FROM_PREPARE --reviewer REAL_SESSION_ID`；无独立工具时保持 PENDING。`review status` 只核本地证据，不认证会话身份。

用户提供外部 ComfyUI 视频工作流时，用 `workflow 源文件 --intake 新目录` 按 [统一接入步骤](USAGE.md#接入外部-comfyui-视频工作流) 解析。只分析时止于报告。视频提示词以审核后的原文为准，不接入 T8 或其他提示词优化插件。不得把候选图或插件目录当作运行证明。

## 执行权限和能力选择

首次在 16GB Blackwell 上评估 Tela 画质时，先复用已有样片，按 `references/generation-strategy-guide.md` 的首次画质探测运行 `quality-probe --project P`。探测与授权生成分开，普通任务不强制跑样。

1. **先设计，再选择能力。** 未知 ID 用 `capability list`、`capability list --id ID` 查真实定义、实现和依赖。设计阶段按 `references/generation-continuity-policy.md` 及 `LORA_DECISION.md` 决定状态承接与 LoRA；非彻底硬切默认设计状态关键帧，换机位不重置身体状态。普通 Ref2VA 软参考、原生首尾帧、时间码 pins、CF AddGuide 和 Tela 窗口化不可互相冒充；单窗足够不自动窗口化。音频条件不等于后期混音。LoRA 查同名资料、明确授权后才采用，不扫描无关权重。
2. **实际执行必须完整 DICI。** 锁定引擎，准备实际 Job 计划、草案 build-config 与能力请求，按 [core/abstraction/README.md](core/abstraction/README.md#mandatory-video-decision-loop-dici-p0) 运行 capability discover、resolve、decisions-check。先 `capability context --project P` 查全工程，再加 `--job JOB` 核对每个 Job，使用同一最新 discovery_sha256。八轴（工作流、模型、采样、参考、音频、连续性、LoRA、后处理）及 required_comparisons 不得省略。严格首尾帧、时间码、参考音频、AddGuide、窗口化使用已注册的具体 ID。查看 execution_conditions、lora_review；按 `references/generation-strategy-guide.md` 和 strategy_review 比较耦合的模型、Sigma、LoRA、采样候选，不能以名称猜视觉效果。其余适用模型与引擎条款按 capability 阶段的 on_demand 查。
3. **验证后编译。** 先用 `capability platform --project P --out REPORT` 获取目标环境候选，再用 `capability context --project P --job JOB --platform-report REPORT` 比较完整 Profile；平台候选不是 Job 硬条件/授权结论。优先使用 model-plan 表达整套方案，选完重新 discover/resolve/platform；（CF 可加 --base-url），blocked 先修，unknown 不称可用；不更换锁定引擎、不自动下载、不降低硬要求。context 只读，目录与静态图不证明真机。按真实 API/模板及段映射执行 `config generate P --write`、`build --project P`、`check --project P --stage build`、`run --project P --preflight-only`。实际参数查询 `params show --project P --job S01`；修改先 `config set P 参数名 值 --preview`。build 产生实际执行回执，run 复核；纯创作不要求。
4. **授权与实际交付。** 报告有效工作流、模型、参考、音频、分段、提示词与未验证项，获得明确生成授权才 `project run P`（已编译可加 --generate-only）。安装、下载、覆盖也须明确确认。停止按 FIXED_PIPELINE.md P7 同时停止 Runner 与相应引擎任务。出片后核查实际文件和审片证据，`check --project P --stage final`。按事实报告已交付、未验证、阻塞，不伪造授权、调用或视觉通过。

## 需要细节时

- 业务触发条件、素材与路线检查见 `AGENT_ROUTE_GUIDE.md` 对应章节；以本入口与实际阶段合同为准。
- 安装、版本、CLI、跨引擎操作、参数与运行维护见 `SKILL_OPERATIONS.md` 相应章节。
- 仅涉及安装或部署时打开 `COMFYUI_SETUP_GUIDE.md`、`TELA_SETUP_GUIDE.md` 或 `references/HOST_ADAPTERS.md` 中对应内容。

## 摄影与短剧持续状态（现行）

短剧和动作迁移设计阶段也使用共享 `skills/h3-camera-director/SKILL.md`。短剧的 `blocking.state_timeline`、actor_event.state_after 与 Job continuity_anchor 使用现有 Scene 时钟和 DICI，规则见 generation-continuity-policy。设计完成后以 `task next` 推进，不让独立 Job 重置人物世界状态。真实源段依赖默认在 Runner 消费前用 `film-review seam --project P --job TARGET` 取帧并记录真实观察；看到待审核时保留完成段、处理后恢复。不是引擎切换或生成授权。
