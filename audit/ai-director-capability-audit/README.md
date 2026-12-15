# AI 导演能力与上下文审计 + 升级实施报告

**日期**：2026-12-15　**仓库**：`D:/Users/Administrator/StudioProjects/H3-AutoVideo-Skillpack`　**基线**：`main @ 15e7ecf`（0.28.3）
**性质**：先只读取证，再按两份任务书做最小增量实施；结论逐项区分「已确认 / 源码验证 / 仅文档 / 未验证」。

---

## 0. 两阶段方向修正（重要）

本次收到两份前后衔接的任务书。第一份（架构升级方案）提出新建 Grilling Controller、Context Resolver、Context Manifest、动作库物理拆分；第二份（现有功能核对与精确文档补丁）基于源码核对指出这些机制**已存在**，不应重建。本人先按第一份做了 P1/P2 原型，读到第二份后：

- **撤回** `references/grilling-controller.md`（独立协议），改为把 Pressure 写入既有 `references/creator-interview-protocol.md §2.1` + intent-router 路由；
- **撤回** `tools/context_manifest.py`、`core/schemas/context-manifest.schema.json`、`tests/test_context_manifest.py`、`core/quality/skill-dependency-manifest.json`（与既有 `route-reading-contract.json` + `h3av reading open` 回执重叠）；95 个 Skill 依赖的扫描结论仅写入本报告，不落第二套工具；
- **撤回**把 `#161` 当纯 Sigma 开关的实现（见 §3 耦合风险）。

以第二份补丁文档为最终方向：**补功能语义、补 Pressure 交互、补读取合同缺口、补真实参数映射与验证；不重建既有系统**。

---

## 1. 已存在、不重建的机制（源码核对）

| 机制 | 权威文件 | 结论 |
|---|---|---|
| Guidance 引导 | `skills/intent-router/SKILL.md`、`references/creator-interview-protocol.md` | 已有单问题节奏、事实/推断/提案分层、素材不重问；不重做 |
| 创作介入三档 | `references/creative-collaboration-modes.md` | execution/collaborative/autonomous + 项目/阶段/任务级覆盖 + 锁定项；不建第二套 schema |
| 知识读取与回执 | `references/agent-knowledge-use-protocol.md`、`core/quality/route-reading-contract.json`、`tools/reading_receipt.py`、`h3av reading open` | FULL_UNIT/FULL_CORPUS/TARGETED/SAMPLED + 文件哈希/行数覆盖；不建 Context Manifest |
| 舞蹈库与索引 | `references/source-library/dance-motion-chain-h3-Rev1.14.md`、`dance-quality-system/` 七个生成目录 | Rev.1.14 为 canonical；目录由 `build_catalogs.py` 生成、禁止手改；不物理拆库 |
| DICI 能力 | `core/abstraction/capability-catalog.json` 等 | 基线 42/46 → 本轮 43/47（新增 sigma 能力，状态 needs_derivation） |
| 参数账本 | `tools/parameter_catalog.py`、`parameter_ledger.py`、`parameter-snapshot.json` | 四层覆盖 + mapping + apply_to_graph；不另造参数引擎 |
| 执行链 | `h3av check/config/build/run`、Runner、execution evidence | 已存在；`PARAM_NOT_IN_CATALOG` 是 warning（不是 hard error），映射节点/字段缺失才是 error |

**Skill 依赖规模事实**（扫描结论，不落工具）：20 个 SKILL.md，共引用 95 个必读文件（skill 目录相对路径优先、仓库根次之解析）；扫描中发现并修正 1 处真实失效引用：`skills/h3-multimodal-prompt/SKILL.md` 的 `drama-director/references/short-drama-directing.md` 缺 `skills/` 前缀。修正后 0 失效。

---

## 2. 本轮已实施的文档补丁（对应第二份任务书 Patch A–I）

| Patch | 落点 | 状态 |
|---|---|---|
| A Pressure | `references/creator-interview-protocol.md` 新增 §2.1（四类检查、P0–P3、证据七要素、读取范围、不得以文档代替实现） | 已改 |
| B 路由 | `skills/intent-router/SKILL.md` 加 Pressure 触发行与触发顺序 | 已改 |
| C 读取矩阵 | `references/agent-knowledge-use-protocol.md` §3.1（Guidance/正式创作/Pressure 局部/全库四模式） | 已改 |
| D Dance Quality 入口 | `core/quality/route-reading-contract.json` dance.files 19→20，加入 `dance-quality-system/README.md` | 已改 |
| E 陈旧统计 | `skills/dance-choreography/SKILL.md` 去掉 5582 行/638KB 硬编码，改为以 reading-receipt 的 total_lines/sha256 为准 | 已改 |
| F 功能说明 | `references/capability-abstraction/skill-contract.md` 加「面向 AI 的功能说明要求」七条 + 高价值能力定位清单 | 已改 |
| G 审计快照 | `references/capability-abstraction/capability-audit.md` 顶部加采集条件（commit/时间/命令/43-47-20）；旧 42/46/19 标为历史基线 | 已改 |
| H 详细定位 | 同上 F 的能力清单；Sigma 细节见 `workflow-recipes.md` 结构证据节 | 已改 |
| I Sigma 未验证 | 能力状态 `needs_derivation`；不在 director-interface/workflow-recipes 宣称高/低动态可用；#161 不作为纯开关 | 已改 |

---

## 3. Dynamic Sigmas 取证结论与实现边界

### 3.1 拓扑（UI 原件逐节点核对，两支工作流一致）

- 两条 sigma 链：主链 `#159`（mode=0，`on_false=#167 simple/20`，`on_true=#201 Extend(2,0.75,0,linear) ← #200 beta/12`，输出喂 `#125` 主采样器）；续接链 `#175`（整链 mode=4 bypass，`#177 simple/20` 与 `#204 扩展 ← #203 beta/8`，采样器 `#182` bypass）。
- **耦合风险**：`#161 PrimitiveBoolean(true)` 同时驱动 `#159`、`#160`、`#175`；`#160` 在 `#170 UNET` 与 `#169 Turbo LoRA` 之间选模型。它不是纯 Sigma 开关——自动切换会连带改模型路线。
- **文档与图不一致**：MarkdownNote（#199/#232）写高动态 `beta/8 + Extend[2,...]`、低动态 `beta/4 + Extend[3,...]`；实际活动主链是 `beta/12 + Extend[2,...]`，图中没有 `beta/4 + Extend[3,...]`。注记不构成已验证 Recipe。
- **默认值漂移**：`config/project-defaults.json` 把 `extend_steps/start_at_sigma` 挂在 `tail_extend(simple/20)` 角色下，但扩展参数实际属于 `beta/12 (on_true)` 路径；simple/20 是无扩展直连路径。记录为待核对项，本轮不改默认值（属产品语义决策）。

### 3.2 已实现（`tools/sigma_schedule.py`）

- 按**结构**发现 sigma 链（节点类型 + 连线，不依赖节点号；UI/API 兼容），输出图签名；
- 只覆盖**当前活动路径**的 `BasicScheduler(scheduler/steps/denoise)` 与 `ExtendIntermediateSigmas(steps/start_at_sigma/end_at_sigma/spacing)` 字段；
- 检测到控制变量同时驱动非 sigma（模型/LoRA）Switch 时，**拒绝**路径切换并给 `[switch]` 分层错误；控制变量不进参数账本、不写补丁；
- 七参数逐项范围/类型校验（不猜枚举；调度器/间距只接受模板观测值）；未知 profile、非法参数、拓扑不符均在正确层失败；
- `gen_build_config` 集成：`sampling.sigma_schedule` 声明 → 生成 `parameter-ledger/v1` 片段（带 discovered mapping）→ build 期既有 `parameter_ledger.verify/apply_to_graph` 再核对一遍；`PARAM_NOT_IN_CATALOG` 保持既有 warning 语义，不伪称 hard fail；
- 能力注册为 `sampling.sigma_schedule`，状态 `technical=derived / evidence=source_verified / executable=needs_derivation / policy=allowed`——**不是 ready**。

### 3.3 二次核对补做（2026-12-15 晚，按第二份任务书 §5 S1/S3/S4）

本机 ComfyUI 0.47.3 在线，取得 `/object_info` 权威节点定义：

- **S1 Switch 语义**：`ComfySwitchNode` 的 `on_false`/`on_true` 均为 `lazy=true`（节点定义来自本机 ComfyUI 0.47.3 `/object_info` 接口，`python_module=comfy_extras.nodes_logic`；本机未找到源码文件，证据级别为"运行时接口定义"，非源码逐行核对）→ 执行时只求值被选中分支；未选中分支不执行。这取代了此前仅由 UI 连线推断的证据。
- **S3 合法域修正**：此前按模板观测值自造的约束是错的，已按真实节点定义纠正：
  - `BasicScheduler.scheduler` 为 11 项枚举（simple/sgm_uniform/karras/exponential/ddim_uniform/beta/normal/linear_quadratic/kl_optimal/bong_tangent/beta57），不是只许 simple/beta；
  - `BasicScheduler.steps` 1–10000（曾误设 1–150）；
  - `ExtendIntermediateSigmas.steps` 1–100（曾误设 1–20）；
  - `start_at_sigma` -1.0–20000（曾误设 ≥0）；`end_at_sigma` 0–20000；
  - `spacing` linear/cosine/sine（曾误设只许 linear）；
  - 节点定义**没有** start≥end 约束，自造该规则已删除（-1.0 是合法哨兵）。
  - 定义固化在 `tools/sigma_schedule.py::NODE_DOMAINS`，来源 `NODE_DOMAIN_SOURCE`。
- **S4 Job 级穿透**：新增 7 个测试，真实跑 `parameter_ledger.resolve/verify/apply_to_graph/snapshot`：项目默认写到 #200/#201、目标 Job（SEG04）覆盖为 7 步且 source=job、默认 Job 仍为 12 步 source=project（隔离性）、节点缺失为 error。此前只测到 config generate。
- **Patch H 补齐**：`references/capability-abstraction/skill-contract.md` 新增「高价值功能 → 详细语义的权威定位」表（10 项能力逐项指向 Owner Skill / reference / 源码 / 测试），不新增注册表；表中路径已逐条核实存在。

### 3.3.1 三次核对：P1 签名与 P2 多链选择（2026-12-15）

对 `a310f7e` 的外部核对指出两处真实缺陷，已按结构调整修复（非 addendum）：

- **P1 图签名**：`graph_signature()` 原 docstring 声称含连线，实际只哈希类名列表——连线变了签名不变。现改为规范化拓扑签名：节点类集合 + 连线（表达为 `源类[槽]→目标类.输入名`）+ sigma Switch 的分支类事实，**不含易变节点号**。新增测试：连线变异必须改变签名、整体重编号签名不变。
- **P2 多主链**：`discover()` 原把所有未 bypass 链都标 main，`ledger()/expand()` **按发现顺序隐式选择第一条**（不是随机，但没有可靠语义保证）。现改为：只有"未 bypass 且到达输出节点"的链才是 main；多条并存直接 `[topology]` 报错，不按发现顺序隐式选第一条；新增 `select_main_chain(target_sampler=...)` 作为显式逃生阀（指向 bypass 链同样报错）。`sampling.sigma_schedule.target_sampler` 写进 build-config schema 与 sigma_trace，由 gen_build_config 传入。
- 测试从 31 增至 35（`test_graph_signature_includes_edges` / `test_graph_signature_stable_across_renumbering` / `test_multiple_active_chains_are_rejected` / `test_target_sampler_selects_specific_chain`）。

### 3.3.2 四次核对：P2 调用顺序与 P1 同类节点碰撞（2026-12-15）

- **P2 调用顺序缺陷（已修）**：上一版把 `target_sampler` 传给了 `select_main_chain()`，但 `expand()/ledger()` 先调用 `discover()`，而 `discover()` 在多主链时已直接报错——显式目标永远到不了（死参数）。现把 `target_sampler` 下沉到 `discover()`：指定且唯一匹配未 bypass 链 → 先消歧；指定但不存在/已 bypass → 报错；未指定且多条 → 报错；单条 → 自动选中。`select_main_chain()` 退化为一致校验。新增两活动 Sampler 图测试：不指定失败 / 指定 #125 选 #159 链 / 指定 #182 选 #175 链 / `expand` 同样可用目标消歧。
- **P1 同类节点碰撞（已修）**：取证发现旧签名对 #159/#175 两个同类 `ComfySwitchNode` 互换 `on_true` 来源（主链从 beta/12 扩展变为 beta/8 扩展）**签名不变**——规范化边 `源类[槽]→目标类.输入名` 无法区分同类实例。现给同类节点加"结构身份序号"（按上游类序列 + 下游类序列在同类内排序编号，不含节点号），边表达为 `源(类#序号)[槽]→目标(类#序号).字段`。验证：同类互换 → 签名变化；Switch 分支变化 → 变化；整体重编号 → 不变；无关节点 widget 变化 → 不变（拓扑签名不管参数值，参数值由 catalog/checker 管）。
- sigma 测试 35 → 38。规格文档 `reports/workflow-profile-execution-strategy-spec.md` 单独产出，不动执行代码；Grilling 行为测试仍待用户确定范围。

### 3.4 仍未验证/不允许宣称

- 高/低动态视觉差异（需同素材同模型同参数对照出片）；#161 解耦方案（需真实工作流原型 + 用户产品决策）；续接链参与策略（当前整链 bypass）；真实 Runner 提交与生成日志（配置层与 apply_to_graph 已测，真机出片未测）。

---

## 4. 全量能力面差异（C1–C8）与报告

机械抽取 UI 工作流全部 63 节点的 widget 值并与能力/账本/实现比对，按断点分类：

| 断点 | 本轮发现 | 处理 |
|---|---|---|
| C1 能力未注册 | sigma 策略原未注册 | 已注册为 needs_derivation |
| C2 无参数映射 | ExtendIntermediateSigmas 四字段原不在 CF_NODE_PARAMS | 已补；BasicScheduler 三字段原本就有（旧报告"Scheduler 完全缺失"的说法不准确） |
| C3 参数目录缺失 | 同上 | 已补 |
| C4 Schema 不支持 | build-config/parameter-ledger 无采样声明与 trace 落点 | 已加 `sampling` 块与 `sigma_trace`（8 个字段） |
| C5 生成器不传递 | gen_build_config 无 sigma → ledger 链路 | 已加 `apply_sigma_schedule`，带声明冲突/签名/层级校验 |
| C6 Build 不应用 | 既有 `apply_to_graph` 已支持带 mapping 的参数 | 复用，不重建 |
| C7 Checker 不校验 | 无 sigma 分层校验 | 已加 capability/catalog/topology/range/switch/propagation 六层；全部有变异测试 |
| C8 Runner 未验证 | 配置穿透已测，真实出片未测 | 显式标 `needs_derivation`，不宣称可用 |

其他待审领域（未逐项验证，按第二份任务书 §6 列为后续范围）：Sampler/Scheduler 其他枚举、Switch 模型路线耦合、LoRA 强度/模式传递、`video.condition.*` 引擎边界、音频切段、字幕/合并/超分、画幅、续接与长镜头机制区分。

---

## 5. 测试与验收

- `tests/test_sigma_schedule.py`：**25 passed**（结构发现、耦合检测、当前路径覆盖、耦合拒绝、七参数范围、3 组变异测试、4 个 config 集成用例）。
- 全量快车道（`h3av.py test --fast`）：改动前 **1366 passed / 54 skipped**；本轮补丁后需重跑确认（见最终提交记录）。
- 既有目录校验：`h3av capability check --strict` → 43 capabilities / 47 implementations / 20 skills，零结构错误。
- 失败模式均有明确错误：`[capability]`、`[catalog]`、`[topology]`、`[switch]`、`[range]`、`[propagation]`；无静默丢弃。

---

## 6. 动作库拆分计划（仅计划，不迁移）

按两份任务书共识：**不物理拆库**。Rev.1.14 原文（约 5610 行）保持 canonical；`dance-quality-system/build_catalogs.py` 生成的 7 个目录（motion 112 / k 324 / hero 31 / camera 73 / shot 19 / transition 23 / routine 98，共 680 编号）继续负责定位。若未来上下文限制必须分片，必须：保留原文 → 生成器派生章节副本 → 同步改造行号/引句溯源与 Reading Receipt → 逐项核对 ID、动作链入口/出口、来源与内部链接 → 回归后才切换默认入口。不允许手工切文件、改原始 ID、补造来源或只迁索引不迁内容。

---

## 7. 需要用户决定的事项

1. **Sigma 控制变量是否解耦**：#161 同时选模型/LoRA 与 Sigma 路径。要让导演真正切换策略，必须先决定是分离控制信号（改拓扑、需原型验证），还是接受模型路线随 Sigma 一起切换。未决定前能力保持 needs_derivation。
2. **`project-defaults` 漂移**：`tail_extend(simple/20)` 下的 `extend_steps/start_at_sigma` 与真实拓扑（扩展属于 beta 路径）不符；是否修正默认值影响现有工程，需确认。
3. **高/低动态策略命名与默认**：MarkdownNote 的 beta/8 与 beta/4 建议未经出片验证，是否立项做对照实验。
4. **动作库物理拆分**：本轮按共识不做；如后续上下文成为瓶颈，再按 §6 流程立项。
