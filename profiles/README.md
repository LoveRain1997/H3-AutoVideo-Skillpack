# profiles/ —— Workflow Profile 与 Execution Strategy 持久化位置

本目录是规格 `reports/workflow-profile-execution-strategy-spec.md` 的草案持久化位置。当前全部为 `candidate`，**不是可执行合同**——静态分析/构建/运行时/视觉证据未齐前不得当可用 Profile 使用。

## 目录

- `workflows/`：Workflow Profile（描述具体工作流图实现）。
- `strategies/`：Execution Strategy（描述分段/续接/窗口化方式）。

## 当前草案

| 文件 | 类型 | 状态 | 关键限制 |
|---|---|---|---|
| `workflows/cf.h3.ref2va.standard.json` | Profile | candidate | 源 UI 工作流真实存在；API 可执行图按工程派生，仓库内无随包副本；未做 build/runtime 验证 |
| `workflows/cf.h3.pih3_1_5_dwd.json` | Profile | candidate | 上游工作流未随包；Subgraph 必须先递归展开；两个 LoadImage 默认 bypass，未验证输入可达；Windowed unsupported |
| `workflows/tela.h3.ref2va.json` | Profile | candidate | Tela 单节点模板（产物类型与 CF 不同）；静态证据，无运行证据 |
| `strategies/cf.addguide_continuation.json` | Strategy | candidate | 复用基础 Profile + R-005 图补丁；不复制 Recipe 步骤 |
| `strategies/tela.windowed_long_video.json` | Strategy | candidate | 不预设独立 Profile；不是 AddGuide，不是分段合并 |

**Windowed 为何没有 Profile**：规格评审确认它是执行过程，除非证实 Tela 存在具有独立拓扑/接口的窗口工作流模板，否则不为策略单独建 Profile。

## 校验

```bash
python tools/workflow_profile.py list
python tools/workflow_profile.py check --strict
python -m pytest tests/test_workflow_profile.py tests/test_workflow_resolver.py -q
```

**Resolver（只读、确定性选择）**：
```bash
python tools/workflow_resolver.py resolve --request <request.json>
python tools/workflow_resolver.py validate-derived --record <derived.json>
```
request 含 `project.engine_lock` / `director_requirements.required_capabilities` / `model.profile_id` / `execution.strategy_id` / `selection.required_evidence`。未声明能力按 `unknown` 处理；`candidate` 不可自动选；多候选返回 `needs_user_decision` 不静默选。

校验是**只读静态检查**（schema、ID 引用、源文件哈希、证据等级门槛、能力开放世界、派生 Recipe 兼容性）；不启动模型、不占 GPU。真实产物哈希或签名未定的字段如实报出，不会悄悄当已验证。
