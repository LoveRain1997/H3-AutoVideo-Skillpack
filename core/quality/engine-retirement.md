# 引擎生命周期与退役门禁（engine-policy/v1）

> 这份文件是「什么条件下允许把 ComfyUI 从执行引擎降为只读兼容层」的唯一权威。
> 它约束的是**执行入口的可用性**，不是产物格式，也不是生成质量。

## 1. 为什么需要独立门禁

产物合同（`route-units/v4` + `contract-result/v1`）回答的是「这次交付的产物是否合法」。
引擎退役回答的是另一件事：**关掉一个执行入口之后，这个工程以后还能不能做出来。**

两者不能互相替代：

- 产物合同 PASS，不代表新引擎跑得过整套业务；
- 冒烟矩阵通过，不代表旧工程能导入、备份能还原；
- 任何一项缺失，都不构成「可以退役」的理由。

所以退役结论单独用 `engine-retirement-result/v1` 表达，不复用 `contract-result/v1`。

## 2. 三态策略

写在工程根 `engine-policy.json`，契约见 `core/schemas/engine-policy.schema.json`。

| stage | 允许执行 | 允许打开/导入/备份/审计 | 含义 |
|---|---|---|---|
| `parallel` | tela 与 comfyui 都可新建 | 都允许 | 双引擎并行期 |
| `converge` | 只有 `default_engine` 可新建 | 都允许 | 收敛期：旧引擎不再接新活，但旧工程照常 |
| `retired` | 只有 `default_engine` | 都允许 | 退役期：`retired_engines` 里的引擎不再执行生成 |

**硬约束**：`retired` 阶段不允许退役 `default_engine`。退役后必须有引擎能干活，否则工程直接失去执行能力，门禁会拒绝并提示先改 `default_engine`。

阶段只能逐级推进：`parallel → converge → retired`。越级会被拒绝，理由是每一级的证据要各自独立成立，跳过 converge 等于没有验证「旧工程还能打开」这一段。

回退（`--rollback --reason`）允许，会清空 `retired_engines` 并写入 `history`。回退不需要证据，因为回退是恢复能力，不是削减能力。

## 3. 三项证据

缺任何一项 → `RETIRE_NOT_RUN`，**永远不等于 PASS**。

| 证据 | 证明什么 | 怎么产生 | 是否启动模型 |
|---|---|---|---|
| `business_regression` | 所有业务覆盖点在新引擎下都能做出来 | 读取外部业务回归产出的矩阵结果 | 否 |
| `legacy_import` | 旧引擎工程能派生为新引擎视图并通过校验 | 在工程**副本**上 `derive` + `validate` | 否 |
| `backup_restore` | 工程可备份、可还原、逐文件校验和一致 | 现场 `backup` → `restore` → 比对 sha256 | 否 |

业务覆盖点不是四条路线名的复读，而是「路线 × 交付形态」：

```
dance:full_mv      drama:single      drama:series
motion_transfer:full   galgame:full
image_only:image   design_only:design
```

`drama` 必须同时覆盖单集与系列：系列缺集、虚报完成这类问题一旦在退役后才暴露，就没有旧引擎可以兜底了。

判定只认显式结论，不给默认值兜底：

- `ok` 必须**显式为 true**。缺这个字段就是「没给结论」，记入 `unverified`，整体判失败——默认通过是最容易发生的假绿。
- `run: false`（或 `ran: false`）表示只做了静态审计、没真跑，同样记入 `unverified`，不算通过。「槽位存在」不能冒充「业务跑通」。
- `ok: false` 记入 `failed`，与 `unverified` 分开报告，修复方向不同：一个是查出问题，一个是根本没验。

### 证据为什么绑定源文件

`backup_restore` 的证据输入是被备份的**业务源文件**，不是备份 zip：

- zip 通常是临时产物，清理后会让证据莫名其妙失效；
- 源文件才是「这份工程可以被完整还原」这句话的主语；
- 工程内容一变，证据就应当过期。

门禁自己的元数据目录 `task/engine-retirement/` 会被排除在输入之外。否则每写一次 `gate-status.json` 都会让这份证据自证过期——那是自指死锁，不是校验。

## 4. 命令

统一入口是 `scripts/h3av.py`，两种写法等价：

```bash
python scripts/h3av.py engines retire status   --project <工程> [--json]
python scripts/h3av.py engines retire evidence --project <工程> --kind backup_restore
python scripts/h3av.py engines retire evidence --project <工程> --kind legacy_import --source <旧工程>
python scripts/h3av.py engines retire evidence --project <工程> --kind business_regression --matrix <结果.json>
python scripts/h3av.py engines retire check    --project <工程> [--to converge|retired] [--no-write] [--json]
python scripts/h3av.py engines retire stage    --project <工程> --to converge --confirmed
python scripts/h3av.py engines retire stage    --project <工程> --to parallel --rollback --reason "..."
```

`check --stage retire` 会分流到同一门禁，因此不需要记住第二条路径：

```bash
python scripts/h3av.py check --project <工程> --stage retire --json
```

退出码沿用 contract-protocol：`PASS=0 / BLOCKED=1 / NOT_RUN=3 / 用法错误=2`。

唯一持久化记录：`task/engine-retirement/gate-status.json`（`--no-write` 时不写）。
证据文件：`task/engine-retirement/evidence-<kind>.json`。

## 5. 错误码

| 码 | 含义 | 修复 |
|---|---|---|
| `E_RETIRE_EVIDENCE_MISSING` | 证据文件不存在 | 先采集该证据 |
| `E_RETIRE_EVIDENCE_STALE` | 证据的输入在采集后被改动或删除 | 重新采集 |
| `E_RETIRE_BUSINESS_INCOMPLETE` | 业务覆盖点不全或有用例失败 | 补齐业务线，重出矩阵结果 |
| `E_RETIRE_LEGACY_BROKEN` | 旧工程派生或校验失败 | 修工作流/配置/连续性 |
| `E_RETIRE_BACKUP_BROKEN` | 备份还原有缺失或校验和不一致 | 修备份差异 |
| `E_ENGINE_NOT_PRIMARY` | `converge` 阶段仍用非默认引擎执行 | 换默认引擎，或 `--allow-legacy-engine` 显式放行 |
| `E_ENGINE_RETIRED` | 该引擎已退役，不再执行任何生成 | 换默认引擎，或回退策略 |
| `N_LEGACY_ENGINE_ALLOWED` | `converge` 下显式放行了旧引擎 | 迁移完成后应去掉该参数 |

## 6. 策略必须真的拦住执行层

`engine-policy.json` 只在 `engines retire check` 里被读写的话，「退役」就只是文档状态：工程照样能被 `build`/`run` 起旧引擎。所以策略需要在执行入口生效：

| 策略阶段 | 工程执行引擎 | 结果 |
|---|---|---|
| `parallel` | 任意 | 放行 |
| `converge` | 默认引擎 | 放行 |
| `converge` | 非默认引擎 | `E_ENGINE_NOT_PRIMARY`，加 `--allow-legacy-engine` 可显式放行既有旧工程 |
| `retired` | 在 `retired_engines` 里 | `E_ENGINE_RETIRED`，**没有后门**，只能回退策略 |
| 无 `engine-policy.json` | 任意 | 按 `parallel` 放行（历史工程不受影响） |

守卫插在 `h3av build`（`prompts` 门禁之后、编译之前）和 `h3av run`（`preflight` 门禁之后、生成之前）。放在合同检查之前，是因为「这个引擎此刻不该接活」与「产物齐不齐」是两件事，先答前者才不会给出误导性的修复方向。

`converge` 允许显式放行，是因为迁移期必须能跑完手头旧工程；`retired` 不给放行口，否则退役即可被一条参数绕过。要恢复执行入口只有一条路：

```bash
python scripts/h3av.py engines retire stage --project <工程> --to converge --rollback --reason "..."
```

`galgame` 路线本身不出视频工程，守卫不参与。

## 7. 双引擎对照与退役的关系

`tools/engine_smoke_matrix.py --engines tela,comfyui` 产出 `matrix-result/v1`，给的是**引擎能力点**（槽位数、工作流、是否可跑）。

它**不是** `business_regression` 证据。能力点只说明「这个引擎视图能接多少槽」，不说明业务线是否跑通。把两者混为一谈，就等于用「槽位存在」冒充「业务可用」。

ComfyUI 侧在该文件里一律标 `run: false`：没有 VHS 接线的工程本来就无法真跑动作迁移，不能伪装成已真跑。

## 8. 当前真实状态（截至本次实现）

- 门禁、契约、双引擎审计、CLI 接入均已完成并自测通过；
- 执行层守卫已接入 `build`/`run`：策略不再是文档状态，`retired` 下旧引擎确实无法起动；
- **任何真实工程当前都应为 `RETIRE_NOT_RUN`**，因为业务回归尚未在新引擎下跑出结果；
- 因此 `stage` 不会推进，ComfyUI 继续作为可执行引擎可用。

这是正确结论，不是缺陷：先有证据，才谈退役。
