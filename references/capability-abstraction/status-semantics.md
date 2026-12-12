# 能力状态语义

DICI 不把全仓状态压成一个枚举。能力状态回答四个独立问题；执行生命周期回答第五个问题，不能混入能力状态。

## 1. 四个能力维度

| 维度 | 字段 | 取值 | 回答的问题 |
|---|---|---|---|
| 技术支持程度 | `technical` | `native` / `derived` / `limited` / `unsupported` / `unknown` | 这个实现是否原生支持该能力？需要派生吗？有硬限制吗？ |
| 证据等级 | `evidence` | `documented` / `source_verified` / `runtime_verified` / `visual_verified` / `none` | 我们凭什么相信它？文档、源码、真机运行，还是看过成片？ |
| 当前可执行状态 | `executable` | `ready` / `needs_derivation` / `unavailable` / `unknown` | 在这个工程和这台机器上，现在能不能用？ |
| 执行政策 | `policy` | `allowed` / `denied` / `unconfirmed` | 即使用得了，政策允许吗？ |

## 2. 五个等级的含义

### `technical`

- `native`：模型或引擎原生提供该能力，不靠旁路。
- `derived`：需要预处理、参数变换、节点组合或后处理才能得到同等效果。
- `limited`：只有部分场景可用，或有明确上限（时长、分辨率、输入数量）。
- `unsupported`：当前实现根本不提供。
- `unknown`：没有足够事实判断。

### `evidence`

- `documented`：只有文档或口头说明，未核对源码或真机。
- `source_verified`：源码、测试或构建链已验证，未在目标机器出片。
- `runtime_verified`：在目标机器真实跑通，有运行日志或产物。
- `visual_verified`：看过实际画面，确认观众效果符合要求。
- `none`：没有任何证据。

`documented` 不等于可用；`runtime_verified` 不等于画面正确。只有 `visual_verified` 才能说“观众看到的效果已验证”。

### `executable`

- `ready`：当前工程可以直接调用，不需要新增派生步骤。
- `needs_derivation`：存在可行路径，但必须先做预处理、转换、节点改造或参数派生。
- `unavailable`：当前工程或机器无法执行。
- `unknown`：缺少工程事实，不能承诺也不能判死。

### `policy`

- `allowed`：允许执行；付费、上传、覆盖等业务门仍按原规则单独确认。
- `denied`：明确禁止；即使技术上可用也不得采用。
- `unconfirmed`：尚未确认许可；不得当成允许。

## 3. 与现有状态的关系

DICI 不删除现有状态，而是做投影：

| 现有来源 | 投影到 DICI |
|---|---|
| `model-profile` 的 `native / derived / limited / unsupported / unknown` | `technical` |
| `compiled-execution-context` 的 `available / available_after_derivation / unavailable / unknown` | `executable` |
| `compiled-execution-context` 的 `allowed` | `policy` |
| `compiled-execution-context` 的 `verification_level` | `evidence` |
| `core/capability-registry` 的 `unverified / verified / degraded / unavailable` | 分别投影为 `evidence=documented`、`evidence=runtime_verified`、`technical=limited`、`executable=unavailable`，并保留原始 registry 记录 |
| `execution-evidence` 的 `READY / GENERATED / FAILED / NOT_RUN` | **不投影**；属于执行生命周期 |

## 4. 执行生命周期

`READY / GENERATED / FAILED / NOT_RUN` 只描述一次运行，不描述能力。它们继续留在 `execution-evidence` / `gate-status` / `review-receipt`，不得写进 `capability-catalog`。

## 5. 判定规则

1. `policy=denied` 一票否决，不管 `technical` 多强。
2. `policy=unconfirmed` 不得当成 `allowed`；Resolver 返回 `needs_confirmation` 或 `unknown`。
3. `executable=needs_derivation` 只能算“有路径”，不能算“已满足硬要求”。
4. 硬要求只能由 `executable=ready` 且 `policy=allowed` 的实现满足。
5. 偏好要求可以由 `degraded` 满足，但必须写明降级点。
6. `documented` 可以支持“可以做”，不能支持“已经跑通”。
7. 任何“已验证”都必须带证据等级，不允许裸写 `verified`。
