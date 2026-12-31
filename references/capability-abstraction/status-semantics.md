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

## 6. Provider 支持声明与五类对外状态

Provider 独立声明能力，不取引擎交集。对外可使用五类面向用户/导演的支持状态，但它们是四维状态与接入事实的**投影**，不是另一套注册表，也不替代 `technical / evidence / executable / policy`：

| 对外状态 | 含义 | 现有维度投影 |
|---|---|---|
| `supported` | H3 已封装接入，并在当前 Provider/环境完成真实运行验证 | `technical=native/derived` + `executable=ready` + `evidence=runtime_verified` 或 `visual_verified` |
| `unverified` | H3 已封装接入，但还没完成真实运行验证 | 有实现且 `executable` 可达；`evidence=documented/source_verified/none` |
| `not_integrated` | 上游官方支持，但 H3 Skillpack 的该 Provider 还没有可请求的实现/消费者 | 上游 Provider 能力事实存在，但 H3 实现条目缺失或 `executable=needs_derivation` 且无正式入口 |
| `unsupported` | 当前 Provider 本身不提供该能力（不是 H3 没接入） | `technical=unsupported` |
| `unavailable` | 已接入但当前环境缺权重、节点、依赖或硬件不满足 | `executable=unavailable`（或 `policy=denied` 时明确拒绝） |

约束：

- `limited` 不并入五类状态：仍用 `technical=limited` 加 `limits` 说明边界，对外可写“支持但受限”。
- 官方支持不等于 `supported`；只有 H3 封装完成且本机真跑通过才可标 `supported`。
- 尚未实测不得写成 `unsupported`；`not_integrated` 与 `unsupported` 必须分开，避免把“我们还没接”误报成“引擎不行”。
- 具体技术机制（如 Tela Extend、AddGuide、Windowed Long Video、RefMod）按 Provider 独立登记；某机制在某 Provider 不支持，不影响另一 Provider 开放该机制，也不据此禁用整个创作能力。
- Provider 缺失能力时，由导演重新选择合法实现或明确停止；禁止文字提示词冒充、近似能力伪装、静默降级或自动切换引擎。
- 新能力登记必须同时记录官方依据、Skillpack 接入状态、真实验证等级和本机可用性；只看到 CLI help 参数只能算官方证据，不能升级为运行验证。
