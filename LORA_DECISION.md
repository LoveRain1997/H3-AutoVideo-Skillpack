# LoRA 决策协议（剧本分析阶段，强制先于提示词）

> 用户规则（2026-12-05）：**启用哪个 LoRA、设置多少强度，必须从 `loras/` 目录下与 LoRA 同名的 json 文件里读取**（里面有详细使用场景、案例提示词、触发词、建议强度）。**所有 LoRA 效果必须经用户确认后才能使用**。这些步骤全部在**剧本分析阶段**完成——提示词写之前要准备很多东西，LoRA 决策是其中之一。

## 一、阶段位置（不可错位）

```
素材清点 → 意图路由 → 【剧本分析阶段：读同名 json → 选 LoRA → 生成候选 → 用户确认】 → 写 H3 提示词 → 工作流/Runner
```

- **禁止**在提示词已经写成、甚至出片后才补选 LoRA——那时提示词里的触发词/风格描述都要返工。
- 三条路线都要做：dance（在段计划前）、drama（在 `drama-director` SD1–SD6 前）、galgame（资产计划前，若用图生成）。
- motion_transfer 归入 dance 的 LoRA 决策，但源视频忠实性铁律优先：LoRA 不得改变源视频动作结构。

## 二、知识来源：同名 json（唯一权威）

目录：`ComfyUI/models/loras/`（本地路径由用户或环境变量给定，禁止扫描全盘猜）。

对候选 LoRA `<name>.safetensors`，读取同名 json：

| 文件 | 存在时读什么 |
|---|---|
| `<name>.metadata.json` | `modelDescription`（HTML，含使用场景/案例提示词/建议强度）、`civitai.trainedWords`（触发词）、`base_model`、`preview_nsfw_level` |
| `<name>.json`（无 metadata 后缀时） | 整份按 json 读；若为工作流文件则跳过并告知用户 |

**禁止**：凭文件名推断用途、凭印象填强度、从别的 LoRA 的说明套用。同名 json 缺失或为空 → 把该 LoRA 标为 `unknown`，直接问用户，不得自行决定。

读取 `modelDescription` 是 HTML，需转成纯文本再分析；重点提取：适用场景、案例提示词片段、触发词、建议强度区间（如 `lora str at 0.8-1.0`、`Strength 1.0 Video/Audio Shift 12/3`）。

## 三、决策步骤（每步留痕）

1. **清点候选**：列出 loras 目录里与本次任务相关的 LoRA（文件名 + 同名 json 是否存在）。
2. **逐份读 json**：按 §二 提取场景/触发词/建议强度，写成候选清单。
3. **匹配任务**：只保留与本次内容相关的（如舞蹈→DANCE 类；卡点→卡点滑块；加速类按工作流已配置情况判断），无关的不列。
4. **分类**（沿用 `per-segment-api.md §3`）：加速类默认保留但要说明依据；特效类全部列出让用户决定；无法判定就问。
5. **生成候选方案**：每个 LoRA 写清「用途 / 触发词 / 建议强度 / 依据的同名 json 文件」。
6. **用户确认门（强制）**：把候选方案给用户过目，明确问「启用哪些？强度各多少？」。**未确认不得写进提示词、不得改工作流**。
7. **记录**：确认结果写入 `task/lora_decision.json`（见 §四），并在 `knowledge_trace` 里登记来源文件。

## 四、产物 `task/lora_decision.json`

```json
{
  "status": "pending_review | approved",
  "source_dir": "<用户给定的 loras 目录（本地，不进仓库）>",
  "candidates": [
    {
      "id": "DANCE-minimax-h3",
      "meta_file": "DANCE-minimax-h3.metadata.json",
      "purpose": "<从 modelDescription 提取的适用场景>",
      "trigger_words": ["<从 trainedWords/Description 提取>"],
      "suggested_strength": "<建议区间，原文引用>",
      "category": "accelerate | effect | unknown",
      "decision": "enable | disable | pending",
      "final_strength": null,
      "user_confirmed": false
    }
  ],
  "notes": "<用户确认时的补充说明>"
}
```

- `status=approved` 且每个启用的条目 `user_confirmed=true` → 才允许进入提示词生成。
- 本文件属于**任务产物**，进任务目录但不进 skillpack 仓库；其中若写了真实触发词，随任务目录走，注意不要外传。

## 五、与工作流开关的关系（两个层面不要混）

- **工作流已内建的 LoRA 开关**（如 `ComfySwitchNode` + `PrimitiveBoolean`）：属于"工作流能力"，由 `per-segment-api.md` 负责分析和询问。
- **从 loras 目录选新 LoRA**：属于"剧本分析阶段的素材决策"，由本协议负责。
- 两者最终都落到提示词与工作流配置，但**决策时点不同**：本协议在前（提示词之前），工作流分析在真正生成之前。若选出的 LoRA 需要加节点，在工作流分析阶段完成，不在提示词阶段临时改。加挂动作统一走 `tools/add_lora.py`（Power Lora Loader 追加 `lora_N` / `LoraLoaderModelOnly` 插链，用法见 `workflow-to-api.md` 底料表）。

## 六、红线

- 未经用户确认的 LoRA 效果一律不写进提示词、不改工作流。
- 同名 json 里含成人内容的 LoRA，只在用户明确要求时才列入候选；不主动推荐。
- 强度不得凭空填数：必须来自同名 json 的建议区间，或用户当场指定；两者都没有就问。
