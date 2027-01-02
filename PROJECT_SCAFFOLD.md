# PROJECT_SCAFFOLD —— 新项目骨架（唯一结构说明）

> 入口：`python scripts/h3av.py project create <目录> --template <dance|drama|motion_transfer|galgame> --engine <comfyui|tela>`（用户指定 ComfyUI / 自带 CF 工作流时须显式 `--engine comfyui`；`--engine auto` 仅在用户未指定且接受自动能力路由时使用，落 `PROVISIONAL` 锁需确认）。
> 共享构建器、Runner 与启动脚本由 Skillpack 直接执行，**不复制进工程**。产物职责以 `core/quality/route-units.json` 为唯一机器合同；工作区生命周期见 [PROJECT_WORKSPACE.md](PROJECT_WORKSPACE.md)。

## 1. 项目创建生成什么

`project create` 只建立必要初始化：

- `project.manifest.json`：项目身份、素材登记与用户确认记录（schema 见 `schemas/project-manifest.schema.json`）。
- `prompts/`：实际 H3 提示词（dance / motion_transfer 为 `segNN.md`，drama 为 `jobNN.md`，galgame 为 `sceneNN.md`）。
- 按路线写入 `task/build-config.json`（视频路线构建配置；由 `h3av config generate` 生成/核对）。

不默认生成：公共 Python 脚本副本（`run_all.py`、`task/build.py`、`tools/*.py`）、`NEXT_STEPS.md`、项目级 `AGENTS.md`、`全部提示词合并.md`、固定空目录树、审核请求/报告 Markdown 或重复母稿。

旧项目、旧脚本布局与本轮新骨架不兼容：需要时按当前合同重新组织创作数据，不猜旧目录结构。

## 2. 工程目录与创作产物

```
<project>/
├── project.manifest.json      # 项目身份 / 素材登记 / 用户确认
├── task/director-manuscript.md # 唯一艺术权威（自然语言导演母稿）
├── task/storyboard.json       # dance / MV 最小镜头执行时间轴（storyboard/v2）
├── prompts/                   # 实际 H3 提示词（唯一模型输入）
├── inputs/ 或 reference/      # 实际参考素材（保留原文件名）
├── <路线最小执行 JSON>
│   ├── dance:  task/storyboard.json, task/cuts_manifest.json, task/music-analysis.json,
│   │           task/reference-map.json（含机器可读 creative_direction、表演事件与参考绑定）
│   ├── drama:  task/drama/drama-plan.json（最小执行合同）, task/common/, task/reference-map.json
│   ├── motion_transfer: master/motion-sequence.json, master/transfer-plan.json, task/reference-map.json
│   └── galgame: task/galgame/story-master.json（故事/角色/分支/场景权威）, task/galgame/assets.json
├── task/build-config.json     # 构建配置（AI 编辑源；生成工作流与 project.json 的输入）
├── project.json               # 构建产物（禁止手改；改源后重新运行共享构建器）
├── workflow*.api.json         # 构建产物（ComfyUI 工作流）
├── execution-policy.json      # 构建产物
├── segments/                  # 段产物与音频切片（Runner 写入）
├── output/                    # 最终合并成片与交付物
├── runs/                      # 运行状态与真实执行证据
└── task/reviews/              # 结构化审核证据与最终验收回执（按真实执行生成）
```

补充规则：

- **构建入口**：`h3av build --project <project>` → 共享 `templates/build.py --project-root <project>`。改提示词、分段、图槽或音频后重新运行 `h3av build`，不手改 `project.json` / `workflow*.api.json`。
- **生成入口**：`h3av run --project <project>` → 共享 `runner/run_all.py --project-root <project>`；日志、运行状态、输出都写入当前工程。
- **唯一艺术权威**：`task/director-manuscript.md`（自然语言导演母稿）是艺术设计（构思、表演、镜头意图、动作与剪辑取舍）的唯一权威（见 `core/quality/director-manuscript.md`）；最小执行 JSON 只写时间、ID、资产绑定、真实剪辑操作等执行事实。不新建 `task/master-prompt.md`、`task/episode-master.md`、`task/story-master.md`、`task/transfer-master.md`、`task/user_constraints.md` 或 `reverse-engineering/*.md` 等平行艺术母稿；用户明确要求独立剧本或人工报告时才作为附加成果按需生成。
- **命名**：段提示词 `segNN.md`、Job 提示词 `jobNN.md`、段产物 `S01.mp4…`、音频切片 `s01.mp3…`；`segNN.md` / `jobNN.md` 保留 `## H3 BODY (English only)` 分隔标记。提示词文件路径以 `task/build-config.json` 为准。
- **引擎与启动**：服务/共享 Runner 由 `h3av` 或仓库 `templates/start_gen.ps1`（读取 `H3AV_PROJECT_ROOT`）管理；ComfyUI 模型搜索路径如需任务级覆盖写入工程 `extra_model_paths.yaml`，不依赖全局配置。
- **审核**：日常提示词质量由导演创作闭环自检负责；独立审核按需执行（仅用户要求或明确开启时），实际执行时审核请求动态组装、结构化证据写入 `task/reviews/prompt-review-calls/`；普通 build/preflight 不要求该目录回执作为门禁，不生成 `task/prompt-audit.md` / `task/art-review.md` 默认报告。
- **不生成固定空目录**：需要的素材/输出目录在真实产物写入时创建。

## 3. 路线裁剪

| 路线 | 核心创作权威 | 实际提示词 | 不默认生成 |
|---|---|---|---|
| `dance` / MV | 音乐分析、导演构思、编舞设计、分镜、参考权责 | `prompts/segNN.md` | `master-prompt.md`、合并提示词 |
| `drama` | `task/drama/drama-plan.json`（含完整剧情、台词、表演与分镜） | `prompts/jobNN.md` | `episode-master.md`、固定镜头表 |
| `motion_transfer` | `master/motion-sequence.json`、`master/transfer-plan.json`、`task/reference-map.json` | `prompts/segNN.md` | `transfer-master.md`、`reverse-engineering/*.md` |
| `galgame` | `task/galgame/story-master.json`、`task/galgame/assets.json`、Ren'Py 工程 `game/*.rpy`（`script.rpy` 等）、场景剧本、视觉计划与 `game/images/` | 场景/正文或视觉提示词 | 平行 `story-master.md` 投影；不再交付 `galgame.json`/launcher/HTML |

- 只要提示词、编舞设计或反推证据的任务也遵守相同文件名与权威结构；进入执行路线时通过同一工程合同补齐构建配置，不改名、不迁移。
- 独立交付物（用户明确要求的剧本/文学稿/分析报告）可以按需生成，但不是机器合同或校验依据。
- 推进用 `h3av task advance <project> --json`，单独诊断用 `h3av check --project <project>`。
