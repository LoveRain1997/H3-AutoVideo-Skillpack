# 实际产出边界（四条业务线通用）

本文件是「AI 在项目里到底该写哪些文件」的唯一权威。各路线 SKILL 的交付清单与本文件冲突时，以本文件为准。

## 0. 三条规则

1. **一份事实只有一个家。** 切段时间只在 `cuts_manifest.json`，动作链只在 `dance-composition.json`，剧情与分支只在 `story-master.json`，能力状态只在 `capability-registry.json`。别处一律引用，不复制。
2. **写出来的文件只有三种归宿：下游要读（AI 写）／机器生成（AI 不写、不改）／不产出。** 没有消费者的文件不写。
3. **报告类全项目只留两份，职责不同**：`task/prompt-audit.md`（G1/G2/G3 提示词一致性审计：BLOCK/FIX/REVIEW/PASS，发现硬冲突必须修复）与 `task/art-review.md`（独立艺术评审：只给建议、不评分、不阻断，用户决定是否采纳）。门禁证据另存为 `task/reviews/receipt.json`（有效评审）或 `task/reviews/skip.json`（用户明确跳过），由 `h3av review` 生成；prose 不会把 review 刷成 REVIEWED。检查结果不再落盘成报告——`scripts/h3av.py check` 的输出直接作为工具结果返回给 AI，唯一持久化机器记录是 `task/gate-status.json`（2026-12-11 收束，`contract-check.json`/`gate-report.md` 废止）。AI 不写自评、进度、分析、总结类 Markdown。

| 文件 | 职责 | 写入者 |
|---|---|---|
| `task/review-request.md` | 艺术评审输入 | 现有生成器 |
| `task/art-review.md` | 艺术评审结果 | 评审 AI |
| `task/prompt-review-request.md` | 提示词语义审核输入 | 现有生成器 / `review audit` |
| `task/prompt-audit.md` | 提示词语义审核结果 | 审核 AI |
| `task/gate-status.json` | 合同检查结果 | 检查脚本 |
| `task/storyboard-preview.json` | 短剧与舞蹈/MV 的全片视觉分镜合同回执（覆盖全部计划 Shot/动作时刻；普通分镜审阅默认 `asset_kind: storyboard_lineart` 专业线稿，真实静帧/动作预演按需；与 H3 `keyframe_shots` 策略独立） | `preview --source lineart --execute` / `preview --source still --execute` / `pack` 机器检查通过后自动登记；可选 `approve` 仅记录用户或获授权 AI 的实际看图反馈，不是门禁必要条件 |

机器可读版产物合同：`core/quality/route-units.json`（由 `tools/check_deliverables.py` 执行）。本文件与其冲突时，以 route-units.json 为准。

「想过」的证据只记选择，一句话理由，不写论述。下游不读的内容，留在对话里，不落盘。

---

## 1. 舞蹈（dance）

### AI 必写（下游真实消费）

| 产物 | 谁在读 |
|---|---|
| `task/creative_context.json` | `check_deliverables.py` 对账（脚本回写可确定的素材路径与哈希） |
| `task/build-config.json` | `templates/build.py` |
| `task/reference-map.json` | reference-mapper；评审投喂包 |
| `task/music-analysis.json`（有音频才写；没有就不建文件） | 评审投喂包 |
| `task/art-direction.json`（导演构思：视觉命题、视觉母题、音乐戏剧结构、镜头语法、剪辑语法、参考权责；全片方向的权威） | 评审投喂包（审核对照「设计想做什么 / 提示词做成了什么」） |
| `task/dance-composition.json`（编排唯一源） | 合同校验器；评审投喂包 |
| `task/storyboard.json`（镜头时间轴唯一源；Segment 是音乐/音频切段与整段镜头时间轴，Job 是引擎生成窗口，Shot 是导演镜头） | storyboard 校验器；评审投喂包 |
| `task/creative_decisions.json`（只记 use / not_use / unsupported / needs_user_confirmation + 一句理由） | 提示词校验器 |
| `task/knowledge_trace.json`（只登记「动链编号 → 动作库行号」，不写说明） | 来源校验器 |
| `task/segment-plan.json`（由 storyboard 的段落/多 Job 分区适配，只补 handoff、机位摘要、prompt_file 与音频切片） | `templates/build.py` |
| `task/master-prompt.md` + `prompts/segNN.md`（多 Job 时为 `prompts/segNN-jMM.md`） | 母稿校验、批次校验、H3 审计、runner |
| `task/prompt-audit.md`（G1/G2/G3 审核回执；`task/art-review.md` 是艺术评审，两者不能合并） | `check_deliverables.py`、build |
| `task/art-review.md`（评审会话写，导演不写） | 导演按回执修改 |

### 机器生成（AI 不写、不改）

`task/cuts_manifest.json`（audio-lyric-splitter）、`project.json` / `workflow*.api.json` / `execution-policy.json` / `全部提示词合并.md`（build.py）、`task/review-request.md`（艺术评审输入，生成器）、`task/prompt-review-request.md`（提示词语义审核输入，生成器 / `review audit`）、`task/reviews/receipt.json` / `skip.json`（`h3av review` 写入的正式证据）、`task/gate-status.json`（`h3av.py` → `check_deliverables.py` 写入的唯一最终机器记录；`gate.py` 只查格式、不写任何状态文件）、`task/lora_decision.json`（LoRA 决策流程）。

### 不产出

`prompt_audit.json`、`art-review-upgrade.json`（经验上收写进 `art-review.md` 末节「经验上收」，没有就写一句「本轮无」）、`time_contract.json`、`compile_status.json`（测试脚本不要求）、`h3-segments.json`、`workflow-analysis.json`、`choreography.json`（已退役）、任何自评／进度／分析类 Markdown。

---

## 2. 短剧（drama）

### AI 必写

| 产物 | 谁在读 |
|---|---|
| `task/creative_context.json` | check_deliverables.py 对账（脚本回写可确定的素材路径与哈希）|
| `task/drama/drama-plan.json`（导演计划；不需要 approved 才能读） | 格式检查、Job 编译器、评审投喂包 |
| `task/episode-master.md`（整集母稿） | 母稿校验、批次校验、评审投喂包 |
| `prompts/jobNN.md` | 批次校验、H3 审计、runner |
| `task/common/capability-registry.json`（只在声称 `verified` 时改；没真实证据就保持 `unverified`） | 能力门 |
| `task/common/canon.json` / `reference-registry.json` / `asset-registry.json`（用了共享 Core 才写） | 上下文检查、评审投喂包 |
| `task/reviews/`（条件产物：只有计划声明 `review_refs` 时才需要；评审会话写） | 计划校验器核对 `review_refs` |
| `task/prompt-audit.md`（G1/G2/G3 审核回执；不能和 `task/art-review.md` 合并） | `check_deliverables.py`、build |
| `task/art-review.md`（评审会话写） | 导演按回执修改 |

`task/common/decisions.jsonl` 不是必写：只有重大取舍追加一行。

### 机器生成

`task/generation/contexts/<JOB>.json`（测试脚本编译）、`task/review-request.md`（艺术评审输入，生成器）、`task/prompt-review-request.md`（提示词语义审核输入，生成器 / `review audit`）、`task/gate-status.json`（`h3av.py` → `check_deliverables.py` 写入的唯一最终机器记录；`gate.py` 只查格式、不写任何状态文件）。

### 不产出

逐镜分镜 Markdown、镜头表、人物小传、情节分析、任何自评／进度类文件。镜头设计只存在于 `drama-plan.json` 和 `prompts/jobNN.md`。

---

## 3. 动作迁移（motion_transfer）

### AI 必写

| 产物 | 谁在读 |
|---|---|
| `task/creative_context.json` | check_deliverables.py 对账（脚本回写可确定的素材路径与哈希）|
| `task/build-config.json` | `templates/build.py` |
| `reverse-engineering/<source_id>.json` 每个参考来源一份结构化证据（`source-evidence/v1`：看到了什么、证据帧、事实三态、缺口；不写 Markdown 报告） | 评审投喂包、设计核对 |
| `task/reference-map.json`（目标人物映射，左右身份全片锁定） | 评审投喂包、提示词引用 |
| `master/motion-sequence.json`（动作序列唯一源） | 迁移校验器、`master/transfer-plan.json` 引用 |
| `master/transfer-plan.json`（模式与分段计划，`segments` 在这里） | 迁移校验器 |
| `prompts/segNN.md` | 批次校验、H3 审计、runner |
| `task/prompt-audit.md`（G1/G2/G3 审核回执；`task/art-review.md` 是艺术评审，两者不能合并） | `check_deliverables.py`、build |
| `task/art-review.md`（评审会话写） | 导演按回执修改 |

### 机器生成

`task/review-request.md`（艺术评审输入，生成器）、`task/prompt-review-request.md`（提示词语义审核输入，生成器 / `review audit`）、`task/gate-status.json`、`project.json` / `workflow*.api.json`（build.py）。

### 不产出

`task/video_forensics.json`、`task/choreography_breakdown.json`、`task/segment_plan.json`、反推中文报告、`reverse-engineering/*.md`、onset 表单独落盘。这些内容分别归入 `reverse-engineering/<source_id>.json`（结构化证据）、`master/motion-sequence.json`（动作）、`master/transfer-plan.json`（分段与段末交接）。

`task/transfer-master.md` 不再默认生成：动作、迁移决策、分段与参考权责分别由现有结构化权威承载；如用户明确需要人类可读汇总，可按需从这些权威派生只读报告，不作为校验输入或第二权威。

---

## 4. 视觉小说（galgame）

### AI 必写

| 产物 | 谁在读 |
|---|---|
| `task/creative_context.json` | check_deliverables.py 对账（脚本回写可确定的素材路径与哈希）|
| `task/galgame/story-master.json`（唯一设计源：剧情弧、角色 `identity_anchor`、场景 `scene_anchor`、分支图 `route_graph`、资产计划 `asset_plan` 全在这一份） | 结构校验器、评审投喂包、母稿编译依据 |
| 原文事实账本一份（`canon/v1`，`entries` 不得为空；用共享 Core 时放 `task/common/canon.json`，也可以放项目内其他路径，位置由 `story-master.json` 的 `source.canon_ledger` 指向，路径须相对项目根、不许绝对路径与 `..` 越界） | 结构校验器、评审投喂包（两者都只按这个引用定位，指向的文件缺失就报错，绝不回退默认位置） |
| `task/story-master.md`（JSON 的直译母稿：场景顺序与分支，不新增设定） | 母稿校验、批次校验、评审投喂包 |
| `galgame.json`（运行数据） | galgame-runtime / launcher |
| `prompts/sceneNN.md` | 批次校验、runner |
| `task/art-review.md`（评审会话写） | 导演按回执修改 |

启用 CF 时：`workflows/image.api.json`、`workflows/image_map.json`。

### 机器生成

`task/review-request.md`（艺术评审输入，生成器）、`task/prompt-review-request.md`（提示词语义审核输入，生成器 / `review audit`）、`task/gate-status.json`、`assets/` 下已生成的图片。

### 不产出

`character_bible.md`、`world_scene_bible.md`、`route_graph.md` / `route_graph.json`、`visual_asset_plan.md`、`task/knowledge_trace.json`（galgame 的知识证据就是 `story-master.json`）。角色与场景锚点、分支图、资产计划只存在于 `story-master.json`，不另立平行文档。空账本（`entries: []`）不算交付：它合规但证明不了原文事实已读完。

短剧可选 task/edit/edit-plan.json。启用后以 task/edit/edit-verify.json 绑定的剪辑成片为交付对象，保留原始合并版与实际审片要求。
