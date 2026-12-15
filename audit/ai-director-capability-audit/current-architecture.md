# current-architecture —— 当前架构现状

**基线**：`0.29.0 @ 15e7ecf+`｜20 个 Skill｜43 capabilities / 47 implementations｜34 类 ComfyUI 节点（模板）｜95 个 tools 脚本（14 个登记进 DICI）。

## 四系统映射（任务书 §1：复用优先，不新建）

| 任务书设想的系统 | 仓库已有实现 | 本轮处理 | 职责边界 |
|---|---|---|---|
| Grilling Controller | `intent-router/SKILL.md` + `creator-interview-protocol.md`（Guidance）；`references/creative-collaboration-modes.md`（三档介入） | **复用**：Pressure 写入既有协议 §2.1 + 路由行；不建独立 Skill/状态 schema | 只管交互模式；不编译工作流 |
| Skill Context Resolver | `agent-knowledge-use-protocol.md`（FULL_UNIT/FULL_CORPUS/TARGETED/SAMPLED）+ `route-reading-contract.json` + `h3av reading open` 回执 | **复用**：加模式读取矩阵、补 dance-quality-system/README.md；撤回本轮误建的 Context Manifest | 只管读取覆盖；不替导演创作 |
| AI Director | `dance-director`/`drama-director` 等 6 工作域 + DICI 能力请求 | **复用**：加 Execution Authority 规则（AGENT_START_HERE）；不虚构能力 | 只写创作意图与能力请求；不写节点号 |
| Execution Orchestrator | `capability_engine.py`→`gen_build_config.py`→`templates/build.py`→`runner/run_all.py` + checker | **复用**：sigma 能力接入既有链；不另造参数引擎 | 只做转换/执行/验证；不改创意 |

## 三个控制维度现状

- **Grilling 模式**：Guidance（已有）+ Pressure（本轮补齐 §2.1）。自动选择规则已写入 intent-router。
- **创作介入程度**：execution / collaborative（默认）/ autonomous 已完整存在（项目/阶段/任务级覆盖、局部锁定、临时覆盖回收），不重建。
- **知识读取深度**：FULL_SKILL ≈ FULL_UNIT / FULL_CORPUS / TARGETED / SAMPLED / NOT_APPLICABLE 已存在；`Full Skill ≠ Full Corpus` 已明确；动态行数以 reading-receipt 为准。

## 能力链条与已知断点

DICI 43 能力中：绝大多数 `source_verified / ready`；`video.h3.t2va` 为 documented/needs_derivation；本轮新增 `sampling.sigma_schedule` 为 derived/needs_derivation（耦合未解耦、视觉未对照）。

断点分类详见 `workflow-parameter-gap-report.md`。核心断点模式：

1. 文档说可做 ≠ 能力目录注册（伪规则：MarkdownNote 高低动态）；
2. 能力注册 ≠ 参数目录有映射（PrimitiveBoolean 有意不映射）；
3. 参数进账本 ≠ build 真写图（既有 parameter_ledger.verify/apply_to_graph 已兜底）；
4. 配置生效 ≠ 视觉验证（sigma 未做对照出片）。

## 用户空间保护

`~/.h3-autovideo` 个人知识、用户 L1/L2 层与官方包分离；`PRIVATE_LAYER.md` 规则已有；本轮未新增覆盖机制。

## 本轮修改文件（21 个，均已在 git 工作区）

见 `evidence-index.md`。
