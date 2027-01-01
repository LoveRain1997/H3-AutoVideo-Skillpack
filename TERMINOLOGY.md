# 术语表（canonical terms）

本表是文案用词的唯一权威。新写或改写的文档、错误信息、模板与注释都用「术语」列；「弃用」列不再用于新文本。术语的中文是工作词，英文是它的领域名，两者指同一件事。

| 术语（英文） | 定义 | 弃用 / 禁止 | 强制点 |
|---|---|---|---|
| **最小执行合同**（minimal execution contract） | 只承载时间轴、生成/剪辑任务、真实承接、参考绑定、资产依赖与执行策略的最小结构化事实（如 `storyboard.json`、`drama-plan.json`）；不是艺术分镜或导演意图的替代品。 | 把执行 JSON 当导演权威；把母稿逐项搬进 JSON；让提示词由 JSON 机械编译而非 AI 直接写作 | `schemas/`、`core/quality/route-units.json`、`core/quality/deliverables.md` |
| **派生**（derivation） | Python 从创作权威与最小执行合同派生工程配置、工作流与引擎输入（如 `project.json`、`build-config`、上下文索引）的确定性过程。 | 派生过程新增动作、换机位、改光向、加道具，或代替 AI 编写/改写原生提示词 | `skills/h3-multimodal-prompt`、`templates/build.py`、`h3av check --stage prompts` |
| **合同**（contract） | 前置条件、后置条件、不变量与产物清单的组合；回答「这次交付合不合法」。 | ~~契约~~（同义混用，不再用于新文本） | `core/quality/route-units.json`、`core/quality/deliverables.md`、能力合同 |
| **静态检查**（static check） | 不运行产物、只读文件就能判定的规则：存在性、数量、命名、JSON/Schema、时间码、标签、重复。 | 把审美判断写成 `ERROR`；把「格式 PASS」说成「阶段 PASS」 | `h3av check`、`tools/h3_rules/` |
| **门禁**（gate） | 阶段交付边界上的阻断点，只有三个：`design` / `prompts` / `final`。门禁 = 静态检查 + 回执，不是单个脚本。 | 把任意检查都叫「门禁」；用 prose 代替回执 | `task/gate-status.json`、`h3av build/run` 前置检查 |
| **回执**（receipt） | 机器可读、可被脚本复核的证据文件或结构化记录：`gate-status.json`、`reading-receipt.json`、`reviews/receipt.json`、`reviews/prompt-review-calls/*.json`。 | 用正文里的「已读过 / 已审过」当证据；默认再写一份报告 Markdown | `core/quality/*` 与对应 schema |
| **来源凭证**（provenance） | 从产物回溯到输入、版本、步骤的可复算链：SHA256、digest、manifest、参数快照。 | 把日志当凭证；手写哈希 | `audit-basis` / 独立审核请求的 digest、`PACKAGE_MANIFEST.json`、`parameter-snapshot.json` |
| **幂等**（idempotent） | 同一操作重复执行，结果与执行一次相同；重跑不产生第二份真相。 | 「再跑一次会覆盖，所以算幂等」这类口头承诺 | `h3av init`、`inject_audio_drive.py`、共享 `templates/build.py` |
| **可复现**（reproducible） | 相同输入、环境、指令能重建相同的计划与提示词字节；不承诺扩散采样逐像素一致。 | 承诺「同 prompt 同视频」；用记忆代替锁定版本 | `PACKAGE_MANIFEST.json`、`VERSION.json`、`parameter-snapshot.json` |
| **能力请求 / 能力解析**（capability request / resolution） | 导演只声明要什么能力、硬/偏好/可选、输入与产物；解析器对已登记实现返回 `satisfied / degraded / blocked / unknown / needs_confirmation`。 | 导演文件里写节点名、模板名、模型参数；把 `unknown` 当 `satisfied` | `task/capability-requests.json` → `capability-resolution.json`（DICI） |
| **准入**（admission） | 执行前对「这次能不能起生成」的拦截：引擎门、硬件门、权重门、模板门、入口守卫。它发生在产物落盘之后、任务提交之前。 | 把准入说成「静态检查」；只在 CLI 外壳上拦、允许工程内脚本绕过 | `runner/run_all.py --check`、`engine_retire_gate.enforce()` |
| **视觉回归**（visual regression） | 用一组已批准的基准帧对比新产物，差异超过阈值即拦截。查「看起来变了没有」，不查结构对不对。 | 用「审片 receipt」冒充差异比对 | **尚未实现**（缺口，见根 `README.md` 的待办讨论） |
| **Scene / Shot / Job / Segment** | Scene = 戏剧场景，时间轴是唯一事件权威；Shot = 导演镜头；Job = 生成任务，短剧只覆盖一个 Shot，舞蹈可覆盖多个 Shot；Segment = 舞蹈的音乐与音频切段。 | 把 Job 边界当剪辑点；把 Segment 当 Shot；用 Job 数推镜头数 | `drama-plan-v2`、`storyboard.json`、`build-config.json` |
| **导演母稿 / 最小执行合同**（director manuscript / execution contract） | `task/director-manuscript.md` 是整片创意、剧情表达、动作、表演、摄影与剪辑的唯一艺术权威；最小执行合同只记录其执行层事实，不再复制一套艺术正文。 | 让 AI 同时维护两份表达相同艺术的母稿；用工程 JSON 覆盖母稿；普通创作被要求填写艺术 JSON | `core/quality/director-manuscript.md`、`core/quality/route-units.json`、各路线最小执行 Schema |
| **参考权责**（reference authority） | 每张参考图对哪个维度有权威（身份 / 服装 / 场景 / 风格），以及禁止从它继承什么。 | 「图 1 是女主」这种不指明维度的说法 | `reference-map.json`、`skills/reference-mapper` |
| **授权模式**（authority mode） | 创作允许偏离参考的程度：`style-locked` / `style-guided` / `free`。 | 把「用户没说」当成默认放权 | `task/style-contract.json`、`check_invention` |

## storyboard 四义消歧

英文单词 `storyboard` 在本仓库指四种不同事物。写作与对话必须带限定词，不得混称；历史文件名与 CLI 命令不因此改名。

| 名称 | 含义 | 本仓库落点 | 不等于 |
|---|---|---|---|
| **Shot 执行时间轴**（Shot Timeline） | 镜头时间、生成单元、真实承接与资产依赖的最小执行时间轴；镜头艺术设计（看什么、为何切、如何运动）写在 `director-manuscript.md` | `task/storyboard.json`（schema `dance-quality-system/schemas/storyboard.schema.json`，现行标识 `"storyboard/v2"`，最小执行字段 `id`/`start`/`end`；旧工程 `"storyboard/v1"` 由 `storyboard.v1.schema.json` 兼容读取） | 不是图片，不是多格线稿，不是艺术分镜权威 |
| **Cinematic Storyboard Lineart** | 多格导演分镜线稿：只用于多人复杂调度、遮挡、视角与空间关系难以用文字表达的镜头的视觉辅助，按需启用 | `storyboard-lineart` Skill、`lineart_keyframes` / `storyboard_lineart` 资产与参考权责 | 不冒充真实首帧，不替代 Shot Timeline，不是每片必产 |
| **正式视觉资产（Visual Asset）** | 导演为具体视觉控制目的声明的正式图片资产：身份/场景参考、首尾帧、中间关键帧、Opening Hero、多格专业导演分镜、动作分解宫格 | `tools/asset_requirements.py`、`tools/asset_canvas.py`、`tools/gen_image.py`、`task/reference-map.json` | 经 `assets needs/produce/fulfill` 生产、登记与绑定；不经过预览画布、拼版或用户确认阶段 |
| **Storyboard Review** | 分镜艺术评议：导演/评审对镜头叙事、节奏、构图与可拍性的判断意见 | 会话评审结论或既有审核回执 | 不是新的 JSON 账本，不用评分门槛阻断生成 |

## 使用规则

1. 同一概念只用一个词；同义词只在引用原文或解释英文时出现，并标注「（即 X）」。
2. 新增术语先进本表，再进正文；不要在正文里发明第二套叫法。
3. 本表不改变任何 schema 字段名、代码标识符或文件名；它只约束人读文本与错误信息。
4. 知识来源与历史原文（`references/source-library/` 等）保留原文，不回改，避免篡改记录与来源；过期的开发计划、变更记录与审核报告不保留为当前权威（由 Git 历史承载）。
