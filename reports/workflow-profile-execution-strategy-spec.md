# Workflow Profile / Execution Strategy 精确升级规格 v3（规格，不是实施）

**性质：** 架构规格文档。本轮按第三轮评审补 P0 合同闭合，不改执行代码。
**基线：** 原始审计 `a310f7e`；sigma 修复 `3dad807` / `0d7ff25`；Profile 静态实施 `eb44096`。下一轮实施跟随已修复版本。
**核心不变量（不放宽）**：换工作流 ≠ 换模型能力；换模型 ≠ 换执行策略；换执行策略 ≠ 换工作流图。Model Profile ≠ Workflow；Engine Lock ≠ Model Lock；Strategy ≠ Profile。

---

## 1. 七层职责与数据流

| 层 | 决定什么 | 不决定什么 | 权威 |
|---|---|---|---|
| AI 导演 / DICI | 需要什么能力 | 节点怎么连、选哪张图 | `core/abstraction/capability-catalog.json` |
| Model Resolver | 按 Engine Lock 选/验 Model Profile | 工作流拓扑、执行策略 | `references/model-profiles/catalog.json` |
| Strategy Resolution | 执行方式（独立/续接/窗口） | 具体图实现 | 本规格 §4 + `references/generation-continuity-policy.md` |
| **Workflow Resolver** | 把需求映射到 Profile，确定性筛选 | 创作判断、参数细节 | 本规格 §5（只筛选/验证/给结果，**不是万能控制中心**） |
| Workflow Profile | 具体图的身份、产物、IO、依赖、能力、证据 | 模型/能力/策略定义（只引用 ID） | 本规格 §3 |
| Recipe | 对 Profile 的**受控变换**（不是独立决策层） | Profile 身份与合同 | `workflow-recipes.md` |
| Build / Engine Adapter / Runner | 校验、编译、落配置、执行 | 创作决策 | 现有脚本 |

数据流：
```
Director Requirements → Model Resolver ┐
                      → Strategy Res ──┴→ Workflow Resolver → Base Profile
                          → Approved Recipe → Derived Workflow
                          → Artifact / Signature Check → Build → Engine Adapter → Runner
```
Recipe 只在需要变换时参与；Runner 不做创作决策。

---

## 2. 与现有组件的关系

`workflow-analysis.schema.json` = **一次分析**的产物格式；`absorb_reference_workflows.py` = 归一化导入入口；`workflow-recipes.md` = 已验证变换。Profile 引用分析结果与 Recipe ID，不复制其步骤，也不把分析 Schema 改造成合同。

---

## 3. Workflow Profile 合同（v3）

```yaml
workflow_profile:
  id: cf.h3.ref2va.standard
  schema_version: workflow-profile/v1
  revision: 1.0.0                    # semver：patch=内部修正；minor=兼容新增；major=接口不兼容
  lifecycle: candidate               # candidate 不可自动选；active 可（仍需证据）；deprecated 旧项目可锁定
  engine: {id: comfyui, compatibility_ref: engine-capability-contract}

  artifacts:                         # 两种引擎产物生命周期不同，executable 可选
    source: {kind: comfyui_ui, file: ..., sha256: <64hex|null>}
    executable:                      # 静态 API 文件 / 运行时派生配置 / 动态请求均可
      {kind: comfyui_api, file: ..., sha256: <64hex|null>, lifecycle: static|derived|runtime}
    derivation: {tool: ..., version: ..., recursive_subgraphs: false}

  signature: {algorithm: canonical_workflow_graph, version: "1", value: ...}

  model_compatibility: {profiles: [h3-ref2va-int8]}   # 真实 ID；只引用

  capability_realization:            # 开放世界：未声明 = unknown（见 §8）
    - {capability_id: video.h3.ref2va, status: supported, evidence_ref: <具体记录>}

  interface:
    inputs:
      - id: prompt
        required: true
        binding:
          artifact_ref: executable
          locator: {node_id: "138", node_type: CLIPTextEncode, field: text}
          expected_artifact_sha256: <64hex|null>
    outputs: [...]

  dependencies:                      # 通用依赖合同，不假定所有引擎都是 CF 自定义节点
    engine: {min_version: "..."}
    plugins: [{package: "...", version: "..."}]
    custom_nodes: [{package: "...", node_type: "...", version: "..."}]

  compatibility:
    execution_strategies: [independent_segment_generation]
    recipe_refs: [R-001]
    not_supported_strategies: [cf.addguide_continuation, tela.windowed_long_video]

  parameters: {mapping_ref: parameter-ledger/v1, catalog_ref: parameter-catalog/v1}
  evidence: {static_analysis: {...}, build: {...}, runtime: {...}, visual: {...}}
  project_lock:                      # 项目锁定，避免默认 revision 漂移
    revision: 1.0.0
    source_sha256: <64hex>
    executable_sha256: <64hex|null>
```

**版本/生命周期规则**：同一实现内部修正 → 保留 ID 提 patch；兼容新增 → minor；接口/执行合同不兼容 → major；换成完全不同图 → 新建 ID；换权重/Adapter 不改 ID（除非图实质变化）。`candidate` 不可自动选、`active` 仍需过证据与兼容检查、`deprecated` 旧项目可锁定但新 Job 不自动采用。项目必须能锁定 revision 与产物哈希。

**输入绑定重定位**：文件 SHA 一致 → 可用精确 node_id；SHA 变但规范图签名一致 → 必须重新验证/定位绑定；节点定位歧义 → 阻断；**不允许静默绑到同类第一个节点**。node_id 只在源文件版本约束下有效，必须附 `node_type` + 结构定位。

---

## 4. Execution Strategy 最小合同（P0-1）

Strategy 不能只靠 ID + Markdown 让 Resolver 猜。在 `references/generation-continuity-policy.md` 与 `references/engine-capability-contract.md` 中为每个 Strategy ID 定义规范合同：

```yaml
strategy:
  id: cf.addguide_continuation
  scope: sequence
  execution_unit: job
  continuity: {type: guided_continuation, requires_previous_output: true}
  requirements:
    engine: [comfyui]
    workflow_profile: [cf.h3.ref2va.standard]
    recipes: [R-005]
  operations: [extract_tail_frames, apply_noise_transform,
               apply_addguide_patch, trim_duplicate_frames]
  constraints: {same_continuous_shot: true, tail_frame_count: 22}
  failure_policy:
    missing_previous_output: block
    missing_recipe: block
    unsupported_engine: block
```

三个关键策略必须写明：

| Strategy | 必须定义 |
|---|---|
| `independent_segment_generation` | Job 独立、不保证跨段连续；后期合并不改变此性质 |
| `cf.addguide_continuation` | 前序输出、尾帧提取、噪声变换、图补丁、重复帧裁切 |
| `tela.windowed_long_video` | 单长 Job、窗口长度、overlap、融合策略、窗口失败处理 |

**`tail_frame_count` 等执行参数属于 Strategy，不得搬进 Workflow Profile。**

---

## 5. Workflow Resolver：输入、算法与输出（P0-2）

**输入契约**（门槛由执行方/项目设定，AI 不得为了成功而降低）：
```yaml
workflow_resolution_request:
  project: {engine_lock: comfyui}
  director_requirements: {required_capabilities: [...], optional_capabilities: []}
  model: {profile_id: ...}
  execution: {strategy_id: independent_segment_generation}
  selection:
    preferred_profile_id: null
    required_evidence: {static_analysis: static_verified, build: build_verified,
                        runtime: unknown, visual: unknown}
```

**六阶段算法**：①读约束 → ②硬条件过滤（引擎/模型/必需能力/Strategy/生命周期/依赖）→ ③证据门槛过滤 → ③.5 执行资格（`execution_eligibility()`，与 `check_profile()` 同源：产物真实哈希、图签名非 PENDING、Binding 可定位、active 证据门槛）→ ④唯一性判断（项目锁定先于唯一性）→ ⑤输出决策记录。

执行资格不合格的候选必须进入 `rejected_candidates` 并带 `execution_ineligible:<原因>`，不得静默改选；校验器判不合格的 Profile 不可能被 Resolver 选中。

**选择优先级（禁止字母序/文件名序/最高 revision 当默认依据）**：
1. 用户或项目明确固定的 Profile；
2. 项目配置的默认 Profile；
3. 唯一满足全部条件的候选；
4. 多个仍满足 → 返回候选与差异，交用户/导演决策。

**输出**（不能只有 ID）：
```yaml
workflow_resolution:
  status: resolved
  selected_profile: {id: cf.h3.ref2va.standard, revision: 1.0.0}
  selected_strategy: {id: independent_segment_generation}
  evidence_check: {passed: true}
  rejected_candidates: []
  reasons: [engine_compatible, model_compatible,
            required_capabilities_satisfied, strategy_compatible]
```
证据门槛是准入条件，不是加权评分——视觉验证更完整不代表更适合当前任务。

---

## 6. 图签名：共享算法核心，不同范围（P1-1）

```
Canonical Graph Normalizer
  ├─ full_executable_graph  → Workflow Profile signature      ← 本轮已实现并用于校验
  └─ sigma_relevant_subgraph(target_sampler) → Sigma path signature   ← 未实现，明确拒绝
```
**当前能力边界**：只支持 `scope="full_executable_graph"`。`sigma_relevant_subgraph` **未实现**，签名器对它直接报错拒绝，不静默退回完整图签名；在任何文档、回复或验收记录中不得把它当作已支持能力。子图签名在出现明确业务需求前不再扩架构。

图信息分三类：

| 类别 | 例子 | 是否进拓扑签名 |
|---|---|---|
| 结构条件 | 节点类型、连线、Bypass、Switch 分支、子图展开 | 是 |
| 工作流固定语义 | 真正决定执行方式的静态开关 | 按明确规则纳入 `included_static_fields` |
| 动态执行参数 | Prompt、Seed、Job 参数覆盖 | 否，交参数账本；列入 `excluded_dynamic_fields` |

必须定义 `included_static_fields` / `excluded_dynamic_fields`，避免各工具自行解释、避免合法 Job 参数变化被误判为结构变化。

---

## 7. Recipe 派生工作流追溯（P0-3）

应用 Recipe 后实际图已不是基础 Profile 的图，基础签名不能证明派生图正确。每次派生记录：

```yaml
derived_workflow:
  base_profile: {id: cf.h3.ref2va.standard, revision: 1.0.0}
  transformations: [{recipe_id: R-005, recipe_revision: <verified>}]
  executable_artifact:
    sha256: ...
    graph_signature: {algorithm: canonical_workflow_graph, version: "1", value: ...}
  validation:
    base_profile_verified: true
    recipe_compatible: true
    derived_graph_verified: true
```

**规则**：Recipe 只能作用于其声明兼容的基础 Profile **和 revision**；不因名称相似就套到另一张 H3 图。Profile 定义基础身份、Recipe 定义变换、Strategy 定义何时用、派生产物记录最终执行的图。派生不需要新建永久 Profile ID。

---

## 8. 能力实现的开放世界规则（P0-4）

| Profile 声明 | Resolver 解释 |
|---|---|
| `supported` | 可满足必需能力 |
| `partial` | 仅在满足明确限制条件时采用，不当完整支持 |
| `unsupported` | 明确不能满足 |
| `unknown` | 尚未查明，不得当已满足 |
| **完全没有声明** | **按 `unknown` 处理** |

必需能力不满足 → 阻断；可选能力不满足 → 可继续但必须报告。`evidence_ref` 必须指向具体证据记录（测试结果、分析文件、源提交、环境），不是描述性目录。

---

## 9. 五条路线验收样本

| 样本 | Profile | Strategy / Recipe | 核心验收 |
|---|---|---|---|
| CF 普通 Ref2VA | `cf.h3.ref2va.standard` | `independent_segment_generation` | 多参考槽、IO 绑定、不宣称连续 |
| CF AddGuide | 复用基础 Profile | `cf.addguide_continuation` + R-005 派生记录 | 跨 Job 尾帧引导 + 裁重复帧；不是分段拼接 |
| CF pi-H3 1.5 DWD | `cf.h3.pih3_1_5_dwd` | `independent_segment_generation` | 递归子图展开、Adapter 独立绑定、Windowed unsupported |
| Tela Ref2VA | `tela.h3.ref2va` | `independent_segment_generation` | Tela 原生绑定；换引擎不改 DICI ID |
| Tela Windowed | 不预设 Profile | `tela.windowed_long_video` | 单长 Job 窗口调度 + overlap/blend |

pi-H3 额外验证：bypass 状态、递归展开后真实连线、输入可达活动 FL2VA 子图、2/4-step Adapter 独立绑定、DWD 在活动路径、CF/Tela 状态分别记录。

---

## 10. 实施阶段与验收矩阵

| 阶段 | 必须交付 | 验收 |
|---|---|---|
| P0 | 最终合同（Strategy/Profile/Recipe/Resolver 边界无歧义） | 规格评审通过 |
| P1 | Profile Schema + 存储结构 | CF UI/API 与 Tela Template 都能表达，不重复 Model/DICI |
| P2 | 五条路线 Profile 草案 | 所有 ID、IO、来源可追溯 |
| P3 | Recipe 关系 + 派生工作流记录 | 派生图有独立哈希/签名，不冒充基础 Profile |
| P4 | 只读 Resolver + Validator | 正确筛选、错误阻断、多候选明确处理 |
| P5 | 五条路线验证 | 静态/构建/运行时/视觉证据分别记录 |

**负向测试（必须）**：模型不兼容阻断；缺必需能力按 unknown 阻断；依赖缺失/版本不符阻断；Strategy 不支持引擎阻断；Recipe 不适配 Profile revision 阻断；UI 变但执行图未变→不单凭哈希判失效但必须重验派生；同图重编号→签名稳定但绑定须重定位；多 Profile 符合→不静默选；runtime/visual 未验证却要求该等级→阻断。

---

## 11. 本轮不做

不新增 DICI 能力；不重建 Model Profile / Capability Registry；不把 Grilling / Pressure 验收混入；**不改执行代码**（含已实施的 schema/草案/校验器，留待下一版同步）。规格只是设计，未经明确批准不动仓库代码。
