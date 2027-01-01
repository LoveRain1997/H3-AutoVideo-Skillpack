# 术语表（canonical terms）

本表是文案用词的唯一权威。新写或改写的文档、错误信息、模板与注释都用「术语」列；「弃用」列不再用于新文本。术语的中文是工作词，英文是它的领域名，两者指同一件事。

| 术语（英文） | 定义 | 弃用 / 禁止 | 强制点 |
|---|---|---|---|
| **中间表示 IR**（intermediate representation） | 只描述「要发生什么」、不绑定执行引擎的结构化产物：`drama-plan.json`、`storyboard.json`、`dance-composition.json`。提示词由它派生，不是它的替代品。 | 把 `prompts/*.md` 当创作源文件；在提示词里补 IR 缺的镜头信息 | `schemas/`、`core/quality/route-units.json` |
| **编译**（lowering） | 从 IR 派生目标产物（逐 Job / 逐 Segment 的 H3 提示词）的过程。编译只做翻译与映射，不改语义。 | 编译期新增动作、换机位、改光向、加道具；把「装不下」在编译期压缩掉 | `skills/h3-multimodal-prompt`、`h3av check --stage prompts` |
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
| **设计权威 / 计划**（design / plan） | 结构化设计 JSON 是导演、剧情、动作、分镜与台词的权威数据；非结构化创作意图只写入该路线已有设计权威，不另立平行母稿。 | 让 AI 同时维护两份表达相同内容的母稿；用母稿覆盖机器字段 | `core/quality/route-units.json`、各路线 schema |
| **参考权责**（reference authority） | 每张参考图对哪个维度有权威（身份 / 服装 / 场景 / 风格），以及禁止从它继承什么。 | 「图 1 是女主」这种不指明维度的说法 | `reference-map.json`、`skills/reference-mapper` |
| **授权模式**（authority mode） | 创作允许偏离参考的程度：`style-locked` / `style-guided` / `free`。 | 把「用户没说」当成默认放权 | `task/style-contract.json`、`check_invention` |

## storyboard 四义消歧

英文单词 `storyboard` 在本仓库指四种不同事物。写作与对话必须带限定词，不得混称；历史文件名与 CLI 命令不因此改名。

| 名称 | 含义 | 本仓库落点 | 不等于 |
|---|---|---|---|
| **Shot Timeline** | 文字镜头设计母稿：每个镜头的时间、景别、机位、动作/状态与承接关系，是提示词与生成单元编译的权威来源 | `task/storyboard.json`（schema `dance-quality-system/schemas/storyboard.schema.json`，现行标识 `"storyboard/v2"`，最小执行字段 `id`/`start`/`end`；旧工程 `"storyboard/v1"` 由 `storyboard.v1.schema.json` 兼容读取） | 不是图片，也不是多格线稿 |
| **Cinematic Storyboard Lineart** | 多格导演分镜线稿：只用于多人复杂调度、遮挡、视角与空间关系难以用文字表达的镜头的视觉辅助，按需启用 | `storyboard-lineart` Skill、`lineart_keyframes` / `storyboard_lineart` 资产与参考权责 | 不冒充真实首帧，不替代 Shot Timeline，不是每片必产 |
| **正式视觉资产（Visual Asset）** | 导演为具体视觉控制目的声明的正式图片资产：身份/场景参考、首尾帧、中间关键帧、Opening Hero、多格专业导演分镜、动作分解宫格 | `tools/asset_requirements.py`、`tools/asset_canvas.py`、`tools/gen_image.py`、`task/reference-map.json` | 经 `assets needs/produce/fulfill` 生产、登记与绑定；不经过预览画布、拼版或用户确认阶段 |
| **Storyboard Review** | 分镜艺术评议：导演/评审对镜头叙事、节奏、构图与可拍性的判断意见 | 会话评审结论或既有审核回执 | 不是新的 JSON 账本，不用评分门槛阻断生成 |

## 使用规则

1. 同一概念只用一个词；同义词只在引用原文或解释英文时出现，并标注「（即 X）」。
2. 新增术语先进本表，再进正文；不要在正文里发明第二套叫法。
3. 本表不改变任何 schema 字段名、代码标识符或文件名；它只约束人读文本与错误信息。
4. 知识来源与历史原文（`references/source-library/`、`references/KNOWLEDGE_CHANGELOG.md`）保留原文，不回改，避免篡改记录与来源；过期的开发计划与审核报告不保留为当前权威（由 Git 历史承载）。
