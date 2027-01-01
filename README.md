# H3 AutoVideo Skillpack

**面向 MiniMax H3 的 AI 导演、分镜设计与自动化视频创作工具链**

从一句创意、一张人物图、一首歌、一个剧本或一段参考视频出发，让 AI 完成素材分析、导演设计、镜头规划、H3 提示词、工程构建、实际生成与成片交付。

不仅是提示词模板，也不是把视频机械切成固定长度的批量生成脚本。Skillpack 将专业导演知识、正式视觉资产登记与参考绑定和 ComfyUI / Tela 执行能力连接起来：**AI 负责创作判断，CLI 负责可确定的工程事务。**

[创作能力](#创作能力) · [快速开始](#快速开始) · [翻拍与动作迁移](#翻拍与动作迁移) · [分镜与连续镜头](#分镜与连续镜头) · [使用示例](#使用示例) · [生成引擎](#生成引擎) · [使用许可](#使用许可)

> 不会 ComfyUI、不懂节点、不会写 H3 提示词，也可以先让 AI 完成设计。只有需要实际出片时，才准备本机生成环境。

## 创作能力

| 想做什么 | 提供什么 | 能交付什么 |
| --- | --- | --- |
| **原创舞蹈 / 音乐 MV** | 人物图、音乐、歌词、创意 | 音乐结构分析、完整编舞、表演与拍点设计、摄影剪辑、分镜、H3 提示词与视频 |
| **影视短剧** | 剧本、小说、故事梗概、人物与场景 | 剧情、人物关系、表演调度、分镜、对白与声音设计、提示词与成片 |
| **视频翻拍 / 重制** | 原参考视频、目标人物、场景与修改要求 | 原片反推、逐镜重设计、关键帧与分镜规划、详细 H3 提示词、新版成片 |
| **动作迁移** | 一个或多个动作参考视频、目标人物图 | 原动作与节奏分析、角色映射、参考视频条件绑定、迁移提示词与结果 |
| **Galgame / 视觉小说** | 小说、角色、剧情与世界观 | 剧情分支、立绘与 CG 规划、可本地运行的互动小说工程 |
| **故事开发** | 一句话灵感、世界观、已有原文 | 故事、人物、情节、剧本与改编设计，可不创建视频工程 |
| **图片与视觉资产** | 人物图、场景图、构图或设计要求 | 角色与场景设计、参考素材权责、按需多格专业导演分镜及显式视觉资产 |
| **音乐与声音设计** | 歌词、音乐、声音事件、音色参考 | 音乐创作/分析、对白与声音路线设计；实际制作取决于已验证能力与授权 |

以上是面向用户的创作入口，不代表每种业务都设立一种视频工程模板。底层视频工程使用 `dance`、`drama`、`motion_transfer`；Galgame 独立运行。故事、图片、音乐可以单独交付，也可以服务于同一作品。详见 [路线与交付边界](AGENT_ROUTE_GUIDE.md)。

### 为什么使用 Skillpack？

- **从整部作品出发。** AI 先理解音乐、故事、人物和目标，再确定分镜、动作、表演、运镜与剪辑，不把每段当成互不关联的独立视频。
- **真实参考权责。** 人物图负责身份与外观，场景图负责世界；多格 Cinematic Storyboard Lineart 只在显式选中时提供 Camera/Blocking/Composition/Temporal layout/Continuity 五类规划，鞋服等外观仍归身份/服装参考；视频和音频各自承担被授权的维度，不让模型自行混淆。
- **视觉资产按需生产。** 默认以完整导演文字设计推进；只有导演主动决定的正式视觉资产（首尾帧、中间关键帧、Opening Hero、多格专业导演分镜、动作分解宫格）才通过通用图片能力生成、登记与绑定；不为每个 Shot 默认生图，没有预览画布、二次拼版或用户确认阶段。
- **按镜头组织生成。** 镜头、Job、引擎内部窗口分离；需要短镜头、真实状态接力或连续长镜头时使用不同策略。
- **按需读取专业知识。** 导演、编舞、摄影、表演、声音和剪辑知识随任务披露，不强制每次全文加载知识库，也不强制固定审美公式。
- **自动化工程。** 引擎能力发现、参数编译、参考绑定、依赖与格式检查、生成调度、日志及失败恢复由确定性脚本承担，AI 不手工重复维护派生文件。

## 快速开始

### 1. 下载仓库

在本机准备 Git 和 Python。实际 Python 兼容范围以 `compat` 输出为准。

```bash
git clone https://github.com/LoveRain1997/H3-AutoVideo-Skillpack.git
cd H3-AutoVideo-Skillpack
python scripts/h3av.py init
python scripts/h3av.py doctor
```

也可以使用 GitHub 的 **Code → Download ZIP** 下载完整仓库。系统使用 `python3` 时相应替换命令。初始化只准备用户空间，不等于下载安装视频模型。

### 2. 让 AI 读取仓库

推荐使用能读取本地目录、编辑文件及执行终端命令的 AI Agent，例如 Codex、Claude Code、Cursor、Gemini CLI、DeepSeek Harness（DSH）。

在 AI 宿主中打开完整 Skillpack 目录，或授予源仓库和独立作品工程目录的访问权限，然后发送：

```text
请使用 H3 AutoVideo Skillpack 完成我的创作。
先读取根 SKILL.md，按实际需求选择导演路线与交付范围。
已有工程先 inspect；日常推进使用 task advance，按返回的任务上下文
查阅适用的专业原文，完成导演设计、提示词、审核及工程准备。
只询问真正影响创作或执行授权的事项，技术配置与机械操作由 CLI 完成。
```

| 使用环境 | 接入方式 |
| --- | --- |
| Codex / Claude Code / Cursor / Gemini CLI | 直接打开完整仓库；独立工作区可用 `host attach` 创建轻量导航桥 |
| 任意支持标准 Skill 目录的宿主 / 指定目录 | `python scripts/h3av.py install --target <宿主的 skills 目录>`（把根与子 Skill 以标准 `SKILL.md` 卡片 + `SKILLPACK_ROOT` 标记复制到目标目录，安装后重启宿主；保留完整权威源仓库，不覆盖已有文件） |
| 普通聊天 AI | 可协助分析素材、创作方案和提示词；没有本地文件及终端权限时，不能代替本机执行 |

宿主适配不是必需的第二套框架。详见 [宿主接入](references/HOST_ADAPTERS.md)。

### 3. 告诉 AI 你的目标

直接描述想要的作品，附上已有素材，明确哪些内容必须保留、哪些可以创新，以及希望交付到哪一步。

| 交付范围 | 含义 |
| --- | --- |
| `design_only` | 仅故事、导演或设计成果 |
| `prompts` | 完整设计及适用的 H3 提示词 |
| `build` | 编译可运行视频工程，不启动视频生成 |
| `generate` | 准备完整生成链；实际视频提交仍需用户授权 |

仅设计或提示词不要求事先下载模型或启动生成引擎。创建工程只是准备骨架，不会自动替你构思作品。

### 4. 需要出片时再准备引擎

AI 应根据本机实际运行程序、显卡、权重与工作流判断可用能力。引擎在视频执行设计前正式锁定，不静默切换。若希望使用另一引擎，需要新建对应工程并重新适配创作素材与设计。

```bash
python scripts/h3av.py doctor --capability video    # 本机现状（只读；未初始化也是 0）
python scripts/h3av.py setup --capability video     # 给缺失项与安装建议，不下载
```

- [ComfyUI 安装与工作流指南](COMFYUI_SETUP_GUIDE.md)
- [Tela 原生推理指南](TELA_SETUP_GUIDE.md)

### 5. 自动推进工程

以新建翻拍提示词工程为例（也适用于动作迁移）：

```bash
python scripts/h3av.py project create ./my-remake --template motion_transfer --scope prompts --engine auto
python scripts/h3av.py task advance ./my-remake --json
```

`task advance` 一次完成设计事务、派生、阶段检查和下一步导航。默认只给来源路径，使用 `--details` 展开。独立文字审核按需调用，最终验收见[审核政策](REVIEW_POLICY.md)。

上例只交付提示词，到该范围即停止。实际需要出片时，先由用户明确确认扩大交付范围至 `generate`，或新建该范围的工程，再完成对应的准备、正式资产补齐与预检；获得视频生成授权后才运行：

```bash
python scripts/h3av.py project run "./my-remake"
```

Galgame 使用独立入口，不调用此视频 Runner。完整操作见 [USAGE.md](USAGE.md)。

## 翻拍与动作迁移

**翻拍不是更长、更详细的动作迁移提示词。两者由不同的创作目标决定。**

| 比较 | 严格动作迁移 | 翻拍 / 重制 |
| --- | --- | --- |
| 创作目标 | 保留源动作、镜头、节奏和剪辑，只换人物、背景或风格 | 参考原视频重新拍一版，可改变动作、表情、机位、分镜、剪辑与叙事表达 |
| 源视频作用 | 经验证的动作及指定镜头行为参考 | 分析证据，或按需用于个别镜头的参考 |
| H3 提示词 | 使用现有经过调试的严格迁移结构，普通迁移不反复复述完整动作时间轴 | 按 Shot 写详细时间码、动作、表情、摄影、切镜与修改意图 |
| 人物与场景 | 按目标图及参考权责绑定，不默认继承源人物与服装 | 可重新设计角色与世界，按目标资产锁定 |
| 分镜 | 忠实记录源镜头与运动关系 | 以真实源镜头为基线，明确保留、删除、修改或新增的目标镜头 |
| 验收 | 重点检查源动作、身体力学、节奏、身份及承接 | 重点检查新版表演、分镜、身份、镜头语言、节拍与修改目标 |

### 翻拍如何完成

1. **完整反推原片。** 对全部源视频取证，核对镜头边界、人物位置、动作过程、表演、机位、运镜、剪辑和声音关系。区分真实观察与推测，不能只分析开头。
2. **确定继承与改写。** 明确哪些动作、音乐节奏、构图、镜头和场景保持，哪些需要重新设计。
3. **建立视觉分镜（按需）。** 通过源片真实抽帧建立摄影证据；只在导演显式选中复杂调度序列时转成 Cinematic Storyboard 多格专业导演分镜，默认不生成全片线稿、单张姿势图或服装设计稿。
4. **逐镜编写 H3 提示词。** 使用现有 H3 多模态提示词规范，明确目标镜头的时间、表演、动作、摄影与参考权责，按最终生成单元编译。
5. **生成与复核。** 按引擎的真实能力选择文字、图片、关键帧或局部视频参考；经过适用审核与预检后生成，根据实际结果检查并局部修正。

原片默认是创作分析证据，不是必须全程绑定的 `<Video 1>`。翻拍不能套用严格动作迁移的“原动作禁止增删”语义。

已有的 [video-reverse](skills/video-reverse/SKILL.md) 负责相关创作入口；严格动作迁移沿用 [既有提示词模板 §6B](skills/video-reverse/references/segmentation-and-prompts.md)，翻拍使用 [H3 多模态逐镜创作规范](skills/h3-multimodal-prompt/SKILL.md)。二者不新增独立 Runner、工程模板或平行提示词体系。

当参考视频并不进入最终工程、只是供创作者借鉴时，也可以按成片目标选择 `dance` 或 `drama`，而不是机械要求 `motion_transfer`。

## 分镜与连续镜头

### 三层视觉分镜

| 层 | 作用 |
| --- | --- |
| 多格专业导演分镜（Cinematic Storyboard Lineart） | 仅在导演显式 `lineart_keyframes` 时生成：原创依导演计划，翻拍依选中源帧；同一 Job 至少 2 个有序 Panel 的中性人体代理分镜，逐格写 Shot/时间/景别/机位/运镜/人物/调度/动作/承接，并标注摄影机路径（红色）、人物路径（蓝色）、目标站位（绿色）与遮挡/视线（虚线）；不画服装/发型/鞋履/时装稿或单张姿势图；默认 960×540，不超分 |
| 真实画面锚点 | 按需准备人物/场景参考、关键帧重绘、动作时刻静帧、首尾状态；不把线稿冒充真实关键帧 |
| H3 条件输入 | 根据参考映射编译最终输入槽；只有显式写入 `reference-map.json` 的多格 Cinematic Storyboard 才按 `cinematic multi-panel storyboard and camera-blocking reference only` 仅作 Camera/Blocking/Composition/Temporal layout/Continuity 软参考；未绑定不进入模型；不是首帧；身份、鞋服、场景、硬首尾帧与 Opening Hero 仍有独立权责 |

多格专业导演分镜与动作分解宫格本身就是完整的视觉规划资产：经通用 `assets needs → assets produce → assets fulfill` 生成、登记并绑定，不做二次拼版，不生成总览展示板；普通镜头无图片需求时不生成图片、不产生预览目录或预览回执。用户可提出修改意见，AI 返修受影响资产；用户不查看任何图片也不影响生产推进；视频生成授权独立于图片生产授权。

正式图片资产依本机已验证且可用的图片能力执行，当前默认 ComfyUI + Qwen2.1；指定 Tela H3-Image 时须单独核实。禁止宿主云端生图、远程图片生成 API、子代理绕过与本地不可用时自动云端回退；本地不可用时保留阻塞/待执行状态。详见 [分镜线稿 Skill](skills/storyboard-lineart/SKILL.md) 与 [图片能力及权限](IMAGE_GEN.md)。

### 镜头、生成 Job 与时间窗口

一个影视镜头（Shot）不等于一个生成 Job，也不等于一个引擎内部采样窗口。导演根据作品决定镜头长度、剪辑节奏与连续关系：

- **独立短镜头**：按动作、音乐节拍、反应、表演或剪辑需要选择，可以是约 5–6 秒的独立生成单元，也可以更短或更长；不是强制时长。
- **不同机位的状态接力**：剪辑不代表人物状态重置。需要承接时，根据参考权责使用真实上游画面、状态资产或适用的引导机制。
- **同机位连续长镜头**：有真实连续需求才使用合适的窗口化或跨 Job 延续，不强制所有作品追求一镜到底。

| 连续机制 | 实际含义 |
| --- | --- |
| Tela `windowed_long_video` | 同一 Job 内部窗口化；AI 写完整单 Shot 正文，构建器按实际窗口编译局部提示词 |
| Tela `tela_extend` | 符合条件时使用前一 Job 真实媒体尾部作为后续前缀 |
| ComfyUI `addguide_chain` | 符合工作流条件时将前一 Job 的真实视频尾部用于后续视频条件 |
| Runtime references | 按导演声明的时刻及参考权责，提取实际视频帧作为后续参考 |

这些不是跨 Job 同步 AV latent 延续，也不是无条件无缝衔接保证。能否使用取决于引擎版本、工作流接线、资源与项目能力检查。详见 [连续生成能力合同](references/generation-continuity-policy.md)。

## 使用示例

以下内容可以直接发给 AI，按需替换素材与交付范围；不是直接提交给 H3 的底层提示词。

### 原创舞蹈 MV

```text
用我提供的人物图和音乐设计一支完整原创 MV。
根据这首音乐的节奏、情绪与段落重新编舞，
自然表达人物魅力，按需要设计构图、运镜、长短镜头和转场。
先完成整曲设计与视觉分镜，再编写 H3 提示词。
人物、服装和场景按参考权责保持一致，生成前先完成预检。
```

### 30 秒影视短剧

```text
原创一集 30 秒的搞笑短剧，剧情有明确的因果和自然的喜剧反应。
先完成剧本、角色、表演、对话节奏、声音与分镜设计；
按真实镜头需求安排生成单元，确保台词说完整、
跨镜头状态连续，必要时规划真实入点与出点参考。
交付导演设计和完整提示词，确认后再生成。
```

### 参考视频翻拍（可改变原片）

```text
参考我提供的视频翻拍一版，保留我指定的节奏和表现重点。
先完整分析原片的镜头、动作、表情、构图、运镜和剪辑。
使用我提供的新人物与场景，重新设计需要修改的镜头、
动作和表演；保留的部分按原片证据处理。
做出逐镜分镜设计及按需的关键帧，再编写详细 H3 提示词。
源视频不必作为全程视频条件，只对确有需要的镜头使用。
输出可以逐镜调整并重新生成的工程。
```

### 严格动作迁移（不改原动作）

```text
把提供的参考视频动作迁移到新的目标角色。
保留原片动作、节奏、镜头、剪辑和结束状态，只更换角色外观。
先完整分析所有源视频并统一角色映射。
按已有严格迁移模板和真实参考权责写提示词，
不把原片演员的脸、衣服或背景错误继承给目标角色。
明确视频引导路径是否可用；不可用时说明重构损失。
```

### Galgame 或故事开发

```text
把我提供的故事制作成有真实选择后果的视觉小说。
先完成完整故事、角色关系和分支，再设计立绘、背景与 CG。
先验证分支、阅读和存档流程，再按需制作正式资产。
```

只想写故事时，明确“只输出故事/剧本，不建视频工程、不生成”。更多启动范例见 [用户提示词模板](USER_PROMPT_TEMPLATES.md)。

## 生成引擎

| 能力 | ComfyUI | Tela |
| --- | --- | --- |
| 执行方式 | 已验证的 API 节点工作流 | 原生推理程序及包内 Tela 模板 |
| 适用场景 | 复杂工作流、自定义节点、特定参考输入 | 满足硬件及程序条件的原生 H3 执行 |
| 当前单 Job / 单窗参考上限 | 本包当前 ComfyUI 工作流 15 秒 | 普通短片段 124 帧以内可用 `single_pass`；连续长镜头由导演显式选择 `windowed_long_video` 窗口化生成（651 帧为引擎单次采样边界，不是导演切镜上限；真实硬切优先独立镜头素材生成再剪辑） |
| 连续视频 | 符合条件时使用 AddGuide | 符合条件时使用窗口化或跨 Job Extend |
| 视频引导 | 真实可达的加载及 `ref_videos` 接线 | 原生视频参考槽 |
| 准备文档 | [ComfyUI 指南](COMFYUI_SETUP_GUIDE.md) | [Tela 指南](TELA_SETUP_GUIDE.md) |

能力满足时自动路由可优先 Tela；并不代表所有显卡、工作流、参考模式和模型组合都已经真实验证。默认 ComfyUI 动作参考加载路径可能处于 bypass，必须实际启用、接线并通过预检，不能仅凭节点存在宣称可用。

时长以 [引擎限制实现](tools/engine_limits.py) 和实际能力为准，不将最大时长当成导演拆镜规则。参考槽、音频直驱、LoRA、分辨率、帧率和首尾帧也以当前工程环境为准。

```bash
python scripts/h3av.py engines scan
python scripts/h3av.py tela capabilities
python scripts/h3av.py capability list
```

## 质量检查与交付

视频创作通常经过：作品设计 → 镜头与参考决策 → 提示词 → 工程编译和预检 → 按需正式视觉资产补齐与真实执行 → 合成和成片验收。具体顺序以工程阶段合同为准，不将这张概念流程当成固定脚本。

| 层次 | 负责什么 |
| --- | --- |
| 主导演 | 故事、表演、编舞、摄影、声音、提示词及创作自查 |
| 独立艺术审核 | 按适用路线独立核对设计、提示词对齐、分镜、表演与参考权责；舞蹈及短剧正式编译与生成前须满足审核合同 |
| CLI 技术检查 | Schema、时间码、引用、文件、能力、指纹、配置和运行证据 |
| 真实成片检查 | 实际画面与声音、人物身份、动作连续性、交付物一致性及最终验收 |

仅技术检查通过不代表艺术质量通过；生成与合成结束也不等于最终成片验收。最终交付须有有效成片验收回执或用户明确授权跳过。具体阻断、独立证据及复审规则以 [REVIEW_POLICY.md](REVIEW_POLICY.md) 为准。

### 典型工程产物

| 路径 | 用途 |
| --- | --- |
| `task/` | 导演设计、参考权责、能力合同、执行配置及必要检查证据 |
| `reverse-engineering/<source_id>.json` | 参考视频路线的逐来源结构化反推证据 |
| `master/motion-sequence.json`、`master/transfer-plan.json` | 动作迁移/翻拍的序列与统一导演设计权威 |
| `prompts/` | 每个生成单元的正式 H3 提示词 |
| `assets/` | 正式视觉资产、候选与资产登记 manifest（没有预览目录） |
| `project.json` | 编译后的运行配置 |
| `segments/`、`output/` | 视频段落及成片等交付物 |
| `runs/`、`run.log` | 必要运行、归档及错误证据 |

不同交付范围和路线所需产物不同，不默认写重复管理报告、提示词汇总文档或平行导演母稿。以 [正式产物合同](core/quality/route-units.json) 及 [工程规范](PROJECT_SCAFFOLD.md) 为准。

## 常用命令

以下在完整 Skillpack 根目录执行，将 P 替换为你的工程目录。

| 操作 | 命令 |
| --- | --- |
| 环境检查 | `python scripts/h3av.py doctor` |
| 查看版本兼容 | `python scripts/h3av.py compat` |
| 检查已有工程 | `python scripts/h3av.py inspect --project P` |
| 查看状态与生效 Skill 来源 | `python scripts/h3av.py status`（`skill-source` 列出发现的来源） |
| 推进创作与工程准备 | `python scripts/h3av.py task advance P --json` |
| 只读查询下一步 | `python scripts/h3av.py task next P --json --brief` |
| 写词前核对生成能力 | `python scripts/h3av.py capability render-plan --project P` |
| 查看工程准备计划 | `python scripts/h3av.py project prepare P --plan` |
| 确定性编译派生产物 | `python scripts/h3av.py compile --project P --target segment-plan`（或 drama-job-contexts / galgame-visual-plan） |
| 非生成执行预检 | `python scripts/h3av.py run --project P --preflight-only` |
| 查看执行测量摘要 | `python scripts/h3av.py metrics --project P` |
| 授权后执行完整视频工程 | `python scripts/h3av.py project run P` |
| 查看任务状态与日志 | `python scripts/h3av.py task status P` / `python scripts/h3av.py task logs P` |
| 重跑指定段 | `python scripts/h3av.py task rerun P --segments S01,S03` |
| 最终阶段检查 | `python scripts/h3av.py check --project P --stage final` |
| 备份工程 | `python scripts/h3av.py project backup P` |

非交互 Windows 长任务可由公共 CLI 独立后台运行；恢复前先读任务状态、日志和实际产物，避免重复提交。详细参数见 [USAGE.md](USAGE.md) 与各子命令 `--help`。

## 常见问题

**普通用户需要学习 H3 或 ComfyUI 吗？** 不需要先学习底层节点。提供创作需求即可开始设计，但实际出片仍需符合条件的本地环境和执行权限。

**翻拍和动作迁移能混用吗？** 可以在翻拍项目中局部参考源动作或视频，但总导演目标仍是翻拍，不套用整片严格迁移的禁止改动规则。

**为什么成片可能出现串脸、动作漂移或衔接失败？** H3 是生成式模型，参考条件与提示词不能保证逐帧完全一致。Skillpack 提供明确权责、正式资产参考、审核及修复机制，但不承诺百分之百复现、零返工或所有硬件通用。

**失败后是否需要重新生成全片？** 通常不需要。Runner 依据实际 Job 指纹、输入与依赖记录判断可复用范围；修改上游参考或设计时需要同步核对其受影响镜头。

**私人素材和经验如何管理？** 用户空间默认在 `~/.h3-autovideo`（可由 `H3AV_HOME` 指定）；可用 `private status` 查看私人创作库位置与权限。项目专属素材保留在独立工程，保存经验需明确授权。不要把私人素材、密钥和生成日志提交到 Skillpack 仓库。

## 文档导航

| 想了解 | 从这里开始 |
| --- | --- |
| AI 创作总入口 | [SKILL.md](SKILL.md) / [业务路线](AGENT_ROUTE_GUIDE.md) |
| 用户启动与交付 | [用户提示词模板](USER_PROMPT_TEMPLATES.md) / [用户输入指南](USER_INPUT_GUIDE.md) |
| 原创 MV | [舞蹈导演](skills/dance-director/SKILL.md) |
| 短剧 | [短剧导演](skills/drama-director/SKILL.md) / [声音导演](skills/drama-director/references/audio-direction.md) |
| 翻拍与动作迁移 | [视频反推](skills/video-reverse/SKILL.md) / [H3 多模态提示词](skills/h3-multimodal-prompt/SKILL.md) |
| 分镜与图片 | [多格专业导演分镜](skills/storyboard-lineart/SKILL.md) / [图片能力](IMAGE_GEN.md) |
| Galgame | [视觉小说指南](GALGAME_MODE.md) |
| 工程操作与排错 | [USAGE.md](USAGE.md) / [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| 项目开发与技术架构 | [项目设计纲领](PROJECT_PRINCIPLES.md) / [能力抽象](core/abstraction/README.md) / [质量系统](core/quality/README.md) |
| 版本和兼容 | [VERSION.json](VERSION.json) |

## 更新与验证

Git 用户在仓库根目录执行：

```bash
git pull --ff-only
python scripts/h3av.py doctor
```

ZIP 用户更新完整解压目录。用 `install --target` 装过卡片的用户重新运行同一命令并核对冲突，保留自定义文件。升级已有作品前先备份并停止活动任务；恢复时先 inspect，再按当前合同推进，不用旧回执冒充当前审核通过，不擅自切换原引擎。

开发者须按 [AGENTS.md](AGENTS.md) 检查测试和分发清单。离线测试、真实模型执行和成片质量是三类不同证据。本仓库持续开发，请以当前提交的 [Actions](https://github.com/LoveRain1997/H3-AutoVideo-Skillpack/actions)、实际环境和具体工程回执判断验证状态，不将功能登记等同于已完成实机验收。

问题反馈：[GitHub Issues](https://github.com/LoveRain1997/H3-AutoVideo-Skillpack/issues)。建议提供版本、AI 宿主、操作系统、GPU、生成引擎版本、复现步骤与必要日志；请勿提交私人素材及凭据。

## 使用许可

本项目原创且有权授权的材料采用 [Free Use and No-Paid-Redistribution License v1.0](LICENSE)。

- 允许免费使用、学习、修改、Fork、免费分享与分发，并按许可证保留版权和许可声明。
- 允许商业创作、企业内部使用，以及合法出售或变现用工具制作的独立作品。
- 未经权利人书面授权，不得出售、付费分发、设置付费访问或将 Skillpack 本身作为收费功能；真正独立的服务等例外以 LICENSE 为准。
- 第三方 Skill、代码、模型、素材和相关内容继续遵循各自适用许可证，原有授权权利不因本项目许可证被取消。用户须拥有使用输入素材及创作结果所需权限。

本项目与 [ComfyUI](https://github.com/Comfy-Org/ComfyUI)、[Tela](https://github.com/sfumato-ai/tela) 等相关项目独立，不是其官方发行版。完整授权条款以根目录 [LICENSE](LICENSE) 为准。
