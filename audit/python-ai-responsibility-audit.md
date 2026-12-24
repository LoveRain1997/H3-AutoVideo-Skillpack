# Python 与 AI 职责边界审计报告

日期：2026-12-24  
仓库：`D:/Users/Administrator/StudioProjects/H3-AutoVideo-Skillpack`（C 盘 `skills/h3-autovideo-skillpack` 为自动 Junction，同一工作树）  
范围：排除 `.venv` 后全部 **227** 个 Python 文件；从 `scripts/h3av.py`、`templates/build.py`、`runner/run_all.py`、`tools/project_cli.py`、`apps/__init__.py`、`launcher/entry.py`、`packaging/build_skill.py` 出发的可达文件 **103** 个。  
方法：AST 扫描（模型调用/子进程/`instruction` 等字段/Skill 读取/艺术文本）+ 导入关系 + 对 P0/P1 文件的真实调用链人工复核。本文只做审计与改造记录，不新增语义校验脚本。

## A. 审计发现

### A1. 模型调用入口

1. **正常生产审核链**：旧路径 `scripts/h3av.py review audit --reviewer-command ...` → `tools/review_receipt.py run_prompt_audit()` → `tools/drama_session.py invoke()` → `subprocess.run()` 外部 Claude/GLM CLI。该路径已在正常生产中移除：`--reviewer-command` 不再注册，`review_receipt` 不再导入 `drama_session`，只走宿主原生独立会话；无独立能力记录 `NOT_RUN`。
2. **可选实验**：`tools/drama_session.py` 仍保留显式外部命令实验能力，但不被正常生产链导入；`prepare()` 默认 `include_prompt_skill=False`，不再重复注入完整 H3 Skill。
3. **工程子进程**：`runner/run_all.py`、`templates/build.py`、`tools/gen_image.py`、`tools/audio_production.py` 等对 FFmpeg/FFprobe、ComfyUI、Tela 的调用是正常执行接口，不是模型调度，保留。

### A2. Python 中曾经维护的 AI 指令来源

| 文件 | 原问题 | 现状 |
|---|---|---|
| `tools/project_cli.py` | `semantic_review`、`storyboard`、`audio_direction` 混入长篇艺术/审核指导，dance/drama 再覆盖一套 | 改为结构化任务数据（`reviewer_mode`、`review_policy`、`review_scope`、`review_inputs`、`rules`、`status` 等），不再向 AI 发艺术指导；渲染只输出状态与命令 |
| `tools/review_coverage.py` | 内部维护 `_INSTRUCTION_HEAD/_TAIL/_QUESTIONS/G3` | 规范正文迁移到 `core/quality/art-director-review.md`，路由问题/输出合同迁移到 `core/quality/art-review-data.json`；Python 只编译审核对象、范围、哈希与请求 |
| `dance-quality-system/build_review_request.py` | `compose()` 写入 L0–L3、合理性判断、回执要求；`--g2-batch` 靠截断字符串生成 G2 指令 | 规范段落统一从 `art-director-review.md` 读取；批量使用结构化 `batch_instruction()`；保留文件发现、内嵌、版本指纹、哈希和目标范围 |
| `tools/storyboard_preview.py` | `three_layers`、`context_note`、`instruction` 硬编码静帧导演指导 | 导演简报迁移到 `core/quality/still-preview-director.md`；Python 只提供当前 Shot、动作时刻、参考与输入编号，再装配对应段落 |
| `tools/drama_timeline.py` | `voice_options`、`coverage_choice`、`review_notes` 写创作建议 | 改为能力/约束事实与回切组事实，不再给艺术处理建议 |
| `tools/contract_service.py` | 骨架 `guidance` 写机位/快照创作指导 | 改为结构说明，字段语义交 Skill 与 Schema |
| `tools/drama_session.py` | 组合完整 Skill 文本注入生成上下文 | 限定为可选实验；默认不注入 Skill |

### A3. 上下文重复与事实归属

| 内容 | 权威来源 | Python 行为 |
|---|---|---|
| 剧情母稿/分镜/表演 | `task/drama/drama-plan.json`、`task/storyboard.json` 等 | `build_drama_job_context`、`review_coverage._design_slices` 按目标提取，不复制 Skill |
| 音乐/动作设计 | `task/music-analysis.json`、`task/dance-composition.json`、`cuts_manifest` | 按段内嵌必要区间，不生成艺术标准 |
| 专业知识 | `skills/**`、`core/quality/**` | 正常流程不整本注入 JSON；`reading_receipt.stage_context` 是有界原文片段且带续读游标，不是第二套规则 |
| 审核标准 | `core/quality/art-director-review.md` + `art-review-data.json` | 只由该单一来源读取，Python 不再维护第二份 |
| 当前参考图/时间轴 | `reference-map`、`cuts_manifest` | 只给路径、角色、哈希和区间 |

`build_drama_job_context.py`、`creative_context_resolver.py`、`director_intent.py` 未发现整本 Skill 注入；`drama_session.py` 的重复注入已默认关闭。

### A4. 真实调用链结论

- 正常生产入口：`h3av.py task advance/next`、`check`、`build`、`run`、`review audit --native`、`film-review`。
- 正常生产链**不存在**自动探测/登录/启动 Claude、GLM 或其他外部模型的路径。
- `drama_session.py` 是显式实验适配器，不进入正常生产审核或生成链。
- 机器合同、哈希、签名和审核证据校验全部保留；艺术评审与工程校验不再混在同一套指令里。

## B. 职责边界与接口兼容方案

### B1. 四层职责

1. **AI 导演与创作主体**：创意、剧本、人物、表演、导演、分镜、编舞、声音、H3 提示词。
2. **Skill 专业知识**：各导演/摄影/编舞/提示词/评审 Skill 是专业知识唯一权威。
3. **Python 确定性工程层**：解析、提取、计算、编译、哈希、合同、状态、路径、执行计划。
4. **CLI 与运行引擎**：统一入口、ComfyUI、Tela、FFmpeg、审核证据与执行事实。

### B2. 接口兼容

| 位置 | 旧字段/行为 | 新字段/行为 | 兼容说明 |
|---|---|---|---|
| `project_cli.py` `semantic_review` | `default`/`instruction`/`host_independent`/`fallback`/`external_adapter`/`note` | `required`、`reviewer_mode`、`review_policy`、`review_scope`、`review_artifact`、`review_status`、`review_inputs`、`rules`、`supports_incremental`、`visual_access`、`host_transport`、`external_cli`、`allow_self_review`、`fallback_status`、`blocking_severities` | 任务渲染只显示策略、状态、回执路径与命令；不再依赖旧长文本 |
| `project_cli.py` `semantic_review_head` | `instruction` | `status`、`receipt`、`review_policy`、`reviewer_mode`、`issues` | 保留 `status`/`receipt`/`issues` 原字段 |
| `project_cli.py` `storyboard` | `command`、`instruction`、`design` | `command`、`mode`、`preview`、`await_confirmation`、`auto_still_packets` | `command` 字段不变；文案读取移至 Skill/文档 |
| `project_cli.py` `audio_direction` | `instruction` + 命令 | `draft`、`scaffold`、`validate`、`direct`、`produce`、`timing`、`auto`、`design_choices` | 原命令键全部保留 |
| `review_coverage.art_request` | `instruction` 内联字符串 | 仍保留 `instruction` 字段 | 内容由 `art-director-review.md` 统一生成；`prompt_art_review/v2` 字段集合不变 |
| `dance-quality-system/build_review_request.py` | 字符串截断生成 G2 | `batch_instruction(route)` | CLI 参数、输出文件、`--g2-batch I/N` 不变 |
| `drama_session.prepare` | 总是注入 `prompt_skill` | `include_prompt_skill=False` 默认不注入 | 需旧行为时显式传 `True`，仅实验入口使用 |

## C/D. 已执行改造

- P0-1 `tools/project_cli.py`：结构化 `semantic_review`；删除 `storyboard.instruction`、`audio_direction.instruction`、`storyboard.design`；渲染器改为状态摘要。
- P0-2 `tools/review_coverage.py`：统一规范读取（上一阶段已完成），本次补充 `common_questions` 迁移到 `art-review-data.json`。
- P0-3 `dance-quality-system/build_review_request.py`：`compose()` 的固定规范文本迁移到 `art-director-review.md`；保留数据打包与回执合同。
- P0-4 `tools/storyboard_preview.py`：静帧导演简报迁移到 `core/quality/still-preview-director.md`，Python 仅装配当前镜头事实与输入编号。
- P1 `tools/drama_session.py`：可选实验标记，`include_prompt_skill=False`。
- P1 `tools/drama_timeline.py`、`tools/contract_service.py`：去除艺术建议文本，保留事实/结构字段。
- 文档：`REVIEW_POLICY.md`、`core/quality/prompt-self-audit.md`、`SKILL.md`、`skills/dance-director/SKILL.md`、`skills/drama-director/SKILL.md`、`skills/h3-multimodal-prompt/SKILL.md` 统一到“独立 AI 艺术总监评审完整创作链”；`art-director-review.md` 增补 `packet_*` 单一规范段落。
- 工程卫生：`skills/storyboard-lineart` 补登记到 `core/abstraction/capability-catalog.json`；`PACKAGE_MANIFEST.json` 按当前工作树机械对齐（740 条，改 34，新增 0）。

## E. 验证

- 定向回归：审核/增量评审/分镜预演/动作预演/导演意图/模型路由，116 项通过后修正 `dialogue_drive` 文案适配。
- 全量回归（`D:/Users/Administrator/miniconda3/python.exe -m pytest -q`）：**688 passed, 1 skipped, 38 warnings, 27 subtests passed**。
- 提速修复：`gate.build_and_preflight`、`gate.check_all`、`project_cli` 的 `task advance/next` 整个阶段循环与 capability→preflight 准备路径改为单次累计 reading 校验并按阶段切片复用；Runner preflight 复用已校验的 reading 结果给 prompt audit，避免重复 `verify_receipt`。不引入缓存、不降低门禁。
- 历史失败项处理：
  - `test_homophone_at_line_end_still_passes`：代码无问题；sandbox Python 缺 `pypinyin` 导致回退逐字比较。改用带 `pypinyin` 的 miniconda 环境后通过。
  - `knowledge check --repo`：新 `skills/storyboard-lineart/SKILL.md` 未登记；补 catalog capability/skill/implementation 后通过。
  - `PACKAGE_MANIFEST.json` 哈希：按当前工作树机械对齐后通过。
- 边界说明：文字艺术评审不能宣称已经验证实际画面美感；成片艺术评审需用户明确授权看图，另行记录。低/高能力模型消融（P01–P12）本阶段仅完成结构与回归验证，真实出片对照需在用户授权的创作任务中另行记录。

## F. 逐文件清单（227 个）

说明：“直接生成AI提示词”仅指 Python 自己编写并返回给 AI 的创作/审核指导；“间接生成”指从统一规范文档编译任务请求，Python 不维护审美标准；“调用模型”除 `drama_session` 实验入口外，正常生产链不再有外部 AI CLI。

| 文件 | 直接生成AI提示词 | 间接生成 | 调用模型 | 读取Skill | 艺术规则硬编码 | 被导入 | 正常生产链 | 处置 |
|---|---|---|---|---|---|---|---|---|
| apps/__init__.py | 否 | 否 | 否 | 否 | 否 | 无 | 是 | 保留（事实编译/执行接口） |
| dance-quality-system/build_catalogs.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| dance-quality-system/build_review_request.py | 否 | 是（读取统一评审规范与数据） | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 已按 P0/P1 收敛或限制为实验入口 |
| dance-quality-system/check_composition.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| dance-quality-system/review_io_contract.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（非正常生产链） |
| dance-quality-system/selfcheck.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| galgame_assets.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| galgame_launcher.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 见导入关系 | 否 | 保留（非正常生产链） |
| launcher/entry.py | 否 | 否 | 否 | 否 | 否 | 无 | 是 | 保留（事实编译/执行接口） |
| packaging/build_skill.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| runner/run_all.py | 否 | 否 | 否（仅工程工具/引擎） | 是 | 是（见正文说明） | 见导入关系 | 是 | 保留（机械合同/执行） |
| scripts/h3av.py | 否 | 否 | 否（已移除 --reviewer-command） | 是 | 提及 | 见导入关系 | 是 | 已完成外部 CLI 移除/证据分流 |
| templates/build.py | 否 | 否（构建/执行模板） | 否 | 是 | 是（见正文说明） | 无 | 是 | 保留（机械合同/执行） |
| tests/audio_test_support.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 否 | 保留（测试） |
| tests/execution_test_support.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 否 | 保留（测试） |
| tests/storyboard_continuity_support.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（测试） |
| tests/test_action_previsualization.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（测试） |
| tests/test_asset_model_paths_contract.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_audio_ace_adapter.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_audio_contract.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_audio_decision_and_dialogue_relations.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_audio_delivery_mux.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 否 | 无 | 否 | 保留（测试） |
| tests/test_audio_episode_runtime.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_audio_timeline_mix.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（测试） |
| tests/test_audio_voice_music.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（测试） |
| tests/test_audit_migration_decision.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_build_snapshot_refresh.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_build_template_precheck.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_cache_parallel_and_cli.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_capability_decision_contract.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_combat_vfx_directing.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_compiler_and_audit_pipeline.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_cross_route_consistency.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_dance_continuity_guards.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_dance_jobs.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_dance_reference_analysis.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_dance_singing.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_delivery_trim.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_dialogue_audio_audit.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（测试） |
| tests/test_director_intent.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_director_map.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_director_map_audit.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_director_style.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_drama_binding.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_drama_board.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_drama_state.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_edit_plan.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_edit_plan_dance.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_entry_ownership_review_basis.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_entry_preparation.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_global_work_consistency.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_incremental_review_closure.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_knowledge_architecture.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_media_time_boundaries.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_model_routing_config_contract.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_music_director_registration.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_music_review.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_mv_contract_wiring.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（测试） |
| tests/test_mv_failure_injection.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_mv_paths.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_mv_preview_invalidation.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_packaging_build_skill.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_plan_derivation_and_request_evidence.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_portable_core.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_private_library.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_production_flow.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_render_resources.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_resource_runtime.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_review_coverage.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_run_dependencies.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_runner_review_control.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_runner_ui_to_api.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（测试） |
| tests/test_runtime_admission.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_runtime_sync_task_state.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_shot_index_board.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_slot_adaptation.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（测试） |
| tests/test_stage_and_reading_contract.py | 否 | 否 | 否 | 是 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_storyboard_canvas.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_storyboard_continuity_build.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_storyboard_continuity_e2e.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_storyboard_continuity_module.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_storyboard_continuity_pipeline.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tests/test_storyboard_preview.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（测试） |
| tests/test_tela_optimizations.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（测试） |
| tests/test_work_consistency.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（测试） |
| tools/absorb_reference_workflows.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/ace_adapter.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/add_lora.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| tools/analyze_workflow.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/artifact_compiler.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/asset_audit.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/asset_canvas.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/asset_manager.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/asset_resolver.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/audio-lyric-splitter/scripts/align_lyrics_local.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/audio-lyric-splitter/scripts/analyze_audio.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/audio-lyric-splitter/scripts/cut_by_lyrics.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| tools/audio-lyric-splitter/scripts/separate_voice.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/audio-lyric-splitter/scripts/transcribe_lyrics.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/audio_batch.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/audio_binding.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/audio_decision.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/audio_production.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/build_drama_job_context.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/build_launcher_exe.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/capability_combinations.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/capability_decision.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/capability_engine.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/check_deliverables.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/comfy_image_task.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/compat.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/condition_ast.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/continuity_capability.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/contract_service.py | 否（骨架路由元数据） | 否 | 否 | 否 | 否（结构说明） | 见导入关系 | 是 | 已按 P0/P1 收敛或限制为实验入口 |
| tools/creative_context_resolver.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/dance_jobs.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/dance_reference_analysis.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/dance_singing.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/describe_generation.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/design_binding.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/diagnose.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/dialogue_audio_audit.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/director_capability_match.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/director_intent.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/director_map.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/doc_drift.py | 否 | 否 | 否 | 是 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/drama_binding.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/drama_board.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/drama_session.py | 否（仅可选实验） | 否 | 是（仅可选实验） | 是 | 是（见正文说明） | 见导入关系 | 否 | 已按 P0/P1 收敛或限制为实验入口 |
| tools/drama_state.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/drama_timeline.py | 否（已事实化） | 否 | 否 | 否 | 否（事实化） | 见导入关系 | 是 | 已按 P0/P1 收敛或限制为实验入口 |
| tools/edit_plan.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/effective_job.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/enable_continue_chain.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/engine_capability.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/engine_capability_snapshot.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/engine_limits.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/engine_lock.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/engine_profile.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/engine_request_evidence.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/engine_retire_gate.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/engine_scan.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/engine_smoke_matrix.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/engine_views.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/entry_preparation.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/execution_evidence.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/expand_workflow_image_slots.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/film_review.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/final_format.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/galgame_visual_plan.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/gate.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/gate_status.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/gen_build_config.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/gen_image.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/generation_strategy.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/graph_facts.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/h3_rules/__init__.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（机械合同/执行） |
| tools/h3_rules/anchor.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（机械合同/执行） |
| tools/h3_rules/contracts.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（机械合同/执行） |
| tools/h3_rules/craft.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（机械合同/执行） |
| tools/h3_rules/drama.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（机械合同/执行） |
| tools/h3_rules/prompt_contract.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（机械合同/执行） |
| tools/h3_rules/syntax.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（机械合同/执行） |
| tools/image_engine_adapter.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/import_renpy_story.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/init_creative_project.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/knowledge_architecture.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/launcher_scripts.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/local_check.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/local_image.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/lora_compat.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/lora_decision.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/lora_metadata.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/lora_payload.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/lora_prune.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/make_tela_view.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/media_env.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/model_catalog.py | 否 | 否 | 否 | 是 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/model_plan.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/music_review.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/parameter_catalog.py | 否 | 否 | 否 | 是 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/parameter_ledger.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/platform_readiness.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/playback_manager.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/portable_env.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/private_library.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/project_backup.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/project_cli.py | 否（结构化任务数据） | 否 | 否 | 是 | 是（见正文说明） | 见导入关系 | 是 | 已按 P0/P1 收敛或限制为实验入口 |
| tools/project_workspace.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| tools/read_comfy_png.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/reading_receipt.py | 否 | 否 | 否 | 是 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/resource_runtime.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/review_coverage.py | 否 | 是（从 art-director-review.md 与 art-review-data.json 编译） | 否 | 否 | 否（读取统一 JSON） | 见导入关系 | 是 | 已按 P0/P1 收敛或限制为实验入口 |
| tools/review_receipt.py | 否 | 否（证据/传输，不写审美标准） | 否（正常链仅宿主原生会话） | 否 | 是（见正文说明） | 见导入关系 | 是 | 已完成外部 CLI 移除/证据分流 |
| tools/route_validators.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/run_behavior_cases.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/run_dependencies.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/run_metrics.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/runtime_paths.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/runtime_sync.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/sanitize_workflow.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/scheduler.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/setup_comfyui.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/setup_tela.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/shot_index_board.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/sigma_schedule.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/storyboard_canvas.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/storyboard_continuity.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/storyboard_preview.py | 否 | 是（从 still-preview-director.md 编译） | 否 | 否 | 否（读取统一规范） | 见导入关系 | 是 | 已按 P0/P1 收敛或限制为实验入口 |
| tools/subtitle_delivery.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/task_control.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/tela_env.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/tela_migrate.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/tela_optimizations.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/tela_quality_probe.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/tela_upscale.py | 否 | 否 | 否（仅工程工具/引擎） | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/tela_window_plan.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/timeunits.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/token_ledger.py | 否 | 否 | 否 | 是 | 是（见正文说明） | 无 | 否 | 保留（非正常生产链） |
| tools/validate_extra_model_paths.py | 否 | 否 | 否 | 否 | 是（见正文说明） | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/verify_task_scaffold.py | 否 | 否 | 否 | 否 | 提及 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/verify_workflow_inputs.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/voice_profile_hash.py | 否 | 否 | 否 | 否 | 否 | 无 | 否 | 保留（非正常生产链） |
| tools/workflow-tools/ui_to_api.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 是 | 保留（事实编译/执行接口） |
| tools/workflow_profile.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
| tools/workflow_resolver.py | 否 | 否 | 否 | 否 | 提及 | 无 | 否 | 保留（非正常生产链） |
| tools/workflow_signature.py | 否 | 否 | 否 | 否 | 否 | 见导入关系 | 否 | 保留（非正常生产链） |
