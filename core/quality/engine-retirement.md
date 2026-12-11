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

### 用例要写清「验了什么」

矩阵用例除 `name / ok / run` 外可以带三组字段，门禁会读到证据里：

| 字段 | 作用 | 缺失时的判定 |
|---|---|---|
| `artifacts` | 真实产物（视频/图片/`run.json`） | 声明了但文件不存在 → 该用例记 `unverified`（产物缺失） |
| `scope.segments_done / segments_total` | 本次实际执行范围 | 只有 `done < total` 且带 `acceptance.accepted=true` 才算证据 |
| `scope.acceptance` | 部分覆盖的验收授权（`by` / `at` / `note`） | 没有授权 → `unverified`，不判失败也不判通过 |
| `execution_kind` | `engine_run` / `contract_only` | 缺省 `engine_run`；合同类覆盖点（如 `design_only`）必须显式写 `contract_only` |

`artifacts` 里的文件会被逐个算 sha256 记进证据输入：产物被覆盖、被删、被替换，证据立刻 `E_RETIRE_EVIDENCE_STALE`，不会出现「矩阵说跑过、磁盘上找不到片子」却仍然 PASS 的情况。相对路径先按工程目录解析，再退回矩阵文件同目录。

部分覆盖如实记录、不升级：`dance` 本轮只跑 `S01–S14`（14/19），证据里写 `partial=true`、`segments_done=14`、`segments_total=19`、验收人与验收时间；`covered` 里仍然是业务路线名 `dance:full_mv`，不会写成「19/19」，也不会因为这 5 段没跑就判执行失败。`check` 输出会带一条 `N_PARTIAL_SCOPE` 便签提醒结论的范围。

### 证据为什么绑定源文件

三类证据的输入都必须绑到「这句话的主语」上，而不是一份中间产物：

| 证据 | 绑定的输入 |
|---|---|
| `business_regression` | 矩阵 JSON + 每个用例声明的真实产物（逐个 sha256） |
| `legacy_import` | 旧工程**整棵目录树**（按相对路径排序后逐文件哈希再汇总；排除 `output/ segments/ assets/ runs/ .git` 与门禁元数据） |
| `backup_restore` | 被备份的**业务源文件**（逐个 sha256） |

`backup_restore` 不用备份 zip 作为输入，因为 zip 通常是临时产物，清理后会让证据莫名其妙失效；源文件才是「这份工程可以被完整还原」这句话的主语。

`legacy_import` 只绑 `project.json` 是不够的：工作流、引用映射、素材映射改了，派生结果就可能不同，而证据仍显示有效。目录级指纹让这类改动同样触发过期。

`engine-policy.json` 与门禁自己的元数据目录 `task/engine-retirement/` 会被排除在输入之外。否则每写一次 `gate-status.json`、每推进一个阶段都会让证据自证过期——那是自指死锁，不是校验。策略文件描述的是生命周期阶段，不是派生所依赖的工作流/配置。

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
| `E_ENGINE_POLICY_INVALID` | `engine-policy.json` 存在但不可用（解析失败/合同违规：非法 stage、默认引擎非法、`retired` 的 `retired_engines` 不是恰好一个、退役引擎等于默认引擎、非 retired 阶段却写着退役引擎） | 修好策略；或 `stage --to parallel --rollback --reason ...` 重建 |
| `N_LEGACY_ENGINE_ALLOWED` | `converge` 下显式放行了旧引擎 | 迁移完成后应去掉该参数 |
| `N_PARTIAL_SCOPE` | 该覆盖点是部分执行范围（如 dance 14/19），已获验收 | 只是范围提示，不是错误 |

**缺失兼容、损坏拒绝**：没有 `engine-policy.json` 的历史工程按 `parallel` 放行；文件存在但读不懂时一律拒绝，绝不降级成 `parallel`。把损坏的策略当成「什么都能干」，比没有策略更危险——它是静默失效。

## 6. 策略必须真的拦住执行层

`engine-policy.json` 只在 `engines retire check` 里被读写的话，「退役」就只是文档状态：工程照样能被 `build`/`run` 起旧引擎。所以策略需要在执行入口生效：

| 策略阶段 | 工程执行引擎 | 结果 |
|---|---|---|
| `parallel` | 任意 | 放行 |
| `converge` | 默认引擎 | 放行 |
| `converge` | 非默认引擎 | `E_ENGINE_NOT_PRIMARY`，加 `--allow-legacy-engine` 可显式放行既有旧工程 |
| `retired` | 在 `retired_engines` 里 | `E_ENGINE_RETIRED`，**没有后门**，只能回退策略 |
| 无 `engine-policy.json` | 任意 | 按 `parallel` 放行（历史工程不受影响） |

守卫插在 `h3av build` 与 `h3av run` 的**合同检查之前**、编译/生成之前：先答「这个引擎此刻该不该接活」，再答「产物齐不齐」。反过来会把「引擎已退役」掩盖成一堆产物缺失的修复建议。

守卫必须覆盖全部正式执行入口，不能只守住最外面一层：

| 入口 | 守卫位置 |
|---|---|
| `h3av build` / `h3av run` | `scripts/h3av.py::engine_policy_guard()` |
| `h3av project run`（工程台/后台任务最终都落这里） | `tools/project_cli.py::cmd_project_run()`，拦停返回 3 |
| `h3av task start` | `tools/task_control.py::start_task()`，入队前就报 `TaskError` |
| 工程台按钮（构建/生成） | `apps/h3av_ui/service.py::_require_engine_permit()` |
| 直接执行 `task/build.py` | `templates/build.py::engine_permit_gate()` |
| 直接执行 `run_all.py` | `runner/run_all.py::_engine_permit_gate()` |

最后两条是兜底：工程目录里的脚本可以被单独执行，也可以被旧启动器调起。只在 CLI 层拦，等于给这些路径留后门。兜底策略同样是「缺失兼容、损坏拒绝」：没有策略文件就放行，声明了策略但守卫模块找不到就拒绝。

`converge` 允许显式放行，是因为迁移期必须能跑完手头旧工程；`retired` 不给放行口，否则退役即可被一条参数绕过。要恢复执行入口只有一条路：

```bash
python scripts/h3av.py engines retire stage --project <工程> --to converge --rollback --reason "..."
```

`galgame` 路线本身不出视频工程，守卫不参与。

## 7. 双引擎对照与退役的关系

`tools/engine_smoke_matrix.py --engines tela,comfyui` 产出 `matrix-result/v1`，给的是**引擎能力点**（槽位数、工作流、是否可跑）。

它**不是** `business_regression` 证据。能力点只说明「这个引擎视图能接多少槽」，不说明业务线是否跑通。把两者混为一谈，就等于用「槽位存在」冒充「业务可用」。

ComfyUI 侧在该文件里一律标 `run: false`：没有 VHS 接线的工程本来就无法真跑动作迁移，不能伪装成已真跑。

## 8. 当前真实状态（2026-12-11）

状态按工程记录，不再写「任何工程都应为 NOT_RUN」这种会立刻过期的全局结论。

| 工程 | 业务回归 | 策略阶段 | 默认引擎 | 说明 |
|---|---|---|---|---|
| `proj_drama`（锚工程） | 7/7 PASS（dance 为 14/19 部分覆盖，已验收） | `retired` | tela | 锚工程退役通过；`retired_engines=["comfyui"]`，实测 `enforce()` 对 comfyui 返回 `E_ENGINE_RETIRED` |
| `proj_dance` | 14/19 段（用户指定范围） | 未声明（parallel） | tela | 只证明范围内的舞蹈全片可做，不代表 19 段全集；不续跑 S15–S19 |
| `proj_series` | EP01–EP02 真渲 | 未声明（parallel） | tela | 系列容器 + 两集单集工程合同 PASS |
| `proj_motion` | S01 真渲（11.54s） | 未声明（parallel） | tela | 参考视频 12s 上限已实测 |
| `proj_galgame` | 4 张图（Tela 图片通道） | 未声明（parallel） | tela | 未启动 ComfyUI |
| `proj_image` | 单图 | 未声明（parallel） | tela | 图片通道独立成立 |

「退役」只落在已经采齐三项证据的工程上；其他工程继续 `parallel`，因为它们的证据还没采齐，不是因为门禁没做完。

新工程默认引擎与「旧工程是否允许 CF」是两个独立问题：前者是迁移政策（Capability-aware Tela-first，见 `SKILL.md`、`tools/engine_capability.py` 与 `templates/build.py::resolve_engine_route`；能力不足的机器落 ComfyUI，不是无条件 Tela），后者由每个工程的 `engine-policy.json` 决定。不要用改全局默认值的方式让某个工程看起来已退役。
