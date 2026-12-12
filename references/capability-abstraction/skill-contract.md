# 功能 Skill 契约

每个功能 Skill 在能力目录里必须回答六件事：

1. 我能完成什么？
2. 什么情况下应该调用我？
3. 我需要什么输入？
4. 我输出什么标准产物？
5. 哪些决策不属于我的职责？
6. 我的输出由哪个脚本或下游 Skill 消费？

## 契约字段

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
3. 输入契约能覆盖请求中的输入；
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

## 现有 Skill 接入方式

初期不搬目录。`capability-catalog.json` 的 `skills` 数组用元数据索引现有 Skill；现有路径保持不变。只有确实需要新目录时，才在 `skills/functional/` 下新增，不强制迁移旧 Skill。
