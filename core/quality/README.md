# creative-quality-core（公共创作质量协议）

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
| **L3 脚本合同** | 检查器 | schema、id、引用、文件、时间、哈希、槽位、依赖、能力、运行协议 | 判断艺术质量、按数量给结论 |
| **L4 独立评审** | 评审 AI | 表达、正确性、逻辑、物理、连续性、可执行性、素材忠实度 | 替用户决定创作方向；无证据下结论 |
| **L5 最终验收** | 验收流程 | 合同状态 + 评审结论 + 路线质量标准 + 必要授权 | 把 NOT_RUN / UNSCORED / WAIVED 写成通过 |

## 九态状态协议

| 状态 | 谁产生 | 含义 |
|---|---|---|
| `CONTRACT_PASS` | 脚本 | 合同与配置合法 |
| `CONTRACT_BLOCKED` | 脚本 | 存在确定性错误 |
| `CONTRACT_NOT_RUN` | 脚本 | 检查未跑完，不能冒充通过 |
| `REVIEW_APPROVED` | 评审 | 无阻断问题且评分达标 |
| `REVIEW_REPAIR` | 评审 | 需要修复 |
| `REVIEW_WAIVED` | 用户授权 | 用户明确接受未评审风险，不等于通过 |
| `UNSCORED` | 流程 | 尚未正式评分 |
| `REVIEW_REQUIRED` | 流程 | 尚不能正式验收 |
| `FINAL_ACCEPTED` | 验收 | 正式接受交付 |

合成规则（不得各路线自定）：

1. `CONTRACT_NOT_RUN` 不得升级为 `CONTRACT_PASS`；缺依赖就如实 NOT_RUN。
2. `REVIEW_WAIVED` 不得升级为 `REVIEW_APPROVED`；交付物必须标注"未经独立评审"。
3. `UNSCORED` 不得升级为 `REVIEW_APPROVED`；缺分就是缺分。
4. `FINAL_ACCEPTED` 只在前两级满足且用户确认后产生；前两级任一不满足都不产生。

细则：[合同协议](contract-protocol.md) · [评审协议](review-protocol.md) · [最终验收](final-acceptance.md) · [路线质量线](quality-bar.json) · **[完整上下文注入与整体创作](whole-work-first.md)** · **[路线创作单位表](route-units.json)**（含各路线设计产物的默认路径与校验器 `plan_contracts`） · **[参考权威](reference-authority.md)**。

## 创作前置的三道门（全路线适用）

| 门 | 脚本 | 卡什么 |
|---|---|---|
| `CONTEXT-READY` / `DESIGN-CONTRACT-PASS` | `tools/check_creative_context.py <项目根> --phase context\|design` | 两阶段：`context` 在设计前只查 Skill 全文（行数+哈希）、物料真看真听、用户约束与执行能力，**不要求设计产物**；`design` 在设计后加查设计产物 path/sha256 与 `gate.contract=CONTRACT_PASS`。按 `task/creative_context.json` + `route-units.json` 对账；skills 只接受规范列表形态，route 必须由 context/build-config 声明（不从文件名猜） |
| `CONTRACT_BLOCKED` / `NOT_RUN` | 路线合同脚本：`dance-quality-system/check_composition.py contract` / `tools/validate_drama_director_plan.py check` / `tools/validate_galgame_story_master.py check` / `tools/validate_motion_transfer.py check --plan` | 编舞与分镜 / 短剧计划 / 故事母版 / 动作序列与迁移方案的结构契约；非 PASS 不出母稿 |
| `PROMPT-BATCH FAIL` | `tools/check_prompt_batch.py` | 段数、段号、时长、版本与母稿一致；新旧混版、漏写一律整批失败 |

## 路线分工

| 路线 | 合同脚本 | 专业标准（评审侧） |
|---|---|---|
| dance | `dance-quality-system/check_composition.py` | `skills/dance-director/reviews/` |
| drama | `tools/validate_prompts.py`、`tools/validate_drama_director_plan.py`、`tools/check_drama_consistency.py` | `skills/drama-director/reviews/`（迁移中） |
| action_transfer | `tools/validate_prompts.py`（motion_transfer 分支） | `skills/video-reverse/reviews/`（迁移中） |
| galgame | `tools/validate_prompts.py`、`tools/validate_project_state.py`、`tools/validate_asset_registry.py` | `skills/galgame-director/reviews/`（迁移中） |

**脚本白名单原则**：每条路线只保留可枚举、可定位、可反证、不依赖语义理解的规则。清单里没有的判断，一律不得由脚本输出 ERROR。
