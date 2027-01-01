# 项目产物说明

本文件解释各路线项目产物的职责和边界，供人与 AI 阅读。实际必需产物、适用条件、阶段依赖、消费者与校验规则以 `core/quality/route-units.json` 为唯一机器合同；本文件不建立额外产物要求。两者不一致时，应修正本文件或合同，不保留平行权威。

## 三类角色

- **创作权威 / 源数据**：由主 AI 根据用户需求与导演设计编写，承载真正的意图、剧情、动作、分镜、表演、参考权责与提示词。不同路线只保留各自必要的创作权威，不重复写一份意思相同的“母稿”。
- **机器生成物**：由 CLI/Python 从创作权威确定性编译或调度产生（例如 `project.json`、工作流配置、执行状态、回执）。AI 读取或通过 CLI 重建，不手改派生结果。
- **审核与运行证据**：由真实审核、真实执行生成。独立审核证据保存在 `task/reviews/prompt-review-calls/`；最终成片验收保存在 `task/reviews/receipt.json`；运行与恢复状态由 Runner/CLI 写入。技术检查记录唯一写入 `task/gate-status.json`。

## 当前路线产物概览（详细合同以 route-units.json 为准）

| 路线 | 核心创作权威 | 实际提示词 | 备注 |
|---|---|---|---|
| `dance`（含 MV） | `task/director-manuscript.md`（唯一艺术权威）、`task/storyboard.json`（`storyboard/v2` 最小镜头执行合同）、`task/music-analysis.json`（有音频）、参考映射 / 连续性设计；正式视觉资产登记在 `assets/manifest.json` 与 `task/reference-map.json`，没有预览回执 | `prompts/segNN.md` | 旧 `task/art-direction.json` / `task/dance-composition.json` / `task/creative_decisions.json` 仅作 legacy 兼容读取，不是新工程产物；新工程的机器可读创作方向写在 `task/reference-map.json` 的 `creative_direction`（`creative_mode` / `reference_inputs`），导演意图正文仍只在母稿 |
| `drama` | `task/director-manuscript.md`（唯一艺术权威）、`task/drama/drama-plan.json`（最小执行合同：镜头时间轴、台词/表演事件、生成策略与参考绑定）、`task/common/`、参考映射 | `prompts/jobNN.md` | 不另建平行“母稿 JSON”或固定镜头表；场景美术描述不再要求艺术字段 |
| `motion_transfer` | `master/motion-sequence.json`（源动作/摄影事实与不确定）、`master/transfer-plan.json`（迁移授权/分段/承接/策略）、`task/reference-map.json` | `prompts/segNN.md` | 不默认输出 `task/transfer-master.md` 或 `reverse-engineering/*.md` 报告 |
| `galgame` | `task/galgame/story-master.json`（角色/分支/场景权威）、`task/galgame/assets.json`（资产台账）、场景剧本、视觉计划、Ren'Py 工程 `game/*.rpy` 与 `game/images/` | 场景/正文或视觉提示词 | 不另建平行 `story-master.md` 复述 JSON |

## 不默认生成的产物

- 不默认生成 `task/prompt-audit.md`、`task/art-review.md`、`task/review-request.md`、`task/prompt-review-request.md`：审核请求动态组装，独立审核结论进结构化证据，G1 自检留在会话。
- 不默认生成 `全部提示词合并.md`、`task/NEXT_STEPS.md`、项目级 `AGENTS.md` 或项目级 `task/transfer-master.md`；执行步骤与提示词分别通过现有任务/阅读导航和真实 `prompts/` 获取。
- 不生成重复 JSON 母稿、重复审核报告、临时汇总 Markdown 或单项目自检报告；用户明确要求独立文学作品/人工报告时才按需生成并明确其非机器权威地位。
- 工具残留与一次性文件（如 `prompt_audit.json`、`art-review-upgrade.json`、`h3-segments.json`、`time_contract.json`、`compile_status.json` 等）不进入交付；各路线 `forbidden` 列表见 `route-units.json`。

## 生成与修改边界

- 创作权威由主 AI 修改；机器生成物由 `h3av` / Runner 重新生成；运行证据只由真实执行写入。
- 审核请求、拒绝、未执行与过期状态必须如实保留；不得手写 PASS 或伪造哈希。
- 旧项目文件、旧母稿或旧审核报告不作为新项目的必需输入；需要时按当前权威数据重新组织。修改后的实际产物由现有 CLI 重新校验。
