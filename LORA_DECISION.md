# LoRA 决策协议（完整导演设计之后、执行之前）

> 原则：**LoRA 是生成阶段的辅助能力，不改变导演设计及提示词创作的职责。**
> 音乐理解、编舞设计、身体动力、音乐重音响应、卡点设计、摄影、剪辑与提示词艺术表达，无论是否使用 LoRA 都由导演完整完成。

## 一、阶段位置

```
音乐/素材分析 → 完整导演设计（母稿、舞句、镜头、节奏、剪辑） → 能力决策（判断是否需要 LoRA） → 完整提示词（含必要的 LoRA 触发词/格式适配） → Python 自动配置与执行
```

- 三条路线统一：dance、drama、galgame 都在完整导演设计或对应创作方案完成之后判断 LoRA，不再在段计划、导演设计或资产规划之前做 LoRA 决策。
- 导演设计阶段不需要阅读本文件，也不需要提前查 LoRA；先完成作品设计。
- 不新增独立“LoRA 决策阶段”，复用现有能力决策流程；决策结果写入 `task/lora_decision.json`，由构建与执行链自动消费。

## 二、AI 只需要回答四个问题

1. **是否有必要使用 LoRA**：当前引擎/模型/路线下，LoRA 对这支作品的表达是否有实际增益？没有就不使用，不要为“可能有用”默认加。
2. **使用哪一个**：从 Python 返回的候选摘要里选择文件名与用途匹配者；不凭文件名猜测，不逐个手读大量元数据文件。
3. **使用范围**：全片、某些段落或仅特定 Job；不需要为了统一而全片硬加。
4. **是否调整推荐强度**：默认采用元数据推荐值/区间内的合理值；需要时只调整数值并写明理由（例如因动作幅度、风格强度或与加速 LoRA 的兼容性）。

其余全部由 Python 负责：扫描本地 LoRA、读取同名元数据、提取用途与推荐强度/区间、基础兼容性检查、返回相关候选摘要、参数解析与写入、Tela/ComfyUI 加载方式、文件身份与加载核对。AI 不需要通读本文，也不需要手工逐个读取 `.metadata.json`。

### 候选发现（Python）

```bash
python tools/lora_decision.py brief --loras-dir <LoRA目录> --query "<用途/舞种/动作关键词>" --json
```

- `brief` 扫描目录、调用现有 `tools/lora_metadata.py` 解析同名元数据，输出每个候选的 `file`、`status`、`base_model`、`purpose`、`recommendation`、`trigger_words`、`meta_file`、`errors`。
- 无元数据或元数据为空时 `status=unknown`，不得编造强度或用途；此时可只把它当作候选并在决策中写明不确定，必要时再问用户。
- 输出中的 `recommendation.source` 与 `strength_range` 是元数据证据；`final_strength` 是本次导演最终采用值。

## 三、决策记录 `task/lora_decision.json`

- 仅当本次需要启用创作型/未知 LoRA 时写入；没有选用任何 LoRA 时不创建该文件，或在旧工程中把条目标为 `disable`/`pending`。旧文件中的启用项不能自动继承到新导演方案。
- `status=approved` 表示本次导演/能力决策已记录并通过结构校验，不是“用户逐项审批”；`user_confirmed` 是旧字段，保留兼容但不再是写入条件。
- 只有 `status=approved` 且 `decision=enable` 的条目可写入执行图；`pending` 不得写入；全部 `disable` 表示明确不选 LoRA（此时执行图中不应有创作型 LoRA 加载器）。
- `lora_file` 必须是真实文件名；`final_strength` 必须是数字（区间先在决策中选定一个值）；`final_clip_strength` 可为 `null`；`sha256`、`base_model`、`trigger_words`、`meta_file` 用于身份与触发词留痕。
- `recommendation` 只读留痕，不因最终值不同被覆盖；`notes` 写选择理由、作用范围与强度调整原因。

示例：

```json
{
  "schema_version": 2,
  "status": "approved",
  "source_dir": "<LoRA目录>",
  "candidates": [
    {
      "id": "lora_1",
      "lora_file": "example_style_lora.safetensors",
      "decision": "enable",
      "final_strength": 1.0,
      "final_clip_strength": null,
      "meta_file": "example_style_lora.metadata.json",
      "sha256": "<真实文件 sha256>",
      "base_model": "<元数据声明的基模>",
      "trigger_words": [],
      "recommendation": {"source": "usage_tips", "model_strength": 1.0, "strength_range": [0.8, 1.2]},
      "notes": "导演完整设计后判断：仅特定段落启用，其余段落不启用；按作品需要选择合理强度。"
    }
  ],
  "notes": "本次仅启用 1 个创作型 LoRA；未列入的 LoRA 不进入执行图。"
}
```

## 四、Provider 默认加速 / 兼容 LoRA（不逐次审批）

- Provider 模型配置里的默认蒸馏加速/兼容适配器（例如 Tela Ref2VA 的官方默认 Pika、ComfyUI `cf_video.loras` 的 `role=turbo`/`kind=acceleration`）随模型 Profile 自动保留，不写入 `task/lora_decision.json`，不需要逐次询问用户。
- 权威来源只读 `templates/tela/profiles.json` 与 `config/project-defaults.json`；代码不硬编码文件名或强度。
- `config/project-defaults.json` 中 `required=false` 的 LoRA 条目（如 DANCE、卡点滑块）只是候选资料，不是默认启用项，不得在项目初始化、能力发现、build-config 编译、工作流生成或 Runner 中自动注入；只有 `task/lora_decision.json` 明确启用并经构建校验后才进入有效执行参数。
- 修改了 Provider 默认加速 LoRA 的强度、采样参数或模式，或引入其他来源加速 LoRA 时，不再匹配默认配置，按普通创作型/未知 LoRA 处理。

## 五、写入与校验

- 统一写入：`python tools/add_lora.py <api.json> --decision task/lora_decision.json --node <id> --out <new>.json`（ComfyUI）；Tela 由项目参数账本与构建链读取决策后写入 LoRA 参数。
- 结构校验：`python tools/lora_decision.py check task/lora_decision.json --loras-dir <目录> --require-files`；正式写入前校验文件存在与 sha256。
- 能力发现与构建会核对实际活动加载器是否与决策条目一致（文件、模型强度、CLIP 强度）；未登记的活动 LoRA 会被拦截，已登记的 LoRA 不会因未选段落而被自动补入。
- 决策时点在完整导演设计之后；提示词只为已选 LoRA 添加必要触发词/格式适配，不因为选了 LoRA 而省略舞蹈、节奏、摄影与剪辑设计。
