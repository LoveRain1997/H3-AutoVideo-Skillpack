# profiles/ —— Workflow Profile 与 Execution Strategy 登记

本目录登记工作流路线（Workflow Profile）与执行策略（Execution Strategy），供 `workflow_resolver.py` 只读选择。第三方 Provider（ComfyUI / Tela）支持的路线默认可用，不记录是否跑通、不设运行/视觉证据门槛，也不因 `candidate` 标签锁死能力；唯一默认限制是显存/硬件与上游明确不支持的策略。

## 目录

- `workflows/`：Workflow Profile（描述具体工作流图/模板实现）。
- `strategies/`：Execution Strategy（描述分段/续接/窗口化方式）。

## 当前登记

| 文件 | 类型 | 说明 | 关键边界 |
|---|---|---|---|
| `workflows/cf.h3.ref2va.standard.json` | Profile | ComfyUI Ref2VA 基线，API 图由工程从包内 UI 派生 | 多参考不等于硬首尾帧；严格首尾帧改 FL2VA |
| `workflows/tela.h3.ref2va.json` | Profile | Tela 单节点 Ref2VA 模板 | 槽位按模板；不复制模板参数 |
| `strategies/cf.addguide_continuation.json` | Strategy | 复用基础 Profile + R-005 图补丁派生 | 基础图不自动获得 AddGuide |
| `strategies/tela.windowed_long_video.json` | Strategy | Tela 窗口化长视频执行策略 | 不是 AddGuide，不是分段合并 |

**Windowed 为何没有 Profile**：它是执行过程，不为策略单独建 Profile。

## 校验

```bash
python tools/workflow_profile.py list
python tools/workflow_profile.py check --strict
```

**Resolver（只读、确定性选择）**：
```bash
python tools/workflow_resolver.py resolve --request <request.json>
python tools/workflow_resolver.py validate-derived --record <derived.json>
```

Resolver 只检查引擎锁定、模型路线、能力支持与策略兼容；不按运行/视觉证据等级拒绝候选。多个候选仍返回 `needs_user_decision`，不静默选择。
