# 编译后的执行能力上下文（compiled-execution-context/v1）

P8-D2 的只读事实视图。它把**既有来源**放在一起核对，不定义新能力、不做导演决策、不切换引擎。

## 它回答什么

| 来源 | 只回答 |
|---|---|
| `project.json` / `task/build-config.json` | 工程固定了哪个引擎、实际用哪份工作流/模板 |
| `continuity-capability/v1` | 五种连续性能力在这份工作流上的事实 |
| `templates/tela/profiles.json` | 引擎登记的能力、限制、上游支持状态 |
| `runner/run_all.py` | 输入能否真正进入执行链 |
| `creative_decisions.json` | 导演决定使用、不使用或需要确认什么 |

快照的 `facts[]` 用 `namespace + id` 保留原来源的标识，不创造跨系统第四套 ID。

## 四状态

- `available`：当前工作流/模板与 Runner 消费链都证实接通。
- `available_after_derivation`：当前未接通，但有具体、可执行、可验证的派生方案。
- `unavailable`：证据完整，明确证明当前引擎/执行链不提供。
- `unknown`：输入缺失、解析失败、版本不明、证据过期或链路无法确认。**不得判不可用，也不得宣称可用。**

`allowed` 独立于状态：能力可能存在但执行政策不允许（如末帧图片续接）。`verification_level` 独立于状态：`static_evidence` / `runner_path_confirmed` / `dry_run_confirmed` / `end_to_end_verified`，静态接线不冒充真实出片。

## 与 DICI 的关系

DICI 的 `capability-resolution.json` 回答“导演要的能力由哪个 Skill/脚本实现”，本文件的 `compiled-execution-context/v1` 回答“当前工程的工作流/模板/Runner 能否真正兑现某个执行能力”。两者不合并：

- 能力目录选实现，不选引擎；
- 执行快照给事实，不做创作裁决；
- DICI 的 `technical/evidence/executable/policy` 四维是对现有 `status/allowed/verification_level` 的投影，不新增第二套运行时状态；
- `READY/GENERATED/FAILED/NOT_RUN` 仍只属于执行证据，见下文。

需要把“导演请求 + 当前引擎事实”放在一起判断时，先用 `h3av capability resolve` 过滤实现，再用 `tools/director_capability_match.py` 对目标工作流 scope 做执行匹配。

## 使用

```bash
python tools/engine_capability_snapshot.py <工程目录>
python tools/engine_capability_snapshot.py <工程目录> --out <审计副本.json>
```

- 快照只在内存/审计副本中存在，不写回 `project.json`。
- 后续阶段使用前必须重新采集；旧快照可能已因工作流 SHA256 变化而过期。

## 执行证据：READY 不是生成结果

`tools/execution_evidence.py` 只读本地文件，输出四种状态：

| 状态 | 证据 |
|---|---|
| `READY` | 有 `task/compiled-execution-context.json`（schema `compiled-execution-context/v1`），且 `project.json` 给出 engine / checkpoint / mode；不要求已经有 run |
| `GENERATED` | 完成态 task 的 `run_id` 能绑定到同 `run_id` 的 `runs/<id>/run.json`，且有 merged 产物与起止时间 |
| `FAILED` | 失败态 task，带 `run_id`、`runner` 与 `failed_at` |
| `NOT_RUN` | 其余情况；缺 run、run_id 不匹配、产物被删或证据不完整都不得推断成功 |

`READY` 是“可以执行”的能力快照，不是“已经生成”的证明；`GENERATED` 必须同时满足
完成态与同 run 绑定。旧 task-state 没有 `run_id` 时按 task_id 回退查找，找不到同名
run 一律 `NOT_RUN`。

## 来源指纹与重验

快照记录每项事实的来源指纹，`revalidate()` 在消费旧快照前逐项复核：

| 来源 | 变化后的处理 |
|---|---|
| `project.json` / `task/build-config.json` | 全部工程事实降 `unknown` |
| `sources.workflows[].sha256` | 该工作流 scope 的事实降 `unknown` |
| `runner/run_all.py` | 依赖 Runner 注入/消费路径的创作能力事实降 `unknown` |
| `templates/tela/profiles.json` | 依赖上游登记的创作能力事实降 `unknown` |
| `tools/continuity_capability.py` 或连续性政策 | 连续性事实重新计算，旧结论降 `unknown` |

工作流条目同时保留 `business`（`mode` / `task_mode` / `scene_id(s)` / `job_id(s)` / `segment_ids`）和实际路径、哈希。段级选择按 build-config 既有合同读取：`scenes.overrides.<段>.video_workflow` 指向哪份工作流，就把该段挂到那份 scope；没有段级覆盖时，`video_workflow` 是默认工作流，并标 `role=default_video_workflow`。导演必须按 Segment / Scene / Job 选择对应 scope，**不得把多份工作流的能力取并集**；归属无法判断时返回 `unknown`。

ComfyUI `guide_video=available` 还要求工程 `video_map.video_input` 指向真实 `VHS_LoadVideo` 节点且字段存在；只有 loader 接线没有映射时，最多是 `available_after_derivation`。

工作流缺失、JSON 损坏、工程未固定引擎时，相关事实一律 `unknown`，不拿包内默认模板冒充当前工程。

## 导演需求匹配

用户意图先按 `references/user-intent-to-director.md` 写成能力需求，再交给 `tools/director_capability_match.py`：

- `proceed`：当前引擎可满足；
- `derive`：当前工作流可派生，执行派生并复检；
- `switch_engine`：当前引擎不满足创作要求，改选能满足的引擎，不缩小用户要求；
- `blocked`：证据完整但不满足，先说明替代与损失；
- `unknown`：证据不足，不能承诺也不能判死。

匹配器必须拿到目标 `scope`（或可唯一解析出 scope 的 segment/scene/job 标识）；多份工作流无法唯一确定时返回 `unknown`，不取并集。`allowed` 必须为 `true` 才进入 `satisfied`；`false` 进入 `policy_denied`，`null` 进入 `policy_unconfirmed`，两者都不得被改写成 `unavailable`。

匹配结果只用于 AI 内部调度；对用户只解释画面结果，不解释节点、脚本或引擎选择过程。

## D3 消费规则

导演上下文只读 `facts[]` 的状态、`allowed`、`verification_level` 与 `derivation`，不得向用户暴露 `AddGuide`、`VHS_LoadVideo`、`ref_videos`、`Runner` 等实现名。选择实现方式时：

1. 只使用 `available`；
2. `available_after_derivation` 先执行 `derivation.method`，再重新采集并确认变为 `available`；
3. `unknown` 不得当成不可用，也不能直接承诺；
4. `unavailable` 不得宣称可用；
5. `allowed=false` 时即使技术上 `available`，也不得采用该用法。
