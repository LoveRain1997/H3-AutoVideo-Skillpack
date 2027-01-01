# DICI · Director Intent & Capability Interface

DICI 是领域导演、功能 Skill、Resolver 与执行脚本之间的**统一能力语义层**。它不创作作品，也不执行视频，只回答同一组问题：

1. 导演要让观众看到什么效果；
2. 这需要哪些能力；
3. 哪些要求是硬约束，哪些只是偏好；
4. 哪些资产可以作为输入；
5. 输出什么标准产物，交给谁继续消费；
6. 当前有哪些已登记实现，缺哪一项。

## AI 执行入口

实际视频决策使用 `python scripts/h3av.py capability context --project P` 得到 Job 索引，再加 `--job JOB_ID` 读取单段。首屏 `agent_head` 提供当前发现哈希、必须比较的真实候选及分区查询命令。工具输出截断时分别查 `--section model`、`sampling`、`conditions`、`requests`；这些是同一完整发现与解析的只读视图，不是新增审批或决策文件。每段用同一 discovery_sha256 比较模型、采样及条件的真实组合，再写现有八轴决策并 `capability decisions-check`。决策模板会预填 discovery 已证明的引擎/工作流/参考/音频事实；未修改的 Provider 默认加速 LoRA 自动预填 retain，创作型/未知 LoRA 由导演在完整设计后按现有能力决策记录（`task/lora_decision.json`），不要求用户逐项审批；continuity、postprocess 等创意轴保持空白。不要把 expected 值当作艺术推荐；目录候选只表达 Provider 支持与能力边界，第三方支持即默认可用。

### 能力导航语义

先按作品与素材思考可用技法，跨领域候选按需要取用；不是强制清单。目录等级不是当前 Job 的要求，不记录是否跑通；第三方 Provider 支持即默认可用，显存/硬件不足时降档。未登记不代表遗漏，登记不代表选择；实际取舍写现有导演计划与 DICI 请求。已锁引擎不得切换，其他引擎只作对照；执行由 capability context、discover、resolve、decisions-check 等现有合同验证。

## 它不是什么

- 不是第二套 `core/`。共享项目状态、用户合同、Canon、资产和决策记录仍由 `core/` 管理。
- 不是领域计划。`dance-plan`、`drama-plan`、`storyboard` 等是各业务的执行产物；舞蹈路线的艺术权威是 `task/director-manuscript.md`，机器可读创作方向写在 `task/reference-map.json` 的 `creative_direction`，最小执行时间轴是 `storyboard/v2`。
- 不是执行配置。`build-config.json`、`project.json`、Tela 参数和工作流映射由脚本派生。
- 不是模型目录。模型能做什么仍由 `model-profile` / `compiled-execution-context` 回答；DICI 只引用它们的事实。
- 不是强制项目初始化。单领域工程可以直接写 `task/capability-requests.json`，不必先建 Creative OS Core 项目。

## 六层位置

| 层 | 角色 | 权威 |
|---|---|---|
| L0 | 用户意图 | 用户原话与 `user-contract` |
| L1 | 领域导演 | `dance-director` / `drama-director` / `galgame-director` 的业务计划 |
| **L2** | **DICI** | 能力目录、能力请求、解析结果、状态语义 |
| L3 | 功能 Skill | 编舞、摄影、参考映射、提示词、资产导演等专项产物 |
| L4 | Resolver / Compiler | `capability-resolution.json`、`model-plan`、`build-config` |
| L5 | Runtime Adapter | ComfyUI / Tela / 图像生成 / FFmpeg / Runner |
| L6 | Evidence & Review | 运行证据、资产审计、成片审查、失败归因 |

L3 不是僵硬流水线。导演可以反复调用功能 Skill；DICI 只固定每次调用的语义和产物，不规定调用顺序。

## 首批对象

| 对象 | 作用 | 现有权威 |
|---|---|---|
| `CreativeIntent` | 用户要求、硬约束、质量目标 | `user-contract` / `creative-context` |
| `Subject` | 人物身份、实例、关系 | `character_id` / `instance_id` / `subject_binding` |
| `Asset` | 图片、视频、音频、生成资产 | `project.assets[]` / `asset-manifest` |
| `ReferenceAuthority` | 参考控制什么、不控制什么、生效范围 | `reference-map` |
| `Timeline` | Job、Shot、动作与表演事件 | `dance-plan` / `drama-plan` / `storyboard` |
| `StateHandoff` | 身体、场景、镜头、声音的跨段交接设计记录（非自动物理继承；标准影视转场或真实无缝机制由 `generation-continuity-policy` 决定） | `generation-continuity-policy` |
| **`CapabilityRequest`** | 要什么能力、多硬、吃什么、产出什么 | 本目录 |
| `ExecutionIntent` | 生成目标、质量、模型与交付要求 | `model-plan` / `build-config` 的上游 |

`CapabilityRequest` 是新增核心。它不出现模型名、节点号、工作流文件名、Tela 参数或 ComfyUI 槽位。

## 文件

- `capability-catalog.json`：能力分类、Skill 合同、已登记实现与四维状态。
- `../schemas/capability-request.schema.json`：导演能力请求。
- `../schemas/capability-resolution.schema.json`：Resolver 回答。
- `../schemas/capability-catalog.schema.json`：目录结构。
- `../../references/capability-abstraction/`：分类、Skill 合同、导演接口、执行边界与状态语义。

## 总原则

> 上层只依赖下层公开的抽象接口，不依赖具体实现；下层可以更换、升级或增加实现，但不得改变上层已确认的创作意图。

因此：

- 换 Qwen 图像模型、换 CF 工作流、换 Tela 模板，不应改写舞蹈/短剧导演的创作文件；
- 新增功能 Skill 或模型 Profile，不应要求所有导演重新学习内部参数；
- 脚本无法兑现硬要求时，必须返回缺失能力，不能静默降级；
- 任何执行结果都能追溯：导演意图 → 能力请求 → 功能 Skill → 模型选择 → 编译参数 → 真实产物。

### Provider 权威与能力并集

H3 Skillpack 是统一创作入口，也是能力并集型系统，不是取引擎交集的最低公共能力系统。各层权威边界：

| 内容 | 权威来源 |
|---|---|
| Tela CLI 参数、权重与采样配方、H3 提示词语法与结构、参数组合限制、新功能用法 | Tela 官方 Skill |
| ComfyUI H3 节点与参数 | ComfyUI 实际节点及其官方文档 |
| 创作能力定义、创作决策与能力选择、功能封装与工程执行、艺术设计与质量标准 | H3 Skillpack |

执行规则：

- Provider 独立声明支持状态；具体机制（如 Tela Extend、AddGuide、Windowed Long Video、RefMod）在 Provider 实现层分别登记，不把某引擎不支持误写成整个创作能力不存在。
- **长镜头连续生成是单一创作能力。** 导演只提“同一长镜头持续多长时间、中间要发生什么”，不选择窗口化、Extend 还是 AddGuide；具体走同 Job 内部窗口、跨 Job 续接还是 AddGuide 引导，由 Provider 适配按引擎能力、时长和返工边界内部决定。Windowed Long Video、Tela Extend、AddGuide Chain 是 Provider 实现机制，不作为三个导演可见能力分别暴露。Skillpack 不提供“一次生成整条长镜头、不做连续接力”的路线，长镜头一律由 Provider 按统一能力完成连续生成并收尾成一条成片。迁移前现有能力目录中的机制 ID 暂作实现层登记保留，后续实现轮合并到统一能力。
- 不为兼容较弱 Provider 而限制领先 Provider 的新能力，也不要求两个 Provider 的 H3 功能完全对等。
- 新能力先通过现有能力目录、模型档案、Provider 适配与能力解析封装，再向导演开放；禁止绕过 H3 统一能力层直接拼装 Tela CLI。
- 第三方 Provider 支持且已封装的能力默认全部可用，不记录是否跑通，不设“未验证”门槛；缺权重/依赖按需准备，显存不足按档位降档或拆分。仅上游明确不提供入口时才标 unsupported，由导演重新选择合法实现，遵守引擎锁定，不静默换引擎或降级。
- Tela 路径的提示词语法与结构（包括非 Ref2VA 组织、compact 适用条件、首尾帧标签与参考组合）按 Tela 官方规范；H3 只可在官方允许范围内增强艺术表现，不自行制定与引擎原生规范相反的旧限制。
- 状态表达只描述 Provider 支持与能力边界，复用 `references/capability-abstraction/status-semantics.md` 的现有维度；不记录运行/视觉验证状态，不另建注册系统或跑通清单。

## 最小用法

```powershell
python scripts/h3av.py capability list
python scripts/h3av.py capability resolve --request task/capability-requests.json --project . --out task/capability-resolution.json
python scripts/h3av.py capability check --request task/capability-requests.json --strict
```

`capability resolve` 只选择已登记的 Skill/脚本实现，并报告 `satisfied` / `degraded` / `blocked` / `unknown` / `needs_confirmation`。它不生成 `build-config`；`build-config` 仍由 `h3av config generate` 生成。传 `--project`（或请求文件位于 `<project>/task/` 时自动推断工程根）会：
- 把 `inputs.*.asset_id` 对照 `assets/manifest.json` / `project.json.assets` 核验；硬输入资产不存在或文件缺失返回 `blocked`，没有工程上下文时至少写 `asset_ref_unverified:<id>` 警告；
- 读取工程锁定的引擎与 `continuity_capabilities`，把 `video.condition.*` / `video.h3.i2va|l2va|fl2va` 投影到真实引擎事实；CF 缺 `image_keyframe` 且该引擎明确不提供时硬首帧返回 `blocked`，路由可用性以 `resolve --task` 的第三方支持结果为准。

存在 `task/capability-requests.json` 时，`h3av config generate` 会读取 `task/capability-resolution.json`：`hard_blocked=true` 或 resolution 引擎与 build-config 引擎不一致会直接失败，已选实现写入 `build-config.source.json`，让 resolution 真正成为编译输入而不是死端。

## Mandatory video decision loop (DICI P0)

For dance, drama and motion_transfer execution, do not treat capability discovery as optional.
First design the whole work. Lock the engine. Before compiling, inspect the actual API
workflow(s) and write a draft build-config plus the authoritative Job plan. Do not invent a
registered profile for a custom workflow: `task/model-plan.json` formally supports
`model_route: workflow_native` (real graph is the evidence), `custom_model` (declared
checkpoint/loader verified on the real graph), and `registered_profile` (official catalog).
Unregistered models are not unavailable models, and scripts never auto-replace the user's
selected checkpoint.

1. Before writing requests, use `python scripts/h3av.py capability list` for registered IDs,
   then `capability list --id CAPABILITY_ID` (repeat --id) or `--category reference`
   for implementation paths, owner skills, requirements, conflicts, authorization and
   dependency definitions from the same catalog. This lookup does not prove project
   feasibility or resolve combinations. Native first/last/timed frames and external reference audio have separate registered
   requests (`video.condition.first_frame`, `video.condition.last_frame`,
   `video.condition.timed_keyframe`, `video.condition.audio_reference`).
   The effective Job workflow exposes condition_bindings, used by resolution and compiled
   graph recheck. FL2VA requires both ends; I2VA and L2VA require their respective end.
   External audio needs an actual Job audio_file and a proved mapping into H3 reference audio; a
muxed output or orphan loader does not count. For a dual-track Job (`audio_driver_file`
present), `audio_driver_input` must feed H3 `ref_audios` while `audio_input` must be a distinct
LoadAudio feeding the delivered `CreateVideo.audio`; configuration validation checks both.
Discovery, Build config validation, post-compile `check_compiled`, `diagnose`, and Runner
preflight/runtime all call `audio_binding.resolve_audio_context(effective_scene,
effective_video_map, effective_graph, engine)`; Scene overrides are merged over the top-level
`video_map` first.  A scene override that loses top-level audio slots or swaps delivery/driver
wiring must fail with structured `E_AUDIO_*` diagnostics aggregated by root cause.
Unknown custom CF frame/timecode paths need specialized evidence. `video.continuity.long_shot` (CF) and `video.continuity.long_shot` (Tela) use
   scoped execution_conditions from actual scene assembly and the effective graph, not general
   template features. AddGuide requires a same-shot prior Job and actual mapped video on the
   selected guide path. Tela requires a real overlapping CLI window plan and matching prompt
   blocks. The existing build rechecks selected evidence. LoRA review exposes active loader
   names/strengths, marks unchanged Provider default acceleration LoRAs, and runs decision-only
   matching for creative/custom LoRAs before build; weight identity, sampling compatibility
   and approval remain subject to the existing strict build check. Static binding 只核对权重/槽位/映射依赖；不设运行或视觉验收门槛，第三方支持即默认可用。
   Write task/capability-requests.json with explicit unique request_id and scope. Every Job
   must have hard model.route_selection, execution.video_generation, exactly one video.h3.*
   route and, for CF, execution.workflow_analysis. Add real reference/continuity/audio/etc.
   requests based on the creative plan, not a copied example. A request without scope covers
   all current Jobs. Hard requirements may not degrade. Optional means intentionally optional.
2. Run `python scripts/h3av.py capability discover --project PROJECT`. The complete
   task/capability-discovery.json remains the evidence authority. In progressive mode,
   first query `capability context --project PROJECT` for the complete Job index,
   then `capability context --project PROJECT --job JOB_ID` for every actual Job.
   Compare all required candidate IDs and relevant alternatives, including model profiles,
   actual workflow paths, sampling, coupled model/LoRA branches, reference and continuity
   facts. Other-mode/rejected profiles remain visible as summaries; inspect their full
   inventory rows before considering a route change. Use the same fresh discovery_sha256
   for the whole batch; if it changes, refresh all affected decisions. Legacy full reading
   remains supported. Static inventory does not attest hardware readiness, runtime success
   or visual superiority. Context is a projection of full resolution, not a replacement
   for discover, resolve, platform or decisions-check.
3. Run `python scripts/h3av.py capability resolve --project PROJECT --request PROJECT/task/capability-requests.json --out PROJECT/task/capability-resolution.json --strict`.
   Requirements/dependencies are scoped to the same Job. Unknown/blocked/confirmation/degraded
   are not satisfied hard requirements. Explicit user approval for a selected implementation
   is recorded in task/capability-authorizations.json, schema capability-authorizations/v1,
   authorizations array with request_id, implementation_id, request_sha256 (canonical JSON
   SHA-256 from capability_decision.digest(request)), approved=true, user_confirmation
   (actual user words). Never fabricate authorization.
4. Write task/capability-decisions.json with schema capability-decisions/v1,
   discovery_sha256 exactly as reported, and jobs keyed by actual Job ID. Each Job must
   explicitly decide all eight axes. Discovery leaves model, sampling and creative LoRA choices blank:
   copy the selected values from the Job expected object only AFTER independently checking
   candidate bundles and the current task, and give a real reason, including rejected
   relevant alternatives. A single feasible candidate is recorded as a capability constraint,
   not claimed as a comparison. For references/audio/continuity/lora/postprocess choose use,
   retain or not_applicable, with reasons and concrete bindings. Provider default acceleration
   and compatibility LoRAs declared by Provider config (Tela Pika Flex @1.0, CF turbo 4-step)
   are model-profile configuration: when all active LoRAs are unchanged Provider defaults,
   the lora axis is prefilled as retain and needs no task/lora_decision.json entry; CLI
   validates weight existence, sampling compatibility and no acceleration stacking. Every
   creative/custom/unknown active LoRA needs an enabled entry recorded by the director
   decision in task/lora_decision.json (the decision is made after the complete director
   design; no separate user-confirmation flag); discovery facts are not authorization.
   Do not use not_applicable to discard existing audio/references. Example structure:

```json
{
  "schema": "capability-decisions/v1",
  "discovery_sha256": "<reported digest>",
  "jobs": {
    "S01": {
      "workflow": {"choice": "<actual workflow file>", "reason": "<why this graph fits>"},
      "model": {"choice": "workflow_native", "reason": "<actual checkpoint/adapter compatibility>"},
      "sampling": {"choice": "extended", "reason": "<actual branch/model/LoRA combination and tradeoff>"},
      "references": {"choice": "use", "reason": "<actual references and roles>"},
      "audio": {"choice": "use", "reason": "<actual audio source and route>"},
      "continuity": {"choice": "use", "reason": "<actual anchor or explicit cut>"},
      "lora": {"choice": "retain", "reason": "<provider default retain, or creative LoRA user confirmation and task fit>"},
      "postprocess": {"choice": "use", "reason": "<actual merge/subtitle/delivery requirements>"}
    }
  }
}
```

5. Run `python scripts/h3av.py capability decisions-check --project PROJECT`. Fix real
   issues, not hashes or status fields by hand. Config generation may add parameter
   definitions: if it changes the inventory, rediscover, resolve and review again.
   Build writes task/capability-execution-receipt.json with source/decision/compiled-file
   hashes. Run checks that receipt. Official CLI always enforces the decision gate for
   video execution; copy current build.py and run_all.py into legacy projects before
   migrating them. Pure design/prompt delivery does not require GPU execution receipts.
   Never fabricate historical decisions or user authorizations.

After an edit, use the existing sequence rather than manually refreshing hashes: `capability discover --project PROJECT` → `capability resolve --project PROJECT --request PROJECT/task/capability-requests.json --out PROJECT/task/capability-resolution.json --strict` → review changed candidates and actual decisions (record the new reported digest only after that review) → `capability decisions-check --project PROJECT` → build. If independent feedback is requested, review changes in scope. A new digest alone provides no review evidence. Discovery records the declared render strategy and window-plan request; the builder computes the actual window plan. Do not mistake static discovery for a successful render.

### Sigma and model combinations

ComfyUI's direct and extended scheduler paths are separate observed candidates; the
shared control may also switch UNET/LoRA paths. Discovery exposes the actual node
parameters, coupled controls and upstream model path for each branch. An inactive
path is a derivation candidate, not an available independent Sigma toggle.
For a deliberately coupled preset, prepare an explicit derived API graph with the
chosen whole combination, then rediscover. Do not silently detach or toggle the
shared control. The parameter ledger cannot switch controls; it only binds the
already-selected path. Dynamic/static are artistic hypotheses until matched A/B
renders establish their effects; keep model, LoRA, input, seed and engine evidence
with the comparison. Tela native schedules are different candidates, not CF Sigma
presets. Do not transfer CF node parameters into Tela.

### Engineering references

- [Kubernetes scheduling framework](https://kubernetes.io/docs/concepts/scheduling-eviction/scheduling-framework/): filter feasibility before scoring preferences.
- [pip dependency resolution](https://pip.pypa.io/en/stable/topics/dependency-resolution/): check dependency compatibility; no silent invalid combinations.
- [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver): feasibility separate from optimization.
- [OPA decision logs](https://www.openpolicyagent.org/docs/management-decision-logs): explicit decisions and policy trace.
- [SLSA provenance](https://slsa.dev/spec/v1.0/provenance): bind build inputs and outputs with digests.
- [ComfyUI custom sampler implementation](https://github.com/comfyanonymous/ComfyUI/blob/master/comfy_extras/nodes_custom_sampler.py): scheduler depends on model sampling.

P0 is a deterministic scoped decision/consistency gate, not a complete constraint
optimizer, security signature, GPU test, or visual quality validator. Dependency
closure rejects infeasible chosen combinations; it does not yet backtrack across all
alternative implementations. Existing LoRA authorization, model, workflow, runtime
and independent review contracts remain authoritative. Unsupported plugin-specific
parameter/LoRA payloads still require their specialized checks.

构建末端再次检查真实逐 Job 图（含参数账本 Job 覆盖）：工作流、采样分支、Tela 模式与连续性硬条件必须一致。常见 ComfyUI LoraLoaderModelOnly/LoraLoader 及 Tela LoRA 字符串会沿实际输出路径核对启用文件与强度；未修改的 Provider 默认加速/兼容 LoRA（只认 `templates/tela/profiles.json` 与 `config/project-defaults.json` 的 Provider 配置，不按文件名猜测）自动保留并校验权重存在性、Tela 采样兼容（lcm / 6 步 / cfg 1.0，不叠加其他加速 LoRA）；其余必须匹配已批准的 `lora_decision.json`，且真实权重存在。未识别的活动 LoRA Loader 不能假定已授权，需扩展专用绑定校验。该检查不替代元数据阅读、授权和真实生成验证。

### P1: bounded implementation-combination search

The project resolver now searches locally eligible implementation combinations instead
of blocking immediately when the first priority candidate conflicts. Hard requests
are searched before preferred/optional requests. Candidate-specific approval,
same-Job dependency coverage, symmetric conflict checks and the effective capability
identity of degraded candidates are enforced. It can omit a soft candidate to find
a feasible combination, but the existing review gate still requires the director's
explicit rationale where applicable. No dependency is silently inserted and no
authorization is created. The deterministic budget is 20,000 candidate attempts;
search_limit is unknown, not proof of infeasibility. Candidate order is a technical
tie-breaker, not a visual score or a global quality/VRAM optimum. Alternatives in
individual rows are not complete joint solutions.

The execution receipt also binds existing project-local static media (and planned
copy destinations using source bytes), excludes future segment outputs, and requires
the selected workflow and execution-policy files. External media and future generated
assets still depend on their specialized runtime checks. Hashing is streamed to avoid
loading whole videos into memory. This is consistency checking, not signed provenance.

Reference: [pip dependency resolver](https://pip.pypa.io/en/stable/topics/more-dependency-resolution/),
[OR-Tools feasibility](https://developers.google.com/optimization/cp),
[GitHub Actions Python testing](https://docs.github.com/en/actions/tutorials/build-and-test-code/python).
CPU regression tests: `python -m unittest discover -s tests -p test_capability_combinations.py -v`.

Receipt media checks use resolved local paths to exclude generated assets/segment
outputs (including alias spellings such as ./segments/S01.mp4). Each compiled project
variant contributes its static media inputs. The build hashes a planned copy from
its source before writing, then run verifies the actual destination. An existing
static input omitted from a receipt fails verification. Generated outputs can
change without falsely invalidating the build. Regression command:
`python -m unittest discover -s tests -p test_capability_receipt_media.py -v`.

### P2: effective Job parameter compilation

The model plan now feeds the actual parameter-ledger project/jobs layers before
scene assembly. For Tela, an explicit standard profile clears a previous DWD
adapter; explicit ledger overrides are preserved but cannot pretend to be a
different registered checkpoint/quant/adapter. DWD sampler and step basis must
match the selected adapter. CF does not import Tela sampler/quant values:
a custom CF graph uses workflow_native, while an explicitly selected registered
profile must prove its checkpoint/adapter on the selected output path.

Each Job resolves parameters against its own prepared graph before any shared
graph is mutated. Missing mappings for managed semantic execution parameters
and conflicting mappings block rather than becoming ignored warnings.
Discovery exposes each Job's effective parameters and effective workflow facts;
build compares its final Job patch to discovery and stores the per-Job snapshot
in the existing parameter-snapshot.json. No new director artifact is required.
Native Tela mode derivation preserves mode-specific scheduler/LoRA/slots instead
of copying Ref2VA overrides into FL2VA. The environment probe inspects compiled
Job overrides including DWD Adapter and uses the exact pending graphs in an
isolated shadow, not stale live workflow files. No downloads or engine switches.

Tela compatibility source: [upstream CLI](https://github.com/sfumato-ai/tela/blob/main/docs/cli.md)
and [upstream README](https://github.com/sfumato-ai/tela): INT8/BF16 supports fold,
branch and ref; INT4/NVFP4 require compatible low-bit modes. VAE quantization is
not the DiT precision. Other low-bit or unverified weight families retain the
conservative existing policy. Static compilation only checks bindings and support; third-party supported routes are usable by default with VRAM as the physical limit. Existing projects must rediscover/resolve
and rebuild with the current template/Runner after this policy change.

Regression: `python -m unittest discover -s tests -p test_effective_job.py -v`.

### P3: target-platform candidate evidence

After drafting the actual workflow and before final technical decisions, run:

```bash
python scripts/h3av.py capability platform --project PROJECT
# ComfyUI: explicitly select the intended server when necessary
python scripts/h3av.py capability platform --project PROJECT --base-url http://127.0.0.1:8188
```

This command recomputes static discovery and queries the selected instance, not a
random available server. It outputs per-Job current combination requirements,
workflow candidate platform results, registered model candidate joint status
(static evidence plus platform evidence), route-match hints, and missing evidence.
Exit codes: 0 selected Jobs passed these limited platform checks; 1 at least one
selected Job has an observed blocker; 3 unknown. A report is advisory evidence,
not a new registry or a hand-written required artifact. `--out` optionally writes
it. Do not rank visual quality or automatically adopt an alternative profile:
reselect, bind actual graph/parameters, then rediscover and resolve.

CF checks the actual instance's GET /object_info (class types, exposed critical
checkpoint/LoRA/encoder/VAE/sampler/scheduler COMBOs), and GET /system_stats
(device/version/VRAM). These are submission-graph dependencies, including inactive
branches that remain in the submitted graph. Media slots awaiting upload and
dynamic output widgets are excluded from exact COMBO checks. Missing class/COMBO
is an observed server exposure problem, not proof a file was never installed.
An offline instance is unknown; AMD is not rejected merely for lacking CUDA.

Tela reuses the executable/version and doctor probes and the existing model
inventory, GPU support policy, quant-format map and VRAM guidance. Compare actual
checkpoint, LoRA, base stack, adapter, quant and GPU requirements. Local doctor
cannot certify a remote or differently launched serve instance. GPU support
follows the Provider support policy: third-party supported GPUs are usable by
default; only explicit unsupported architectures or insufficient VRAM block/downgrade.
Free VRAM is transient evidence; no new automatic low-bit selection policy.

The platform report is separate from the static discovery hash so a transient
service outage/free-VRAM change does not invalidate artistic decisions. Static
runtime requirements are included in discovery. For managed CF execution Runner
queries its **actual connected** instance again and blocks observed missing
classes/critical COMBOs; no /object_info is not a pass. Uncovered custom schema
details remain unknown and need the actual server submission validator. Tela
Runner checks the effective per-Job graphs including checkpoint/LoRA/Adapter.
No downloads, engine switches, prompt rewrites, or quality promises.

Sources: [ComfyUI server routes](https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx),
[Tela CLI](https://github.com/sfumato-ai/tela/blob/main/docs/cli.md).
CPU regression: `python -m unittest discover -s tests -p test_platform_readiness.py -v`.

### P4: strategy comparison grounded in current Jobs

Read [Generation Strategy Guide](../../references/generation-strategy-guide.md)
along with the actual candidate inventory (per-Job context and original rows as needed). `capability discover` now attaches
`strategy_review` to each Job: actual sampling branch IDs and parameters,
upstream model/LoRA loader paths, shared controls, registered model evidence,
route-change or trial-only limits and a mode-specific question list. This is a
projection of the existing facts, not a second registry or an aesthetic score.

For axes listed in `strategy_review.required_comparisons`, add a
`comparisons` object to the existing axis decision, keyed by the exact unselected
candidate IDs. Example (only if this graph really exposes both branches):

```json
"sampling": {
  "choice": "extended",
  "reason": "Keep the approved active bundle; the intended movement is designed in the choreography.",
  "comparisons": {
    "direct": "Changes the model/LoRA path as well as scheduling; no matched render establishes a visual advantage."
  }
}
```

For the model axis, compare same-route alternatives that are not statically
rejected, including Provider-supported candidates. Explain hard condition
mismatches, platform blockers and capability boundaries where relevant. Other routes
remain visible but require new scope/conditions and a fresh resolution before use.
The gate checks exact candidate coverage and nonempty reasons only; it cannot
judge whether the reasons are aesthetically correct. No fabricated dynamic/static
labels, arbitrary scores, or automatic graph switching. Existing approved
configuration, LoRA policy, platform checks and independent AI review retain
their authority. If there are no required alternative IDs, no extra comparison
is required. Re-discover and re-review existing managed projects; do not copy old
hashes forward. Pure design/prompt delivery remains outside the execution receipt gate.

CPU regression: `python -m unittest discover -s tests -p test_generation_strategy.py -v`.

### P5: acceptance boundaries

A managed build/run binds both project-local execution copies (task/build.py and
run_all.py) to the current package versions. The build refuses missing or stale
copies instead of merely warning; receipt verification also checks actual bytes.
Equivalent CRLF/LF copies are accepted at build, then bound byte-for-byte.
Synchronize those two scripts explicitly before rebuilding; do not fabricate
old decisions, disable gates, or overwrite project work. Managed CF builds no
longer create an unreviewed automatic Tela view; legacy unmanaged export
behavior is unchanged. The engine is locked, not an optimization fallback.

P5 acceptance evidence is retained in Git history; no standalone reports/ current authority remains.
CPU fixture tests and the CI matrix are not GPU/visual validation. CI must
report failures and skips; no release/final acceptance based on a test
configuration file or a queued run.
