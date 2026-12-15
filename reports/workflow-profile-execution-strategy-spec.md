# Workflow Profile / Execution Strategy 精确升级规格（规格，不是实施）

**性质：** 架构规格文档。本轮不动执行代码、不新增 DICI 能力 ID、不新建平行注册表。
**基线：** `main @ a310f7e`（随后 P1/P2 修复提交另计）；核对依据为仓库当前源码与 `reports/pi-h3-1.5-benchmark-2026-12-13.md`。
**核心判断：** 当前缺的不是"再一套能力目录"，而是**一份持久化、可选择、可验证的工作流实现合同**。它把已有的分析结果、吸收流程、Recipe 收敛成稳定身份与兼容关系，不重复维护模型/能力信息。

---

## 1. 职责边界（不得越界）

| 层 | 决定什么 | 不决定什么 | 权威文件 |
|---|---|---|---|
| AI 导演 / DICI | 需要什么能力（Ref2VA / 首尾帧 / 连续性 / 字幕…） | 具体节点怎么连、选哪个工作流文件 | `core/abstraction/capability-catalog.json`、`director-interface.md` |
| Model Profile | 模型家族、权重、量化、Adapter、Sampler、Decoder | 工作流拓扑、执行策略 | `references/model-profiles/catalog.json` |
| **Workflow Profile（本规格新增职责）** | CF/Tela 中**具体工作流图**的身份、版本、输入输出绑定、拓扑签名、插件依赖、兼容的 Model Profile、实现的 DICI 能力、证据状态 | 模型选哪个（引用 Model Profile ID）、导演该要什么（引用 DICI ID）、如何分段（引用 Execution Strategy） | 本规格定义的合同（见 §3） |
| Execution Strategy | 如何分段、续接、窗口化、重叠、合并 | 具体节点参数值 | `references/generation-continuity-policy.md`、`references/engine-capability-contract.md` |
| 现有脚本 / Engine Adapter | 校验条件、编译参数、生成执行配置、跑通 | 创作决策 | `tools/capability_engine.py`、`gen_build_config.py`、`templates/build.py`、`runner/run_all.py` |

**不变量**：换工作流不等于换模型能力；换模型不等于换执行策略。Model Profile ≠ Workflow；Engine Lock ≠ Model Lock。

---

## 2. 与现有三个组件的关系（不互相替代、不重复维护）

| 现有组件 | 实际职责 | 在 Workflow Profile 中的角色 |
|---|---|---|
| `schemas/workflow-analysis.schema.json` | 描述**单份**工作流分析结果（workflow/inputs/parameters/outputs/execution/graph_patches/warnings） | **事实来源**：一份分析产出的事实，不负责稳定身份与跨项目复用 |
| `tools/absorb_reference_workflows.py` | 吸收、导入外部参考工作流 | **归一化入口**：把外部工作流导入为 Profile 草稿；不定义合同 |
| `skills/python-script-generator/references/workflow-recipes.md` | 记录**经过验证**的工作流变换与配方 | **已验证变换来源**：Recipe 说明"怎么改"，Profile 说明"这份图是什么"；Profile 可引用 Recipe ID，不复制其步骤 |

数据流：`analyze_workflow.py` 产出事实 → `absorb_reference_workflows.py` 归一化 → 人工/脚本把稳定信息沉淀为 Profile → Recipe 记录对 Profile 的已验证变换 → 运行时脚本按 Profile 校验合同。

---

## 3. Workflow Profile 合同字段（规格草案）

一份 Profile 至少要回答以下问题；字段值必须能溯源到分析产物或真实运行：

```yaml
workflow_profile:
  id: cf.h3.ref2va.standard          # 稳定标识；换图才换 ID，换权重不换
  engine: comfyui                    # comfyui | tela
  version: "1"                       # Profile 合同版本，不是模型版本
  source:
    file: templates/dance-default-workflow/工作流-ui.json
    sha256: <真实文件哈希>
    graph_signature: <规范化拓扑签名>   # 复用 sigma_schedule.graph_signature 口径
    template_version: <包版本>
  identity:
    family: h3                       # h3 | pih3 | other
    route: ref2va                    # ref2va | fl2va | t2va | dwd_fl2va | ...
    role: independent_segment        # independent | continuation | windowed | ...
  model_compatibility:
    profiles: [h3-ref2va-standard]   # 引用 model-profiles/catalog.json 的 ID；不复制权重细节
    restriction_notes: [...]
  capabilities:
    implements: [video.h3.ref2va, ...]   # 引用 DICI ID；不新增重复 ID
    not_implemented: [first_frame_anchor] # 明确"不实现"，防止过度宣称
  topology:
    inputs:                          # 每个输入槽绑定到真实节点/字段
      prompt: {node: "138", field: "text"}
      reference_images: {node: "136", field: "ref_images.ref_image_{i}"}
    outputs: {video: {node: "..."}}
    custom_nodes: [{name: "ComfySwitchNode", version: "0.47.3"}]  # 依赖与版本
  execution_strategy:
    supports: [independent_segment]   # 引用 Strategy ID；AddGuide/Windowed 不得混写
    constraints: [...]
  parameters:
    mapping_ref: parameter-ledger/v1  # 通过 ledger 落到节点；不在这里复制参数表
    catalog_ref: parameter-catalog/v1
  evidence:
    static_analysis: {status: verified, ref: workflow-analysis.json}
    build_check: {status: verified, ref: tests/...}
    runtime: {status: unknown | verified, ref: <run log / snapshot>}
    visual: {status: unknown | verified, ref: <对照出片>}
```

**证据分级统一**：`verified` / `partial` / `documented` / `unknown` / `unsupported`；运行时与视觉证据不得由静态分析替代。"工作流有节点 ≠ 参数可覆盖；参数可覆盖 ≠ 配置已穿透；配置已穿透 ≠ 视觉已验证"。

---

## 4. 五条真实路线的规格验证样本

以下 ID 是**建议的 Profile 标识**，不是让 DICI 新增 7 个能力。每条只写本规格要验证的边界；事实以仓库权威文件为准。

| # | Profile ID（建议） | 引擎 | 真实事实依据 | 本规格必须验证的边界 |
|---|---|---|---|---|
| 1 | `cf.h3.ref2va.standard` | CF | 默认舞蹈工作流（63 节点）、`workflow-recipes.md`、多参考图槽 | 多参考 ≠ 硬首尾帧；参考图绑定真实节点；独立分段，不宣称连续 |
| 2 | `cf.h3.addguide.continuation` | CF | R-005：22 帧尾段 + ImageAddNoise + AddGuide；构建/Runner 硬校验 | 连续生成必须是真实引导链；重复帧后期裁掉；**不得与"分段后拼接"混为一谈** |
| 3 | `cf.h3.pih3_1_5_dwd` | CF | `reports/pi-h3-1.5-benchmark-2026-12-13.md`、`model-profiles/catalog.json` 的 `pih3-1.5-dwd-2step/4step`（状态 documented） | DWD ≠ 普通 VAE 解码；2/4-step Adapter 不通用；pi-H3 无完整 Ref2VA；CF/Tela 1.5 状态 documented 不得标 ready；**Subgraph 必须先经 `ui_to_api.py` 递归展开**；上游 First/Last frame 节点默认 bypass，转换时死边省略，**不得因有两个 LoadImage 就宣称首尾帧接通**；窗口化长视频支持为 unsupported |
| 4 | `tela.h3.ref2va` | Tela | `templates/tela/profiles.json`、`tela-engine.md` | Tela 原生 Ref2VA 槽位；与 CF 多参考不是同一实现；换引擎不改 DICI 能力 ID |
| 5 | `tela.h3.windowed` | Tela | `references/generation-continuity-policy.md`、`engine-capability-contract.md` | Windowed Long Video 是**单长 Job 内分窗口 + overlap/blend**，既不是 CF AddGuide，也不是普通分段合并；不得把 pi-H3 DWD 长单段当成此策略 |

五条样本共同验收：AI 只依据"导演需求 + Model Profile + Profile 合同"就能选对 Profile；脚本能按 Profile 的 `graph_signature` / `mapping_ref` 校验实际工程；证据状态如实反映验证深度。

---

## 5. 本轮明确不做

- 不新增 DICI 能力 ID、不把七个 Profile 写成能力。
- 不改 `runner/run_all.py`、不改 `gen_build_config.py`、不改任何 Schema 的执行语义（P1/P2 的 sigma 修复另计）。
- 不把 Grilling / Pressure 行为验收测试捆绑进来；那是独立的行为验收任务。
- 不声明 pi-H3 DWD、AddGuide、Windowed 的视觉验证结果；没有对照出片就是 `unknown`。

## 6. 后续实施顺序（待用户决定后才启动）

1. 先把 `workflow-analysis.schema.json` 扩展/派生出 Profile 合同（单一权威，不复制模型与能力信息）；
2. 用五条样本做 Profile 草案，逐条核对源文件哈希与拓扑签名；
3. 把 Recipe 与 Profile 建立 ID 引用关系；
4. 加只读校验器：配置/工作流不符合 Profile 声明时阻断；
5. 真机验证后才把证据从 `unknown` 升为 `verified`。

**本规格只是设计。未经用户明确批准，不改仓库执行代码。**
