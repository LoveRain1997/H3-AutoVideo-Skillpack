# 合同协议（Contract Protocol）

> 适用全部路线。产物结构：`core/schemas/contract-result.schema.json`（`contract-result/v1`）。

## 1. 脚本能断言什么

只允许四类，且必须能指向一个 id 或一行数据：

| 类别 | 例子 | 反例（不得进合同） |
|---|---|---|
| **结构与类型** | schema 必填、枚举外值、类型错误、`case_id` 唯一 | "结构不够丰富" |
| **引用完整性** | 编号在目录里存在、锚点与引句逐字可查、`reps` 与源文件哈希一致 | "引用得很好" |
| **时间与文件** | `range` 落在段内、动作不重叠、镜头连续覆盖、文件存在、时长求和一致 | "节奏太慢" |
| **确定性矛盾** | `movement=null` 却写 `trigger_time`；`state.out_id ≠ state.in_id`；评分算术不等于扣分合计；`compliance.passed` 与合同结论相反 | "情绪断裂" |

**事实（facts）**：脚本可以输出中性数字（段数、动作数、圈数、镜头数、时长），但 facts 只用于当次运行与评审阅读，**不落盘成评分、不参与任何门禁、不得被下游换算成分数**。

**说明项（notes/INFO）**：机器看到但不构成缺陷的事实（文字差异、缺失可选的 id、未覆盖的空隙）。notes 不阻断，也不打分。

## 2. 三态，不是二态

| 状态 | 条件 | 退出码 |
|---|---|---|
| `CONTRACT_PASS` | 全部检查真的跑了，且没有 ERROR | 0 |
| `CONTRACT_BLOCKED` | 存在确定性 ERROR | 1 |
| `CONTRACT_NOT_RUN` | 有检查没跑（缺 `jsonschema`、输入读不了、目录溯源失败） | 3 |

**NOT_RUN 永远不是 PASS。** 缺依赖时 fail closed：宁可说"没检查"，不得说"通过"。用法错误退出码 2。

## 3. 产物形状

```json
{
  "schema_version": "contract-result/v1",
  "route": "dance",
  "artifact": "dance-composition.json",
  "artifact_sha256": "<sha256>",
  "state": "CONTRACT_PASS",
  "checks": [{"check_id": "json_schema", "status": "PASS"},
             {"check_id": "source_references", "status": "PASS"}],
  "errors": 0,
  "notes": [{"level": "INFO", "code": "STATE-PROSE-DIFF", "where": "SEG01/M02", "message": "..."}],
  "facts": [{"fact_id": "motions", "value": 19}],
  "generated_at": "2026-12-08T12:00:00",
  "statement": "Contract and configuration only. No artistic-quality judgement was performed."
}
```

`statement` 不是客套：任何合同产物都必须自带"没有做艺术判断"的声明，防止下游把 PASS 读成"作品好"。

## 4. 门禁状态由工具生成

`gate-status/v2`（dance 已落地）把三层拼在一起，**不得手写**：

```json
{
  "schema_version": "gate-status/v2",
  "contract": {"state": "CONTRACT_PASS", "checks": [], "errors": 0, "notes": []},
  "review": {"state": "REVIEW_REPAIR", "total": 75.5, "threshold": 80},
  "final": {"state": "NOT_ACCEPTED",
            "locks": {"contract_pass": true, "no_blocker": false, "score_at_or_above_threshold": false},
            "reasons": ["评审状态 REVIEW_REPAIR：正式验收需要无 BLOCKER 且评分达标"]}
}
```

手写状态文件会撒谎（旧项目就出现过挂着已删规则名的手写 blocker）。状态必须能从产物与评分重算。

## 5. 路线接入检查单

- [ ] 产物有 schema，且 schema 与合同脚本一致
- [ ] 每条 ERROR 都有变异测试（改一处，恰好报一条）
- [ ] 没有 WARN 层；观察项一律 INFO/facts
- [ ] 有 `--gate-status` 或等价机制，状态可重算
- [ ] 缺依赖时返回 NOT_RUN，不返回 PASS
- [ ] 代码里不存在按数量/标签/格式给结论的规则
