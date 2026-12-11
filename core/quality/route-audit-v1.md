# 三条路线机械规则只读审计（v1）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

本轮只读，不改任何代码。方法：对每条路线的合同工具抽取全部断言码（`error()` / `warn()` / `note()` 的字符串码），逐条判断它断言的是"结构、引用、时间、确定性矛盾"（允许留脚本），还是"用计数/标签/字数代理艺术判断"（越权，须移出）。

分类口径：

- **A｜合同**：可枚举、可定位、可反证，且不依赖语义理解。留在脚本，最终以 ERROR 或 note 表达。
- **B｜降级**：断言本身合法，但当前用 WARN 冒充"评审意见"。改成 note（事实）或改写成中文事实句。
- **C｜越权**：以字数、计数、标签、丰富度判断作品好坏。删除，迁到该路线 `reviews/` 的 rubric。
- **D｜缺口**：路线缺少应有的合同检查（不是越权，是没查）。

## 1. 短剧（`tools/gate.py`，29 码）

| 码 | 现在断言什么 | 类 | 处理 |
|---|---|---|---|
| `E_SCHEMA_*`（JSON/版本/必填/ID/时长） | 结构与类型 | A | 保留 |
| `E_ID_DUPLICATE` / `E_REF_UNRESOLVED` | 唯一性、可解析引用 | A | 保留 |
| `E_TIMEBASE_*` / `E_TIME_WINDOW` / `E_TIME_BEYOND_JOB` / `E_TIME_CAMERA_BEFORE_TRIGGER` | 时间轴形式、重叠、越界、相机不能早于触发 | A | 保留 |
| `E_BEAT_REFS` / `E_DIALOGUE_SPEAKER_MISMATCH` | beat 引用存在、说话人与台词绑定 | A | 保留 |
| `E_HANDOFF_MISSING` | 相邻 job 必须有 handoff 声明 | A | 保留 |
| `E_AUTH_*` / `E_APPROVAL_*` | 授权行与输入哈希一致、批准必须有评审与哈希 | A | 保留 |
| `W_BEAT_NOT_VISIBLE` | beat 既无可见动作也无台词 | A（存在性） | 改写成"该 beat 没有任何可见落点"的事实句，保留检测 |
| `W_CAMERA_INCOMPLETE` | moving 相机缺 path/motivation/final_composition；locked 缺 rationale | A（条件必填） | 本质是 schema 的 required-if，建议并入 schema |
| `W_CAMERA_LOCKED_PATH` | locked 却声明了 path | A（自相矛盾） | 与舞蹈 `CAM-FIXED-TRIGGER` 同类，保留，级别可升 ERROR |
| `W_CAMERA_ANTICIPATORY` | 预判式运镜没写观众理由 | A（条件必填） | 保留；"理由是否成立"归评审 |
| `W_DIALOGUE_TIGHT` | 台词字数 ÷ 时长 > 4 字/秒 | **C** | 阈值是经验值，等于用字数判"演得好不好"。删除，改成 facts（每秒字数）交评审 |
| `W_HANDOFF_MISMATCH` | 相邻 job 的角色集/道具/相机/地点字段不一致 | **B** | 检测合法（声明矛盾），但"是否该变"是连续性判断。降为 note 事实，评审判定是否需要边界声明 |
| `W_AUTH_DOC_ABSENT` / `W_LEGACY_TIMEBASE` / `W_TIMEBASE_GAP` | 文档缺失、旧时基、时间轴空隙 | B | 事实即可 |

结论：短剧唯一明确越权是 `W_DIALOGUE_TIGHT`（字数代理演技/节奏）。`W_HANDOFF_MISMATCH` 属"检测保留、结论交出"。

## 2. 动作迁移（`tools/gate.py` 20 码；`final_format.py`、`final_format.py` 无断言码）

| 码 | 断言 | 类 | 处理 |
|---|---|---|---|
| `E_SCHEMA_*` / `E_ID_DUPLICATE` / `E_REF_*` / `E_FILE_MISSING` / `E_HASH_MISMATCH` | 结构、引用、文件、哈希 | A | 保留 |
| `E_APPROVAL_NOT_APPROVED` | canonical 锚点未批准即被引用 | A | 保留 |
| `E_CYCLE_NO_ROOT` / `E_CYCLE_VARIANT` / `E_SCHEMA_CANONICAL` / `E_SCHEMA_DIMENSIONS` | 变体树有根、canonical 唯一、维度不重叠 | A | 保留 |
| `W_STALE_ASSET` | 资产标记 stale 仍被引用 | B | 事实（"被引用的资产已过期"），保留检测 |

结论：动作迁移路线本身**没有一条越权码**，但也没有迁移质量合同——`final_format.py` 与 `final_format.py` 全文不产出任何码，等于"引用了库但没验引用完整性"。这是 **D 类缺口**：源视频动作事件 ID、时间码、片段覆盖、派生哈希目前无人检查。这条路线的问题不是脚本越权，而是脚本缺位。

## 3. Galgame（`tools/final_format.py`，21 码）

| 码 | 断言 | 类 | 处理 |
|---|---|---|---|
| `E_SCHEMA_*` / `E_ID_DUPLICATE` / `E_REF_*` / `E_HASH_MISMATCH` / `E_TIME_*` | 结构、引用、哈希、时间格式 | A | 保留 |
| `E_SCHEMA_DOMAIN` / `E_SCHEMA_ENUM` | 域与枚举合法 | A | 保留 |
| `E_AUTH_FACT_WITHOUT_EVIDENCE` | 声称事实但无来源 | A | 保留（这是"证据强制"，正是 GQ1 要的） |
| `W_INFERENCE_UNBACKED` | 高置信推断无来源 | B | 与上一条重叠，合并为 note |
| `W_HARD_NO_FAILURE_CONDITION` | hard 约束没写失败条件 | A（条件必填） | 保留；"这条约束合不合理"归评审 |
| `W_PLAN_WITHOUT_CANON` | 注册了计划但 canon 为空 | B | 事实（地基未定），保留检测 |

结论：Galgame 没有越权码，但 `W_INFERENCE_UNBACKED` 与 `E_AUTH_FACT_WITHOUT_EVIDENCE` 语义重叠，应合并。另外分支图可达性、变量引用、结局可达这些**本该由脚本查**的项目目前不在这个文件里（它在 `galgame-runtime`，运行时才算），属 D 类缺口。

## 4. 汇总与迁移顺序

| 路线 | 越权码 | 需降级 | 缺口 |
|---|---|---|---|
| 短剧 | 1（`W_DIALOGUE_TIGHT`） | 1（`W_HANDOFF_MISMATCH`） | 无阻断级缺口 |
| 动作迁移 | 0 | 1（`W_STALE_ASSET`） | 迁移质量合同缺失（源事件/时间码/覆盖/哈希无人查） |
| Galgame | 0 | 2（`W_INFERENCE_UNBACKED`、`W_PLAN_WITHOUT_CANON`） | 分支图与变量引用不在合同内 |

建议顺序：短剧先动（越权码最少、rubric 已定待写，改动风险低）→ Galgame（合并重叠码 + 补分支图合同）→ 动作迁移（先补合同，再谈 rubric）。

## 5. 改名测试在三路线的落地前提

改名测试要求"只改描述标签，结果不变"。当前三条路线里最容易翻车的是：

- 短剧：`visibility`、`shot_size`、`camera.mode` 等标签被当成质量近似值（`W_CAMERA_*` 依赖 mode 字符串）。迁移时必须保证 mode 只用于**结构分支**（locked 不能有 path），不用于打分。
- 动作迁移：动作 `level` / `tags` 一旦进合同，就会重演舞蹈 v2 之前的错误。
- Galgame：`confidence` 字段（`W_INFERENCE_UNBACKED` 用它）是标签，只能触发"要不要来源"的检查，不能当可信度评分。

审计到此为止；本轮未改这三条路线的任何代码。

