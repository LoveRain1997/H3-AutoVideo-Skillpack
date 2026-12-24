# PROJECT_WORKSPACE —— 项目工作区生命周期（唯一权威）

> 本文件是项目工作区规则的**唯一权威**。所有路线（dance / drama / motion_transfer / galgame /
> image_only）在任何素材分析、提示词生成、配置写入、脚本运行**之前**，必须先完成本文件定义的
> P0 Workspace Open。任务目录树与文件名合同见 `PROJECT_SCAFFOLD.md`；两者冲突时以本文件为
> 工作区规则、以 PROJECT_SCAFFOLD 为工程树规则。

**统一入口**：视频路线（dance / drama / motion_transfer）用 `python scripts/h3av.py project create <目录> --template <mode>` 一次建立工程树、启动文件与 `project.manifest.json`；`project_workspace.py init` 只用于仅工作区 / Galgame / image_only 等没有 Runner 工程的场景。两条命令写同一个 manifest schema，不得各自维护一套项目 ID 与确认记录；已有 manifest 时 `project create` 只补工程骨架，不覆盖输入登记与用户确认。

## W0 识别（轻量，不扫描）

- 从用户自然语言判断初步意图；不可靠时先问，禁止靠素材扩展名猜。
- 只检查用户明确给出的路径、对话附件、已配置的项目根（`H3_AUTOVIDEO_PROJECTS_ROOT`）。
- **禁止**扫描磁盘、ComfyUI input/、下载目录或历史项目来猜素材与工作区。

## W1 新建 / 沿用判定

| 场景 | 动作 |
|---|---|
| 用户指定目录 + 有 project.manifest.json | 读 manifest → 核对 project_id/mode/status → 沿用 |
| 用户指定目录 + 无 manifest | 有限目录清点 → 分类（旧版视频工程 / galgame / 仅提示词 / 无法确定）→ 问导入或新建，**不覆盖** |
| 无目录 | 提出新建候选（完整路径+命名）→ 等确认后才创建 |
| 意图不能可靠判断 | 先问 |

工具：`python tools/project_workspace.py identify <dir>`（只读分类，不改文件）。

## W2 命名

`YYYYMMDD_<mode>_<slug>_vNN`

- mode ∈ dance / drama / motion_transfer / galgame / image_only
- slug：小写 ASCII 字母数字下划线；不含真实姓名/账号/敏感信息
- 同名存在 → vNN 递增，**永不覆盖**
- 路径确认后整个生命周期固定使用，禁止中途另建随机目录或改名

## W3 确认摘要（首次写入前展示）

```
【项目工作区确认】
项目名称 / 任务模式 / 操作（新建|沿用|导入旧项目）
项目目录（绝对路径） / 版本 vNN
素材来源（用户提供路径 | 对话附件 | 已有项目引用）
本轮生成的目录（按模式裁剪）
不会做的事：不向共享输入目录写项目文件；不自动运行 ComfyUI / tela serve；不覆盖原素材或旧项目
```

用户明确给出路径并要求新建/沿用 = 路径授权；否则必须等确认。**不在路径未定时先写文件。**

## Manifest 合同

每个项目根有且只有一个 `project.manifest.json`（与 Runner 的 `project.json` 是两个文件）：
字段与校验见 `schemas/project-manifest.schema.json`，样例见
`examples/workspace/project-manifest.example.json`；读写统一走
`tools/project_workspace.py`（init / identify / register / status / confirm）。

- `source_inputs[]`：源路径、项目内路径、文件名、媒体类型、大小、SHA-256、角色、是否复制、只读
- `user_confirmations[]`：目录确认、参考权责确认、提示词确认、生成执行授权（时间+内容摘要）
- 状态机：initialized → inputs_indexed → planning → awaiting_confirmation → prompts_ready →
  execution_ready → running → completed（分支：blocked / failed / needs_review）

## 中断与新会话恢复

已有视频工程从 `task next P --json` 重新获取实际阶段合同。recovery_context 为只读投影，不是新产物：优先返回 creative_context 中原样 user_requirements（含原始证据）、task、participation、素材声明，再提供 manifest 历史确认及已登记决策、路线产物路径。声明与文件存在均标明未验证；真实阶段以本次重新检查的 verified/issues/action/platform 为准，不采信历史 current_stage。已运行或疑似活动任务先 status，不重启、不重做、不覆盖。

用户提出新增或修订要求时，先与现有声明核对，将已确认的任务级硬要求及证据写回原有 creative_context.user_requirements（保留唯一来源、不得覆盖不相干要求）；一般偏好与导演取舍留原有适用产物。旧工程未登记要求不等于没有要求。恢复包正文有界；REQUIRES_READ 回读同一工程内的精确文件及字段，真实导演母稿和时间轴仍须读适用范围。不能访问原始上下文时如实报告，不恢复不存在的聊天记录或假造批准。历史授权、已锁定引擎和已完成审核不得被重新解释为当前执行许可；扩大范围、改动授权及实际生成遵循原有合同。

不从共享输入目录或其他工程搜集“历史记忆”，不写第二份恢复台账，不自动访问私人资料层。--metadata-only 不加载恢复正文，不能代替恢复时的实际阅读。

## 共享输入纪律

ComfyUI 的 `input/` 是**运行时交接目录**，不是项目存储：

1. 项目产物（prompts/reports/assets/segments/output/manifest）禁止写入任何共享输入目录。
2. `execution-policy.comfy_input_dir` 是**运行实例的属性**，必须等于该实例的真实 input 目录；
   启动前放探针文件确认实例可见，读不到就快速失败——禁止照抄其他任务的值。
   留空时用**工程目录下的 `input`**（启动器把它作为 `--input-directory` 传给实例，Runner 往同一目录拷素材）。
3. 原素材默认只读；纳入项目时复制进 `inputs/` 或按合同引用，登记源路径与 SHA-256。
4. 恢复只认 `project.manifest.json` + 固定目录，不从共享目录猜文件。

**Tela 引擎不经过 ComfyUI 的 `input/`**：参考图、音频、引导视频以路径直接交给 Tela；路径含非 ASCII 字符时 Runner 复制进任务目录的 `.tela-work/in/`——那是缓存，不是项目存储，随时可删。`comfy_input_dir` 对 Tela 任务不适用，构建配置里不必给。

## 模式裁剪

| 模式 | 设计期必产 | 出片时 |
|---|---|---|
| dance | task/reference-map、knowledge_trace、dance-composition、storyboard、segment-plan、creative-decisions、prompts/ | 追加 PROJECT_SCAFFOLD §2 视频工程骨架 |
| drama | 原文账本、task/drama/drama-plan、prompts/ | 同上 |
| motion_transfer | reverse-engineering/*.json、task/reference-map、master/motion-sequence、master/transfer-plan、prompts/ | 同上 |
| galgame | galgame.json、launcher、assets/、saves/ | 绝不生成 Runner project.json |
| image_only | 图片分析 + 可选 reference map | 不建视频/Galgame 文件 |
