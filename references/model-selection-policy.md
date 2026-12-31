# 模型选择政策（Model Selection Policy）

> 2026-12-12 定稿。项目锁的是执行后端（ComfyUI / Tela），不是模型路线。
>
> 一句话：**AI 导演决定每个 Job 需要什么画面、该用哪条模型路线；脚本只核对路线声明、支持边界与依赖。第三方 Provider 支持的路线默认可用，不记录是否跑通，唯一默认物理限制是显存/硬件。Engine Lock ≠ Model Lock，Model Profile ≠ Workflow。**

## 0. CF 主力模型（2026-12-21 更新）

**ComfyUI 主力/默认模型改为 Singularity V3**（`DataifyResearch/Minimax-h3_Singularity_V3`），按本机显存选权重文件：

| 本机显存档 | CF UNET 文件 | Profile |
|---|---|---|
| **≤16GB（含 16GB）** | `Minimax-h3_Singularity_ref2va_v3_pruned_int8.safetensors`（约 21GB） | `h3-singularity-v3-ref2va-pruned-int8` |
| **>16GB（24GB+）** | `Minimax-h3_Singularity_ref2va_v3_int8.safetensors`（约 34GB） | `h3-singularity-v3-ref2va-int8` |

- 这是 ComfyUI 路线的主力选择，不改变 Tela 路线的默认权重与选模规则（Tela 仍按 `templates/tela/profiles.json` 与 `resolve-ref2va` 走）。
- 随包舞蹈/短剧工作流默认写 16GB 档 pruned_int8；若本机显存 >16GB，构建前改用 int8 全量版并同步改工作流 `UNETLoader.unet_name`，不得只改 profile 不改工作流。
- Singularity V3 为社区融合微调权重，按 MiniMax H3 社区许可协议使用；ComfyUI 支持的路线默认可用，按显存档选择权重文件；权重未安装时按需下载准备。

---

## 1. 权责：谁能决定什么

| 层 | 谁负责 | 产出 |
|---|---|---|
| 创作决策 | AI 导演 | 这段要人物一致、多参考、首尾帧、动作状态、音频还是速度 |
| 模型选择 | AI 导演 | `task/model-plan.json`：Job → `model_route`（`registered_profile` / `workflow_native` / `custom_model`）+ 理由 + 硬需求 + 取舍 |
| 可行性验证 | 脚本 | 模型路线声明完整、引擎支持、实际工作流节点/加载器/checkpoint 绑定、硬需求满足 |
| 编译与执行 | Runner | 按路线落成 CF 参数 / Tela 参数，按段重载模型；禁止自动替换用户选定 checkpoint |
| 结果复核 | AI + 真实帧/音频 | 画面没实现设计时，定位是提示词、参考、模型还是引擎问题 |

### 1.1 三条正式模型路线（不是白名单）

| `model_route` | 权威来源 | 验证方式 |
|---|---|---|
| `registered_profile` | 官方 Model Profile 目录的 `profile_id` | Profile 能力边界、硬需求、实际工作流 checkpoint/adapter 绑定 |
| `workflow_native` | 用户指定的实际工作流 | 读取真实工作流输出路径上的 checkpoint/loader；声明了 checkpoint/loader 时必须精确匹配 |
| `custom_model` | 用户指定的模型 | `checkpoint` 必填；可选 `loader`；核对真实工作流节点上的模型、加载器与兼容性 |

未登记在官方目录的模型不等于不可用；第三方 Provider 支持即可用。`checkpoint_replacement` 必须为 `false`，脚本不会静默换成官方模型。`registered_profile` 仍是旧文件的默认路线（省略 `model_route` 且填写 `profile_id` 时等价）。

脚本不能替 AI 决定“哪条路线艺术上更好”；AI 只按 Provider 支持边界与显存/依赖条件选择路线。

DICI 的 `model.route_selection` 是“决策 + 校验/编译”的接口名，不改变本表的权责：决策在 AI 导演，脚本只校验并编译。

---

## 2. 六个决策层必须分开

| 层 | 选择对象 | 典型值 |
|---|---|---|
| ① 执行后端 | 工程级 `engine_lock` | `comfyui` / `tela` |
| ② 模型家族与模式 | Profile 的 family / base_mode | H3 Ref2VA、H3 FL2VA、Tela 专用 pi-H3 1.0/1.5 |
| ③ 基础模型 | checkpoint / quant | INT8、BF16、NVFP4、INT4 |
| ④ Adapter / LoRA | 类型 + 文件 + 强度 + 模式 | 普通 LoRA、参考 Adapter、DWD Adapter、加速 Adapter |
| ⑤ 参考与控制 | 多参考图、首帧、尾帧、原生时间码、视频引导 | 见 `generation-continuity-policy.md` |
| ⑥ 推理与解码 | sampler / steps / cfg / shift / VAE / DWD | piflow 4-step、lcm 6-step、DWD decode |

**DWD Adapter 不是普通 LoRA。**它包含 DWD 输出头，不能塞进 `loras` 数组当风格 LoRA；参数账本用独立 `model.dwd_adapter` 键。

---

## 3. 三个数据源不能合并

| 数据源 | 回答什么 | 位置 |
|---|---|---|
| Model Profile Registry | 这条路线能做什么、边界是什么、Provider 是否支持 | `references/model-profiles/catalog.json` |
| Local Model Inventory | 本机实际装了什么权重、Adapter、LoRA、量化 | `tools/model_catalog.py` 扫描结果 |
| Runtime Capability Snapshot | 本机 GPU/显存/架构、引擎版本、插件、真实输入槽 | `tools/continuity_capability.py` / preflight |

三者关系：

```text
Profile Registry + Local Inventory + Runtime Snapshot
        ↓
候选过滤（脚本，确定性）
        ↓
AI 选择（创作判断）
        ↓
model-plan.json
        ↓
确定性校验 + 编译 + 按段执行
```

**第三方支持即默认可用，不要求先有运行或视觉验收记录。**本机检查只确认依赖是否就绪：模型/Adapter/模板文件按需安装，引擎能加载，输入条件与工作流节点绑定匹配；缺依赖按需补齐，显存不足按档位降档，不因“没跑过”禁用路线。

---

## 4. 能力状态与 Provider 支持

能力状态只描述模型/引擎对该能力的支持程度，不记录是否跑通：

| 状态 | 含义 | 是否可用 |
|---|---|---|
| `native` | 原生支持 | 可用 |
| `derived` | 可经明确派生支持 | 可用（按派生路径执行） |
| `limited` | 有明确边界但支持 | 可用，按边界执行或降档 |
| `unsupported` | 模型或 Provider 明确不支持 | 不满足该硬需求，改路线 |
| `unknown` | 未细化 | 默认按 Provider 支持可用，执行时按实际能力处理 |

Provider 支持状态：

| 状态 | 含义 | 能否执行 |
|---|---|---|
| `supported` | 第三方 Provider 支持，默认可用 | 可以（显存不足时降档/窗口化） |
| `unavailable` | 该路线不在该引擎范围内或上游明确无入口 | 改走该引擎的其他路线 |
| `unknown` | 未细化 | 默认按可用处理 |

不设 `verified` / `runtime_verified` / `visual_verified` / `documented` 准入门槛，不需要 `allow_unverified` 开关；唯一默认物理限制是显存/硬件。

---

## 5. AI 怎么选：先硬约束，再判断

不要用“画质 40% + 速度 30% + 显存 20%”这种加权分。先过滤，再裁决。

### 第一步：从导演设计提取需求

每个 Job 判断：

- 人物身份、服装、场景是否要分别锁；
- 是否需要多张参考图；
- 是否需要上一段身体状态、首帧、尾帧、原生时间码；
- 开场是否必须精确匹配导演设计的开场英雄特写（硬首帧），还是只需视觉引导（软参考）；
- 是否允许换机位；
- 是否需要源视频动作引导；
- 是否需要同步音频；
- 时长是否超过单窗；
- 质量目标：人物稳定 / 动作自然 / 细节 / 速度。

这些来自导演产物，不要求用户逐项填表。

### 第二步：分硬需求与软偏好

**硬需求**：用户明确要求或业务不可替代。例如同一角色、多参考图、严格首尾帧、源视频动作、指定引擎；开场第一帧必须精确匹配导演开场图时，`first_frame_anchor: native` 是硬需求。
**软偏好**：更快、更省显存、更少模型切换、更高细节。开场只需视觉引导、允许模型自由起势时，普通参考图是软方案。

硬需求不能被软偏好覆盖。一个很快但只能首帧的路线，不能因为速度分高就替代“必须多参考图”的路线。

### 第三步：脚本过滤不可执行候选

- Profile 未登记；
- 当前引擎对该路线明确 `unavailable`（不在该引擎执行范围内）；
- Adapter / 权重 / 量化与路线不兼容（按需安装或换量化档）；
- 硬需求只有 `unsupported`（模型/Provider 明确不支持）；
- 硬件架构明确不支持（例如 Tela sm_75/sm_80）；显存不足则按档位降档、窗口化或拆分 Job。

这些过滤只针对**自动推荐候选**。用户显式指定自己的模型（`custom_model` 路线，或直接写出本机权重路径）时，不走推荐清单筛选；只要实际文件存在、与工作流/加载器绑定核对通过就能用，不能因为不在推荐列表而报错。

### 第四步：AI 比较候选

按顺序回答：

1. 哪个满足全部硬需求？
2. 哪个更适合人物/场景/动作/关键帧？
3. 哪个适合本段运动复杂度与镜头设计？
4. 哪个边界更少、依赖更省、显存档位更合适？
5. 以上都满足后，哪个速度/资源更合适？

必须写：为什么选、为什么不选、有什么功能损失、有哪些能力边界、有没有更高质量但更慢的备选。

### 第五步：邻接 Job 默认复用

不为了展示选模能力每段换模型。相邻 Job 默认复用同一 Profile，减少卸载/重载与测试成本；只有新 Job 的硬需求原路线满足不了，或换路线有实质收益时才切换。

---

## 6. `model-plan.json`

权威决策产物，一个工程一份：

```json
{
  "schema": "model-plan/v1",
  "engine": "tela",
  "project_default": {
    "profile_id": "h3-ref2va-int8",
    "reason": "全片以人物、服装、场景多参考为主"
  },
  "jobs": {
    "S03": {
      "profile_id": "pih3-1.5-dwd-4step",
      "reason": "单主体、动作起点和结束姿态明确，适合高速 FL2VA",
      "requirements": {
        "first_frame_anchor": true,
        "last_frame_anchor": true,
        "multi_reference_images": false
      },
      "bindings": {
        "first_frame": "runtime_ref:S02:end",
        "last_frame": "reference/s03_target_end.png"
      },
      "tradeoffs": ["DWD 不支持窗口化长视频", "没有 Ref2VA 多参考"]
    }
  }
}
```

说明：

- `engine` 必须与 `project.json` 的 `engine_lock` 一致；
- `requirements` 里 `true` 的是硬需求；
- `bindings.first_frame/last_frame` 只对支持帧槽的路线生效；`runtime_ref:<job>:<capture>` 表示运行期从上一段截帧；
- 不需要 `allow_unverified`；第三方支持即默认可用，不因未跑过要求额外开关；
- 没写的 Job 用 `project_default`，不要求每段重复；
- 上面这段就是可查样例，Schema 在 `schemas/model-plan.schema.json`；实体文件 `task/model-plan.json` 是运行时决策产物，仓库里不会预置。只要 Job 需要偏离项目默认的 profile，就必须生成它；只跑默认 profile 的工程可以没有该文件，构建按默认路线走。
- `profile.base_mode` / `template_mode` 是模板选择的唯一依据：`base_mode` 决定字段族与能力，`template_mode` 决定 Tela 模板；`job.h3_mode` 必须与两者一致，不能各写一套。

校验命令：

```bash
python tools/model_plan.py catalog-check
python tools/model_plan.py list --engine tela
python tools/model_plan.py check --plan task/model-plan.json --engine tela
python tools/model_plan.py resolve --plan task/model-plan.json --engine tela
```

构建时 `templates/build.py` 会自动读取 `task/model-plan.json`，校验后把解析结果合并进参数账本；构建失败必须阻断，不能回退到旧的固定 Ref2VA 模板。

---

## 7. 与关键帧/连续性的关系

模型选择必须先看连续性需求：

| 需求 | 应查能力 | 不能接受的替代 |
|---|---|---|
| 上一段结束姿态必须硬锚定 | `last_frame_anchor` / `native_timed_keyframe` | 只给普通参考图却宣称硬控制 |
| 换机位但身体状态要继承 | 普通软参考 + 摄影机重新设计 | FL2VA 首帧锁死旧构图 |
| 同一镜头多姿态 | 多关键帧/原生时间码 | 把多图说成“硬时间控制” |
| 真正不中断长镜头 | AddGuide / 窗口化 | 用多张参考图冒充视频引导 |
| 开场第一帧必须精确匹配导演开场图 | `first_frame_anchor` = `native` | 普通 `<Picture N>` 参考却宣称首帧锁定 |
| 开场只需视觉引导、允许自由起势 | 普通图片参考 + 重新设计起势 | 把软参考写成硬首帧 |
| 人物/服装/场景分别锁 | `multi_reference_images` | 只靠首帧 + 提示词 |

Ref2VA 不等于原生时间码关键帧；FL2VA 不等于多参考；pi-H3 不等于 Ref2VA 的升级替代品。开场英雄特写只在 `first_frame_anchor: native` 且模板真实接住 `first_frame` 时才是硬首帧；否则它只是普通视觉参考，不能说“第一帧已锁定”。

---

## 8. 引擎编译边界

```text
project.json.engine_lock = comfyui | tela
task/model-plan.json      = 每 Job 的 profile_id + bindings
        ↓
Model Plan Resolver       = checkpoint / quant / adapter / sampler / template_mode
        ↓
ComfyUI Compiler          = 用户 API 工作流 + 节点映射 + per-Job 参数
Tela Compiler             = 单节点模板 + per-Job CLI 参数
```

规则：

- CF 工作流仍是用户自带的 API 模板；AI 选的是 Profile，编译器负责把 Profile 映射到真实节点。
- Tela 不再固定 `tela-video-ref2va` 一份模板；`template_mode` 可选 ref2va / fl2va / i2va / l2va，模板文件必须真实存在。
- 同一工程允许多份 Tela 视频 checkpoint，但必须由 `model-plan` 说明每段为什么切换；没有理由的多 checkpoint 仍给警告。
- 模型切换按 Job 生效；Runner 负责卸载/重载与显存管理，不能让“换模型”退化成“换整份工作流”。

---

## 9. 失败与重选

### 执行前失败

权重缺失、Adapter 不兼容、GPU 架构不支持、模板不存在。

处理：重新生成候选，让 AI 在当前锁定引擎内重选；没有可行方案就阻断。不能静默换模型，也不能降低创作需求。需要下载大文件时先给安装计划并等确认。

### 运行时失败

显存不足、加载失败、Sampler 不支持。

处理：先定位原因。资源不足才评估更低显存路线；版本不兼容先修依赖；Adapter 加载失败查宿主层；路线本身不支持才重选。

### 出片质量不合格

人物融合、背景漂移、姿势失控、关键帧不准确。

处理：AI 看真实帧与音频，先判断是提示词、参考权责、人物/动作设计、模型能力还是引擎限制。只有后两者才构成换模型的充分理由。保留旧决策、变更原因、新方案。

---

## 10. pi-H3 仅用于 Tela

ComfyUI 工程使用标准 Ref2VA 或 FL2VA。旧计划选中以下 Tela 专用配置时，须重新选择与需求匹配的 ComfyUI 工作流和权重，保持引擎锁定。

| 项目 | Tela |
|---|---|
| pi-H3 1.0 | hybrid INT8 基座 + 1.0 2/4-step Adapter，保留为 legacy |
| pi-H3 1.5 | 原生 DWD Adapter + piflow；使用前按需安装 1.5 Adapter 与官方 FL2VA 基座 |
| 2/4 步 | 1.5 有官方配置；1.0 legacy 支持 2/4-step |
| DWD | 原生支持 |
| 完整 Ref2VA | 不支持 |
| 同步音频 | 支持 |
| 严格首尾帧 | 官方建议优先标准 FL2VA，不把 DWD 当质量保证 |
| 显卡 | Tela 官方支持 RTX 30/40/50 与指定数据中心卡；其他架构按默认支持尝试，显存不足时降档或改 ComfyUI |

pi-H3 是“高速 FL2VA 执行配置”，不是新工程类型，也不是 Ref2VA 替代品。**1.5 与 1.0 的 Adapter 文件名必须分开**：`pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors` 是 1.5，`pi_h3_4step_dwd_adapter_int8_convrot.safetensors` 是 1.0 legacy；把 1.0 文件名挂到 `pih3-1.5-dwd-4step` 名下属于配置错配，必须按型号分开。

---

## 11. 文件地图

| 文件 | 作用 |
|---|---|
| `references/model-profiles/catalog.json` | 模型方案目录与能力边界 |
| `schemas/model-profile.schema.json` | Profile 结构 |
| `schemas/model-plan.schema.json` | AI 决策结构 |
| `tools/model_plan.py` | 目录体检、plan 校验、解析、合并 build-config |
| `tools/parameter_ledger.py` | 参数覆盖；新增 `model.dwd_adapter` 与 `sampler.steps` |
| `tools/engine_profile.py` | Tela 模板不再只认 ref2va |
| `runner/run_all.py` | 按 Job 执行 checkpoint/adapter/sampler；多 checkpoint 只警告不硬拦 |
| `templates/build.py` | 构建期自动校验 model-plan 并合并 |

---

## 12. 六条最终原则

1. **Engine Lock 不等于 Model Lock。**锁 CF/Tela，不锁模型。
2. **Model Profile 不等于 Workflow。**模型路线是决策对象，工作流只是执行实现。
3. **第三方支持即默认可用。**不记录是否跑通；权重/模板按需准备，显存不足才降档。
4. **模型选择属于 AI，不属于脚本。**脚本验证可行性，不代替创作判断。
5. **模型选择必须进入 Job 级。**一部作品可用不同路线，但每次切换要有理由。
6. **硬性创作要求不能因模型限制被静默降级。**做不到就明确说，不能假装完成。
