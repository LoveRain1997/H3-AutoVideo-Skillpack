# 功能 Skill 合同

每个功能 Skill 在能力目录里必须回答六件事：

1. 我能完成什么？
2. 什么情况下应该调用我？
3. 我需要什么输入？
4. 我输出什么标准产物？
5. 哪些决策不属于我的职责？
6. 我的输出由哪个脚本或下游 Skill 消费？

## 合同字段

```yaml
skill:
  id: opening-hero-keyframe
  path: skills/asset-art-director/SKILL.md
  type: functional   # director / functional / orchestrator / adapter

capabilities:
  - visual.opening_hero_keyframe
  - visual.identity_anchor

input_contract:
  - identity_anchor_asset
  - scene_anchor_asset
  - director_intent

output_contract:
  - opening_keyframe_asset
  - asset_role
  - reference_map_update

script_dependencies:
  - tools/gen_image.py
  - tools/asset_audit.py

does_not_own:
  - project_story
  - full_work_directing
  - model_runtime_selection
  - engine_switching
```

## 规则

- `capabilities` 必须引用 `capability-catalog.json` 中已存在的 ID；新增能力先登记目录。
- `input_contract` / `output_contract` 使用稳定产物名，不写临时文件名。
- `script_dependencies` 只写真正会被该 Skill 调用的脚本；不要把所有工具都列上。
- `does_not_own` 必须明确写出容易越界的决策：故事、镜头、模型、引擎、付费、发布。
- 一个 Skill 可以有多个实现路径；实现登记在目录的 `implementations`，不要写进 Skill 正文冒充唯一方案。
- 功能 Skill 不直接写 `build-config.json`。它输出标准产物，由 Resolver / Compiler 消费。

## 何时调用

导演用**能力 ID** 请求，而不是按 Skill 名字点名。Resolver 按以下顺序选实现：

1. `executable=ready` 且 `policy=allowed`；
2. 同一能力下 `priority` 更小；
3. 输入合同能覆盖请求中的输入；
4. 若都不可用，返回缺失能力或候选清单。

这样换实现不需要改导演文件。

## 输出边界

功能 Skill 可以输出：

- 创作计划（编舞、镜头、分镜、提示词）；
- 资产文件与资产角色；
- 参考权责映射；
- 审查报告与修复建议。

功能 Skill 不输出：

- `build-config.json`、`project.json`、Tela 实际参数；
- 节点号、工作流文件名、引擎槽位；
- 对用户的付费/发布承诺。

## 面向 AI 的功能说明要求

上述六项不能只用一句泛化 summary 回答。对 AI 会选择、调用或据此制定方案的功能，Owner Skill 必须说明：

1. 具体解决什么用户问题，以及输出会改变什么；
2. 哪些输入/条件满足时应该调用，哪些情况不应调用；
3. 输入字段和产物字段在业务上的真实含义；
4. 关键参数如何影响结果，是否与其他参数/开关耦合；
5. 执行前提、适用引擎、兼容限制和不支持情况；
6. 失败时会返回什么状态，是否阻断，如何修复；
7. 哪个脚本、Schema、Checker 或测试能证明该功能真实存在。

**能力目录短 summary 只作检索摘要，详细行为以 Owner Skill、接口文件、参数说明和代码为准。** 权威归属不变：Capability ID 与实现登记以 `core/abstraction/capability-catalog.json` 为准；功能语义由 Owner Skill / 对应参数文档解释；参数映射以真实工作流和参数目录为准；执行行为以代码与测试为准。不得在本文件或其他 YAML 中复制整个 Capability Registry。

优先补齐详细定位的高价值功能：`creative.director_plan_dance`（六个工作域、全片先行、导演产物权威）、`creative.dance_choreography`（动作库读取、完整链、溯源与原创边界）、`creative.camera_design`（机位物理化、物理关系优先与数字辅助锚点、镜头触发）、`creative.music_analysis`（拍点置信度、未知数据）、`execution.workflow_analysis`（UI/API 分析能给什么事实）、`execution.config_generate`（哪些字段不能手写）、`execution.capability_evidence`（证据等级）、`video.condition.*`（首帧/软参考/时间码/运行时参考的区别与引擎依赖）、`model.route_selection`（AI 选、脚本校验编译）、`post.subtitle / post.merge / post.upscale`（执行时机与限制）。

## 高价值功能 → 详细语义的权威定位（不是第二套注册表）

下表只回答"去哪里读真规则"。Capability ID 与状态仍以 `core/abstraction/capability-catalog.json` 为唯一权威；本表不复制、不改写能力定义，也不新增 ID。2026-12-15 逐项核对：

| Capability ID | 详细语义的权威文件（读全文） | 实现/验证证据 |
|---|---|---|
| `creative.director_plan_dance` | `skills/dance-director/SKILL.md`（六工作域、全片先行、导演产物权威） | `core/quality/director-sovereignty.md`、`deliverables.md`、测试 `tests/test_dance_*.py` |
| `creative.dance_choreography` | `skills/dance-choreography/SKILL.md` + `references/source-library/dance-motion-chain-h3-Rev1.14.md` 原文 + `dance-quality-system/README.md` | `dance-quality-system/build_catalogs.py --check`、`check_composition.py`；回归 `tests/test_dance_jobs.py`、`tests/test_dance_continuity_guards.py` |
| `creative.camera_design` | `skills/h3-camera-director/SKILL.md` + `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` + `references/physical-camera-and-movement.md` | `core/quality/director-sovereignty.md`、`h3-prompt-integrity.md` |
| `creative.music_analysis` | `skills/music-analysis/SKILL.md`（拍点、置信度、未知数据处理） | 分析脚本随业务 Skill 提供，不在本仓库 `tools/`；回归 `tests/test_music_review.py`、`tests/test_music_director_registration.py` |
| `execution.workflow_analysis` | `skills/cf-workflow-analyzer/SKILL.md` + `skills/workflow-adapter/SKILL.md` + `skills/python-script-generator/references/workflow-recipes.md` | `tools/analyze_workflow.py`、`tools/workflow-tools/ui_to_api.py` |
| `execution.config_generate` | `skills/python-script-generator/references/build-config.md` + `tools/gen_build_config.py` 文档字符串 | `schemas/build-config.schema.json`、`tests/test_build_template_precheck.py` |
| `execution.capability_evidence` | `core/abstraction/README.md` + `references/capability-abstraction/status-semantics.md` | `tools/capability_engine.py`、`tools/engine_capability_snapshot.py`、`tests/test_capability_decision_contract.py`、`tests/test_model_routing_config_contract.py` |
| `video.condition.*` | `skills/reference-mapper/SKILL.md` + `references/generation-continuity-policy.md` + `references/film-directing-knowledge/ASSET-STATES.md` + `OPENING-HERO-KEYFRAME.md` | `core/schemas/capability-request.schema.json`、`tests/test_entry_preparation.py`、`tests/test_storyboard_continuity_build.py`、`tests/test_generation_compiler.py` |
| `model.route_selection` | `references/model-selection-policy.md` + `skills/python-script-generator/SKILL.md`（AI 选、脚本校验编译） | `tools/model_plan.py`、`templates/tela/profiles.json`、`tests/test_model_routing_config_contract.py` |
| `post.subtitle / post.merge / post.upscale` | `skills/python-script-generator/references/build-config.md`（output/subtitles、merged_file）+ `README.md` 发布交付节 | `runner/run_all.py`、`tools/tela_upscale.py`、`tests/test_audio_delivery_mux.py`、`tests/test_delivery_trim.py`、`tests/test_audio_episode_runtime.py` |

维护规则：功能语义变更改 Owner Skill / 对应 reference；能力状态或 ID 变更改 `capability-catalog.json`；本表只在文件迁移时更新路径，不承载规则本身。

## 现有 Skill 接入方式

初期不搬目录。`capability-catalog.json` 的 `skills` 数组用元数据索引现有 Skill；现有路径保持不变。只有确实需要新目录时，才在 `skills/functional/` 下新增，不强制迁移旧 Skill。
