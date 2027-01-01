# LoRA 决策协议（剧本分析阶段，强制先于提示词）

> 用户规则（2026-12-05；2026-12-31 按 LoRA 分类修订）：**启用哪个创作型 LoRA、设置多少强度，必须从 `loras/` 目录下与 LoRA 同名的 json 文件里读取**（里面有详细使用场景、案例提示词、触发词、建议强度）。**人物/风格/动作等创作型 LoRA 与未知来源 LoRA 必须经用户确认后才能使用**。Provider 模型配置里的默认蒸馏加速 LoRA 与模型兼容适配器不是创作型 LoRA，随模型 Profile 自动选定，**不需要逐次用户审批**（见 §三·A）。这些步骤全部在**剧本分析阶段**完成——提示词写之前要准备很多东西，LoRA 决策是其中之一。

## 一、阶段位置（不可错位）

```
素材清点 → 意图路由 → 【剧本分析阶段：读同名 json → 选 LoRA → 生成候选 → 用户确认】 → 写 H3 提示词 → 工作流/Runner
```

- **禁止**在提示词已经写成、甚至出片后才补选 LoRA——那时提示词里的触发词/风格描述都要返工。
- 三条路线都要做：dance（在段计划前）、drama（在 `drama-director` 之前）、galgame（资产计划前，若用图生成）。
- 创作型/未知 LoRA 的强度与写入授权只在 `task/lora_decision.json`（由 `tools/add_lora.py` 唯一正式读取、`capability_decision.py` 核对哈希）；选用的艺术理由写在导演母稿与提示词。新工程不创建旧 `task/creative_decisions.json`，旧工程已有的 `lora` 段仅作兼容读取（`references/creative-decisions.md`）。Provider 默认加速 LoRA 不走 `lora_decision.json`，在 `capability-decisions.json` 的 `lora` 轴自动记为 `retain`。
- motion_transfer 归入 dance 的 LoRA 决策，但源视频忠实性铁律优先：LoRA 不得改变源视频动作结构。

## 二、知识来源：同名 json（唯一权威）

目录：实际 ComfyUI 的 `models/loras/`。先用 `python scripts/h3av.py private status` 获取 `loras_dir`；默认按已登记 CF 路径、环境变量和固定安装位置定位。只在无法定位或有多个实际模型目录时核实路径，不让用户重复填写已知路径，不扫描全盘猜。

AI 必须在选用候选 LoRA、编写触发词之前调用现有读取器 `python tools/lora_metadata.py "<候选相对文件名>" --json`（其他模型根用 `--loras-dir`，集中元数据用 `--metadata-root`；需要核实真实权重身份时加 `--hash`）。读取结果 `status=ok` 只表示可解析，仍须检查 `facets`、错误、实际权重存在性；需要完整案例时按返回的 `meta_file` 只读原文。禁止把私有经验库的 JSON 当成 LoRA 同名元数据。经用户确认可把实际试用心得另存到 `private save --category lora`，注明模型、强度、引擎及证据等级；它只是补充证据，不覆盖原始元数据或本次启用授权。

对候选 LoRA `<name>.safetensors`，读取同名 json：

| 文件 | 存在时读什么 |
|---|---|
| `<name>.metadata.json` | `usage_tips`（JSON 字符串，结构化强度）、`civitai.trainedWords`（触发词）、`base_model` / `civitai.baseModel`、`preview_nsfw_level`、`modelDescription`（HTML，用途与案例） |
| `<name>.json`（无 metadata 后缀时） | 整份按 json 读；若为工作流文件则跳过并告知用户 |

**读取优先级**（结构化字段优先，文字描述只能兜底）：

1. `usage_tips` → `strength` / `strength_min`+`strength_max` / `strength_range` / `clip_strength` / `clip_skip`；
2. `civitai.trainedWords` → 触发词（`usage_tips.trigger_words` 次之）；
3. `base_model` / `civitai.baseModel` → 体系兼容；
4. `modelDescription` 转纯文本 → 用途、案例，**仅在没有结构化数值时**按 `0.6-0.9` 这类写法取区间中点；
5. 都没有 → `unknown`，直接问用户，**不得编造数值**。区间也不能当最终值：`final_strength` 必须是单个数字。

元数据位置：默认与 LoRA 同目录；LoraManager 的集中存储（Sidecar）模式必须用明确配置的 metadata 根目录，**禁止全盘搜索后随便匹配**。读取器实现：`tools/lora_metadata.py`（`--loras-dir` / `--metadata-root` / `--hash`）。

字段口径已按 LoraManager 0.8.30 官方 `docs/metadata-json-schema.md` 校准：`usage_tips` 是**JSON 字符串**（不是对象），`trainedWords` 在 `civitai` 下，`base_model` / `modelDescription` 在顶层；`sha256`、`file_path`、`size`、`modified` 属基础字段，可用来核对文件身份，但**不当作推荐强度**。

**禁止**：凭文件名推断用途、凭印象填强度、从别的 LoRA 的说明套用。同名 json 缺失或为空 → 把该 LoRA 标为 `unknown`，直接问用户，不得自行决定。

读取 `modelDescription` 是 HTML，需转成纯文本再分析；重点提取：适用场景、案例提示词片段、触发词、建议强度区间（如 `lora str at 0.8-1.0`、`Strength 1.0 Video/Audio Shift 12/3`）。

## 三、决策步骤（每步留痕）

1. **清点候选**：列出 loras 目录里与本次任务相关的 LoRA（文件名 + 同名 json 是否存在）。
2. **逐份读 json**：按 §二 提取场景/触发词/建议强度，写成候选清单。
3. **匹配任务**：只保留与本次内容相关的（如舞蹈→DANCE 类；卡点→卡点滑块；加速类按工作流已配置情况判断），无关的不列。
4. **分类**：先区分三类。
   - **Provider 默认蒸馏加速 LoRA / 模型兼容适配器**：按模型 Profile/模板配置自动选定，例如 Tela Ref2VA 的 Pika Flex、ComfyUI 的 turbo 4-step；不逐次询问用户，不写 `task/lora_decision.json`（见 §三·A）。
   - **创作型 LoRA**（人物身份、艺术风格、动作、运镜、光影等专项，以及 DANCE/卡点滑块等任务 LoRA）：全部列出让用户决定；即使 `project-defaults.json` 里标了 `required=false` 也不自动豁免。
   - **未知来源 LoRA**：先做能力核实与风险确认，再问用户。
5. **生成候选方案**（只针对创作型/未知 LoRA）：每个 LoRA 写清「用途 / 触发词 / 建议强度 / 依据的同名 json 文件」。
6. **用户确认门（强制，仅创作型/未知 LoRA）**：把候选方案给用户过目，明确问「启用哪些？强度各多少？」。**任何实际启用的创作型/未知 LoRA 未确认都不得写进提示词、不得改工作流、不得通过 capability 或 preflight**。
7. **记录**：创作型/未知 LoRA 的确认结果写入 `task/lora_decision.json`（见 §四），并在 `knowledge_trace` 里登记来源文件。

### A. Provider 默认加速/兼容 LoRA（不逐次审批）

判定只读 Provider 的权威配置，不在代码里硬编码文件名：

| 引擎 | Provider 权威配置 | 当前默认加速 LoRA | 固定兼容参数 |
|---|---|---|---|
| Tela | `templates/tela/profiles.json` 的 `official_defaults.ref2va` / `profiles.*.checkpoints.*.lora` | `pika_h3_flex_ref2va_v1_bf16.safetensors @ 1.0`，INT8/BF16 用 `:fold`，INT4/NVFP4 用 `:branch` | `sampler=lcm`、`steps=6`、`cfg=1.0`、`shift=6/3`；不叠加 Turbo LoRA |
| ComfyUI | `config/project-defaults.json` 的 `cf_video.loras`（`role=turbo` 或 `kind=acceleration`） | `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors @ 1.0` | 随默认工作流采样配置 |

- 这些 LoRA 属于 **Provider 模型配置**，不是导演的创作选择。发现阶段把它们标为 `provider_default_acceleration=true`；若活动的 LoRA 全是未修改的 Provider 默认项，`capability-decisions.json` 的 `lora` 轴可自动预填 `retain`，不需要 `task/lora_decision.json`，也不需要用户逐次确认。
- CLI 仍负责校验：权重在已发现引擎 LoRA 目录中存在（`E_LORA_PROVIDER_WEIGHT_MISSING`）；Tela 采样参数与官方默认一致（`E_LORA_PROVIDER_SAMPLER_MISMATCH` / `E_LORA_PROVIDER_SAMPLING_MISMATCH`）；不叠加不同 Provider 加速 LoRA（`E_LORA_PROVIDER_INCOMPATIBLE`）；既有 Runner 的量化模式（`:fold`/`:branch`）与模板检查继续生效。
- 用户若修改了 Provider 默认加速 LoRA 的强度、采样参数或模式，或引入了其他来源的加速 LoRA，它不再匹配 Provider 默认配置，自动降级为需要核实的自定义 LoRA：必须按创作型/未知 LoRA 走用户确认并写入 `task/lora_decision.json`。
- 五段 MV 等 Tela Ref2VA 工程应保留 `pika_h3_flex_ref2va_v1_bf16.safetensors @ 1.0` 与 6 步 lcm 配置，不要在保持 6 步采样时单独关闭该 LoRA。

## 四、产物 `task/lora_decision.json`（schema_version 2，创作型/未知 LoRA）

**这个文件是创作型/未知 LoRA 工作流写入的唯一授权来源**：写入器只读它，不再接受"边写工作流边挑 LoRA"。Provider 默认加速/兼容 LoRA 由模型 Profile/模板管理，不写进本文件，也不因缺少本文件而被判未授权。

```json
{
  "schema_version": 2,
  "status": "pending_review | approved",
  "source_dir": "<用户给定的 loras 目录（本地，不进仓库）>",
  "candidates": [
    {
      "id": "DANCE-minimax-h3",
      "lora_file": "DANCE-minimax-h3.safetensors",
      "meta_file": "DANCE-minimax-h3.metadata.json",
      "sha256": "<metadata 或实算的文件哈希，可空>",
      "base_model": "Wan Video",
      "purpose": "<从 modelDescription 提取的适用场景>",
      "trigger_words": ["<从 trainedWords/usage_tips 提取>"],
      "recommendation": {
        "model_strength": 0.8,
        "clip_strength": 0.7,
        "strength_range": [0.5, 1.0],
        "source": "usage_tips | model_description | unknown"
      },
      "category": "accelerate | effect | unknown",
      "decision": "enable | disable | pending",
      "final_strength": 0.8,
      "final_clip_strength": 0.7,
      "user_confirmed": true,
      "notes": ""
    }
  ],
  "notes": "<用户确认时的补充说明>"
}
```

硬约束（`tools/lora_decision.py check` 会逐条校验，不过不给写）：

- 只有 `status=approved` + `decision=enable` + `user_confirmed=true` 才允许写入；`pending/disable` 一律不写；
- `final_strength` 必须是**数字**，不能写 `"0.3-0.8"` 这种文本；`final_clip_strength` 可为 `null`（跟随模型强度）；
- `lora_file` 必须是可定位的真实文件名；缺文件身份的旧格式不猜、不写，要求重新解析；
- `recommendation` 只作留痕，用户改最终值时**不得覆盖**推荐依据；
- 本文件属于**任务产物**，进任务目录但不进 skillpack 仓库；其中若写了真实触发词，随任务目录走，注意不要外传。

旧版（无 `schema_version`）仍可读：只要每条启用项都带 `lora_file` 与数字 `final_strength` 就能写入，否则报错要求重做。

## 五、与工作流开关的关系（两个层面不要混）

- **工作流已内建的 LoRA 开关**（如 `ComfySwitchNode` + `PrimitiveBoolean`）：属于"工作流能力"，由 `per-segment-api.md` 负责分析和询问。
- **从 loras 目录选新 LoRA**：属于"剧本分析阶段的素材决策"，由本协议负责。
- 两者最终都落到提示词与工作流配置，但**决策时点不同**：本协议在前（提示词之前），工作流分析在真正生成之前。若选出的 LoRA 需要加节点，在工作流分析阶段完成，不在提示词阶段临时改。

**写入动作**统一走 `tools/add_lora.py --decision task/lora_decision.json`：

- 支持 rgthree 多槽、`LoraLoaderModelOnly`、LoraManager `Loader` / `Stacker` / `WanVideo Select`；Text Loader 与 Pool/Randomizer/Cycler 本轮只识别不写；
- LoraManager 的写入口径按插件 0.8.30 源码校准：`loras` 三种真机形态（数组 / JSON 字符串 / `{"__value__": [...]}`）都认且**写回原形态**；条目字段为 `name`/`strength`/`active`/`expanded`/`clipStrength`/`selected`/`locked`，`active` 缺省即不加载；列表里的名字**不带模型扩展名**，判重也按扩展名无关处理；
- `text` 只承载 `<lora:...>` 语法：纯语法时随列表同步（含新增条目）；`text` 为空时按**活动条目**初始化；一旦混入普通提示词就**不动**、只报告；
- 若 `loras` 为空但另一个字段里躺着 LoRA 列表（老工作流 widget 映射错位），报 `TARGET_SCHEMA_AMBIGUOUS` 停止，绝不覆盖原有 LoRA；
- **正式链必须核对真实文件**：`--loras-dir` 优先，缺省时用决策文件的 `source_dir`，两者都没有报 `DECISION_MODEL_DIR_MISSING` 并拒绝写入；文件不存在报 `DECISION_FILE_NOT_FOUND`，sha256 不符报 `DECISION_HASH_MISMATCH`，`..` 越界报 `DECISION_PATH_ESCAPE`。只有 `--manual` 调试路径不受这条约束；
- **CLIP 强度 `null` 表示跟随模型强度**：更新已有条目时必须显式写回（LoraManager 的 `clipStrength`、rgthree 的 `strengthTwo`），否则旧 CLIP 值残留，最终状态与用户批准的不一致；
- 同名不同路径、同一文件在 Stack 与 Loader 两处 → 报歧义/重复并停止，不双重加载；
- 写盘后重新解析逐项比对（名称/启用/强度），不一致即失败；
- 触发词只核对提示词里是否已有，**不自动注入**；
- 手动 `--lora/--strength` 仍可用，但必须加 `--manual`，仅限调试。

`Save Image (LoraManager)` 是插件注册的输出节点（`OUTPUT_NODE = True`），预检与写入器都把它算作产物出口；否则整条链会被误判为"没有输出/不可达"。

## 六、红线

- 未经用户确认的创作型/未知 LoRA 效果一律不写进提示词、不改工作流；Provider 默认加速/兼容 LoRA 不算创作型 LoRA，按 §三·A 由模型 Profile 自动保留并由 CLI 校验权重与兼容参数。
- 同名 json 里含成人内容的 LoRA，只在用户明确要求时才列入候选；不主动推荐。
- 强度不得凭空填数：必须来自同名 json 的建议区间，或用户当场指定；两者都没有就问。
