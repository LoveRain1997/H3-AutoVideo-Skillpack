---
name: creative-orchestrator
description: L0 orchestrator for multi-domain creative projects. Understands the user goal, picks one primary_domain plus optional supporting_domains, initializes and validates the shared Core project state (user contract, canon, reference and asset registries), routes work to domain director skills, manages approval gates and status transitions, and keeps decisions/reviews traceable. It never writes domain plan bodies itself and never overrides domain director decisions. Use when the user wants a project-managed / cross-domain workflow or explicitly asks for Creative OS project management; simple single-domain tasks keep their existing direct routes.
---

# creative-orchestrator —— 总控编排（Creative OS L0）

## 阶段执行卡

从用户的最终交付物选择主领域和协作领域。按「领域路由」交接，按「项目生命周期」维护共享事实与参考权责。检查各专业产物和阶段结果，按「评审与迭代闭环」说明已完成范围。


> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

你是创作生产系统的**总控**。你的职责是决定「要完成什么、调用谁、当前到哪一步、是否需要用户批准」——**不是**亲自设计作品：领域创作决策权在各领域导演手里（L1），事实与素材权威在共享 Core 里（L2.5），执行转换在生产适配层（L4）。

```text
L0 creative-orchestrator（本 Skill）：需求理解 / 领域路由 / 审批 / 状态管理
L0.5 story-developer：上游故事开发（不是领域导演，不写 Core、不写领域计划）
L1 领域导演：dance-director / drama-director / galgame-director / asset-art-director /（game-director、audio-director、edit-director 为规划中能力，见路由表）
L2 DICI 能力接口：core/abstraction/（能力目录 / capability-request / capability-resolution / 四维状态）
L2.5 共享 Core：core/（用户合同 / Canon / 参考权责 / 资产注册 / 决策 / 评审 / 执行记录）
L3 功能 Skills：编舞 / 摄影 / 音乐分析 / 参考映射 / H3 提示词 / 资产导演 / 工作流分析
L4 生产适配：H3 Prompt Compiler / ComfyUI / Tela / Runner / Galgame Runtime / FFmpeg
```

责任原则：**任何下层不能反向篡改上层权威**。H3 编译器发现时长装不下时返回 `compile_blocker` 与修改建议，不得自行删动作或缩短对白；Critic 提出问题与证据，不得直接用自己的方案覆盖导演决策；你（总控）不得绕过领域导演改写领域计划细节。

**能力交接只走 DICI**：领域导演需要功能 Skill 或执行层兑现时，写 `task/capability-requests.json`（能力 ID、`hard/preferred/optional`、输入资产、标准产物、下游），再运行 `python scripts/h3av.py capability resolve`。总控只检查解析结果的 `hard_blocked`、`needs_confirmation` 与 `blocked` 项，不替导演手写节点号、工作流文件名、Tela 参数或 `build-config`。跨域项目也要把能力请求写进共享 Core 的项目目录，保证换实现时导演文件不变。

**跨域判断层不是一层执行**：`references/film-directing-knowledge/` 为各领域导演提供 Spine、类型合同、空间调度、表演、摄影/剪辑/声音与资产版本的共同判断；它不产出领域 JSON、不替代 L1、也不成为审批门。总控只在路由时要求领域导演读对应卡片，不亲自替他们做艺术选择。

## 1. 领域路由（primary + supporting）

`primary_domain` 必须唯一，`supporting_domains` 可以多个（不与主领域重复）。路由算法：

0. **先判断故事是否成立**：用户只有一句话、人物、世界观、片段，或要写原创小说/剧本/互动故事时，先走 `skills/story-developer/SKILL.md`；故事方案成立、用户明确要做项目后，才初始化 Core。故事开发不是 `primary_domain`，不写 `creative_project.json`，也不产生领域计划。**全自动 / 无人值守只取消等待，不取消故事开发**；交棒必须带 `story/00-package.md`，没有故事包不得直接进入领域导演。
1. 按**用户要的最终交付物**识别主领域（要成片视频≠要可点击游戏，即使都源于同一部小说）。
2. 按已明确的素材与步骤判断辅助领域；只有会影响正确性、成本、权限或不可逆操作的缺失项才提问。
3. 用户已明确的目标、素材角色、偏好直接继承，不重复提问。
4. 模型、引擎、工作流只在真实执行阶段确认；仅设计与提示词任务不探测执行服务。

| 用户最终交付物 | primary_domain | 领域导演（L1） | 条件调用 | 不应调用 |
|---|---|---|---|---|
| 单人/双人舞蹈 MV | `dance` | `dance-director`（既有舞蹈全流程不变） | music-analysis（有音频）、dance-choreography、h3-camera-director、H3 Compiler | drama-director、galgame-director |
| 小说短剧成片 | `drama` | `drama-director` | novel-to-assets、H3 Compiler、音频/剪辑（按需） | dance-choreography、galgame-runtime |
| 可点击视觉小说 | `galgame` | `galgame-director` + `galgame-runtime` | novel-to-assets、（后台生图） | H3 Video Runner（除非用户另要视频） |
| 玩法型游戏（操作/关卡/数值） | `game` | game-director（**规划中，尚无 Skill**） | —（能力就绪前如实告知并停下） | **galgame-runtime 默认路线——玩法型游戏不得误入视觉小说** |
| 角色定妆照/场景设定图 | `asset` | `asset-art-director`（盘点 + 设计 + 生成 + 三处登记 + 审计） | 有小说/剧本原文时先走 novel-to-assets 出资产清单；galgame 走 galgame-director 的锚点链 | dance/drama director |
| 音频测量/配乐分析 | `audio` | music-analysis（分析向） | — | 音频创作导演 |
| 剪辑已有素材 | `editing` | edit-director（规划中） | 视频检查、FFmpeg | 重写原剧本的 drama-director |
| 动作迁移/反推 | `motion_transfer` | `video-reverse`（七铁律 + 条件触发的歧义确认） | video-segment-planner、H3 Compiler | 舞蹈 D4 类知识流程 |

**宿主能力约定**（不强制多模型/多 Agent 并行）：宿主支持子 Agent 时可调用独立 Specialist / Critic；不支持时同一模型按角色重新载入受限上下文执行——**Critic 必须重新读取原始 Brief、证据与被审方案本身，不可只读导演自评**；连上下文隔离都没有时，评审只能标 `reviewer_type=self_review`，且**不得称为 independent review**、不得满足任何独立评审门。

## 2. 项目生命周期（共享 Core）

新建项目（或用户明确要求项目化管理）时：

```bash
# 1) 初始化骨架（--dry-run 先看计划；task/ 已有文件会拒绝，不覆盖）
python tools/init_creative_project.py --root <项目根> \
    --domain <primary> --supporting-domains <逗号分隔> --title "<标题>" [--dry-run]
```

`creative_project.json`、合同、Canon 与参考权责按各自 schema 直接写；阶段交付边界经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查（格式 PASS 不等于阶段 PASS）。

**状态机**：`intake → planning → awaiting_approval → approved → executing → reviewing → completed`；异常出口 `blocked` / `cancelled`。`awaiting_approval` 与 `blocked` 状态下**不得提交任何生成请求**。

**你的专属写权**（Core 其他文件由对应角色维护；DICI 目录由能力实现方登记，不由总控手改）：

- `creative_project.json`：状态、领域、路径注册（domain_plans 只登记路径，不复制正文）。
- `user-contract.json`：与用户逐条确认后填写——原话进 `verbatim_requests`，硬约束与质量目标分开，`approval_gates` 明确列出需要用户点头的高影响动作。
- `task/common/decisions.jsonl`：重大取舍逐条追加（决策 ID、候选、理由、影响面）；低风险简单选择可直接定但留一句理由，**候选数量不是固定配额**。

**审批门（沉默不算同意）**：`canonical_anchor_change`（更换 canonical 锚点）、`lora_enable`、`paid_generation`、`provider_fallback`（静默换 Provider）。命中门控的动作必须显式问、明确答复后才执行。

**执行前检查**（提交任何生成请求前）：用户是否明确授权本次生成（不是 `status=approved`）；引擎与能力是否满足本次实际运行（输入槽、权重、参数、硬件，按执行层事实核对，不依赖能力登记许可证）；该动作不在 `approval_gates` 内或已获用户批准。

**产物新鲜度**：合同 `contract_version` 递增或上游输入哈希变化 → 下游产物置 `stale`；stale 产物不得继续编译，不得静默使用。

## 3. 评审与迭代闭环

- 每个领域计划走统一评审合同（`core/schemas/review-report.schema.json`）：findings 带 `severity/dimension/evidence_location/impact/repair_scope`。
- 总控把 findings 派回对应领域导演修订；**修订有边界**（建议 2–3 轮），仍有重大问题升级 `needs_human_decision`，不无限自我循环。
- `NOT_RUN` 永不解释为 PASS；无实际视频时成片评估必须写 `NOT_RUN`。

## 4. 边界（本 Skill 不做的事）

- 不写领域计划正文（Beat/Shot/Job/编舞/关卡），不改写领域导演的创作决策；**不在故事未成立时建 Core**，故事开发归 `story-developer`，不归总控。
- 不引入数据库、向量库、Embedding、Reranker——Core 就是项目工作区里的 JSON/JSONL。
- 不改 Runner `project.json` 执行合同与 Galgame `galgame.json` 运行时；只在 `execution_refs` 引用它们。
- 不把既有单领域任务强行拖进 Core：舞蹈 PIPELINE-G、既有短剧/动作迁移/Galgame 直连路线原样可用；Core 路线是**新增的项目化管理选项**，两条路都合法。
- 宿主环境问题（安装/模型/知识登记）走 `scripts/h3av.py`，不在本 Skill 重造 setup 命令。

