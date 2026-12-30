# 导演接口

导演只写创作效果、硬约束和输入资产，不写执行实现。

## 1. 先写能力请求

```json
{
  "schema": "capability-request/v1",
  "job_id": "S01",
  "requests": [
    {
      "request_id": "open-01",
      "capability_id": "visual.opening_hero_keyframe",
      "necessity": "hard",
      "scope": {"job_id": "S01"},
      "inputs": {
        "identity_reference": [
          {"asset_id": "character_anchor_01", "role": "identity_costume"}
        ],
        "scene_reference": [
          {"asset_id": "bedroom_scene_01", "role": "environment"}
        ]
      },
      "requirements": {
        "identity_preservation": "hard",
        "costume_preservation": "hard",
        "pose_design": "director_controlled",
        "composition": "director_controlled",
        "output_quality": "high"
      },
      "outputs": ["opening_keyframe_asset"],
      "downstream": ["video.condition.first_frame"],
      "fallback": {"allow_soft_reference": false}
    }
  ]
}
```

用户明确锁定具体实现时，把目录中的 ID 写入请求的 `requirements.implementation_id`。仅在该能力下解析这一项，冲突、缺依赖或待授权时保留缺口。解析记录只表示选择，执行仍以适配器实际请求和回执为准。未指定实现时沿用目录组合求解。

按 `capability list --id <ID>` 看 `related_by_artifact`。缺输入时沿 `consumes` 找可能的提供方，已有产物时沿 `produces` 找可能的消费者。关系仅由同名产物推导，跨实现的候选仍须核对具体适配器、素材、授权和当前任务范围。

## 2. 再写下游条件

开场图不是“生成完就结束”。如果它要成为视频第一帧，必须再写一条能力请求：

```json
{
  "request_id": "open-ff-01",
  "capability_id": "video.condition.first_frame",
  "necessity": "hard",
  "scope": {"job_id": "S01"},
  "inputs": {
    "opening_keyframe": {"asset_id": "opening_keyframe_01", "role": "opening_hero_keyframe"}
  },
  "requirements": {"frame_lock": "hard"},
  "outputs": ["first_frame_condition"],
  "fallback": {"allow_soft_reference": false}
}
```

如果只写普通参考图请求 `video.condition.soft_reference`，就不能对用户说“第一帧已锁定”。

## 3. 导演不能写什么

- 模型名、Checkpoint、LoRA 文件名；
- ComfyUI 节点号、节点类、输入槽；
- Tela 模板名、pins、窗口参数；
- 工作流文件名、`build-config` 字段；
- 具体图片模型供应商。

这些由 Resolver / 功能 Skill / 执行适配层决定。

## 4. 导演可以控制什么

- 观众应该看到什么效果；
- 哪些要素必须稳定，哪些可以变；
- 开场、动作、镜头和剪辑关系；
- 参考图控制身份、服装、场景还是姿态；
- 哪些要求是硬约束，哪些可以降级；
- 失败时能否接受软参考、重设计或停下来问用户。

**采样调度的当前边界（2026-12-15）**：参数账本可通过 `sampling.sigma_schedule` 覆盖**当前活动 Sigma 路径**的调度器/扩展参数（由 `tools/sigma_schedule.py` 按工作流结构发现映射），但该能力状态为 `needs_derivation`——它不是"导演可切换高/低动态策略"。默认工作流的控制变量 `#161` 同时选择模型/LoRA 路径，未解耦前不得把路径切换写成可请求能力；MarkdownNote 里的高/低动态文字未经出片验证。导演请求与实际工作流不一致时构建应报错，不得静默换默认值。

## 5. 硬要求与降级

- `necessity: hard`：只能由 `satisfied` 满足；`degraded` / `blocked` / `unknown` 都必须停下来。
- `necessity: preferred`：可以接受 `degraded`，但解析结果必须写明降级点。
- `necessity: optional`：缺失不阻塞，但要记录未做。
- `fallback.allow_soft_reference`：只有导演明确允许时，才可以把硬首帧降成普通图片参考；否则不得静默替换。

## 6. 与领域计划的关系

`capability-requests.json` 是领域计划的**能力投影**，不是领域计划的替代：

- `dance-plan` 仍写动作、音乐结构、镜头和剪辑；
- `drama-plan` 仍写 Scene / Shot / Job 与戏剧调度；
- `storyboard` 仍写画面序列；
- `capability-requests` 只抽取其中需要功能 Skill 和执行层兑现的部分。

编舞、镜头设计、音乐分析、戏剧调度是导演与对应创作 Skill 的主权判断，不写成 capability request；能力请求只承接执行、资产与校验类需求。

同一份导演请求可以在不同引擎上编译成不同实现；导演文件不应因换引擎而改写。
