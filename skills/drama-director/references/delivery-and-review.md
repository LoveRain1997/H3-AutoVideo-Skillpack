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

## 10. 唯一导演计划

新任务只生成当前导演计划，按 §1 完成设计；不创建平行计划文件或第二套批准状态。

## 11. 写 H3 提示词：成稿规则（测试脚本核的就是这些）

> **模式先定（写正文前第一步）**：先按 `model-plan` 的 `profile_id` 与 Job 硬需求定 `h3_mode`，再按 `h3-multimodal-prompt` §1 选字段族；参考图数量只影响 Ref2VA 内部的槽位，不单独决定模式。Job 的 `h3_mode` 必须与正文字段族一致：Ref2VA 只能写六段（`subject_definitions → summary → retention_analysis → detailed_description → overall_soundscape → non_diegetic_music`），其余模式只能写 `integrated_multimodal_description` 三段族。

> **导演判断怎么进正文**：按 `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 的 H3 落点表，把空间、表演拍、切点、光向、声源分别写进 `detailed_description`、`overall_soundscape`、`non_diegetic_music`；术语名（Spine、Fulcrum、Triangle）不进入正文。剧情目的留在 `summary`，参考权责留在 `retention_analysis`，不要把导演分析整段复制进提示词。

> **矛盾诊断（写正文前）**：按 `references/contradiction-audit.md` 检查镜头语法 / 动作与时间窗 / 运镜与动作 / 参考图权限 / 段间承接 / 声音与内容六类冲突。格式问题由测试脚本报告，语义冲突由导演回到母稿定位，涉及用户锁定项时保留约束。

> **画面美术**：每一镜的画面基调（光向、软硬、光比、色温、色彩、景深、质感）按 `references/visual-art-direction.md` 的六个美术通道定；Scene 先定基调，Job 只承接、不另起一套。**每个 Scene 的 `art_direction` 五键（lighting/color/depth/texture/mood）必填**。

> **交接**　每个 Job 的 `handoff_in` 和 `handoff_out` 都写英文 `prompt_anchor`。描述可见的姿态、朝向、受力、道具和动量，保持相邻镜头的事实一致。跳时或换视点时写清变化。逐字复述无法替代上镜的连续性载体。

> **文字意见**　按[审核政策](../../../REVIEW_POLICY.md)执行。用户要求独立意见时按[审核协议](../../../core/quality/review-protocol.md)获取，禁止将自查当作独立评审。

短剧输出无字幕母版。字幕只在用户明确要求时按 USAGE.md 的独立字幕流程处理。按[写作指引](../../../references/writing-anti-ai-slop.md) §5 区分逐字字幕与译配。逐字轨保留原句，译配只改获准的语言轨，核对说话人、语气、否定、数量与时间窗。遇到上游台本问题回到母稿，别在烧录前单改一份字幕。

## 12. 按范围交付

按[路线合同](../../../core/quality/route-units.json)和 `task advance` 的实际阶段核对。整集设计以 `task/drama/drama-plan.json` 为准，正式提示词为 `prompts/jobNN.md`。Job 上下文由 CLI 派生，修改母稿后重查受影响的镜头。素材不齐时可做文字试排，不得宣称已绑定。

默认不另出导演卡、进度报告、提示词汇总或审批副本。显式的确认、先审后拍和生成授权各自生效。正式短剧交付仍需通过成片验收。
