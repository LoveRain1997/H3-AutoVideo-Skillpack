# 短剧导演 — delivery-and-review

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。默认交付文字导演计划；用户启用 IMAGE_GEN.md 时允许独立预演，预演不替代计划或批准。创作确认与生成授权分开。

## 8. 与共享 Core 的关系

- 事实只写进 `task/common/canon.json`（`source_fact` 必须有来源；`creative_proposal` 不得伪装原著）；本计划通过 `evidence_refs: CAN-*` 引用，不复制事实正文。
- 参考图权责分两层：`task/common/reference-registry.json` 逐维声明 `authoritative / reference_only / inspiration_only / forbidden`（共享 Core 启用时是权责裁决层）；`task/reference-map.json` 把同一权责落到每个 Job 的具体文件与槽位（构建实际读取层）。两层必须同向：map 不得把 registry 的 `authoritative` 维度降级或换图，registry 改了权责就要同步 map。计划的构图/机位描述**不得覆盖 `authoritative` 维度**。
- **图片是事实，提示词只声明映射。** 用户指定为主参考的图在其授权维度内就是外观权威：提示词写「哪张图对应谁、保留哪些维度」，不再用文字复述脸型、发型、发色、肤色、体型、身高、服装细节。只有用户明确要求改动时才描述改动项，并写一行 `APPEARANCE CHANGE`。缺字段、缺映射是错误；多写一段外观描写同样是错误，会和图片打架。
- 资产（锚点/状态图）引用 `AST-*`；canonical 锚点变更属于审批门动作。
- 重大取舍追加 `task/common/decisions.jsonl`（候选数量不是固定配额，低风险选择直接定但留一句理由）。

## 9. 知识的正确用法（研究证据，不是流程步骤）

拉片研究原文（`research-archive/drama-lapian-research/`，已移出活动 references 路径）、决策卡、物理机位词典降级为**非规范性参考**：

- 仅当导演存在明确的未知问题时按需读取；不存在“每场必须检索 2–4 条候选”的要求。
- 检索结果只是证据候选，不得自动决定镜头类型或运镜；采用时在 `technique_refs` 或 Decision 里留痕，原文不进 H3 正文。
- `DR-*` 规则编号、技法名、研究解释**永远不出现在 H3 提示词正文**。

## 10. 旧体系（migration-only，不是活动流程）

`director-plan` v1/v2/v3、D0–D6、`task/director_plan.json`、`knowledge_decisions`、旧100分评分卡及决策卡均已退役。新任务只生成当前导演计划，按 §1 完成设计与独立审核，不创建旧字段、不迁移旧批准。

## 11. 写 H3 提示词：成稿规则（测试脚本核的就是这些）

> **模式先定（写正文前第一步）**：先按 `model-plan` 的 `profile_id` 与 Job 硬需求定 `h3_mode`，再按 `h3-multimodal-prompt` §1 选字段族；参考图数量只影响 Ref2VA 内部的槽位，不单独决定模式。Job 的 `h3_mode` 必须与正文字段族一致：Ref2VA 只能写六段（`subject_definitions → summary → retention_analysis → detailed_description → overall_soundscape → non_diegetic_music`），其余模式只能写 `integrated_multimodal_description` 三段族。

> **导演判断怎么进正文**：按 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的 H3 落点表，把空间、表演拍、切点、光向、声源分别写进 `detailed_description`、`overall_soundscape`、`non_diegetic_music`；术语名（Spine、Fulcrum、Triangle）不进入正文。剧情目的留在 `summary`，参考权责留在 `retention_analysis`，不要把导演分析整段复制进提示词。

> **矛盾诊断（写正文前）**：按 `references/contradiction-audit.md` 检查镜头语法 / 动作与时间窗 / 运镜与动作 / 参考图权限 / 段间承接 / 声音与内容六类冲突。格式问题由测试脚本报告，语义冲突交评审并按用户确认的意见处理。

> **画面美术**：每一镜的画面基调（光向、软硬、光比、色温、色彩、景深、质感）按 `references/visual-art-direction.md` 的六个美术通道定；Scene 先定基调，Job 只承接、不另起一套。**每个 Scene 的 `art_direction` 五键（lighting/color/depth/texture/mood）必填**。

> **交接可执行**：每个 Job 的 `handoff_in` / `handoff_out` 必须带英文 `prompt_anchor`，相邻 Job 的 `out` 与下一个 `in` 必须是同一句；正文开头与 `SEGMENT ENDING` 逐字复述它。`prompt_anchor` 只写非五官的可见状态（视线方向、头部朝向、呼吸与停顿、手部/肩背/重心/道具位置），不写眉眼唇颌、肤色、五官或面部描写（正文会逐字复述，脸部只引用参考图）。

> **艺术自检（格式检查通过之后、提交之前）**：用 `build_review_request.py --route drama --project <项目>` 动态输出自足投喂包到 stdout（不写 `task/review-request.md`）：本业务导演台、导演计划/设计依据与全部 `prompts/jobNN.md`。交给未参与写作的独立审核者一次读完全片并返回结论，结果写回当前会话或 `task/reviews/prompt-review-calls/` 结构化证据，不默认落盘 `task/prompt-audit.md` 或 `task/art-review.md`。

短剧输出无字幕母版。字幕只在用户明确要求时按 USAGE.md 的独立字幕流程处理。按[写作指引](../../../references/writing-anti-ai-slop.md) §5 区分逐字字幕与译配。逐字轨保留原句，译配只改获准的语言轨，核对说话人、语气、否定、数量与时间窗。遇到上游台本问题回到母稿，别在烧录前单改一份字幕。

## 12. 交付物清单（缺一不可进入 H3 提示词）

| 产物 | 路径 | 完成条件 |
|---|---|---|
| 创作上下文 | `task/creative_context.json` | 开工前自查：已读 Skill、物料、`execution.engine` 写全 |
| 导演计划 | `task/drama/drama-plan.json`（v2） | 按 schema 写全（含 `scene_timeline` 七轨、`voice_profiles`、每场 `audio_direction`、每个 Shot 的 `edit_relation`、每个 Job 的 `shot_refs` / `continuity_mode` / `handoff.audio`；不再要求 `seam_method`） |
| 评审报告 | `task/reviews/`（review-report/v2） | 独立评审一轮，意见已记录 |
| 用户确认 | `task/approval.json` | `sha256` 与当前计划一致 |
| 能力登记 | `task/common/capability-registry.json`（capability-registry/v1） | 如实登记：`verified` 的记录带真实证据 |
| Job 上下文 | `task/generation/contexts/<JOB>.json` | `python tools/build_drama_job_context.py <计划> --all-jobs`，每个 Job 一份 |
| 整集导演设计 | `task/drama/drama-plan.json`（含完整剧情、台词、表演、分镜与时间轴） | 先于任何分段提示词形成；不另写 episode-master.md |
| H3 提示词 | `prompts/jobNN.md`，由 h3-multimodal-prompt 按上下文产出 | 格式检查通过，用户确认可以进入生成 |

**清单之外不建文件**：逐镜分镜 Markdown、镜头表、人物小传、情节分析、自评与进度记录都不写——镜头设计只存在于 `drama-plan.json` 和 `prompts/jobNN.md`，取舍理由只有重大项才追加 `task/common/decisions.jsonl`。每个产物谁在读见 `core/quality/deliverables.md`。

**禁止**：计划未经用户确认就写最终提示词；一个 Job 的 `[Shot]` 数量与 `shot_refs` 对不上，或把互不相关的场景硬塞进一个 Job；把“电影感”“专业运镜”当要求写进提示词；把规则编号或中文规划注记写进 H3 正文；在写作过程中逐个运行校验脚本。

