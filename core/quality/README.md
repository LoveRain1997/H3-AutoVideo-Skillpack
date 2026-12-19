# creative-quality-core（公共创作质量协议）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> v1.0 · 2026-12-08 · 适用四条路线：dance / drama / action_transfer / galgame
>
> 这个目录不定义"什么好看"。它定义**谁有资格说什么**：脚本能断言什么，评审必须证明什么，用户最终拍什么板。路线只提供自己的专业标准，不重造质量系统。

## GQ1 公理

> **机械检查与艺术评审必须相互独立。任何路线不得把描述标签、数量统计、格式完整度或代理指标直接当作艺术质量结论。脚本负责结构、数据、引用、配置与确定性矛盾；AI 负责结合真实素材、创作目标和专业知识评价内容质量。**

四条判据（任一条不成立，就是脚本越权）：

| 判据 | 反例 |
|---|---|
| **a. 可枚举** | "动作密度不足"——密度阈值是创作决定，不是事实 |
| **b. 可定位** | "整体节奏偏慢"——定位不到具体镜头/小节，只能评审说 |
| **c. 可反证** | "旋转太多"——圈数是事实，"太多"是判断 |
| **d. 不依赖语义理解** | "情绪不连贯"——需要读懂人物与剧情 |

**改名测试（回归原则）**：不改变作品，只改描述标签（`level` 文本、`dynamics` 文本、`sections.role` 措辞、标签数组），机械检查结果与艺术评分都不应改变。任何一次"改标签就变结论"，都说明检查系统越权。

## L0–L5 权限边界

| 层 | 谁 | 负责 | 禁止 |
|---|---|---|---|
| **L0 用户意图与授权** | 用户 | 创作目标、素材权责、改编授权、人物身份、最终取舍 | — |
| **L1 证据与知识** | 制作 AI | 参考素材、原文、音视频、知识库、模型与工作流能力 | 编造库外编号、假称已读 |
| **L2 AI 创作** | 创作者 AI | 内容、结构、动作、镜头、场景、提示词 | 自评代替评审 |
| **L3 输出格式** | 检查器 | JSON、字段族、编号、时间码、标签、命名、版本一致性 | 判断艺术质量、按数量给结论、签发创作许可 |
| **L4 独立评审** | 评审 AI | 表达、正确性、逻辑、物理、连续性、可执行性、素材忠实度 | 替用户决定创作方向；无证据下结论 |
| **L5 执行与交付** | 执行/验收 | Runner 检查工作流、文件、输入槽、模型与硬件；用户决定是否采纳建议 | 把 NOT_RUN / UNSCORED / WAIVED 写成通过 |

## 三种结果，不再有九态流水线

| 结果 | 谁产生 | 含义 |
|---|---|---|
| `FORMAT_OK` / `FORMAT_ISSUES` | `tools/gate.py` | 输出格式无误 / 有格式错误，按文件与字段位置修正 |
| `N_*` / `NOTE` | `final_format.py`、`h3_rules/*` | 语义与来源事实提醒，交 AI 判断，不阻断 |
| `REVIEW_ADVICE` | 独立评审 | 一轮改进建议；用户决定是否采纳；不是 approved 门 |
| `EXEC_READY` / `EXEC_BLOCKED` | `runner/run_all.py --check` | 实际执行条件是否具备（工作流、文件、模型、硬件） |

规则：

1. 格式错误只说明文件不合法，不说明作品不好；修格式不等于改创作。
2. 语义提醒不是失败；脚本不得把 `N_*` 升级成阻断。
3. 评审建议不是批准；用户不采纳也能继续生成。
4. 执行阻断只在真正提交时出现，不回头修改导演创作。

细则：[合同协议（历史）](contract-protocol.md) · [评审协议](review-protocol.md) · **[完整上下文注入与整体创作](whole-work-first.md)** · **[参考权威](reference-authority.md)**。

### 导演主权与三道检查（Rev.1，生成前）

上位制度见 **[导演主权与主窗口写作](director-sovereignty.md)**（提示词主窗口亲自写完、禁止 fan-out 子代理代写；批次只决定分几次写、不决定交给谁写）；提示词规范见 **[H3 提示词导演规范](h3-prompt-integrity.md)**；G1/G2/G3 审计指令见 **[当前 AI 自审与按需独立复核](prompt-self-audit.md)**。三者只加生成前的检查，不改上面的 L0–L5 权限边界：

| 阶段 | 谁 | 判什么 | 不做什么 |
|---|---|---|---|
| **G1 写作前** | 主窗口创作主体 | 设计完整性、时间轴覆盖全片、人物/表演/镜头/空间状态已设计、本轮范围含完整规格；样板合格才继续逐批写 | 不完整就开写、靠缩小每段细节塞进上下文、把写作交给子代理 |
| **G2 每批语义审计** | 当前 AI / 已有独立审查者 | 每批（含单段）对照母稿切片：导演意图/微表情/动作过程/人物位置/镜头变化有无丢失，机位可见性、时间轴、槽位矛盾 | 不重新设计、不审生成后的视频 |
| **G3 全片一致性** | 当前 AI / 已有独立审查者 | 全部批次完成后：跨批身份/服装/空间/道具/时间轴/镜头交接、整体一致性 | 不用关键词假装语义检查、不改导演意图、不只查单批合规 |
| **G1/G2/G3 回执** | G1 主窗口；G2/G3 实际审查者（SELF_REVIEW 或独立） | 写入 `task/prompt-audit.md`：审计对象、审计依据、G1 结论、G2 结论、G3 结论；`BLOCK/FIX` 修复后重跑 | 不写进 `task/art-review.md`；不用格式 PASS 冒充质量 PASS；`NOT_RUN/PARTIAL/WAIVED` 不写成 PASS |

职责边界（唯一权威，各 Skill 不复制）：**Python** 管提示词完整性、时间字段、`<Picture N>` 编号与槽位、Job 依赖、静态文件存在、动态参考帧提取、结构化状态表有无缺字段；**AI** 管同一时刻两个位置、OTS 与可见人物、摄影机与动作冲突、服装与参考冲突、身体动力学、道具瞬移、整体镜头叙事。**脚本只查格式，不能用 JSON PASS 冒充质量 PASS。** 审计分级与输出格式见 `prompt-self-audit.md`。

## 创作 → 格式 → 执行

| 阶段 | 做什么 | 不做什么 |
|---|---|---|
| **创作** | 完整读 Skill 与知识、构思、设计、写母稿与提示词 | 不跑准入脚本，不等 `CONTEXT-READY` / `CONTRACT_PASS` |
| **阶段门禁** | 统一入口 `python scripts/h3av.py check`（--stage design / prompts / preflight / final），BLOCKED 按每条 ERROR 的 Path/Reason/Action 修；`final` 要求审片 receipt（或用户明确 skip） | 合同层不判艺术；格式 PASS 不等于阶段 PASS；文本 PASS 不等于画面 PASS |
| **执行** | 提交前 `runner/run_all.py --check` 查工作流、输入槽、文件、模型与硬件 | 不重写导演创作，不评价作品好坏 |

## 路线分工

| 路线 | 格式检查 | 专业标准（评审侧） |
|---|---|---|
| dance | `dance-quality-system/check_composition.py`、`tools/final_format.py` | `skills/dance-director/reviews/` |
| drama | `tools/final_format.py`、`tools/gate.py` | `skills/drama-director/reviews/`（迁移中） |
| action_transfer | `tools/final_format.py`（motion_transfer 分支） | `skills/video-reverse/reviews/`（迁移中） |
| galgame | `tools/final_format.py`、`tools/gate.py`、launcher `--check` | `skills/galgame-director/reviews/`（迁移中） |

**脚本白名单原则**：每条路线只保留可枚举、可定位、可反证、不依赖语义理解的规则。清单里没有的判断，一律不得由脚本输出 ERROR。

