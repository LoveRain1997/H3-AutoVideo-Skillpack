# H3 AutoVideo Skillpack

**面向 MiniMax H3 的 AI 导演与自动化视频创作工具链**

从一句创意、一张人物图、一首音乐或一份剧本出发，让 AI 完成创作分析、导演设计、提示词编写、生成工程配置与任务执行，按需交付故事、提示词、可运行工程或实际成片。

[快速开始](#快速开始) · [创作能力](#创作能力) · [使用示例](#使用示例) · [生成引擎](#生成引擎) · [常见问题](#常见问题) · [文档导航](#文档导航)

[![Version](https://img.shields.io/badge/version-VERSION.json-blue)](VERSION.json) [![Engine](https://img.shields.io/badge/engine-ComfyUI%20%7C%20Tela-555555)](#生成引擎) [![Interface](https://img.shields.io/badge/interface-AI%20Agent%20%2B%20CLI-555555)](#快速开始)

> **你负责想要什么作品，AI 负责研究如何实现。** 不需要先学习 H3 提示词语法、手写 JSON、填写节点编号或研究采样参数。

## 这是什么？

H3 AutoVideo Skillpack 是供 AI Agent 使用的专业创作技能包，包含导演知识、创作流程、工作流分析、能力解析、工程模板、检查工具和生成 Runner。

它不是一个新的视频模型，也不是独立的视频生成客户端或 ComfyUI 插件。AI 使用本仓库完成创作与工程设计，ComfyUI 或 Tela 负责实际推理，Runner 负责提交任务、监控进度、取回结果及后续处理。

| 如果你想…… | 可以做到哪一步 |
| --- | --- |
| 只有创意，暂时不准备生成视频 | 发展故事、设计人物与情节、编写剧本 |
| 已有图片、音乐或参考视频 | 整体设计、分段规划、H3 提示词 |
| 想在本机生成视频 | 检查环境、建立工程、生成配置、提交任务、合成视频 |
| 想制作可交互的视觉小说 | 设计剧情分支、角色和 CG，生成独立运行的 Galgame 工程 |

只做创作与提示词时，不需要安装视频模型或启动生成引擎。实际生成需要可用的推理环境、对应模型以及 AI 的执行权限。

## 创作能力

| 业务 | 适合的素材 | AI 负责的工作 | 交付内容 |
| --- | --- | --- | --- |
| **舞蹈 MV** | 人物图、音乐、歌词、场景图 | 音乐结构、整曲编舞、动作衔接、表演、摄影与剪辑设计 | 完整舞蹈方案、逐段提示词、生成工程及视频 |
| **影视短剧** | 小说、剧本、人物和场景素材 | 剧情拆解、人物关系、表演调度、镜头、台词、声音与字幕设计 | 整集导演方案、资产计划、逐 Job 提示词、视频 |
| **动作迁移** | 一个或多个源视频、目标人物参考图 | 完整反推源视频、联合分析、动作顺序与节奏还原、目标角色适配 | 反推记录、统一迁移方案、提示词及视频 |
| **Galgame / 视觉小说** | 故事、人物、世界观、小说 | 剧情发展、分支逻辑、角色立绘与 CG 规划 | 故事节点、分支、资产及独立运行工程 |
| **故事开发** | 一句话创意、世界观、人物、剧情片段 | 创意诊断、人物欲望、冲突、关系、因果与故事结构 | 故事包、小说或剧本；按需进入下游创作 |
| **图片与资产** | 参考图、文字描述或已有故事 | 图片分析、人物/场景/道具规划、参考图权责、按需补图 | 分析报告、参考资产、可用生图方案 |
| **跨领域创作** | 同一故事的多种创作需求 | 统一人物设定、世界规则与资产，协调不同业务路线 | 共享创作资料与各领域独立产物 |

上述为可进入的创作路线，并非所有模型、硬件与工作流组合均已通过实机验证。实际生成能力以当前工程的能力解析与环境检查为准。

## 快速开始

### 第一步：准备 AI Agent 和仓库

推荐使用能够**读取本地目录、编辑文件、运行 Python 与终端命令**的 AI Agent，例如 Codex、Claude Code、Cursor 或 DeepSeek Harness（DSH）。不同宿主的文件访问和执行权限由其自身设置决定。

普通聊天 AI 也可以协助分析和写提示词，但仅提供仓库链接不代表它已经读取全部 Skill、具备本地执行能力或能够操作你的电脑。

在你的电脑上准备 Git 和 Python，然后在终端运行：

```bash
git clone https://github.com/LoveRain1997/H3-AutoVideo-Skillpack.git
cd H3-AutoVideo-Skillpack
python --version
python scripts/h3av.py init
python scripts/h3av.py doctor
```

如果不使用 Git，也可以从 GitHub 的 **Code → Download ZIP** 下载并解压，然后在解压后的仓库根目录执行 Python 命令。ZIP 用户更新时需重新获取完整仓库。

Python 的最低版本与兼容范围请以 `python scripts/h3av.py compat` 的当前输出为准。若系统使用 `python3` 命令，将上面的 `python` 替换为 `python3`。

`init` 初始化本地用户空间，不是下载视频模型；`doctor` 用于检查安装与环境状态。纯创作阶段不应因为缺少视频引擎或权重而被阻止。

### 第二步：让 AI 加载 Skillpack

在 AI Agent 中打开刚才下载的完整仓库，或授予它读取该目录的权限。工作工程与素材建议放在独立目录，不要混入官方 Skillpack 源码目录。

**通用方式（无需专用插件或 Hook）：** 把下面的话发给 AI，然后附上素材或素材目录。

```text
请使用当前目录中的 H3 AutoVideo Skillpack 完成本次任务。
先读取根 SKILL.md，按 intent-router 判断交付目标。
已有工程先 inspect；按 task next、reading plan/page 获取当前阶段与专业原文，
完整理解本次作品和素材，不默认全文加载整个路线知识库。
只询问真正影响创作结果、执行授权或必要确认的问题，
技术实现、工作流分析和工程配置由你负责。
```

| AI 宿主 | 使用方法 |
| --- | --- |
| Codex / Claude Code / Cursor / Gemini CLI | 打开完整仓库时使用原生项目入口；独立工程可用 `python scripts/h3av.py host attach --host codex --workspace P` 预览，确认后加 `--apply` 创建轻量导航桥（host 可换为 claude/cursor/gemini）。既有入口不覆盖，仍需授权源仓库与终端访问 |
| DeepSeek Harness（DSH） | 可选运行根目录 `install_dsh_skill.bat`（Windows）或 `bash install_dsh_skill.sh`（Shell），重启 DSH；安装核心卡片和子 Skill references，仍需保留完整源仓库；遇到冲突保留原文件并返回失败，核对旧副本后重装 |
| 普通聊天 AI | 提供所需规则与素材，只进行其实际能完成的分析或创作；本地执行由另一个具备权限的环境负责 |

宿主专用 Hook 属于可选增强，不是 Skillpack 的必需组件。详见 [宿主适配说明](references/HOST_ADAPTERS.md)。

### 第三步：告诉 AI 你要做什么

不用先填技术问卷。复制下面的模板，用自己的话填写即可：

```text
【我想做什么】
例如：用这张人物图和这首歌做一支完整的舞蹈 MV。

【已有素材】
图片、音乐、歌词、参考视频、小说或剧本；没有的可以不填。

【我希望的效果】
例如：人物和背景保持一致，动作跟随音乐，镜头自然，近景清晰。

【交付到哪一步】
故事 / 导演方案 / 完整 H3 提示词 / 可运行工程 / 实际成片。

其余技术问题由 AI 按真实能力分析并提出推荐；
如需下载模型、覆盖文件或改变我的核心创作要求，先征得同意。
```

更完整的启动与独立审查模板见 [USER_PROMPT_TEMPLATES.md](USER_PROMPT_TEMPLATES.md)。

### 第四步：只有需要出片时，才准备生成环境

让 AI 检查本机环境，并用通俗语言说明可选方案、缺少的依赖和必要取舍。按实际任务确定画幅、清晰度、引擎与其他需要确认的设置，不用自己找节点号。

- 已有 ComfyUI：让 AI 分析现有 H3 工作流，或核对仓库提供的对应模板是否适配；优先使用可执行的 API JSON。
- 想使用 Tela：让 AI 检查程序、GPU、权重与模板是否齐备；无需为 Tela 视频推理搭建 ComfyUI 工作流。
- 什么都没装：让 AI 先出安装计划和缺失清单；确认后再下载。安装细节见 [ComfyUI 指南](COMFYUI_SETUP_GUIDE.md) / [Tela 指南](TELA_SETUP_GUIDE.md)。

视频工程创建阶段确定引擎。自动推荐可能尚待确认；一旦正式锁定，不得中途切换或静默降级。如需另一引擎，创建新工程并重新检查、适配与编译已有创作设计。

### 第五步：查看设计、生成与交付

AI 应先完成整部作品设计，再按引擎能力拆分生成任务，并完成规定的提示词审查、配置构建和执行前检查。你可以只收取设计或提示词，也可以授权继续出片。

如果工程已经准备好，且确认需要生成，可以让 AI 执行，或在仓库根目录运行：

```bash
python scripts/h3av.py project run "你的工程目录"
```

这条命令用于**已经准备好的视频工程**，不会自行写故事、编舞或生成导演提示词。Galgame 使用独立运行入口，不调用视频 Runner。

## 使用示例

以下是发给 AI 的自然语言需求，不是命令行参数，也不是直接提交给 H3 的提示词。

<details open>
<summary><strong>示例 1：用人物图和音乐制作舞蹈 MV</strong></summary>

```text
用我提供的人物图、音乐和歌词制作一支完整舞蹈 MV。
人物身份、服装和原场景保持一致，舞蹈动作随歌曲发展，
重拍与歌词重点有明确动作，镜头距离适中且人脸清晰。
先完成整曲编舞、摄影和转场设计，再生成全部 H3 提示词。
最终交付可运行工程，实际生成前向我展示执行配置。
```

AI 将按舞蹈路线分析音乐与参考素材，设计整支舞蹈及摄影，之后再拆分生成窗口，检查动作、镜头和段间连续性。不是逐段随机编舞。

</details>

<details>
<summary><strong>示例 2：把小说改编成短剧</strong></summary>

```text
把我提供的小说改编为一集短剧，保留原作关键人物关系和事件。
先完成整集剧本、资产需求、表演、镜头和声音设计，
再编写 H3 提示词。对白清楚，人物位置和动作连续，
按短剧规则输出字幕。先交导演设计和提示词，不急着出片。
```

已有完整原文时，先解析原作与资产，再进行短剧导演设计；只有故事种子时，先发展故事，不直接拼镜头。

</details>

<details>
<summary><strong>示例 3：把参考视频的动作迁移到新角色</strong></summary>

```text
把这些参考视频中的动作迁移到我提供的人物图上。
先分析全部源视频，再统一动作顺序、节奏与衔接，
尽量保留原动作，不擅自添加动作或改变目标人物身份。
输出反推记录、完整迁移方案和 H3 提示词。
```

AI 先完成全部源视频的反推，再做联合迁移设计；能否直接输入参考视频，取决于实际工作流或 Tela 模板的能力。

</details>

<details>
<summary><strong>示例 4：制作有剧情分支的 Galgame</strong></summary>

```text
把这份故事做成有真实选择后果的视觉小说。
先规划完整章节、人物关系和分支，再设计立绘、背景和 CG。
先验证分支、阅读流程与存档，再按需生成正式美术资源。
```

Galgame 走独立故事与资产流程，可在本地浏览器运行；缺少正式美术时，可用模拟图片测试交互，模拟图不算完成美术交付。

</details>

<details>
<summary><strong>示例 5：只有一句创意，想先写故事</strong></summary>

```text
我想写一个关于失去记忆的旅人重新寻找故乡的故事。
先帮我探索不同的故事方向，建立人物、冲突和完整因果链。
暂时不要建视频工程，不要拆镜头，也不要启动生成引擎。
```

AI 进入故事开发路线；待故事成立并明确后续媒介，再进入短剧或 Galgame 等业务。

</details>

## 生成引擎

Skillpack 将导演设计与底层推理分开。AI 提出需要的效果，由能力解析层结合真实环境选择可用实现；并不是所有引擎都能兑现所有导演要求。

| 对比 | ComfyUI | Tela |
| --- | --- | --- |
| 运行方式 | 节点工作流，通过 API 提交任务 | 独立原生推理引擎，通过包内模板与执行接口运行 |
| 适合的情况 | 已有 H3 工作流、需要自定义节点或灵活配置 | 兼容 NVIDIA 环境，希望使用原生 H3 执行路径 |
| 视频工作流 | 用户提供或由 AI 评估包内模板；需检查模型、插件、输入槽及真实接线 | 不需要 ComfyUI 工作流，需匹配 Tela 版本、模型及模板 |
| 当前视频生成窗口 | 本包当前工作流单 Job 上限 15 秒 | `single_pass` 651 帧，按 24 fps 为 27.125 秒；另有窗口式长视频策略 |
| 连续镜头 | 超过单窗且确需同一个不中断镜头时，按能力接通 AddGuide | 按任务与能力使用原生条件输入或窗口策略 |
| 图片资产 | 默认生图路线（Qwen2.1） | 可选 H3-Image 生图路线；具体模式验证状态有区别 |
| 安装文档 | [COMFYUI_SETUP_GUIDE.md](COMFYUI_SETUP_GUIDE.md) | [TELA_SETUP_GUIDE.md](TELA_SETUP_GUIDE.md) |

图片生成默认走 ComfyUI + Qwen2.1，只有用户明确要求「图与视频同源」或指定 Tela 出图时才用 H3-Image；口径以 [IMAGE_GEN.md 引擎](IMAGE_GEN.md) 为准，视频引擎选 Tela 不改变图片默认。

以上窗口限制来自[本包引擎限制实现](tools/engine_limits.py)，不是整个 H3 模型系列的普遍限制；Tela 的窗口式长视频也不是无限制的单次推理。具体执行前应查看工程能力、策略与显存条件。

自动选引擎采用 **能力满足时优先 Tela** 的策略，检查运行程序、硬件、权重、模板。Tela 在本包支持政策下不用于 AMD 等不满足条件的机器；可评估 ComfyUI 路线，但不代表任意 AMD 显卡都已验证可运行。

不确定显卡、模型、LoRA、采样器、动态 sigmas、参考图数量、音频直驱或首尾帧能力？让 AI 先扫描实际环境与工作流。某项能力已登记、节点存在或参数可写，都不等于已接通、可执行或已验证。

```bash
python scripts/h3av.py engines scan
python scripts/h3av.py tela capabilities
python scripts/h3av.py capability list
```

## 它如何工作

```mermaid
flowchart TD
    A[创意与素材] --> B[识别任务与交付目标]
    B --> C[对应 AI 导演与专业知识]
    C --> D[完整作品设计]
    D --> E[分段提示词与创作检查]
    D --> F[需要生成时解析执行能力]
    F --> E
    E --> G[工程配置与执行前检查]
    G --> H[ComfyUI 或 Tela]
    H --> I[分段产物与成片]
    C --> J[故事 / 设计等按需交付]
    D --> K[Galgame 独立运行链]
```

不同路线并不机械套用同一套流程。故事开发可以只交故事包，图片分析可以只交分析结果，Galgame 不经过视频 Runner；上图是主要职责的关系示意，不是固定的逐阶段调用顺序。完整规则以 [SKILL.md](SKILL.md) 与现有阶段合同为准。

### 核心设计原则

- **先整体、后分段：** 整支舞、整集短剧、全部源视频或完整故事弧，是导演首先考虑的单位。拍摄镜头与模型生成窗口不是同一概念。
- **AI 创作，脚本执行：** AI 理解素材、判断艺术效果、设计提示词；脚本负责可确定的检查、能力解析、配置与执行，不以标签数量或分数替代审美判断。
- **导演与引擎解耦：** 导演表达能力需求；执行层核对模型、工作流真实能力、依赖与接线。硬要求无法兑现时报告缺失，不悄悄改变创意。
- **参考素材有明确权责：** 身份、服装、背景、姿势、构图与连续性由相应参考素材或设计授权决定，不把所有参考图当成等价输入。
- **可追溯与可恢复：** 项目保留设计、提示词、配置、执行日志和相关回执，支持断点续跑、指定段重跑、备份与还原。

### 检查与质量保证

| 环节 | 能证明什么 |
| --- | --- |
| AI 提示词自检与独立一致性审计（G1/G2/G3） | 检查导演意图、动作过程、人物状态、镜头、时间与空间是否丢失或矛盾；发现必须修复的问题返回导演处理 |
| 阶段合同与格式检查 | 核对规定产物、结构、引用、时间码、派生关系等；缺必要工具或输入不能视为通过 |
| 执行前检查 | 核对本次模型、输入素材、工作流、执行能力与环境 |
| 艺术评审 | 提供独立改进建议，由创作者决定是否采纳；不以审美打分自动阻断生成 |
| 成片技术检查与交付回执 | 检查适用的技术指标，并按当前规则记录检查/评审或用户明确跳过情况 |

通过格式检查不代表视频一定好看，配置合法也不代表模型一定精确实现全部动作。最终作品仍需结合实际产物确认。详见 [REVIEW_POLICY.md](REVIEW_POLICY.md) 与 [提示词审计规则](core/quality/prompt-self-audit.md)。

## 工程与产物

视频、故事与 Galgame 的产物合同不同；以下是典型视频工程中可能出现的内容，不是所有路线的统一固定目录。

| 文件或目录 | 用途 |
| --- | --- |
| `task/` | 导演母稿、计划、参考权责、能力需求、构建配置和检查记录 |
| `prompts/` | 可独立使用的逐段 H3 提示词 |
| `project.json` | 构建后的运行配置（具体引擎还可能有专用配置） |
| `assets/` | 人物、场景、道具等素材或生成资产 |
| `segments/` | 已生成的视频段落 |
| `output/` | 合并后的视频及适用的字幕等结果 |
| `runs/` | 适用的历史运行与归档产物 |
| `run.log` | 执行日志，方便排查故障 |

短剧保留无字幕母版，字幕按需独立交付；舞蹈与动作迁移默认关闭。字幕不是对烧录在参考视频中的字幕或水印进行搬运。完整产物以 [机器产物合同](core/quality/route-units.json) 与 [产物说明](core/quality/deliverables.md) 为准，新项目目录结构以 [工程结构规范](PROJECT_SCAFFOLD.md) 为准。

## 常用命令

以下命令供希望直接操作工程的用户与 AI Agent 使用。新手通常只需要初始化、环境检查，并让 AI 完成其余操作。在 Skillpack 根目录执行；将示例中的 `./my-mv` 替换成你的实际工程路径。

| 目的 | 命令 |
| --- | --- |
| 初始化 / 查看状态 | `python scripts/h3av.py init` / `python scripts/h3av.py status` |
| 检查环境 | `python scripts/h3av.py doctor` |
| 查看版本兼容范围 | `python scripts/h3av.py compat` |
| 扫描引擎 | `python scripts/h3av.py engines scan` |
| 查看项目状态 | `python scripts/h3av.py inspect --project ./my-mv` |
| 检查提示词阶段 | `python scripts/h3av.py check --project ./my-mv --stage prompts` |
| 构建 | `python scripts/h3av.py build --project ./my-mv` |
| 执行 | `python scripts/h3av.py run --project ./my-mv` |
| 构建并生成 | `python scripts/h3av.py project run ./my-mv` |
| 查看任务状态 | `python scripts/h3av.py task status ./my-mv` |
| 查看任务日志 | `python scripts/h3av.py task logs ./my-mv` |
| 重跑指定视频段 | `python scripts/h3av.py task rerun ./my-mv --segments S01,S03` |
| 备份工程 | `python scripts/h3av.py project backup ./my-mv` |

创建新工程的命令示例（仅建立骨架，不会编舞或生成视频）：

```bash
python scripts/h3av.py project create ./my-mv --template dance --engine auto
```

`auto` 产生能力推荐，按状态完成引擎确认后再执行。视频模板还有 `drama` 和 `motion_transfer`。已有 Galgame 工程请看 [GALGAME_MODE.md](GALGAME_MODE.md)，不要使用以上视频工程创建与运行命令。

Windows 工程如已包含 `一键启动.bat`，也可使用随工程提供的启动入口；它不是独立 GUI 或第二套推理引擎。正式执行以 CLI 与工程锁定策略为准。

## 常见问题

<details>
<summary><strong>完全不会 ComfyUI，可以用吗？</strong></summary>

可以先做故事、导演设计和提示词。如果希望实际出片，需要准备真实运行环境。让有文件与终端权限的 AI 帮你检查、配置和解释错误；不要将 AI 能够设计视频误解为本机已经安装所有模型。

</details>

<details>
<summary><strong>一定要使用 Tela 或购买特定显卡吗？</strong></summary>

不需要为了创作和提示词准备显卡。实际生成取决于任务、引擎、权重、硬件与显存。先扫描现有环境，再确定可行路线，不建议仅凭显存大小下载整套模型或购买硬件。

</details>

<details>
<summary><strong>能不能只要提示词，不要工程或视频？</strong></summary>

可以。明确交付范围即可。AI 仍需完成适用的创作与提示词审查，但不应提前下载模型或启动推理。

</details>

<details>
<summary><strong>没有人物图或场景图怎么办？</strong></summary>

AI 可以先规划所需资产，提出生图方案。实际补图取决于对应引擎与模型的能力以及你的授权；并非所有生图模式都已经完成实机验证。详见 [IMAGE_GEN.md](IMAGE_GEN.md)。

</details>

<details>
<summary><strong>全自动模式是否会跳过故事开发或导演审查？</strong></summary>

不会。无人值守改变的是交互方式，不是创作阶段的必要性。AI 可记录合理假设并继续工作，但不能把未取得的授权写成已确认，也不能将未执行的检查写成通过。

</details>

<details>
<summary><strong>生成失败后必须从头开始吗？</strong></summary>

通常不必。Runner 支持续跑与指定段重跑，并根据配置及产物状态决定哪些结果可复用。先查看 `run.log` 或任务日志，再处理缺失模型、无效工作流、输入错误等具体原因。

</details>

<details>
<summary><strong>为什么有时人物、背景或动作仍会漂移？</strong></summary>

H3 仍是生成式模型，提示词和参考素材不能保证逐帧完全一致。Skillpack 提供参考权责、连续性设计、能力检查、提示词审计与分段重跑等手段降低风险，但不承诺零漂移或零返工。

</details>

<details>
<summary><strong>我的私人素材和创作习惯放在哪里？</strong></summary>

用户空间默认位于 `~/.h3-autovideo`（可由 `H3AV_HOME` 指定）。首次初始化会自动建立私人创作库，默认位于已配置 ComfyUI 的 `models/loras/.h3-private`，无 CF 时使用用户空间的 `private/`；老用户可由 AI 自动补建。直接告诉 AI“把这次经验记下来”，确认后保存精炼的可复用知识，下次按授权检索。也可用 `python scripts/h3av.py private status` 查看位置与权限。LoRA 原始同名元数据不被改写，项目专属素材仍放工程目录。外部知识支持只读登记。该机制不改变 AI 宿主和推理服务的数据处理方式，涉及隐私素材时仍需核对宿主和服务权限。

</details>

## 文档导航

| 读者 | 文档 | 作用 |
| --- | --- | --- |
| 新手 | [用户提示词模板](USER_PROMPT_TEMPLATES.md) | 各业务可复制的完整启动模板 |
| 新手 | [用户输入指南](USER_INPUT_GUIDE.md) | 如何说明需求、选择交付范围与必要设置 |
| 新手 | [ComfyUI 安装指南](COMFYUI_SETUP_GUIDE.md) / [Tela 安装指南](TELA_SETUP_GUIDE.md) | 准备实际生成环境 |
| 用户 | [操作教程](USAGE.md) / [故障排查](TROUBLESHOOTING.md) | 工程运行、续跑与排错参考 |
| 用户 | [Galgame 指南](GALGAME_MODE.md) / [图片能力](IMAGE_GEN.md) | 独立视觉小说与图片资产 |
| AI Agent | [SKILL.md](SKILL.md) | 唯一启动入口；AGENT_START_HERE.md 仅兼容跳转 |
| AI Agent | [SKILL.md](SKILL.md) / [skills/](skills/) | 总入口能力说明及专业 Skill |
| 开发者 | [项目设计纲领](PROJECT_PRINCIPLES.md) | 项目目标、AI/脚本职责边界与开发最高原则（开发前必读） |
| 开发者 | [能力抽象](core/abstraction/README.md) | 导演能力需求与执行实现的接口 |
| 开发者 | [质量系统](core/quality/README.md) / [评审政策](REVIEW_POLICY.md) | 合同、审计和检查边界 |
| 开发者 | [工程生命周期](PROJECT_WORKSPACE.md) / [机器产物合同](core/quality/route-units.json) | 项目创建、执行与产物合同 |
| 开发者 | [术语表](TERMINOLOGY.md) / [示例工程](examples/) | 术语和配置参考（示例不等同于真实可用工作流） |

> 部分配套文档可能包含历史流程。涉及引擎选择、工作流映射、执行入口或能力状态时，以当前代码、根 `SKILL.md` 和对应权威规则为准，不使用旧示例覆盖当前工程事实。

## 项目结构

<details>
<summary>展开技术架构与仓库目录</summary>

<p align="center">
  <img src="assets/architecture-overview.png" width="820" alt="Skillpack 业务链路与执行架构概览">
</p>

```text
H3-AutoVideo-Skillpack/
├── AGENT_START_HERE.md    # AI 任务入口
├── PROJECT_PRINCIPLES.md  # 项目设计纲领（开发 AI 第一入口）
├── SKILL.md               # 根 Skill
├── skills/                # 专业导演与功能 Skill
├── references/            # 知识库、规则及参考资料
├── core/                  # 能力抽象、合同与共享核心
├── dance-quality-system/  # 舞蹈设计与质量检查
├── scripts/h3av.py        # 公共 CLI
├── tools/                 # 环境、工作流、能力和检查工具
├── templates/             # 工程、工作流和执行模板
├── runner/                # 视频执行与产物管理
├── galgame_launcher.py    # Galgame 独立运行入口
├── examples/              # 示例与参考配置
└── tests/cases.json        # 可选独立 Agent 行为评估案例（非自动测试）
```

</details>

## 更新与反馈

版本与兼容信息见 [VERSION.json](VERSION.json)。Git 安装用户可在仓库根目录执行：

```bash
git pull --ff-only
python scripts/h3av.py doctor
```

### 0.30.0：渐进式 Agent 架构重构

本版以根 SKILL.md 和 task next 为唯一创作引导，专业原文按阶段/问题读取；实际执行仍按逐 Job DICI 和真实工作流合同。只做设计、提示词不需安装引擎。旧全文阅读回执、旧引擎锁和切换引擎入口已退役；离线测试套件保留，使用 `python scripts/h3av.py test --all` 或 `python -m unittest discover -s tests` 执行。

**升级已有安装：** 先备份工程和用户修改，停止活动任务。Git 用户更新完整仓库，ZIP 用户换完整解压目录。DSH 用户执行 `python scripts/h3av.py install-dsh`（或原 bat/sh）；若报告冲突，核对后把冲突的旧宿主副本移到 skills 目录之外的备份，再运行安装，重启宿主。安装不会覆盖已有修改；源仓库始终是权威。

**继续旧工程：** 先运行 `inspect --project P`、`task next P --json --brief`，按分区命令读 recovery 和 sources，检查交付范围、当前引擎和真实产物。阶段来源失效时用 `reading open --project P --stage intake --reset` 重登记，再按 task next 推进。保留原导演母稿、素材、提示词和旧成片；旧 engine-lock/v1 不可自动升级或伪造，不能更换原引擎。如无法恢复符合当前合同的锁，备份原工程并另建同引擎工程，复用经核实的创作素材与设计。执行前重新 discovery / resolve / decisions-check，并重新编译受影响的产物；旧回执不代表新版可执行。详见 [USAGE.md](USAGE.md)。

本版仍需真实 Agent 行为和两种引擎实际生成验收；离线冒烟不是最终验收。

遇到问题请提交 [GitHub Issue](https://github.com/LoveRain1997/H3-AutoVideo-Skillpack/issues)，附上 Skillpack 版本、AI 宿主、操作系统、GPU、引擎版本、出错阶段、复现步骤及必要日志。不要上传 API Key、私人素材或包含敏感信息的完整配置。

开发者可用 `python scripts/h3av.py test` 做轻量离线 CLI 冒烟；完整离线测试套件使用 `python scripts/h3av.py test --all`（或 `python -m unittest discover -s tests`）。实际工程仍用 `task next`、`check`、能力解析与执行预检验证；独立 AI 行为和真实生成须另外验收。冒烟通过不是最终验收。

---

**H3 AutoVideo Skillpack** · AI 创作设计与工程执行的连接层。

相关项目：[ComfyUI](https://github.com/Comfy-Org/ComfyUI) · [Tela](https://github.com/sfumato-ai/tela)。本项目不代表上述项目的官方发行版；模型、素材与第三方组件遵循各自的授权条件。

已有活动任务时 `task next` 先提示检查实际 task status；仅创作而尚未选引擎的工程，扩大交付范围须用户确认，首次锁定可用 `project engine confirm P --engine comfyui` 或 `--engine tela`。已选引擎不可改选。`project create --force` 仅允许已有素材的非空目录，不覆盖预留工程文件。
