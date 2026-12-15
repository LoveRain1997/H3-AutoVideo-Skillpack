# Workflow Profile / Execution Strategy 精确升级规格 v2（规格，不是实施）

**性质：** 架构规格文档。本轮按评审修订规格本身，不动执行代码、不新增 DICI 能力 ID、不新建平行能力注册表。
**基线：** 原始审计基线 `a310f7e`；P1/P2 修复 `3dad807`；**当前实现基线 `0d7ff25`**（含 P2 调用顺序与 P1 同类节点碰撞修复）。下一轮实施必须跟随已修复版本，不得只以审计基线为准。
**核心判断：** 缺的不是"再一套能力目录"，而是**一份持久化、可选择、可验证的工作流实现合同**，加上一个确定性的 **Workflow Resolver**。它把已有分析结果、吸收流程、Recipe 收敛成稳定身份与兼容关系，不重复维护模型/能力/策略信息。

---

## 1. 职责边界（七层，不得越界）

| 层 | 决定什么 | 不决定什么 | 权威文件 |
|---|---|---|---|
| AI 导演 / DICI | 需要什么能力（Ref2VA / 首尾帧 / 连续性 / 字幕…） | 具体节点怎么连、选哪个工作流文件 | `core/abstraction/capability-catalog.json`、`references/capability-abstraction/director-interface.md` |
| Model Resolver | 按 Engine Lock 与模型要求选择/验证 Model Profile | 工作流拓扑、执行策略 | `references/model-profiles/catalog.json`、`references/model-selection-policy.md` |
| **Workflow Profile** | CF/Tela 中**具体工作流图**的稳定身份、源与可执行产物、输入/输出绑定、结构签名、依赖、兼容的 Model Profile、实现的 DICI 能力、证据 | 模型选哪个（引用 ID）、导演要什么（引用 DICI ID）、如何分段（引用 Strategy ID） | 本规格 §3 合同；新增独立 Schema（P1） |
| **Workflow Resolver（本轮新增责任主体）** | 把导演需求 + Model Profile 映射到可用 Profile，确定性筛选 | 创作判断、参数细节 | 本规格 §4 |
| Execution Strategy | 如何分段、续接、窗口化、重叠、合并 | 具体工作流图、节点参数值 | `references/generation-continuity-policy.md`、`references/engine-capability-contract.md` |
| 现有脚本 / Engine Adapter | 校验条件、编译参数、生成配置、执行 | 创作决策 | `tools/capability_engine.py`、`tools/gen_build_config.py`、`templates/build.py`、`runner/run_all.py` |
| Recipe | 对 Profile 的**已验证变换步骤**（如 R-005 的 AddGuide 图补丁） | Profile 身份与合同 | `skills/python-script-generator/references/workflow-recipes.md` |

**不变量**：换工作流不等于换模型能力；换模型不等于换执行策略；**换执行策略也不等于换工作流图**。Model Profile ≠ Workflow；Engine Lock ≠ Model Lock；Strategy ≠ Profile。

---

## 2. 与现有三个组件的关系（不互相替代、不重复维护）

| 现有组件 | 实际职责 | 与 Profile 的关系 |
|---|---|---|
| `schemas/workflow-analysis.schema.json` | 描述**一次**工作流分析的产物（workflow/inputs/parameters/outputs/execution/graph_patches/warnings） | **事实来源**；生命周期是"一次分析"，不承载长期身份。Profile 引用分析结果，不把它改造成合同 |
| `tools/absorb_reference_workflows.py` | 吸收、导入外部参考工作流 | **归一化入口**；导入后产出 Profile 草稿，不定义合同 |
| `skills/python-script-generator/references/workflow-recipes.md` | **经过验证的变换与配方** | **已验证变换来源**；Profile 引用 Recipe ID，不复制步骤 |

数据流：`analyze_workflow.py` 事实 → `absorb_reference_workflows.py` 归一化 → 沉淀为 Profile（稳定事实）→ Profile 引用 Recipe（变换）→ Resolver 选择 → 脚本按合同校验。

---

## 3. Workflow Profile 合同（修订结构）

字段值必须能溯源到分析产物、源文件哈希或真实运行。以下结构**不是现成接口**，`multiplicity`、`mapping_ref` 等须与现有 schema/代码核对后定稿。

```yaml
workflow_profile:
  id: cf.h3.ref2va.standard          # 稳定身份；换图才换 ID
  schema_version: "1"                # 合同 schema 版本，不与实例修订号混用
  revision: "1.0.0"                  # 合同与实现配置的修订号
  lifecycle: candidate               # candidate | active | deprecated；与 evidence 分离

  engine:
    id: comfyui                      # comfyui | tela
    compatibility_ref: engine-capability-contract

  artifacts:                         # 源与可执行产物分离（两种引擎产物类型不同）
    source:
      kind: comfyui_ui               # comfyui_ui | comfyui_api | tela_profile_template
      file: templates/example-ui.json
      sha256: <真实哈希>
    executable:
      kind: comfyui_api
      file: generated/example-api.json
      sha256: <真实哈希>
    derivation:
      tool: tools/workflow-tools/ui_to_api.py
      version: <工具版本>
      recursive_subgraphs: true

  signature:
    algorithm: canonical_workflow_graph
    version: "1"
    value: <规范化执行图签名>

  model_compatibility:
    profiles: [h3-ref2va-int8]       # 真实 ID 见 references/model-profiles/catalog.json；只引用，不复制权重细节

  capability_realization:            # 能力支持状态与证据等级分开
    - capability_id: video.h3.ref2va
      status: supported              # supported | partial | unsupported | unknown
      evidence_ref: evidence/ref2va

  interface:
    inputs:
      - id: prompt
        required: true
        binding: {node_id: "138", field: text}
      - id: reference_images
        required: false
        multiplicity: multiple
        binding_ref: mappings/reference-images
    outputs:
      - id: video
        media_type: video
        binding: {node_id: "..."}

  dependencies:
    custom_nodes:
      - {package: "...", node_type: "...", version: "..."}

  compatibility:
    execution_strategies: [independent_segment_generation]  # 只引用 Strategy ID

  parameters:
    mapping_ref: parameter-ledger/v1 # 引用既有账本，不复制参数定义
    catalog_ref: parameter-catalog/v1

  evidence:
    static_analysis: {level: static_verified, ref: "..."}
    build:            {level: build_verified, ref: "..."}
    runtime:          {level: unknown}
    visual:           {level: unknown}
    # 每条证据可附 artifact.ref / tested_at / repository_commit /
    # environment.engine_version / environment.model_profile
```

**身份与版本规则**（替代原"换图才换 ID"）：

| 变更 | 处理 |
|---|---|
| 同一实现的普通节点修订、输入绑定微调，执行语义不变 | 保留 `id`，提升 `revision` |
| 输入/输出接口不兼容变化 | 提升 Profile 主版本 |
| 从 Ref2VA 改为另一种完全不同图实现 | 新建 Profile ID |
| 更换模型权重或 Adapter | 不改 Profile ID（除非工作流图本身实质变化） |

**两类状态必须分开**：

- **能力实现状态**：`supported` / `partial` / `unsupported` / `unknown`（"不支持"不是"证据不足"）。
- **证据等级**：`documented` / `static_verified` / `build_verified` / `runtime_verified` / `visual_verified`；每项可附 artifact、时间、commit、环境。
- 静态通过 ≠ 运行时通过；运行时通过 ≠ 视觉质量通过；`documented` ≠ 可执行。

---

## 4. Workflow Resolver：确定性的选择与失败规则

AI 导演解释创作要求；Resolver 把要求映射到 Profile；脚本做最终验证。

| 顺序 | 检查 | 不通过时 |
|---|---|---|
| 1 | Engine 是否匹配项目锁定 | 阻断 |
| 2 | Model Profile 是否兼容 | 阻断 |
| 3 | 是否实现所有必需 DICI 能力 | 阻断 |
| 4 | Execution Strategy 是否兼容 | 阻断 |
| 5 | 依赖、自定义节点是否满足 | 阻断或按声明降级 |
| 6 | 证据是否达到所需门槛 | 阻断或明确标记未验证 |

候选项处理：唯一匹配→自动选择；多个匹配→确定性规则排序，仍无法区分→交用户；无匹配→明确报告能力缺失。**不允许为生成成功而偷偷换引擎、换模型或取消必需能力。**

---

## 5. 签名口径：通用图签名与 Sigma 路径签名分离

`tools/sigma_schedule.py::graph_signature`（P1 修复后）只服务 Sigma 路径发现，**不直接提升为公共 API**。复用其"不含节点号、同类实例结构序号"的规范化思路，另建通用算法：

| 信息 | 是否进入通用工作流签名 |
|---|---|
| 节点类型、输入输出连接、输入字段名与输出槽 | 是 |
| Bypass 状态、Switch 有效分支、子图展开后结构 | 是 |
| 会影响执行的静态输入值 | 进入语义签名 |
| 节点 ID、界面坐标、UI 备注/非执行显示信息 | 否 |

- `source.sha256`：源文件字节级变化检测。
- `signature{algorithm: canonical_workflow_graph, version, value}`：规范化有效执行图的结构/关键语义变化检测。
- 通用算法 → 同时服务 Workflow Profile 图签名与 Sigma 路径签名，避免两套各自演进的规范化逻辑。

---

## 6. 五条真实路线（修订：Profile 与 Strategy 不捆绑）

| 样本 | Workflow Profile | Execution Strategy / 变换 | 核心验收 |
|---|---|---|---|
| CF 普通 H3 Ref2VA | `cf.h3.ref2va.standard` | `independent_segment_generation` | 多参考图槽、输入绑定、独立生成，不宣称连续 |
| CF AddGuide | 复用基础 Profile；仅在形成独立可执行图时才建组合 Profile | `cf.addguide_continuation` + R-005（`addguide_graph_patch` 引用 Recipe，不复制步骤） | 跨 Job 尾帧引导、重复帧裁切；**不是分段后拼接** |
| CF pi-H3 1.5 DWD | `cf.h3.pih3_1_5_dwd` | `independent_segment_generation` | UI→API 递归子图展开、DWD 路径、2/4-step Adapter 独立绑定；**Windowed 为 unsupported** |
| Tela H3 Ref2VA | `tela.h3.ref2va` | `independent_segment_generation` | Tela 原生输入绑定、模型兼容；换引擎不改 DICI ID |
| Tela Windowed | **不预设独立 Profile**（除非证实存在独立拓扑/接口的窗口工作流模板） | `tela.windowed_long_video` | 单长 Job 内窗口调度与 overlap/blend；不是 CF AddGuide，也不是普通分段合并 |

pi-H3 1.5 额外必须验证：① First/Last Frame 节点 bypass 状态；② 递归展开后的真实节点与连线；③ 两个输入能否到达活动 FL2VA 子图对应输入（**有两个 LoadImage ≠ 首尾帧已接通**）；④ 2-step / 4-step Adapter 独立绑定；⑤ DWD Decode 是否在活动执行路径；⑥ CF 与 Tela 状态分别记录，不互相继承。

---

## 7. 实施顺序（修订：保留分析 Schema，新增独立合同 Schema）

| 阶段 | 工作 | 验收条件 |
|---|---|---|
| P0 | 冻结 Profile 与 Strategy 的职责、身份、证据定义 | 本规格评审通过 |
| P1 | 新增**独立** Profile 合同 Schema 与持久化位置；保留 `workflow-analysis.schema.json` 作为事实分析格式 | 可描述 CF、Tela 两种产物类型 |
| P2 | 把现有分析结果归一化为 Profile 草案 | 五条路线都有事实来源与引用 |
| P3 | 建立 Profile ↔ Recipe 的 ID 引用关系 | 不复制 Recipe 变换步骤 |
| P4 | 建立只读 Profile 校验器 | 变更、错配、缺依赖可被检测 |
| P5 | 真机验证 | 分别升级静态、构建、运行时、视觉证据 |

新增 Schema ≠ 新增平行能力注册表；Model Profile、DICI 能力、Recipe、Strategy 均只引用 ID。

---

## 8. 本轮明确不做

- 不新增 DICI 能力 ID；不把五条样本硬编码成五个 Profile。
- 不改执行代码、不动 `gen_build_config.py` / `runner/run_all.py`、不新增 Schema（P1 才做）。
- 不把 Grilling / Pressure 行为验收测试捆绑进来。
- 不声明 pi-H3 DWD、AddGuide、Windowed 的视觉验证结果；没有对照出片就是 `unknown`。

**本规格是设计，待评审通过后才进入 P1。未经用户明确批准，不改仓库执行代码。**
