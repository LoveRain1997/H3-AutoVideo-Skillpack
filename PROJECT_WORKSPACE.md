# PROJECT_WORKSPACE —— 项目工作区生命周期（唯一权威）

> 本文件规定所有路线（dance / drama / motion_transfer / galgame / image_only）在素材分析、提示词生成、配置写入、脚本运行之前的工作区规则。目录与产物结构见 [PROJECT_SCAFFOLD.md](PROJECT_SCAFFOLD.md)。

**统一入口**：视频路线用 `python scripts/h3av.py project create <目录> --template <mode>` 建立最小工程与 `project.manifest.json`；仅工作区 / Galgame / image_only 可用 `python tools/project_workspace.py init <目录>`。两者写同一个 manifest schema，不各自维护项目 ID 与确认记录。

## W0 识别（轻量，不扫描）

- 从用户自然语言与明确提供的目录判断意图；不可靠时先问，不靠扩展名猜业务。
- 只检查用户明确给出的路径、对话附件、已配置根目录（`H3_AUTOVIDEO_PROJECTS_ROOT`）。
- 不扫描磁盘、ComfyUI `input/`、下载目录或历史项目猜素材；不识别、不迁移旧项目骨架。

## W1 新建 / 沿用

| 场景 | 动作 |
|---|---|
| 用户指定目录 + 有 `project.manifest.json` | 读 manifest 核对 `project_id/mode/status` → 沿用 |
| 用户指定目录 + 无 manifest（目录为空或不存在） | 有限清点用户指定文件 → 直接创建最小工程目录；不猜测旧工程结构、不自动补建旧产物 |
| 用户指定目录但目录非空且含其它工程/用户文件 | 说明可能冲突的内容，确认隔离目录后再写 |
| 用户未指定目录，委托包含建项/制作推进 | AI 在已配置工程父目录（`H3_AUTOVIDEO_PROJECTS_ROOT` 或默认工程目录）下按 W2 自选清晰名称直接创建，在回复中告知完整路径；不为新目录命名单独停一轮确认 |
| 用户提到已有工程但未给路径 | 先问工程路径，不扫描磁盘猜旧项目 |
| 用户明确只要求不落盘的提案/提示词稿 | 交付文本/草稿文件，不强制建工程 |

`project_workspace.py identify` 只读检查新 manifest 与输入文件，不做旧项目分类或迁移。

## W2 命名

`YYYYMMDD_<mode>_<slug>_vNN`

- mode ∈ dance / drama / motion_transfer / galgame / image_only
- slug：小写 ASCII 字母数字下划线，不含真实姓名/账号/敏感信息
- 同名存在时递增 vNN，永不覆盖；目录确定后生命周期内固定，不中途改名或另建随机目录

## W3 工作区摘要（写入时如实告知）

首次写入工程文件时在回复中说明以下信息（新建目录场景随交付一起告知，不单独等确认；上表需先确认的覆盖冲突或已有工程路径不明场景先展示并等回复）：

```
【项目工作区】
项目名称 / 任务模式 / 操作（新建|沿用）
项目目录（绝对路径） / 版本 vNN
素材来源（用户提供路径 | 对话附件 | 已有项目引用）
本轮创建的必需文件（按路线）
不会做的事：不向共享输入目录写项目文件；不自动启动模型/服务；不覆盖原素材
```

目录位置不等于素材路径与生成执行授权：素材路径未明先问、生成前配置摘要与一次明确执行授权按 `USER_INPUT_GUIDE.md` §8 执行。

## Manifest 合同

项目根只有一个 `project.manifest.json`（与构建产物 `project.json` 不同）：字段见 `schemas/project-manifest.schema.json`，样例见 `examples/workspace/project-manifest.example.json`；读写统一走 `tools/project_workspace.py`（init / identify / register / status / confirm）。

- `source_inputs[]`：源路径、项目内路径、文件名、媒体类型、大小、SHA-256、角色、是否复制、只读
- `user_confirmations[]`：只记录用户真实做出的确认（如生成执行授权，含时间 + 内容摘要；未发生的确认不补写，不强制逐项确认门）
- 状态机：initialized → inputs_indexed → planning → awaiting_confirmation → prompts_ready → execution_ready → running → completed（分支：blocked / failed / needs_review）

## 中断与新会话恢复

- 视频工程通过 `h3av task advance <project> --json` 恢复并重新获取当前阶段合同（`task next --json` 只做只读查询）；`recovery_context` 是只读投影，不是新产物。
- 优先返回 `creative_context.user_requirements` 原样要求、任务、参与方、素材声明、manifest 历史确认与已登记决策及路线产物路径；文件存在仅表示存在，阶段以本次 `verified/issues/action/platform` 为准，不采信历史 `current_stage`。
- 已运行或疑似活动任务先看状态，不重启、不重做、不覆盖；历史授权、引擎锁定与旧审核不自动成为当前执行许可。
- 用户修订要求时先核对现有声明，把任务级硬要求与证据写回原有 `creative_context.user_requirements`，不覆盖不相干要求；一般偏好留在原创作产物。
- `--metadata-only` 不加载恢复正文，不代替真实阅读。不写第二份恢复台账，不从共享目录或其他工程猜文件。

## 共享输入与素材纪律

1. 项目产物（prompts/assets/segments/output/manifest）不写入共享输入目录。
2. `execution-policy.comfy_input_dir` 是该运行实例属性；留空使用工程目录下的 `input`；启动前用探针确认可见。
3. 原素材默认只读；纳入项目时复制到 `inputs/` 或按合同引用并登记源路径与 SHA-256。
4. Tela 使用路径直接传参；非 ASCII 路径的 `.tela-work/in/` 只是可删缓存。`comfy_input_dir` 对 Tela 不适用。

## 模式裁剪

| 模式 | 设计期主要创作产物 | 出片时 |
|---|---|---|
| dance | `task/director-manuscript.md`（唯一艺术权威）+ 最小执行字段（`task/storyboard.json`、`task/reference-map.json`、按需音乐分析）与 `prompts/` | 由 `task advance` 派生构建配置与 Runner 产物 |
| drama | `task/director-manuscript.md`（唯一艺术权威）+ `task/drama/drama-plan.json`（执行字段）、`task/reference-map.json`、`prompts/` | 同上 |
| motion_transfer | `task/director-manuscript.md`（唯一艺术权威）+ `master/transfer-plan.json` 等执行计划、`task/reference-map.json`、`prompts/` | 同上 |
| galgame | `task/galgame/story-master.json`、`task/galgame/assets.json`、Ren'Py 引擎工程 `game/*.rpy`（`script.rpy`/`characters.rpy`/GUI 文件）、场景提示词/正文、`game/images/` | Ren'Py 原生工程与引擎运行；不建视频 `project.json` |
| image_only | 图片分析 + 可选参考映射 | 不建视频 / Galgame 工程 |