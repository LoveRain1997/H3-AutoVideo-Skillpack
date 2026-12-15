# execution-dataflow —— 执行数据流与责任函数

链路（任务书 §5.4 / §9.4）：

```
用户目标 → capability-requests.json → capability-resolution.json
→ config generate → build-config.json → build.py → project.json
→ runner → execution evidence → checker/测试
```

## 逐跳追踪

| 阶段 | 输入 | 输出 | 责任函数（实际路径） | 验证方式 |
|---|---|---|---|---|
| Request | 用户目标 + 导演意图 | `task/capability-requests.json` | Director / `core/schemas/capability-request.schema.json` | Schema 校验；necessity 三态 |
| Resolution | requests + catalog | `task/capability-resolution.json` | `tools/capability_engine.py::load_requests / index_catalog / _resolve_one / resolve`（`h3av capability resolve`） | 能力状态四维 + satisfied/degraded/blocked/unknown |
| Generate | resolution + 工程事实 + **sampling 声明** | `task/build-config.json` + `build-config.source.json` | `tools/gen_build_config.py::generate`；本轮新增 `apply_sigma_schedule` 调 `tools/sigma_schedule.py::ledger` | 字段存在检查 + source trace 记录来源 |
| Catalog | 真实工作流 + 本机模型 + ledger definitions | `parameter-catalog.json` | `tools/parameter_catalog.py::cf_parameters / build_parameter_catalog` | 参数登记；未登记仅 **warning**（非 error） |
| Build | build-config | `project.json` + 工作流副本 + `parameter-snapshot.json` | `templates/build.py` 的 `pl.resolve / verify / apply_to_graph`（`parameter_ledger`） | 节点/字段不存在 → error；`applied_fields` 记录真改字段 |
| Runner | project.json + 工作流 | 生成产物 + 运行日志 | `runner/run_all.py` | 运行日志与配置快照 |
| Validation | 实际配置与日志 | 验收结论 | `tools/h3_rules/*`、`tools/check_deliverables.py`、`h3av check --stage preflight`、测试 | 断言 + 快照 |

## sigma 字段的实际穿透（本轮原型）

1. `build-config.json` 写 `sampling.sigma_schedule.profile`（direct/extended，必须与当前活动路径一致）。
2. `gen_build_config.apply_sigma_schedule` 打开 `video_workflow` 文件 → `sigma_schedule.ledger`：结构发现 7 字段 + discovered mapping（node/field）+ `sigma_trace`（图签名、耦合检测、control_exposed=false）→ 并入 `cfg["parameters"]`（parameter-ledger/v1），冲突/非法/拓扑不符 → GenError。
3. `build.py` 既有账本逻辑逐条 `verify`（节点/字段真实存在）→ `apply_to_graph` 写入 → `parameter-snapshot.applied_fields` 可查。
4. **未穿透到 Runner 出片**：本轮无真机运行，能力保持 needs_derivation；`control_coupling` 检测阻止在 #161 上写开关值。

## 数据链路完整性裁决

| 字段 | Request | Resolution | Generate | Build | Runner | 裁决 |
|---|---|---|---|---|---|---|
| sampling.sigma_schedule 七参数 | ✅ schema | ✅ 能力注册 | ✅ 已测（4 集成用例） | ✅ 既有账本 verify/apply | ❌ 未跑 | needs_derivation |
| 参考图权责 / first_frame | ✅ | ✅ | ✅ | ✅ | 部分已测 | 既有能力 |
| 字幕合并 | ✅ | ✅ | ✅ | ✅ | 既有测试 | 已验证（既有） |
| 高/低动态策略 | ❌ | ❌ | ❌ | ❌ | ❌ | **伪规则**：仅 MarkdownNote |
