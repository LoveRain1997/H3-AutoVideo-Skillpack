---
name: python-script-generator
description: Use the fixed H3 CLI, config generator, build template and Runner. Compile verified job facts and capability decisions into actual engine-specific workflows without inventing mappings or switching engines.
---

# 统一构建与执行

## 阶段执行卡

仅适用于交付范围包含构建或执行的 H3 视频工程；纯设计、提示词、Galgame 不进入此流程。

1. 使用工程实际引擎锁、Job 模式、导演能力请求/解析、model-plan、逐 Job 决策及统一素材清单/参考映射。不能为执行而擅自修改艺术设计、换引擎、降级模型或忽略授权。上游设计、素材、模型或配置改变后，运行 `h3av capability sync --project P --generate-config`：它自动刷新发现与组合求解、核对已有决策（只让真正受影响的旧凭证失效）并在决策仍有效时重派生配置；只有出现实质冲突才回到逐 Job 决策，不让 AI 手动记忆 discover→resolve→decisions-check 命令串。
2. CF 读取真实 API 工作流，沿有效输出链分析节点、参数、参考槽及共享控制；通过现有 workflow-adapter 产生必要派生，验证悬空引用、依赖与真实连接。不得凭节点名、旧示例编号猜映射，不在 Runner 运行时偷偷修图。Tela 使用已选模式对应的包内模板和原生参数，不要求用户提供 CF 工作流。
3. 交付工程事实（段清单、prompt、统一 assets/manifest.json 与参考 `asset_id`、模型计划、能力决策、CF 分析映射）；`task advance` 在能力决策成立后自动生成 `task/build-config.json` 与来源证据，只有诊断或单独重生成时才运行 `python scripts/h3av.py config generate P --write`。动作迁移的 `task/segment-plan.json` 自动从 `master/transfer-plan.json` 派生并带 `generated_from`/哈希，禁止 AI 手写派生文件绕过门禁；`postprocess` 自动记录设计目标、请求网格估算与交付策略：默认 Native Duration First，不把预设帧数当作 H3 原始输出的硬性条件；只有项目显式 `trim_to_target=true` 才写入交付裁切预算，实际媒体事实由 Runner 写入 `run.json`。禁止手写配置、project.json 或修改 task/build.py / run_all.py；参数修改走现有 CLI。
4. 使用统一 h3av build/check 编译实际图和逐 Job 参数，核对执行回执、素材哈希、参数/采样/LoRA/模型耦合及锁定引擎，必要时重新生成配置或回到导演决策。不要仅凭有文件或格式 PASS 声称已可运行；构建后跑 `h3av run --project P --preflight-only` 核对 Dry Compile 与门禁。任何手改 workflow / 参考图 / 配置后，重新走 `capability sync --project P --generate-config` 或 build 刷新发现与执行回执，不手改 `project.json`、`task/capability-execution-receipt.json`，也不补哈希绕过过期。图片默认关闭：仅当项目显式声明 `lineart_keyframes` / 通用资产请求的 `keyframe` / `action_previsualization.required` 时，才按 `AGENT_ROUTE_GUIDE.md` 的 scope 边界与 `IMAGE_GEN.md` 用已授权本地引擎走通用 `assets needs → produce → fulfill` 生成、登记并绑定正式资产；多格分镜与动作分解宫格不二次拼版，没有预览回执或审批阶段；没有显式需求时不产生图片任务、不调用图片引擎。禁止宿主云端生图、远程 API、子代理绕过与本地不可用自动回退。`design_only`/`prompts` 不强制且不启动引擎。不提供单窗长视频路线：长镜头统一走 `windowed_long_video` 连续窗口生成或跨 Job 续接，普通短片段才用 single_pass；显存估算/历史 OOM 只提示风险并触发重新决策，不静默改路线。生成窗口不等于导演镜头，执行层分窗不要求导演重写镜头结构。
5. 实际运行前按当前平台做 readiness/preflight：CF 节点与 COMBO、服务与权重；Tela 本机运行时、模型/Adapter/LoRA、GPU、量化及媒体工具。未知如实保留，不自动下载、安装或转另一引擎。用户授权后用 h3av run / 现有项目启动入口调用唯一 Runner。正常 `h3av run P` 会自动准备项目隔离环境并预检；只想先准备不生成可用 `--prepare-only`，只读预检用 `--preflight-only`（未准备时按其提示先 prepare-only 或直接正式 run，不把“未准备”误判成模型/GPU 不可用）。
6. Runner 负责逐 Job 提交、输入注入、状态、重试/恢复、合并和真实输出。设计时间、生成事实、交付时间分层：默认按 H3 实际媒体时长合成/交付，只有显式裁切才按目标帧裁切；舞蹈音乐同步在每个 Job 生成后先用 H3 原生音频与其音乐切片做带约束的音频对齐，再做局部视频重定时，全部校准后以原始音乐母带合片；匹配不可靠或速度越界时保留原片并记录，不强行变速。最终交付/审片以实际交付成片与校准记录为准。失败不得静默重投或用图片冒充视频。遵循当前参数中心、执行策略与回执，服务生命周期按平台文档，不新写 HTTP、轮询、批处理或 GUI。

## 必要技术参考

CF：cf-server-bootstrap.md、per-segment-api.md、workflow-to-api.md、reference-strategy.md、face-identity-refine.md（小脸身份漂移备用修脸，ComfyUI 支持即默认可用，非默认自动触发）按实际需要。Tela：tela-engine.md。两者共用 build-config.md、现有 model-selection-policy / generation-strategy-guide 及 generation-continuity-policy。独立超分（`h3av upscale` / Runner `--upscale` / `post.upscale`）：权重取法与排障见仓库 `TELA_SETUP_GUIDE.md` §4「可选：独立超分权重」与 §10，显存/内存/分段口径见 tela-engine.md。详细原文里的历史备选模板和旧 Runner 参数优先级不是允许已锁工程切引擎的授权；现行项目锁与 DICI 合同为权威。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/execution-contract.md](references/execution-contract.md) | 唯一 Runner、工程事实、引擎服务、配置生成工作流 |
| [references/runner-and-build.md](references/runner-and-build.md) | 输入映射、连续性、参数、状态恢复、构建模板 |
| [references/face-identity-refine.md](references/face-identity-refine.md) | CF 已生成片段的小脸/脸部漂移返修备用路线（comfyui-h3-facerefine；默认可用，不自动触发） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## 能力接口（DICI）与脚本边界

- **AI 负责**：`domain plan`、`reference-map`、`task/capability-requests.json`、模型决策（`task/model-plan.json`）、H3 prompts；提示词正文必须逐 Job 独立创作，不能由脚本模板、数据表或统一变量填充代写。
- **脚本负责**：`task/capability-resolution.json`（`task advance` 能力阶段自动刷新，诊断命令 `h3av capability resolve`）、`build-config.json`（决策成立后由推进自动生成，诊断命令 `h3av config generate`）、`project.json`、工作流实际参数与参数快照；以及 `task split-prompts` 把逐 Job 追加完成的 `prompts/prompts-master.md` 机械切分为声明路径的独立提示词文件（只拆文件，不改正文）。
- **Runner 负责**：校验、加载、逐 Job 执行、模型切换、合并与运行证据。

`task advance` 自动执行同等的配置生成与门禁检查。`task/capability-resolution.json` 的硬要求必须全部 `satisfied`；`blocked` / `unknown` / `needs_confirmation` 不得进入编译。`config generate` 强制读取该文件：存在请求却没有 resolution、`hard_blocked` 或引擎不一致都直接失败，并把已选实现写入 `build-config.source.json`。脚本不判断怎么拍、怎么跳、人物怎么表演，也不替导演改写能力请求。找不到工作流映射时报告缺失实现，不让导演编造节点号。


