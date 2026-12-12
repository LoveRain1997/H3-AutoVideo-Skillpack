# H3-AutoVideo-Skillpack 阶段契约修复：只读盘点与 0.17.0 补丁设计

- 盘点基线：`story-development-rev1` / `372916c feat(continuity): bind multi-keyframe shots to one character instance`
- 工作区状态：盘点开始时干净；本报告是唯一新增文件，未修改任何源码、Schema、Skill 或测试。
- 盘点方式：只读源码与 Schema、定向运行现有离线测试、临时目录实证门禁行为；未启动模型，未连接 ComfyUI / Tela。
- 盘点结论：用户提出的五组补丁全部成立。最优先不是“再加规则”，而是让设计、提示词、构建、生成、验收读同一份契约。

---

## 0. 结论摘要

1. **P0-A 阶段契约分裂已经实证。** 同一个 `job01.md`，设计门禁 `h3av check --stage design` 只报缺失的导演计划与母稿，完全不检查 `## H3 BODY`；`final_format.py` 对同一文件立即报 `E_H3_BODY_MISSING`。这不是文档提醒问题，是门禁分工问题。
2. **`h3av.py check` 的 `-I` 导入问题当前已不存在。** 现有 `tests/test_h3av_gate_unpack.py` 3 项通过，其中 `test_check_runs_isolated_without_pythonpath` 明确在 `python -I`、清空 `PYTHONPATH` 下运行。应保留该测试并加强断言，而不是重写导入层。
3. **锚链目前只有“锚文出现在正文里”的弱检查，没有 `out == next.in` 的链式检查。** `drama.py` 只查当前 Job 的 `handoff_in/out` 文本是否出现在开场/结尾，不检查相邻 Job 是否同一句；也没有锚文语义审查回执与哈希失效机制。
4. **锚文文档有一个真实字段错误。** `skills/drama-director/SKILL.md:112` 写 `handoff.characters[].prompt_anchor`，但 `drama-plan-v2` 的 `handoff.characters[]` 没有这个字段，`prompt_anchor` 只在 `handoff_in/out` 上。按文档写会被 Schema 拒绝，或被迫绕过 Schema。
5. **引擎字段不是“命名不好看”，而是语义被多处复用。** `project.engine` 是视频引擎，但 `final_format.ENGINES` 同时服务图像来源校验，`galgame_launcher` 又把 `image_engine` 当别名读取；`engine_lock` 只有 `locked/legacy_engine_unconfirmed` 两态，无法表达“设计期临时选择、构建探针纠正、用户显式锁定”。
6. **H3 语法检查分散在 `final_format`、`drama.py`、`craft.py` 三处。** `[Shot 1]` 时间码只在 `final_format` 的 drama 分支；`<Subject N>` 去重只在 `craft.py` 的 dance 分支；drama 只做一个很弱的 `<Subject 2>` 角色检查。设计阶段完全不跑这些。
7. **决策与资产追踪缺“执行状态”这一层。** `creative_decisions` 只有 `use/not_use/unsupported/needs_user_confirmation`，没有 `APPLIED/SKIPPED/DEFERRED`；`lora_decision` 只有 `approved/pending`，没有“是否真的写进工作流”；`task/approval.json` 只有 `confirmed/stale/none`，没有 `APPROVED/PENDING/REJECTED`。
8. **场景资产缺口目前只能靠人工发现。** `runner` 会核对 `ref_files` 与 `reference-resolution` 的顺序，但不会报告“已登记但从未进入任何段”的场景资产；`SC_temple`、`SC_corridor` 这类缺口没有自动出口。
9. **0.16.0 的关键帧人物唯一性应保留，并纳入同一个 H3 构建完整性体系。** 不新写一条“关键帧规则”，而是让锚链审查、Subject 解析、引用图核对共同消费 0.16.0 的 `instance_id / subject_binding / keyframe_order / temporal_role`。
10. **LoRA 事故的根因不是 checkpoint 结构，而是 Tela v0.5.4 的宿主 Linear 注册表不完整。** v0.5.4 的 `lora_policy.cpp` 能识别 `audio_patch_proj` 前缀，但 `dit.cpp` 的 `linears()` 没有注册 `audio_patch_proj` / `final_layer.audio_out`；识别键名不等于有宿主层。专项设计见 `LORA-HOST-LINEAR-CONTRACT.md`，并建议作为 **P0-B2** 插在引擎字段之后、锚链之前。

---

## 1. 盘点范围与证据

### 1.1 本轮实际复核的文件

| 类别 | 文件 |
|---|---|
| 提示词与门禁 | `templates/build.py`、`tools/final_format.py`、`tools/gen_build_config.py`、`tools/verify_task_scaffold.py`、`tools/check_deliverables.py`、`tools/project_cli.py`、`scripts/h3av.py` |
| H3 规则 | `tools/h3_rules/craft.py`、`tools/h3_rules/drama.py`、`tools/h3_rules/contracts.py` |
| 引擎 | `tools/engine_lock.py`、`runner/run_all.py`、`galgame_launcher.py`、`tools/media_env.py`、`schemas/project.schema.json`、`schemas/build-config.schema.json` |
| 锚链与计划 | `schemas/drama-plan-v2.schema.json`、`skills/drama-director/SKILL.md`、`references/segment-continuity-and-handoff.md` |
| 资产与决策 | `tools/final_format.py` 的 `decisions_checks()`、`tools/lora_decision.py`、`tools/add_lora.py`、`tools/asset_manager.py`、`schemas/creative-decisions.schema.json`、`schemas/asset-manifest.schema.json`、`task/approval.json` 读取逻辑 |
| 状态与回执 | `schemas/gate-status-v3.schema.json`、`schemas/review-receipt.schema.json`、`schemas/task-state.schema.json` |
| 契约清单 | `core/quality/route-units.json` |
| 测试 | `tests/test_h3av_gate_unpack.py`、`tests/test_character_continuity_contract.py`、`tests/test_keyframe_binding.py` |

### 1.2 本轮实际执行的只读验证

| 验证 | 结果 |
|---|---|
| `python -m pytest tests/test_h3av_gate_unpack.py -q` | `3 passed in 0.38s` |
| `python -I -X utf8 scripts/h3av.py check --help` | 正常输出帮助，无 `ModuleNotFoundError` |
| 临时工程：仅 `task/creative_context.json={"route":"drama"}` + `task/prompts/job01.md`（无 marker），`h3av check --stage design --json` | 只报 `E_ARTIFACT_MISSING`（drama-plan、episode-master），**没有** H3 BODY 问题 |
| 同一临时工程，`python tools/final_format.py <root> --prompts task/prompts` | 立即报 `E_H3_BODY_MISSING`，并报 `E_SHOT_SYNTAX`（无 `[Shot 1]`） |

这组对照是本轮最重要的证据：**设计门禁和构建门禁看的不是同一份契约。**

---

## 2. 现状与缺口

### 2.1 P0-A：提示词契约分裂

#### 2.1.1 当前有多份事实源

| 位置 | 当前定义 | 问题 |
|---|---|---|
| `templates/build.py:42` | `MARKER = "## H3 BODY"` | 用 `in` / `split` 判断，`## H3 BODYtypo` 也会被当成 marker |
| `templates/build.py:482` | 默认 `prompts/seg{nn}.md` | drama 实际写 `prompts/job{nn}.md`，只能靠 build-config 覆盖 |
| `tools/final_format.py:62-64` | `^##\s*H3 BODY.*$` | 接受 `## H3 BODYtypo`，与 build 的 `in` 不完全一致 |
| `tools/final_format.py:180` | `job_mode = pat == "job*.md"` | 用文件名推断路线，不是读路线契约 |
| `tools/final_format.py:195` | `re.search(r"^##\s*H3 BODY", ...)` | 只看 marker 前缀，不校验边界与重复 |
| `tools/gen_build_config.py:47` | `(?m)^##\s+H3 BODY\b` | 比 `final_format` 更严，`BODYtypo` 会失败 |
| `tools/gen_build_config.py:233` | 默认 `prompts/seg{nn}.md` | 与 drama 的 `job` 命名再次分叉 |
| `tools/verify_task_scaffold.py:120,130` | 精确要求 `## H3 BODY (English only)` | 比所有其他检查都窄，文档写 `## H3 BODY` 反而失败 |
| `tools/h3_rules/craft.py:40` | `H3_MARKER = "## H3 BODY"` | 又一份字符串常量 |
| `tools/project_cli.py:331` | 写 `prompts/job{nn}.md` 或 `prompts/seg{nn}.md` | 创建工程时已经知道路线，但契约没有共享 |
| `tools/check_deliverables.py:358-379` | 只查数量与 `count_source` | **不查 marker、不查正文、不查命名模式** |
| `tools/check_deliverables.py:448` | `_check_prompt_naming` 只拦 `seg*.md` 混入 drama | 不拦 `job*.md` 混入 dance，也不检查两位序号 |

#### 2.1.2 Marker 兼容矩阵（按源码推导）

| 写法 | `build.py` | `final_format.py` | `gen_build_config.py` | `verify_task_scaffold.py` | `craft.py` |
|---|---|---|---|---|---|
| `## H3 BODY` | 通过 | 通过 | 通过 | **失败** | 通过 |
| `## H3 BODY (English only)` | 通过 | 通过 | 通过 | 通过 | 通过 |
| `## H3 BODYtypo` | **通过** | **通过** | 失败 | 失败 | **通过** |
| 无 marker | 失败 | 失败 | 失败 | 失败 | 把整篇当 body |

结论：不是一个“格式问题”，是 **4 套不同的格式语言**。设计阶段只要文件数量对就能过，构建阶段才按另一套语言失败。

#### 2.1.3 `check_deliverables` 的设计阶段职责缺口

`check_deliverables` 在 `prompts` 阶段做的是：

1. 从 `route-units` 的 `artifact_contract.prompts.path` 取 glob（`job*.md` / `seg*.md`）；
2. 用 `count_source` 算期望数量；
3. 数量对就 `VALID`；
4. 交给 `route-validators`，其中 `drama.prompt-naming` 只做一件事：drama 目录里不能出现 `seg*.md`。

它没有调用 `final_format`，也没有共享 `prompt_contract`。所以：

- 21 份文件命名全对、数量全对、但每份都没有 `## H3 BODY` → 设计门禁 PASS；
- 到 Build 读提示词时才失败；
- 这正是“生成 21 份文件后才发现格式不兼容”。

### 2.2 P0-B：引擎与注册表语义混杂

#### 2.2.1 `engine` 当前到底指什么

| 位置 | 读法 | 实际语义 |
|---|---|---|
| `schemas/project.schema.json:12` | `project.engine` enum `comfyui/tela` | **视频执行引擎** |
| `templates/build.py:2482` | `resolve_engine_route()` 读 `cfg.engine` / `project.engine` | 视频引擎路由 |
| `templates/build.py:2540` | `engine_policy_for()` 读 `project.engine` | 视频引擎策略 |
| `runner/run_all.py:3897` | `validate_engine_lock()` 校验 `engine` 与 lock | 视频引擎 |
| `tools/final_format.py:39` | `ENGINES = {"comfyui","comfyui+qwen2.1","qwen2.1"}` | **图像来源**（`reference-registry.engine.name`） |
| `galgame_launcher.py:698` | `ig.get("engine") or ig.get("image_engine") or project.json.image_engine` | **图像引擎** |
| `tools/media_env.py:38-48` | `tela+h3-image` / `comfyui+qwen2.1` / `tela+h3-ref2va` | 能力位描述，不是项目字段 |

同名 `engine` 至少承担了三种语义：视频执行、图像来源、能力位描述。当前没有项目级 `image_source_engine`、`video_engine`、`model_template`、`lora_decision` 的明确字段。

#### 2.2.2 引擎锁只有两态

`tools/engine_lock.py`：

- `SCHEMA = "engine-lock/v1"`（第 20 行）
- `build_lock()` 写 `status: "locked"`（第 159 行）
- `legacy_lock()` 写 `status: "legacy_engine_unconfirmed"`（第 176 行）

`runner/run_all.py:3921` 的判断是：

```python
elif not lock.get("locked") or lock.get("status") == "legacy_engine_unconfirmed":
```

即：**只认 `locked` 布尔值与 legacy 字符串**。没有：

- `PROVISIONAL`：设计阶段没有实机探针，只能登记候选；
- `BUILD_PROBE`：构建阶段正在探针；
- `READY` / `CONFIRMED`：探针通过并确认；
- `BLOCKED` / `ALTERNATIVE_REVIEW`：探针失败，需要换引擎或人工裁决；
- `EXPLICIT_USER_LOCK`：用户显式锁定，普通探针不得覆盖。

`project_cli.py:331` 在创建工程时写入 `engine_lock`，其 `selected_by` 可能是 `capability`（自动路由），但 `status` 仍是 `locked`。这会把“能力路由的临时判断”伪装成“用户锁定”。

#### 2.2.3 没有旧字段迁移与冲突检测

- 没有 `image_source_engine`，旧 `image_engine` 只在 galgame 里有别名读取；
- 没有 `video_engine`，旧 `engine` 无法区分“视频引擎”与“图像引擎”；
- 没有 `model_template`，实际模板只在 `video_workflow` / `tela-video-ref2va.json` 里；
- 没有 `lora_decision` 的项目级引用，`task/lora_decision.json` 是独立文件；
- 没有检测 `project.engine` 与 `build-config.engine`、`creative_context.execution.engine` 三处冲突的统一入口；`engine_lock.validate_sources()` 只做部分字符串比对。

### 2.3 P0-C：锚链质量控制

#### 2.3.1 当前锚文只有一个层级

`schemas/drama-plan-v2.schema.json`：

- `handoff` 定义在 1871 行，`prompt_anchor` 在 1875 行，`minLength: 1`；
- `handoff_in` / `handoff_out` 在 1569 / 1572 行，都是 `$ref: handoff`；
- `handoff.characters[]` 在 1901 行，字段只有 `character_id / position / orientation / pose / gaze / motion / appearance_state_asset_ids`；
- **没有** `handoff.characters[].prompt_anchor`。

`skills/drama-director/SKILL.md:112` 写的是：

> 跨 Job 用 `handoff.characters[].prompt_anchor` 保住可见表情状态

这是错的。正确位置是 `handoff_in.prompt_anchor` / `handoff_out.prompt_anchor`；角色级状态应写 `handoff.characters[].appearance_state_asset_ids`。`SKILL.md:163` 的写法才是对的：

> 每个 Job 的 `handoff_in` / `handoff_out` 必须带英文 `prompt_anchor`，相邻 Job 的 `out` 与下一个 `in` 必须是同一句

#### 2.3.2 代码没有执行“相邻 Job 同一句”

`tools/h3_rules/drama.py:545-563` 只做：

```python
hi = (job.get("handoff_in") or {}).get("prompt_anchor", "")
ho = (job.get("handoff_out") or {}).get("prompt_anchor", "")
if not hi or not ho:
    aud.note("N_HANDOFF_ANCHOR", ...)
else:
    # 查 hi 是否出现在正文开场
    # 查 ho 是否出现在 SEGMENT ENDING
```

它**没有**比较：

```python
previous_job.handoff_out.prompt_anchor == current_job.handoff_in.prompt_anchor
```

也没有检查：

- 锚文引用的 `appearance_state_asset_ids` 是否在该时间点已经生效；
- 结束锚是否提前写入下一段才发生的服装/道具/位置；
- 锚文修正后，下游引用是否失效；
- 锚文是否经过独立语义审查。

#### 2.3.3 缺少锚文语义审查回执

当前 `task/art-review.md` 是整片艺术评审，不专门审查锚文。没有：

- `task/anchor-review.json` 或等价回执；
- 每条锚文的 `anchor_sha256`；
- `PASS / FAIL` 与问题清单；
- 锚文变更后下游回执失效。

所以“逐字一致”只能保证链没断，不能保证状态没写错。用户指出的“病句、错译、错误物件名被永久复制”目前没有拦截点。

#### 2.3.4 与 0.16.0 关键帧唯一性的关系

0.16.0 已经建立：

- `shot_id / instance_id / instance_kind / subject_binding / keyframe_order / time_position / temporal_role / keyframe_control / state_asset_ids`；
- 同一 `shot_id + character_id` 复用同一 `instance_id` 与同一 Subject；
- 两个 `primary` 实例直接失败。

但锚链审查还没有消费这些字段。结果是：锚文可以连续，H3 仍可能把同一角色的两个关键帧解释成两个同时存在的人物。锚链审查必须把“人物身份、实例、关键帧时间位置、动作状态”一起看。

### 2.4 P1-A：H3 语法与引用校验分散

| 规则 | 当前实现 | 覆盖缺口 |
|---|---|---|
| `[Shot 1]` 不带时间码，后续 `At MM:SS.mmm` | `tools/final_format.py:276-314` | 只在 `job_mode`（drama）跑；设计阶段不跑 |
| `<Subject N>` 定义与引用 | `tools/h3_rules/craft.py:45,127-141` | 只在 dance craft 跑；drama 不跑 |
| 多 Subject 角色说明 | `tools/final_format.py:317-332` | 只检查 `len(subs)>1` 且没有 `<Subject 2>(is|supplies|—)`，不检查 `<Subject 1>` 是否定义、是否被引用、是否与实例绑定 |
| `shot_refs` 齐全 | `tools/final_format.py` 计划层 + `drama.py` 提示词层 | 两套实现，错误码不统一 |
| H3 BODY marker 位置 | `build.py` / `final_format.py` / `gen_build_config.py` | 三套正则，设计阶段不查 |
| Voice Profile 与角色绑定 | `tools/build_drama_job_context.py` + `drama.py` | 有绑定错误，但没有“所有 Job 的声线哈希一致”的回归测试 |
| 实际引用图与计划一致 | `runner/run_all.py:3710-3743` | 只核对 `ref_files` 顺序，不核对“计划要求但未附加”的场景资产 |

`<Subject N>` 的解析还有一个具体语法缺口：`craft.py:45` 的 `SUBJECT_BLOCK` 只认：

```python
<Subject 1>:
definition
```

如果提示词写 H3 官方的：

```text
<Subject 1> is Keqing, a young woman...
```

或：

```text
<Subject 1> supplies the character reference...
```

`craft.py` 抓不到。`final_format.py:331` 又只针对 `<Subject 2>` 的这一种句式做弱检查。结果是同一份 H3 语法，在不同路线被不同正则解释。

### 2.5 P1-B：决策与资产使用追踪

#### 2.5.1 现有状态词

| 文件/模块 | 现有状态 | 缺什么 |
|---|---|---|
| `task/creative_decisions.json` | `decision: use / not_use / unsupported / needs_user_confirmation` | 没有 `APPLIED / SKIPPED / DEFERRED` 执行状态 |
| `task/lora_decision.json` | `status: pending_review / approved`；候选 `decision: enable / disable / pending` | 没有“是否真的写进工作流”的回执 |
| `tools/add_lora.py` | 成功时打印 `{"status":"ok"}` | 不回写任何持久记录 |
| `task/approval.json` | 读取逻辑返回 `confirmed / stale / none`（`build_drama_job_context.py:198-206`） | 没有 `APPROVED / PENDING / REJECTED` |
| `build-config.variants[]` | 只有试片工程参数 | 没有 `PASSED / FAILED / NOT_RUN` |
| `gate-status-v3` | `execution: NOT_RUN/READY/GENERATED/FAILED`；`review: PENDING/...` | 没有 LoRA / 场景资产 / 试片 / P4 四项统一投影 |

#### 2.5.2 场景资产缺口

`runner/run_all.py:3710-3743` 的 `check_reference_resolution()` 逻辑是：

1. 读 `reference-resolution.json`；
2. 对每个 Scene 取 `references[].file` 作为 `want`；
3. 取 `scene.ref_files` 作为 `have`；
4. 检查 `want` 是否是 `have` 的子序列；
5. 不一致就报“ref_files 与清单不一致”。

它不检查：

- `drama-plan.scenes[].location_asset_id` 指向的资产，是否在 `reference-map` 里登记；
- 已登记的 `SC_temple` / `SC_corridor`，是否进入任何 Job 的 `ref_files`；
- 某场景“需要场景图”但构建结果没带，是否产生缺口。

所以“登记了但没用”只能靠人工在 Inquiry Points 里发现。

#### 2.5.3 试片与 P4

- `build-config.variants[]` 只生成 `project_<name>.json`，没有运行结果状态；
- `task/approval.json` 是计划审批，不是 P4 执行审批；
- `gate-status-v3` 没有 P4 槽位；
- 因此“跳过 LoRA / 未跑试片 / P4 待批”可以被整体状态误读成 `PASS` 或 `DONE`。

---

## 3. 目标架构

### 3.1 一份 Prompt Artifact Contract

#### 3.1.1 权威位置

不新建第二份 JSON。把“提示词产物契约”放在 `core/quality/route-units.json` 的 `artifact_contract.prompts` 里，并新增一个共享解释器：

```text
core/quality/route-units.json
  routes.<route>.artifact_contract.prompts
    path              # 兼容旧字段
    filename_pattern  # 新增：prompts/job{nn}.md / prompts/seg{nn}.md / prompts/scene{nn}.md
    marker            # 新增：## H3 BODY（video routes）；galgame 为 null
    body_required     # 新增：true / false
    field_family      # 新增：ref2va | three_field | image_prompt
    count_source      # 已有
    completion_rule   # 已有

tools/h3_rules/prompt_contract.py
  load_route_contract(route) -> PromptContract
  expected_path(contract, index) -> Path
  parse_prompt(text) -> ParsedPrompt(marker_style, body, body_start_line)
  validate_file(path, contract) -> [Issue]
  validate_design(root, route, plan, build_config) -> [Issue]
```

所有消费者只调用这个模块：

| 消费者 | 调用 |
|---|---|
| `tools/check_deliverables.py` | `validate_design()`，设计/prompts 阶段直接跑 |
| `tools/final_format.py` | `parse_prompt()` + `validate_file()`，不再自带正则 |
| `templates/build.py` | 通过 `load_repo_module(repo, "h3_rules/prompt_contract")` 调用同一模块 |
| `tools/gen_build_config.py` | 同一模块，不再自带 `MARKER_RE` |
| `tools/verify_task_scaffold.py` | 同一模块，不再要求 `(English only)` |
| `tools/project_cli.py` | 从同一模块取 `filename_pattern` 生成路径 |

`templates/build.py` 是复制到 `task/build.py` 的模板，不能直接 `import tools`。现有 `load_repo_module()` 已能定位 Skillpack 根；需要把它扩展为支持 `h3_rules/prompt_contract` 这种包内路径，或增加一个 `tools/prompt_contract.py` 薄壳，内部 `from h3_rules.prompt_contract import *`。推荐前者，避免多一个转发文件。

#### 3.1.2 规范 marker

- 规范写法：`## H3 BODY`
- 兼容写法：`## H3 BODY (English only)`，v0.17 识别但输出 `N_PROMPT_MARKER_LEGACY`，v0.18 再移除。
- 拒绝写法：`## H3 BODYtypo`、`## H3 BODY extra words`、一行内出现两个 marker、marker 不在行首。
- 正文：marker 之后必须非空；marker 之前是说明区，允许为空，但不得再出现第二个 `## H3 BODY`。

#### 3.1.3 设计门禁与构建门禁共用同一检查

`h3av check --stage design` 时：

1. 读 `route-units` 的 prompt contract；
2. 如果 `task/build-config.json` 存在，校验 `scenes[].prompt_file` 是否等于 `filename_pattern`，且序号变量是 `{nn}`；
3. 如果 `prompts/` 下已有文件，校验：
   - 文件名匹配 `filename_pattern`；
   - 序号从 01 连续；
   - 数量等于 `count_source`；
   - 每份文件 marker 唯一、正文非空；
   - 不允许 `job*.md` 与 `seg*.md` 混放；
4. 如果还没有提示词文件，只校验 contract 与计划数量，不要求空文件；
5. 任何命名/marker 问题在设计阶段直接 `BLOCKED`，错误码 `E_PROMPT_CONTRACT_*`。

`h3av check --stage prompts/build` 时调用同一个 `validate_design()`，再跑 `final_format` 的字段族/时间码/Subject 等语义格式检查。

这样“设计通过”就意味着“Build 读得懂这些文件”，不再靠两次不同的检查。

### 3.2 引擎 profile 与锁定状态机

#### 3.2.1 新字段

在 `project.json` 增加可选 `engines` 对象；旧字段保留为兼容别名：

```json
{
  "engine": "tela",
  "image_engine": "comfyui",
  "engines": {
    "image_source_engine": "comfyui",
    "video_engine": "tela",
    "model_template": "tela-video-ref2va",
    "lora_decision": "task/lora_decision.json"
  }
}
```

语义：

| 字段 | 含义 | 允许值 |
|---|---|---|
| `video_engine` | 视频生成后端 | `comfyui` / `tela` |
| `image_source_engine` | 角色图、场景图等图像资产的默认生成后端 | `comfyui` / `qwen2.1` / `tela` / `external` / `unknown` |
| `model_template` | 实际视频模型模板标识 | `tela-video-ref2va` / `comfyui:<workflow 文件名>` / `unknown` |
| `lora_decision` | LoRA 授权文件路径 | 相对任务根路径；默认 `task/lora_decision.json` |

兼容规则：

- 旧 `project.engine` 继续作为 `video_engine` 的别名，读优先 `engines.video_engine`，写回两者；
- 旧 `project.image_engine` 继续作为 `image_source_engine` 的别名，但**不得**从 `video_engine` 自动推断；
- 如果只声明 `video_engine` 而使用图像生成，`image_source_engine` 必须显式写；缺省为 `unknown`，图像阶段报 `E_IMAGE_ENGINE_UNDECLARED`，不静默用视频引擎；
- `model_template` 必须与 `video_workflow` / Tela 模板一致；不一致报 `E_MODEL_TEMPLATE_MISMATCH`；
- 任何新写入必须同时写 `engines` 与旧别名，直到 0.18 移除旧别名。

#### 3.2.2 `engine-lock/v2` 状态机

```text
UNRESOLVED
    |
    v
PROVISIONAL  (设计期：无实机探针，只能登记候选)
    |
    v
BUILD_PROBE  (构建期：开始探针)
    |
    +---- READY ------> CONFIRMED
    |
    +---- NOT_READY --> BLOCKED
                         |
                         +--> ALTERNATIVE_REVIEW

EXPLICIT_USER_LOCK
    |
    +---- 直接 CONFIRMED，authority=USER_EXPLICIT，protected=true
    +---- 普通 BUILD_PROBE 只能读取/复核，不得改写
    +---- 探针与用户锁定冲突 -> E_ENGINE_LOCK_CONFLICT，不静默覆盖
```

`engine-lock/v2` 字段：

```json
{
  "schema": "engine-lock/v2",
  "status": "PROVISIONAL",
  "engine": "tela",
  "authority": "CAPABILITY_ROUTE",
  "protected": false,
  "selected_by": "capability",
  "selected_at": "2026-12-12T10:00:00+08:00",
  "reason": "capability route: runtime/hardware/weights/templates all pass",
  "probe": {
    "state": "NOT_RUN",
    "checked_at": null,
    "result": null,
    "evidence": [],
    "engine_version": null,
    "capability_snapshot_sha256": null
  },
  "previous_engine": null,
  "decision_reason": null,
  "history": []
}
```

迁移：

| v1 状态 | v2 映射 |
|---|---|
| `locked` + `selected_by=user` | `CONFIRMED` / `authority=USER_EXPLICIT` / `protected=true` |
| `locked` + `selected_by=capability` | `PROVISIONAL` / `authority=CAPABILITY_ROUTE` / `protected=false` |
| `legacy_engine_unconfirmed` | `PROVISIONAL` / `authority=LEGACY_DEFAULT` / `protected=false` |
| 无 lock | `UNRESOLVED`，保留旧警告 |

构建探针纠正时写入：

- `previous_engine`（旧值）
- `engine`（新值）
- `probe.result` 与 `probe.evidence`
- `decision_reason`
- `history[]` 追加一条 `{from,to,at,by,probe,reason}`

`runner/run_all.py` 的判断从 `lock.get("locked")` 改为读 `status`：

- `CONFIRMED` / `READY` 可执行；
- `PROVISIONAL` 只在 `--allow-provisional`（仅设计/试片）下可执行；
- `BUILD_PROBE` 不允许正式生成；
- `BLOCKED` / `ALTERNATIVE_REVIEW` 直接拒绝；
- `protected=true` 且探针建议不同引擎时，报冲突而不是改写。

### 3.3 锚链质量控制

#### 3.3.1 保留现有锚链机制

保留：

- `handoff_in.prompt_anchor` / `handoff_out.prompt_anchor` 作为唯一锚文；
- 正文开场必须复述 `handoff_in`，`SEGMENT ENDING` 必须落到 `handoff_out`；
- `handoff.characters[].appearance_state_asset_ids` 作为角色级状态；
- `appearance_transition` 作为外观状态变化的显式理由；
- 0.16.0 的 `instance_id / subject_binding / keyframe_order / temporal_role`。

不新增第二套“角色锚文”。修正 `SKILL.md:112` 的错误字段路径。

#### 3.3.2 结构检查（代码负责）

新增 `tools/h3_rules/anchor.py`，只做可判定事实：

1. **非空**：每个 Job 的 `handoff_in/out.prompt_anchor` 必须非空。
2. **链式相等**：对连续模式（`same_shot_continuation`、`same_scene_new_angle`），
   `previous.handoff_out.prompt_anchor == current.handoff_in.prompt_anchor`；
   `reaction_shot` 允许新锚（反应镜头可能切到另一人物），但仍要做状态边界检查；
   `scene_opening`、`time_jump`、`location_change`、`hard_cut` 允许新锚，但必须显式写 `continuity_mode`。
3. **状态边界**：
   - `current.handoff_in.characters[].appearance_state_asset_ids` 必须等于 `previous.handoff_out` 的对应集合，除非 `appearance_transition` 有 `kind+reason`；
   - `props[].asset_id + state` 必须承接，除非 `appearance_transition` 或 `continuity_mode` 明确 reset；
   - 不允许 `handoff_in` 引用在当前 Job 时间点尚未生效的 `AST-*`（用 `asset-registry.effective_scope` 与 Scene 时间比对）。
4. **锚文哈希链**：
   - 每条锚文计算 `anchor_sha256 = sha256(normalize_space(prompt_anchor))`；
   - `anchor_id = <job_id>:<in|out>`；
   - 下游审查回执必须引用同一个 `anchor_id + anchor_sha256`；
   - 锚文变更后，旧回执自动 `STALE`。
5. **关键帧实例一致性**：
   - 同一 `shot_id + character_id` 的 `keyframe_groups[]` 必须只有一个 `instance_id`、一个 `subject_binding`；
   - 锚文里若出现同一角色的多个姿态描述，不得对应多个 `<Subject N>`；
   - 两个 `primary` 实例直接失败（沿用 0.16.0）。

#### 3.3.3 语义审查（独立评审负责）

代码不能判断“这句话是不是病句/错译/动作快了一拍”。新增 `task/anchor-review.json`：

```json
{
  "schema": "anchor-review/v1",
  "plan_sha256": "...",
  "reviewer": {
    "kind": "independent_ai",
    "session": "review-session-id",
    "reviewed_at": "2026-12-12T12:00:00+08:00"
  },
  "anchors": [
    {
      "anchor_id": "S03:in",
      "anchor_sha256": "...",
      "verdict": "PASS",
      "issues": [],
      "notes": "start state only; no future costume"
    }
  ]
}
```

审查项：

- 起始锚只描述本段开始时已经成立的状态；
- 结束锚只描述本段结束时实际形成的状态；
- 不提前写入下一段才发生的动作、服装、位置、道具；
- 不复制病句、错译、错误物件名；
- 锚文与 `handoff.characters[]` / `props[]` 的结构化状态一致；
- 同一角色连续关键帧不被解释成多个人物。

门禁：

- `prompts` 阶段：所有锚文必须有 `PASS` 回执；缺回执 = `BLOCKED`，错误码 `E_ANCHOR_REVIEW_MISSING`；
- `build` / `generate` 阶段：回执哈希必须匹配当前锚文；不匹配 = `E_ANCHOR_REVIEW_STALE`；
- `FAIL` = `BLOCKED`，`E_ANCHOR_REVIEW_FAILED`；
- 未运行 = `NOT_RUN`，不得报 `PASS`。

#### 3.3.4 修正锚文时的下游失效

- 修改锚文后，`anchor_sha256` 变化；
- 所有引用旧哈希的下游回执自动 `STALE`；
- `h3av check` 报出受影响的 `anchor_id` 与下游 Job 列表；
- 不允许只改中间一段而不更新下游引用。

### 3.4 H3 语法与引用共享模块

新增 `tools/h3_rules/syntax.py`，提供：

```python
parse_shots(body) -> ShotParse
parse_subjects(body) -> SubjectParse
validate_field_family(body, family) -> [Issue]
validate_shot_refs(plan) -> [Issue]
validate_voice_bindings(contexts) -> [Issue]
```

规则：

| 规则 | 实现 |
|---|---|
| `[Shot 1]` 不带时间码 | `ShotParse.first_has_timestamp == False` |
| 后续 Shot 必须 `At MM:SS.mmm` | `ShotParse.later_all_timed`，且时间递增、落在 Job 时长内 |
| `<Subject N>` 定义唯一 | `SubjectParse.duplicates` 为空 |
| 每个引用都有定义 | `SubjectParse.undefined_refs` 为空 |
| 每个定义都被引用 | `SubjectParse.orphan_defs` 为空 |
| 同一角色同一实例只有一个 Subject | 与 `reference-resolution.keyframe_groups[]` 交叉核对 |
| `shot_refs` 与 `[Shot N]` 数量一致 | `validate_shot_refs()` 同时读 plan 与 body |
| 声线绑定一致 | `build_drama_job_context` 输出 `voice_profile_hashes`，跨 Job 比对 |
| 实际引用图与计划一致 | `runner` 已有 `check_reference_resolution()`，扩展为 `asset_usage` |

`<Subject N>` 解析支持三种官方写法：

```text
<Subject 1>: definition
<Subject 1> is definition
<Subject 1> supplies definition
```

`drama.py` / `craft.py` / `final_format.py` 只调用共享解析器，不再各写正则。

### 3.5 决策与资产使用追踪

#### 3.5.1 扩展 `creative_decisions.json`

保留八个必填段，新增可选段：

```json
{
  "lora": [
    {
      "id": "LORA-01",
      "decision": "use",
      "execution_status": "APPLIED",
      "reason": "...",
      "scope": ["S01", "S02"],
      "evidence": ["task/lora_decision.json", "runs/.../workflow.sha256"]
    }
  ],
  "scene_assets": [
    {
      "asset_id": "SC_temple",
      "usage": "ATTACHED",
      "scope": ["S05", "S06"],
      "reason": "scene anchor required by location_asset_id",
      "evidence": ["task/reference-resolution.json"]
    }
  ],
  "previews": [
    {
      "variant": "s01_preview",
      "status": "NOT_RUN",
      "run_id": null,
      "reason": "not executed",
      "evidence": []
    }
  ],
  "p4_approval": {
    "status": "PENDING",
    "artifact": "task/drama/drama-plan.json",
    "sha256": "...",
    "confirmed_by": null,
    "confirmed_at": null,
    "reason": "waiting for user"
  },
  "execution_summary": {
    "lora": {"APPLIED": 1, "SKIPPED": 0, "DEFERRED": 0},
    "scene_assets": {"ATTACHED": 1, "NOT_USED": 0, "PENDING": 0},
    "previews": {"PASSED": 0, "FAILED": 0, "NOT_RUN": 1},
    "p4_approval": "PENDING"
  }
}
```

状态语义：

| 类别 | 状态 | 允许进入 PASS？ |
|---|---|---|
| LoRA | `APPLIED` | 是 |
| LoRA | `SKIPPED`（有理由、有用户确认） | 只能进入 `PASS_WITH_SKIPS` |
| LoRA | `DEFERRED` | 否，`PENDING` |
| 场景资产 | `ATTACHED` | 是 |
| 场景资产 | `NOT_USED`（有理由） | 只能进入 `PASS_WITH_SKIPS` |
| 场景资产 | `PENDING` | 否 |
| 试片 | `PASSED` | 是 |
| 试片 | `FAILED` | 否，`FAIL` |
| 试片 | `NOT_RUN` | 否，`PENDING` 或 `PASS_WITH_SKIPS`（仅明确豁免） |
| P4 | `APPROVED` | 是 |
| P4 | `PENDING` | 否，`BLOCKED` |
| P4 | `REJECTED` | 否，`FAIL` |

#### 3.5.2 资产使用算法

新增 `tools/asset_usage.py`：

输入：

- `task/drama/drama-plan.json` 的 `scenes[].location_asset_id`、`jobs[]`；
- `task/reference-map.json` 的 `assets[]`、`per_segment`；
- `reference-resolution.json`（构建后）；
- `project.json` 的 `scenes[].ref_files`（构建后）。

输出 `task/asset-usage.json`：

```json
{
  "schema": "asset-usage/v1",
  "assets": [
    {
      "asset_id": "SC_temple",
      "registered": true,
      "required_by": ["SC05"],
      "attached_segments": ["S05", "S06"],
      "status": "ATTACHED",
      "reason": null
    },
    {
      "asset_id": "SC_corridor",
      "registered": true,
      "required_by": [],
      "attached_segments": [],
      "status": "NOT_USED",
      "reason": "no shot in this episode uses the corridor"
    }
  ]
}
```

规则：

- `location_asset_id` 指向的资产，必须至少在所属 Scene 的一个 Job 的 `ref_files` 里出现；否则 `E_SCENE_ASSET_UNATTACHED`；
- 已登记但未使用的资产，允许 `NOT_USED`，但必须有 `reason`；否则 `E_ASSET_NOT_USED_REASON_MISSING`；
- 不因为资产存在就强制挂进每个 Job；只对 `location_asset_id` 和显式 `required_by` 强制；
- `asset-usage.json` 由脚本生成，AI 不手写；`creative_decisions.scene_assets` 只写意图与理由，由脚本核对，不重复状态。

#### 3.5.3 P4 审批

扩展现有 `task/approval.json`，不新建平行文件：

```json
{
  "gate": "P4",
  "status": "APPROVED",
  "artifact": "task/drama/drama-plan.json",
  "sha256": "...",
  "confirmed_by": "user",
  "confirmed_at": "2026-12-12T12:00:00+08:00",
  "reason": "approved after review"
}
```

兼容：

- 无 `status` 但 `artifact + sha256` 匹配 → 视为 `APPROVED`；
- `sha256` 不匹配 → `PENDING`（旧称 `stale`）；
- 显式 `REJECTED` → `FAIL`；
- `PENDING` 在 `preflight` 阶段 `BLOCKED`，错误码 `E_P4_NOT_APPROVED`；
- `P4` 审批不得被 `--yes`、环境变量或构建脚本绕过。

#### 3.5.4 统一状态投影

新增 `tools/decision_status.py`，只读聚合：

- 读 `creative_decisions.json`、`lora_decision.json`、`asset-usage.json`、`build-config.variants[]`、`task/approval.json`；
- 输出 `task/decision-status.json`；
- 计算 `overall`：
  - `PASS`：所有必选项 `APPLIED/ATTACHED/PASSED/APPROVED`；
  - `PASS_WITH_SKIPS`：存在有理由的 `SKIPPED/NOT_USED`，但没有 `DEFERRED/PENDING/NOT_RUN/FAILED/REJECTED`；
  - `PENDING`：存在 `DEFERRED/PENDING/NOT_RUN`；
  - `BLOCKED`：P4 未批或关键资产未挂；
  - `FAIL`：`FAILED/REJECTED`。
- `gate-status-v3` 增加 `decisions` 段，引用 `decision-status.json` 的 `overall`；
- 任何 `SKIPPED/NOT_RUN/PENDING` 不得出现在 `PASS` 或 `DONE` 字段里。

### 3.6 LoRA 宿主层能力（P0-B2）

完整专项设计见 `reports/0.17.0-contract-repair/LORA-HOST-LINEAR-CONTRACT.md`。核心变化：

- 兼容性判定从 `LoRA 文件 → 目标模块 → checkpoint` 改为
  `LoRA 文件 → 引擎版本/二进制身份 → 宿主层注册表 → 目标模块 → checkpoint/quant/load_mode → 实际加载`；
- 必须分开检查三层：`recognized_tensor_prefixes`、`registered_host_linears`、`implemented_load_handlers`；
- 状态为 `VERIFIED / UNSUPPORTED_TARGET / COMPATIBLE_PRUNED / UNVERIFIED_RUNTIME / LOAD_FAILED`；
- Tela v0.5.4 + Mystic 原版 = `UNSUPPORTED_TARGET`；v0.5.4 + 核验过的 160 键剪枝版 = `COMPATIBLE_PRUNED`，只能进入实机加载测试；v0.5.19 原版优先，但 Render 成功前不得标 `VERIFIED`；
- 剪枝只允许删除用户确认舍弃的音频目标层，保留张量必须 byte-identical；原始文件永不覆盖；
- 运行时身份绑定 `TELA binary SHA256 + version + checkpoint SHA256 + LoRA SHA256 + quant + load_mode + host_linear_registry_sha256`。

---

## 4. 补丁分组、文件责任与验收映射

### 4.1 分组总表

| 优先级 | 补丁 | 核心改动 | 验收 |
|---|---|---|---|
| P0-A | 门禁与构建契约统一 | 新增 `prompt_contract.py`；route-units 增加 `filename_pattern/marker/body_required/field_family`；设计门禁调用同一校验 | 1, 2 |
| P0-B | 引擎与注册表语义 | 新增 `engines` 对象；`engine-lock/v2` 状态机；迁移与冲突检测 | 3, 4 |
| P0-B2 | LoRA 宿主层能力 | `profiles.lora_host_linears`；`lora_compat` / `lora_prune`；五组版本回归；J01 两项决策拆分 | L1–L5, J01 |
| P0-C | 锚链质量控制 | 锚文链式相等、状态边界、`anchor-review/v1`、哈希失效 | 5, 10 |
| P1-A | H3 语法与引用校验 | 新增 `h3_rules/syntax.py`；Shot/Subject/shot_refs 统一；声线一致性测试 | 6, 9 |
| P1-B | 决策与资产使用追踪 | 扩展 `creative_decisions`；新增 `asset_usage.py`、`decision_status.py`；P4 审批状态 | 7, 8 |

### 4.2 文件责任边界

| 修改位置 | 负责 | 不负责 |
|---|---|---|
| `tools/h3_rules/prompt_contract.py` | 提示词文件名、marker、正文边界、设计/构建共用校验 | 不判断提示词艺术质量 |
| `tools/h3_rules/syntax.py` | `[Shot]`、`<Subject>`、`shot_refs`、字段族、声线交叉引用 | 不判断镜头好不好 |
| `tools/h3_rules/anchor.py` | 锚文链式相等、状态边界、哈希、关键帧实例一致性 | 不判断病句/错译/表演 |
| `tools/h3_rules/drama.py` | 短剧业务：声线、对白、外观状态、提示词审计 | 不再新增通用 Shot/Subject 正则 |
| `tools/h3_rules/craft.py` | 舞蹈业务：节拍、时间码、舞蹈字段 | 不再维护自己的 `SUBJECT_BLOCK` / `H3_MARKER` |
| `tools/final_format.py` | 构建后格式门禁；调用共享模块 | 不再维护自己的 marker/shot/subject 正则 |
| `tools/check_deliverables.py` | 设计/prompts 阶段门禁；调用 `prompt_contract.validate_design()` | 不重复实现 marker 检查 |
| `templates/build.py` | 构建期读取提示词、编译上下文、写 `reference-resolution` | 不定义自己的 marker 语义 |
| `tools/build_drama_job_context.py` | Job 上下文、声线哈希、外观状态、引用资产 | 不判断锚文语义 |
| `tools/engine_lock.py` | 引擎锁定状态机、v1→v2 迁移、探针记录 | 不决定创作选哪个引擎 |
| `tools/engine_profile.py`（新） | `image_source_engine/video_engine/model_template/lora_decision` 归一化与冲突检测 | 不写工作流 |
| `tools/asset_usage.py`（新） | 场景资产使用缺口计算 | 不决定导演要不要用某个场景 |
| `tools/decision_status.py`（新） | 决策状态聚合与 `PASS_WITH_SKIPS` 投影 | 不修改源决策 |
| `core/schemas/` | 数据契约 | 不写业务规则 |
| `skills/drama-director/` | 设计阶段锚文规则、镜头/场景规划 | 不写脚本正则 |
| `skills/h3-multimodal-prompt/` | H3 六段式、Subject、Shot、Audio、关键帧映射 | 不写门禁代码 |
| `references/` | 规范解释、审查标准、失败案例 | 不成为第二套 Schema |
| `tests/` | 每个实际故障的回归测试 | 不用文档测试冒充行为测试 |

### 4.3 逐文件改动清单

#### 新增

| 文件 | 内容 |
|---|---|
| `tools/h3_rules/prompt_contract.py` | Prompt Artifact Contract 解释器 |
| `tools/h3_rules/syntax.py` | H3 Shot/Subject/字段族/引用解析 |
| `tools/h3_rules/anchor.py` | 锚链结构检查与哈希 |
| `tools/engine_profile.py` | 引擎字段归一化、迁移、冲突检测 |
| `tools/lora_compat.py` | LoRA 目标层 × Tela 版本/二进制 × 宿主层注册表判定 |
| `tools/lora_prune.py` | 受控剪枝派生，保留张量 byte-identical |
| `schemas/lora-runtime.schema.json` | LoRA 运行时兼容记录 |
| `schemas/lora-derivation.schema.json` | 剪枝派生记录 |
| `tools/asset_usage.py` | 场景资产使用报告 |
| `tools/decision_status.py` | 决策状态聚合 |
| `schemas/engine-lock-v2.schema.json` | 引擎锁 v2 |
| `schemas/anchor-review.schema.json` | 锚文审查回执 |
| `schemas/asset-usage.schema.json` | 资产使用报告 |
| `schemas/decision-status.schema.json` | 决策状态投影 |
| `schemas/approval.schema.json` | P4/计划审批 |
| `references/anchor-chain.md` | 锚链规范、结构检查 vs 语义审查边界 |
| `core/quality/anchor-review.md` | 锚文独立审查标准与失败案例 |
| `core/quality/lora-host-linear-contract.md` | LoRA 三层能力、运行时身份、剪枝边界与失败案例 |
| `tests/test_lora_host_linears.py` | L1–L5 版本矩阵 |
| `tests/test_lora_prune_integrity.py` | 保留张量完整性、未知张量拒绝 |
| `tests/test_prompt_contract_single_source.py` | 命名/marker/设计门禁 |
| `tests/test_engine_profile_semantics.py` | 图像/视频字段分离 |
| `tests/test_engine_lock_state_machine.py` | PROVISIONAL/BUILD_PROBE/EXPLICIT |
| `tests/test_anchor_chain.py` | 链式相等/状态越界/哈希失效 |
| `tests/test_h3_syntax_shared.py` | Shot/Subject/shot_refs |
| `tests/test_asset_usage.py` | 场景资产缺口 |
| `tests/test_decision_status.py` | 四种状态与 `PASS_WITH_SKIPS` |
| `tests/test_voice_consistency.py` | 跨 Job 声线哈希一致 |

#### 修改

| 文件 | 改动 |
|---|---|
| `core/quality/route-units.json` | `prompts` 增加 `filename_pattern/marker/body_required/field_family`；drama 明确 `prompts/job{nn}.md`；新增 `anchor_review`（`task/anchor-review.json`，review_output）与 `asset_usage` / `decision_status`（generated） |
| `templates/build.py` | 删除本地 `MARKER` 语义；调用 `prompt_contract`；写 `engines`；读 v2 lock |
| `tools/final_format.py` | 删除本地 `SHOT/SECT/marker` 正则；调用 `syntax`/`prompt_contract`；锚链检查 |
| `tools/gen_build_config.py` | 删除 `MARKER_RE`；用 `prompt_contract`；默认路径从 route contract 取 |
| `tools/verify_task_scaffold.py` | 删除 `(English only)` 精确匹配；用 `prompt_contract` |
| `tools/check_deliverables.py` | `prompts` 阶段调用 `prompt_contract.validate_design()` |
| `tools/project_cli.py` | 用 contract 生成 `prompt_file`；写 `engine-lock/v2`；写 `engines` |
| `tools/h3_rules/drama.py` | 调用 `syntax`/`anchor`；保留业务声线/对白/外观检查 |
| `tools/h3_rules/craft.py` | 调用 `syntax`；删除自己的 `H3_MARKER/SUBJECT_BLOCK` |
| `tools/build_drama_job_context.py` | 输出 `voice_profile_hashes`；锚文哈希；`asset_usage` 输入 |
| `tools/engine_lock.py` | 升级到 v2；迁移；状态机；`protected` |
| `templates/tela/profiles.json` | 新增 `lora_host_linears`：0.5.4 / 0.5.18 / 0.5.19 三层能力与证据 |
| `tools/lora_decision.py` | `schema_version` 升 3；新增 `runtime` 段；兼容读 v2 |
| `tools/add_lora.py` | 写入前调用 `lora_compat`；`UNSUPPORTED_TARGET/UNVERIFIED_RUNTIME` 拒绝 |
| `runner/run_all.py` | 按 `status` 校验；`BUILD_PROBE`/`BLOCKED` 拒绝；`asset_usage` 预检；LoRA `LOAD_FAILED` / `VERIFIED` 回执 |
| `galgame_launcher.py` | 读 `engines.image_source_engine`；旧 `image_engine` 兼容 |
| `schemas/project.schema.json` | 增加 `engines`；`engine_lock` 接受 v1/v2 |
| `schemas/build-config.schema.json` | 增加 `engines`；`engine_lock` 接受 v1/v2 |
| `schemas/drama-plan-v2.schema.json` | 修正锚文字段描述；增加 `anchor_id`?（可选，不强制手写） |
| `schemas/creative-decisions.schema.json` | 增加 `execution_status/scene_assets/previews/p4_approval/execution_summary` |
| `schemas/reference-resolution.schema.json` | 增加 `asset_usage` / `keyframe_groups` 已有字段的交叉引用 |
| `skills/drama-director/SKILL.md` | 修正 112 行错误字段；补锚链审查入口 |
| `skills/h3-multimodal-prompt/SKILL.md` | 补 `<Subject N>` 三种写法与锚文关系 |
| `skills/reference-mapper/SKILL.md` | 补场景资产 `required_by/NOT_USED` 规则 |
| `references/KNOWLEDGE_CHANGELOG.md` | Rev0.17.0 |
| `VERSION.json` / `PACKAGE_MANIFEST.json` | 0.17.0 / 清单重算 |

---

## 5. Schema 设计要点

### 5.1 `project.schema.json` / `build-config.schema.json`

新增：

```json
"engines": {
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "image_source_engine": {
      "enum": ["comfyui", "qwen2.1", "tela", "external", "unknown"]
    },
    "video_engine": {
      "enum": ["comfyui", "tela"]
    },
    "model_template": {
      "type": "string",
      "minLength": 1
    },
    "lora_decision": {
      "type": "string",
      "minLength": 1
    }
  }
}
```

`engine_lock` 从 `const: "engine-lock/v1"` 改为：

```json
"oneOf": [
  {"$ref": "#/definitions/engineLockV1"},
  {"$ref": "#/definitions/engineLockV2"}
]
```

旧工程不改文件，读时迁移；新写入只写 v2。

### 5.2 `engine-lock-v2.schema.json`

关键约束：

- `status` enum：`UNRESOLVED / PROVISIONAL / BUILD_PROBE / READY / CONFIRMED / BLOCKED / ALTERNATIVE_REVIEW / LEGACY_ENGINE_UNCONFIRMED`
- `authority` enum：`USER_EXPLICIT / CAPABILITY_ROUTE / BUILD_PROBE / LEGACY_DEFAULT`
- `protected` boolean
- `probe.state` enum：`NOT_RUN / PASS / FAIL / PARTIAL`
- `history[]` 每项 `from/to/at/by/probe/reason`

### 5.3 `drama-plan-v2.schema.json`

- `handoff.prompt_anchor` 描述改为“Job 级锚文，不是角色级字段”；
- `handoff.characters[]` 不新增 `prompt_anchor`，避免第二套锚；
- 可选新增 `handoff.anchor_id`？**不推荐**手写，由工具派生；
- `continuity_mode` 已是 enum，保留；锚链检查按它决定是否要求相等。

### 5.4 `creative-decisions.schema.json`

新增可选字段，不破坏旧文件：

```json
"execution_status": {"enum": ["APPLIED", "SKIPPED", "DEFERRED"]},
"scene_assets": {"type": "array", "items": {"$ref": "#/definitions/sceneAssetDecision"}},
"previews": {"type": "array", "items": {"$ref": "#/definitions/previewDecision"}},
"p4_approval": {"$ref": "#/definitions/p4Approval"},
"execution_summary": {"type": "object"}
```

旧文件没有这些字段时，`final_format.decisions_checks` 只给 `N_DECISION_STATUS_ABSENT`，不直接失败；新工程/新交付要求存在。

### 5.5 `anchor-review.schema.json`

关键约束：

- `schema` const `anchor-review/v1`
- `plan_sha256` 64 hex
- `anchors[]` 必须覆盖所有 `job_id:in/out`
- `anchor_sha256` 64 hex
- `verdict` enum `PASS / FAIL`
- `issues[]` 每条 `{code, detail, suggested_fix}`
- `reviewer.kind` enum `independent_ai / human`

### 5.6 `approval.schema.json`

- `gate` enum `PLAN / P4`
- `status` enum `APPROVED / PENDING / REJECTED`
- `artifact` path
- `sha256`
- `confirmed_by`
- `confirmed_at`
- `reason`

兼容旧文件：无 `status` 时按 `artifact+sha256` 推导。

---

## 6. 错误码与门禁位置

### 6.1 P0-A

| 错误码 | 阶段 | 含义 |
|---|---|---|
| `E_PROMPT_CONTRACT_MISSING` | design/prompts | route-units 没有 prompt contract |
| `E_PROMPT_NAME` | design/prompts | 文件名不符合 `filename_pattern` |
| `E_PROMPT_SEQUENCE` | design/prompts | 序号不连续/重复 |
| `E_PROMPT_MIXED_ROUTE` | design/prompts | `job*.md` 与 `seg*.md` 混放 |
| `E_H3_BODY_MISSING` | design/prompts/build | 缺 marker |
| `E_H3_BODY_EMPTY` | design/prompts/build | 正文为空 |
| `E_H3_BODY_DUPLICATE` | design/prompts/build | 多个 marker |
| `N_PROMPT_MARKER_LEGACY` | design/prompts | 使用 `(English only)` 旧写法 |

### 6.2 P0-B

| 错误码 | 阶段 | 含义 |
|---|---|---|
| `E_ENGINE_PROFILE_MISSING` | design | 需要图像生成但未声明 `image_source_engine` |
| `E_ENGINE_FIELD_COLLISION` | design/build | `engine` 与 `engines.video_engine` 不一致 |
| `E_IMAGE_ENGINE_UNDECLARED` | build/generate | 图像阶段没有图像引擎，禁止用视频引擎兜底 |
| `E_MODEL_TEMPLATE_MISMATCH` | build | `model_template` 与实际工作流/模板不一致 |
| `E_ENGINE_LOCK_CONFLICT` | build | 构建探针与用户显式锁定冲突 |
| `E_ENGINE_NOT_READY` | generate | lock 不是 `READY/CONFIRMED` |
| `E_ENGINE_PROVISIONAL` | generate | 仍是临时判断，拒绝正式生成 |

### 6.3 P0-C

| 错误码 | 阶段 | 含义 |
|---|---|---|
| `E_ANCHOR_MISSING` | design/prompts | `handoff_in/out.prompt_anchor` 为空 |
| `E_ANCHOR_CHAIN_MISMATCH` | prompts/build | 连续模式下 `prev.out != current.in` |
| `E_ANCHOR_STATE_OVERRUN` | prompts/build | 起始锚引用尚未生效的服装/道具/位置 |
| `E_ANCHOR_REVIEW_MISSING` | prompts | 没有锚文审查回执 |
| `E_ANCHOR_REVIEW_STALE` | build/generate | 回执哈希与当前锚文不匹配 |
| `E_ANCHOR_REVIEW_FAILED` | prompts/build | 审查结论为 FAIL |
| `E_ANCHOR_INSTANCE_DUPLICATION` | build | 同一角色连续关键帧被编译成多个实例 |

### 6.4 P1-A

| 错误码 | 阶段 | 含义 |
|---|---|---|
| `E_SHOT_SYNTAX` | prompts/build | `[Shot 1]` 带时间码 / 后续缺 `At MM:SS.mmm` / 时间不递增 |
| `E_SUBJECT_UNDEFINED` | prompts/build | 引用了未定义的 `<Subject N>` |
| `E_SUBJECT_ORPHAN` | prompts/build | 定义了但未引用 |
| `E_SUBJECT_DUPLICATE_SLOT` | prompts/build | 同一 `<Subject N>` 定义两次 |
| `E_SUBJECT_INSTANCE_MISMATCH` | build | Subject 与 `keyframe_groups[].instance_id` 不一致 |
| `E_SHOT_REF_MISSING` | prompts/build | `shot_refs` 缺项 |
| `E_SHOT_REF_UNKNOWN` | prompts/build | `shot_refs` 指向不存在的 Shot |
| `E_VOICE_HASH_DRIFT` | build | 同一角色跨 Job 声线哈希不一致 |

### 6.5 P1-B

| 错误码 | 阶段 | 含义 |
|---|---|---|
| `E_DECISION_STATUS_INVALID` | prompts/build | 非法 `execution_status` / `usage` / `preview status` |
| `E_DECISION_SUMMARY_MISMATCH` | prompts/build | `execution_summary` 计数与实际不一致 |
| `E_SCENE_ASSET_UNATTACHED` | build | `location_asset_id` 未进入任何 Job 的 `ref_files` |
| `E_ASSET_NOT_USED_REASON_MISSING` | build | 登记但未使用，且没有理由 |
| `E_PREVIEW_NOT_RUN` | preflight | 试片未运行，不能进入正式生成 |
| `E_P4_NOT_APPROVED` | preflight | P4 未批准 |
| `E_P4_REJECTED` | preflight | P4 被拒绝 |
| `N_DECISION_STATUS_ABSENT` | prompts | 旧工程没有执行状态字段 |

---

## 7. 十条验收的回归测试设计

| # | 验收 | 测试文件 | 断言 |
|---|---|---|---|
| 1 | `h3av.py check` 在 `python -I` 下不崩 | `tests/test_h3av_gate_unpack.py`（加强） | 无导入错误，且输出含真实业务错误码，证明模块实际执行 |
| 2 | 设计门禁提前拦截命名/分隔标记 | `tests/test_prompt_contract_single_source.py` | 21 份错误命名/缺 marker 在设计阶段 `BLOCKED`，不进入 Build |
| 3 | 视频引擎不能写入图像来源 | `tests/test_engine_profile_semantics.py` | 旧 `engine=tela` 迁移后 `image_source_engine=unknown`，图像阶段报 `E_IMAGE_ENGINE_UNDECLARED` |
| 4 | 临时引擎可被探针纠正，显式锁定受保护 | `tests/test_engine_lock_state_machine.py` | `PROVISIONAL` → `BUILD_PROBE` → `CONFIRMED` 有 history；`USER_EXPLICIT` 冲突 `E_ENGINE_LOCK_CONFLICT` |
| 5 | 锚文语义错误/时间越界被独立审查发现 | `tests/test_anchor_chain.py` | `FAIL` 回执阻断；`appearance_state_asset_ids` 越界 `E_ANCHOR_STATE_OVERRUN`；哈希变更 `E_ANCHOR_REVIEW_STALE` |
| 6 | Subject/Shot/shot_refs 自动检测 | `tests/test_h3_syntax_shared.py` | 三种 `<Subject N>` 写法；未定义/孤儿/重复；`[Shot 1]` 时间码；`shot_refs` 缺失 |
| 7 | 已登记未使用场景资产可追踪 | `tests/test_asset_usage.py` | `SC_temple` 未挂 → `E_SCENE_ASSET_UNATTACHED`；`SC_corridor` `NOT_USED` 有理由 → `PASS_WITH_SKIPS` |
| 8 | 跳过 LoRA/未跑预览/待审批不得 PASS/DONE | `tests/test_decision_status.py` | `SKIPPED/NOT_RUN/PENDING` → `PASS_WITH_SKIPS/PENDING/BLOCKED`，绝不 `PASS` |
| 9 | 声线锁定跨 Job 一致 | `tests/test_voice_consistency.py` | 同一角色所有 Job `voice_profile_hashes` 一致；漂移 `E_VOICE_HASH_DRIFT` |
| 10 | 连续关键帧不被解释成多人物 | `tests/test_anchor_chain.py` + `tests/test_keyframe_binding.py` | 同一 `shot_id+character_id` 只有一个 `instance_id`/`subject_binding`；两个 `primary` 失败 |

补充回归：

- LoRA 专项矩阵 L1–L5 见 `LORA-HOST-LINEAR-CONTRACT.md` 第 6 节：
  - v0.5.4 + Mystic 原版 → `UNSUPPORTED_TARGET`
  - v0.5.4 + 160 键剪枝版 → `COMPATIBLE_PRUNED`
  - v0.5.18 + Mystic 原版 → `UNSUPPORTED_TARGET`
  - v0.5.19 + Mystic 原版 → 静态候选，Render 成功后才 `VERIFIED`
  - 未知 Tela 二进制 + 任意 Mystic → `UNVERIFIED_RUNTIME`
- `tests/test_prompt_contract_single_source.py` 覆盖 marker 矩阵（规范/旧写法/拼写错误/重复/空正文）；
- `tests/test_engine_profile_semantics.py` 覆盖旧 `image_engine` 别名、`video_engine` 与 `engine` 冲突；
- `tests/test_asset_usage.py` 覆盖“资产存在但不该用”的反例，确保不强制全挂；
- `tests/test_decision_status.py` 覆盖 `SKIPPED` 有理由 vs 无理由。

全量命令：

```powershell
python -m pytest -q
```

0.16.0 基线为 `1325 passed, 43 skipped, 25 subtests passed`。0.17.0 预计新增 30–40 项，允许 `jsonschema.RefResolver` 弃用警告继续存在，不把警告当失败。

---

## 8. 迁移与兼容

### 8.1 提示词 marker

- v0.17 同时接受 `## H3 BODY` 与 `## H3 BODY (English only)`；
- 旧写法输出 `N_PROMPT_MARKER_LEGACY`，不阻断；
- v0.18 移除旧写法；
- 不批量改写历史工程文件，只在下次写入时用规范写法。

### 8.2 引擎字段

- 旧 `project.engine` 继续可读；
- 新写入同时写 `engine` 与 `engines.video_engine`；
- 旧 `image_engine` 只在 galgame / 图像阶段读取，不从 `engine` 推断；
- `engine_lock` v1 读时迁移到内存 v2，写回时升级 v2；
- 不做全仓批量迁移，避免大面积重写。

### 8.3 锚文

- 旧工程没有 `anchor-review.json`：在 `prompts` 阶段报 `E_ANCHOR_REVIEW_MISSING`，不静默放行；
- 如果旧工程已经进入 `build`，允许一次性 `h3av migrate-contracts --anchor-review legacy-skip` 生成 `NOT_RUN` 记录，但该记录不能报 `PASS`；
- 锚文修正后，必须重新审查受影响的下游锚。

### 8.4 决策状态

- 旧 `creative_decisions.json` 没有执行状态：给 `N_DECISION_STATUS_ABSENT`，不直接失败；
- 新交付（0.17+）要求存在；
- `task/approval.json` 无 `status` 时按 `artifact+sha256` 推导 `APPROVED/PENDING`；
- 不删除旧 `decision` 字段，新增 `execution_status` 作为执行层。

---

## 9. 执行顺序与停止点

### P0-A：门禁崩溃与阶段契约分裂

1. 新增 `tools/h3_rules/prompt_contract.py`；
2. `route-units` 增加 `filename_pattern/marker/body_required/field_family`；
3. 替换 `build.py/final_format.py/gen_build_config.py/verify_task_scaffold.py/craft.py/check_deliverables.py/project_cli.py` 的本地定义；
4. 设计门禁调用 `validate_design()`；
5. 加强 `-I` 测试；
6. 跑 `test_prompt_contract_single_source.py` + 全量。

**停止点 A**：设计门禁能在 0 份提示词时校验 contract，在已有提示词时提前拦截 marker/命名；Build 不再出现“设计 PASS、构建失败”。

### P0-B：引擎字段与锁定机制

1. 新增 `tools/engine_profile.py`；
2. `engine_lock.py` 升级 v2 + 迁移；
3. `project.schema.json` / `build-config.schema.json` 接受 v1/v2；
4. `build.py` / `runner` / `project_cli` / `galgame_launcher` 接入；
5. 测试状态机与字段分离。

**停止点 B**：`PROVISIONAL` 可被构建探针纠正并留痕；`USER_EXPLICIT` 不被覆盖；图像阶段不再拿视频引擎兜底。

### P0-B2：LoRA 宿主层能力

1. `templates/tela/profiles.json` 增加 `lora_host_linears`；
2. 新增 `tools/lora_compat.py` 与 `tools/lora_prune.py`；
3. `tools/lora_decision.py` 升 `schema_version 3`，新增 `runtime`；
4. `tools/add_lora.py` / `runner` 接入状态；
5. 跑 L1–L5 版本矩阵与剪枝完整性测试；
6. 不启动 J01，不生成真实剪枝文件。

**停止点 B2**：v0.5.4 + Mystic 原版硬阻断为 `UNSUPPORTED_TARGET`；160 键剪枝版只允许进入实机加载；未知二进制不得自动兼容；未 Render 不得 `VERIFIED`。

### P0-C：锚链语义审查

1. 修正 `SKILL.md:112` 字段错误；
2. 新增 `tools/h3_rules/anchor.py`；
3. `drama-plan-v2` 描述更新；
4. `task/anchor-review.json` + Schema；
5. `final_format` / `check_deliverables` 接入；
6. 测试链式相等/状态越界/哈希失效/关键帧实例。

**停止点 C**：锚文链在连续模式下强制同一句；语义审查回执可阻断；修改锚文会使下游回执失效。

### P1-A：H3 语法与引用

1. 新增 `tools/h3_rules/syntax.py`；
2. `drama.py` / `craft.py` / `final_format.py` 改为调用；
3. `build_drama_job_context.py` 输出声线哈希；
4. 测试 Shot/Subject/shot_refs/声线。

**停止点 D**：已踩过的格式坑全部变成自动拦截；drama/dance 不再各写一套正则。

### P1-B：决策与资产追踪

1. 扩展 `creative_decisions.schema.json`；
2. 新增 `asset_usage.py` / `decision_status.py`；
3. `task/approval.json` 状态化；
4. `gate-status-v3` 增加 `decisions`；
5. 测试四种状态。

**停止点 E**：`SKIPPED/NOT_RUN/PENDING` 不会被报告成 `PASS/DONE`；`SC_temple` 这类缺口自动出现。

---

## 10. 风险与未决

### 10.1 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 锚文语义审查增加一轮独立 AI 会话 | 交付变慢 | 只审锚文，不重审全片；回执按 `anchor_id` 增量更新 |
| `PASS_WITH_SKIPS` 可能被误读为通过 | 门禁可信度 | UI/CLI 明确显示 `PASS_WITH_SKIPS`，不折叠成 `PASS` |
| 旧工程 marker 兼容期过长 | 契约再次分叉 | v0.18 移除旧写法；`N_PROMPT_MARKER_LEGACY` 计入迁移清单 |
| `image_source_engine=unknown` 会让旧图像工程失败 | 兼容性 | 只在“使用图像生成且没有显式声明”时失败；旧工程可一次性 `h3av migrate-contracts` 补 `unknown` 并提示 |
| 场景资产强制挂载可能过严 | 导演创作自由 | 只强制 `location_asset_id` 与显式 `required_by`；其他允许 `NOT_USED` + 理由 |

### 10.2 仍需确认的三个设计选择（LoRA 专项已按你的裁决固化）

LoRA Host Linear 的根因、剪枝边界、状态词与 L1–L5 矩阵已按本轮裁决写入专项设计，不再作为待选项。仍需确认的是前面三项通用契约选择：

1. **规范 marker**：推荐 `## H3 BODY`，v0.17 兼容 `(English only)`，v0.18 移除。是否同意？
2. **引擎字段位置**：推荐 `project.engines.{image_source_engine,video_engine,model_template,lora_decision}`，旧 `engine` 保留为 `video_engine` 别名。是否同意？
3. **锚文审查方式**：推荐“另一个 AI 会话自动审锚文，输出 `task/anchor-review.json`”，与整片艺术评审分开；人工只在 `FAIL` 时裁决。是否同意？

---

## 11. 最终裁决对应

| 用户裁决 | 本设计 |
|---|---|
| 优先修阶段间契约 | P0-A 第一，设计门禁直接导入构建契约 |
| 再修锚文质量 | P0-C 在契约之后，保留锚链并加语义审查 |
| 最后完善资产与决策追踪 | P1-B 最后，复用现有 `creative_decisions` / `approval.json` / `gate-status` |
| 先只读盘点和补丁设计，再实施 | 本报告只读；未改源码；下一步等确认后按 P0-A 开始 |
| 不要大面积重写现有 Skill | 单点修改 6 个消费者 + 新增共享模块；不重写 `drama.py` 业务 |
| 代码与文档分开改 | 规则进 `h3_rules/`，数据契约进 `schemas/`，解释进 `references/`，测试进 `tests/` |
| 已有锚链、声线锁、Scene 时钟、Ref2VA 六段式保留 | 全部保留；只补接口与状态 |
| LoRA 根因是引擎宿主层，不是 checkpoint | 新增 P0-B2；三层能力 + 精确运行时 + 剪枝派生 + 实际加载验证 |

---

## 附录 A：本轮关键证据位置

| 证据 | 位置 |
|---|---|
| `MARKER = "## H3 BODY"` | `templates/build.py:42` |
| 默认 `prompts/seg{nn}.md` | `templates/build.py:482`、`tools/gen_build_config.py:233` |
| `body_of()` / marker 检查 | `tools/final_format.py:62-64`、`195` |
| `job_mode` 由文件名推断 | `tools/final_format.py:180` |
| `MARKER_RE` | `tools/gen_build_config.py:47` |
| `(English only)` 精确要求 | `tools/verify_task_scaffold.py:120,130` |
| `H3_MARKER` | `tools/h3_rules/craft.py:40` |
| 设计门禁只查数量 | `tools/check_deliverables.py:358-379` |
| 命名只拦 `seg` 混入 drama | `tools/check_deliverables.py:448` |
| 创建工程写 job/seg | `tools/project_cli.py:331` |
| `engine_lock/v1` | `tools/engine_lock.py:20` |
| `status: locked` | `tools/engine_lock.py:159` |
| `legacy_engine_unconfirmed` | `tools/engine_lock.py:176` |
| Runner 只认 `locked` | `runner/run_all.py:3921` |
| `image_engine` 别名 | `galgame_launcher.py:698` |
| 图像来源引擎集合 | `tools/final_format.py:39` |
| `handoff.prompt_anchor` | `schemas/drama-plan-v2.schema.json:1875` |
| `handoff.characters[]` 无 anchor | `schemas/drama-plan-v2.schema.json:1901-1937` |
| 错误字段文档 | `skills/drama-director/SKILL.md:112` |
| 正确锚文规则 | `skills/drama-director/SKILL.md:163` |
| 锚文只查正文出现 | `tools/h3_rules/drama.py:545-563` |
| Shot 语法 | `tools/final_format.py:276-314` |
| Subject 弱检查 | `tools/final_format.py:317-332` |
| Subject 解析只认冒号 | `tools/h3_rules/craft.py:45,127-141` |
| 决策状态词 | `tools/final_format.py:420-422` |
| `task/approval.json` 读取 | `tools/build_drama_job_context.py:198-206` |
| 参考清单一致性 | `runner/run_all.py:3710-3743` |
| `-I` 回归 | `tests/test_h3av_gate_unpack.py:41-57` |

## 附录 B：本轮未执行/未验证

- 未运行真实模型出片；
- 未连接 ComfyUI / Tela；
- 未做锚文语义质量实测（需要独立评审会话）；
- 未启动 J01，未生成剪枝文件，未验证 Tela v0.5.4 / v0.5.19 实际加载；
- 未做全量 `pytest`（只跑了 `test_h3av_gate_unpack.py` 3 项）；
- 未修改任何源码、Schema、Skill、测试；
- 未提交 Git。
