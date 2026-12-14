# DICI · Director Intent & Capability Interface

DICI 是领域导演、功能 Skill、Resolver 与执行脚本之间的**统一能力语义层**。它不创作作品，也不执行视频，只回答同一组问题：

1. 导演要让观众看到什么效果；
2. 这需要哪些能力；
3. 哪些要求是硬约束，哪些只是偏好；
4. 哪些资产可以作为输入；
5. 输出什么标准产物，交给谁继续消费；
6. 当前有哪些已登记实现，缺哪一项。

## 它不是什么

- 不是第二套 `core/`。共享项目状态、用户合同、Canon、资产和决策记录仍由 `core/` 管理。
- 不是领域计划。`dance-plan`、`drama-plan`、`storyboard`、`dance-composition` 仍是各自业务的权威产物。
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
| `StateHandoff` | 身体、场景、镜头、声音跨段继承 | `generation-continuity-policy` |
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

## 最小用法

```powershell
python scripts/h3av.py capability list
python scripts/h3av.py capability resolve --request task/capability-requests.json --project . --out task/capability-resolution.json
python scripts/h3av.py capability check --request task/capability-requests.json --strict
```

`capability resolve` 只选择已登记的 Skill/脚本实现，并报告 `satisfied` / `degraded` / `blocked` / `unknown` / `needs_confirmation`。它不生成 `build-config`；`build-config` 仍由 `h3av config generate` 生成。传 `--project`（或请求文件位于 `<project>/task/` 时自动推断工程根）会：
- 把 `inputs.*.asset_id` 对照 `assets/manifest.json` / `project.json.assets` 核验；硬输入资产不存在或文件缺失返回 `blocked`，没有工程上下文时至少写 `asset_ref_unverified:<id>` 警告；
- 读取工程锁定的引擎与 `continuity_capabilities`，把 `video.condition.*` / `video.h3.i2va|l2va|fl2va` 投影到真实引擎事实；CF 缺 `image_keyframe` 时硬首帧返回 `blocked`，没有连续性事实或没有引擎事实时返回 `unknown`（`engine_unverified` / `engine_capability_unverified`），不做引擎中立的乐观判断。

存在 `task/capability-requests.json` 时，`h3av config generate` 会读取 `task/capability-resolution.json`：`hard_blocked=true` 或 resolution 引擎与 build-config 引擎不一致会直接失败，已选实现写入 `build-config.source.json`，让 resolution 真正成为编译输入而不是死端。
