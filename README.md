# H3 AutoVideo Skillpack

<p align="center">
  <img src="assets/architecture-overview.png" width="820" alt="H3 AutoVideo Skillpack 业务链路：用户需求 → Skill 总入口 → 意图识别与任务分流 → 导演与专业知识 Skill → 创作设计与能力需求 → 统一能力解析 → 生成执行方案 → 展示配置与可修改参数 → 统一执行前检查 → ComfyUI / Tela → 执行记录与验收">
</p>

> **业务链路总览**：用户需求 → Skill 总入口 → 意图识别与任务分流 → 导演与专业知识 Skill → 创作设计与能力需求 →（执行能力是否满足：缺失 → 寻找替代实现 / 需要授权 → 用户裁决 / 满足 → 生成执行方案）→ 统一能力解析 → 展示配置与可修改参数 → 统一执行前检查 → 执行引擎（ComfyUI / Tela）→ 执行记录与验收。

> **面向 MiniMax H3 的创作编译工具链（Skillpack）。** 故事未成立时先做故事开发；成立后把导演意图固化成中间表示（IR：drama-plan / storyboard / dance-composition），再编译（lowering）成逐 Job 的 H3 提示词。模型执行由 **ComfyUI** 或 **Tela** 完成；Runner 负责提交、监控、续跑与取回产物。
>
> 它不是提示词模板库，也不是另一个推理引擎。它把「故事是否成立 → 走哪条业务线 → 导演设计（IR）→ H3 编译 → 静态检查、准入与一轮艺术评审 → 实际生成」组织成一条可追溯、可复现的流水线；回执与来源凭证固定在每个阶段边界上。

**舞蹈 MV · 短剧 · 动作迁移 · Galgame 视觉小说** ｜ 另含故事开发、图片分析、音乐分析、参考权责映射与提示词完整性审查。

**版本**：见 [VERSION.json](VERSION.json)｜ **仓库**：<https://github.com/LoveRain1997/H3-AutoVideo-Skillpack> ｜ **完整用户模板**：[USER_PROMPT_TEMPLATES.md](USER_PROMPT_TEMPLATES.md) ｜ **术语表**：[TERMINOLOGY.md](TERMINOLOGY.md)

---

## 先选入口：你现在有什么

### 1. 故事还没成立

只有一句话、人物、世界观、梦境、片段或一堆角色图，还没有完整故事：

> 我有一个故事创意，先帮我把故事发展成立，不要急着拆镜头或生成视频。

进入 `story-developer`。先做创意诊断、2–3 个方向比较和一个高影响问题，再建立人物欲望、关系、因果链、世界规则和信息差。故事成立后才判断小说、短剧、Galgame 或视频。

**角色图再多也不是故事。全自动 / 无人值守只取消等待，不取消故事开发。**

### 2. 舞蹈 MV

> 用这张人物图和这首歌设计完整舞蹈，先整体编排，再按 H3 生成段落。动作要有真实动作链，镜头要有变化，表情和手部细节也要设计。

进入 `dance-director`。先完成整支 MV 的视觉命题、动作发展、音乐结构、镜头语法与剪辑语法，再派生 `prompts/segNN.md`。舞蹈的 **Shot Timeline** 与生成 **Segment Timeline** 是两套时间结构，不能混为一谈。

### 3. 短剧

> 把这篇小说改成短剧，先完整读原文，保留核心人物关系和事件，完成整集导演设计后再写每个 Job 的 H3 提示词。

已有完整小说或剧本时，走 `novel-to-assets → drama-director`。先写 `task/episode-master.md` 与 `task/drama/drama-plan.json`（`drama-director-plan/v2`），再编译逐 Job 提示词。**Scene 时间轴是唯一事件权威，Job 时间轴由它派生；Job 边界不等于剪辑点。**

短剧成片**默认开启字幕**，只从 `scene.lines` 的台词与段内 `in/out` 生成，不靠 ASR 猜。舞蹈与动作迁移默认关闭字幕。

### 4. 动作迁移

> 把这几个视频里的动作全部反推出来，再统一迁移到我的角色身上，不要逐个视频单独迁移，也不要擅自改变动作。

进入 `video-reverse`。必须先完成 **N 个源视频的全部反推**，再做联合分析、统一迁移方案和批量提示词。禁止「反推一个、迁移一个」。源视频里烧死的字幕、UI、水印属于画面噪声，不能转成成片字幕。

### 5. Galgame

> 把这篇小说改成有实际选择后果的视觉小说，先完成整章故事和路线设计，再生成必要的角色、场景和 CG 资源。

进入 `galgame-director`。以完整章 / 人物弧为创作单位，先写 `task/galgame/story-master.json`（`galgame-story-master/v1`，`route_graph` 内嵌为唯一分支权威），再拆 `prompts/sceneNN.md` 与 `galgame.json`。Galgame 走独立运行链，**不创建视频 `project.json`，不调用视频 Runner**。

### 6. 跨领域项目

> 我要把这个故事同时做成小说、短剧和 Galgame，先统一管理人物、世界观和原文事实，再分别进入各自的创作路线。

进入 `creative-orchestrator`：判定 primary / supporting domains，初始化共享 Core（user-contract、Canon、reference / asset registry），各领域仍走自己的导演 Skill，不为同一事实建第二份权威。

> README 只负责导航。完整模板、复制用提示词和独立审查模板见 [USER_PROMPT_TEMPLATES.md](USER_PROMPT_TEMPLATES.md)。

## 给 AI Agent 的最小工作方式

1. **先入口，后路由。** 先读 `AGENT_START_HERE.md`，再按 `skills/intent-router/SKILL.md` 判定路线；README 不是规则原文。
2. **先定完整创作单位。** 先确定整支舞 / 整集 / 全部源视频 / 完整故事弧，再按执行限制拆段；不按 Job 重新发明全局设计。
3. **完整读的范围是“本单元必需”，不是“全部文件”。** 当前路线 Skill 与本单元物料必须完整覆盖；其他资料按条件加载或定向回查。完整、定向、抽样与截断续读见 `references/agent-knowledge-use-protocol.md`。
4. **截断续读。** 工具返回截断、摘要或片段时，从最后成功位置继续；覆盖完成前不得声称完整，能自行继续就不把未读清单交给用户。
5. **证据写进现有链路。** 来源声明写 `task/creative_context.json` 的 `sources[]`；走 `h3av check` 时，脚本把 SHA、字节数、行数与 `verified_coverage` 写入 `computed.source_integrity`；采用库条目时写 `task/knowledge_trace.json`。这些只证明可核对事实，不证明艺术理解。
6. **route-units 只覆盖四条主业务。** dance / drama / motion_transfer / galgame 的依赖看 `core/quality/route-units.json`；story、image_only、creative_os 由入口与 `intent-router` 决定。

---

## 路由：先判断阶段，再判断业务线

```text
用户一句话 / 素材
        ▼
intent-router
   ├─ story_seed ──→ story-developer
   │                   → 创意诊断 → 2–3 个方向 → 一个关键问题
   │                   → 故事核心 → story/00-package.md
   │                   → 小说 / 短剧剧本 / 互动故事方案
   │                   → 用户明确要做视频 / Galgame 后，才进入下游
   ├─ dance ───────→ 完整舞蹈母稿 → 分段 H3 → 执行
   ├─ drama ───────→ 完整一集导演计划 → 逐 Job H3 → 执行
   ├─ motion_transfer → N 个源视频全部反推 → 统一迁移 → 批量 H3 → 执行
   ├─ galgame ─────→ story-master → 节点 / 资源 → 独立 launcher
   ├─ image_only ──→ 图片视觉分析，不编舞、不出 H3、不生成
   └─ creative_os ─→ 共享 Core → 各领域导演 → 跨业务一致性检查
```

`story_seed` 是预路由状态，不是 `project.json.mode`。故事开发阶段不写 `project.json`、不判引擎、不列 Shot / Scene / Job、不写 H3 提示词，也没有故事 Schema。

判定路线后，先确认本次工程工作区：已有工程直接登记；新工程先确定位置和名称，确认后再分析素材。项目目录与命名是工作流第一步，不在临时目录里产出，也不先分析素材再问工程放哪。

**无人值守的正确含义**：AI 把完整流程跑完，而不是 AI 自己决定哪些阶段可以省略。关键问题由 AI 自答，假设、取舍和风险写入 `story/00-package.md`，`user_confirmation` 保持 `not_obtained`，不得伪装成用户确认。

---

## 四条业务线，四种专业流程

| 路线 | 完整创作单位 | 核心设计 | 主要产物 |
|---|---|---|---|
| **Dance MV** | 整支音乐作品 | 音乐证据 → 动作与镜头共同设计 → Shot Timeline → 按 Segment 编译 | `art-direction.json`、`dance-composition.json`、`storyboard.json`、`prompts/segNN.md` |
| **Drama** | 完整一集 | 原文事实 → 剧情节拍 → 表演 / 调度 / 摄影 / 剪辑 / 声音 → Scene 七轨 → Job 编译 | `episode-master.md`、`drama-plan.json`、`prompts/jobNN.md` |
| **Motion Transfer** | N 个源视频组成的完整动作序列 | 逐视频反推 → 联合分析 → 统一迁移方案 → 按引擎能力切段 | `reverse-engineering/`、`master/motion-sequence.json`、`master/transfer-plan.json`、`prompts/segNN.md` |
| **Galgame** | 完整章 / 人物弧 | Canon → 人物 / 世界 / 路线 → 节点文本 → 资产计划 | `story-master.json`、`galgame.json`、`prompts/sceneNN.md` |

四条路线共享「先完整设计，再拆分任务」，但不共享同一套产物清单：

- 舞蹈的动作与镜头在同一次推演里互相修改，不先编舞再机械补运镜。Shot 是导演单位，Segment 是生成窗口；一个 Segment 可以包含多个 Shot，一个 Shot 也可以跨生成边界。
- 短剧的 Scene 时间轴是唯一权威事件来源；一个 Job 可以承载一个或多个真实镜头。AddGuide 只用于 **ComfyUI 上同一个不中断镜头跨 Job 且总时长超过 15 秒** 的情况，不能把普通段间动作承接写成尾帧续接。Tela 超过单窗上限走 `windowed_long_video`。
- 动作迁移的源视频反推、全局迁移设计、执行提示词三层分工，不能互相充当权威源。CF 的视频槽必须真实派生、接线并验证后才算可用；Tela 使用原生 `ref_video_N` 槽。
- Galgame 的 `story-master.json` 是唯一设计源，分支图内嵌在 `route_graph`；`story-master.md` 只是直译母稿，不新增设定。

---

## 创作与审查：设计、编译、执行分开

**写作权不外包。** 提示词由主窗口的同一创作主体亲自写完，禁止 fan-out 子代理分批代写。可以委派渲染、校验与独立审计，但不得委派提示词写作；装不下就缩小本轮写作范围，下一轮在主窗口继续。

### 三个阶段

1. **创作**：完整注入本路线 Skill 原文、知识库和全部素材 → 证据分析 → 整体设计 → 母稿 → 拆分。全程不跑脚本、不等 PASS；设计好坏由导演判断。
2. **阶段门禁**：设计产物写完跑 `python scripts/h3av.py check --stage design`；提示词全部写完跑 `--stage prompts`；出片后跑 `--stage final`（缺审片 receipt 即 BLOCKED）。合同层查存在 / 数量 / 命名，格式层查 JSON、字段族、时间码、标签和版本一致性。BLOCKED 按每条 ERROR 的 `Path / Reason / Action` 修复后重跑，PASS 才算阶段完成。
3. **执行**：真正提交生成前由 `runner/run_all.py --check` 检查工作流、输入槽、文件、模型与硬件；缺条件就反馈，不回头修改导演创作。

### 两套审查，不要混在一起

| 审查 | 谁做 | 管什么 | 是否阻断 |
|---|---|---|---|
| **G1 / G2 / G3 提示词完整性审计** | 主窗口 G1；独立审计 AI 做 G2 / G3 | 导演意图、微表情、动作过程、人物状态、镜头、空间、时间轴、跨段交接是否在提示词里丢失或互相矛盾 | G2 / G3 的 `BLOCK` / `FIX` 必须回主窗口修复；`REVIEW` 交导演判断 |
| **独立艺术评审** | 另起独立 AI 会话 | 作品是否成立、哪里不好看、改成什么方向 | 只给一轮建议，不阻断；用户决定是否采纳 |
| **脚本格式 / 合同检查** | `h3av check` 等工具 | 文件是否存在、字段、编号、时间码、标签、版本 | 格式 / 合同错误必须修；不判断作品好坏 |

`task/prompt-audit.md` 是 G1/G2/G3 提示词一致性审计回执，`task/art-review.md` 是艺术评审建议正文。两者不能互相替代；正式门禁只认 `task/reviews/receipt.json`（或用户跳过 `skip.json`）。

**没有「生成后用 AI 审视频」这一环**：生成后的确定性校验由脚本完成，艺术判断由用户确认。

---

## H3 编译：按实际模式读字段族

H3 提示词不是把导演 JSON 机械转成文字，也不是所有路线都套同一套模板：

- 先读当前实际模式对应的字段合同，再编译提示词。
- **Ref2VA 六段式**与**其他模式的 integrated 三字段**分开处理，不能把四条业务线统一塞进 Ref2VA。
- 提示词只编译导演计划，不在编译阶段擅自新增动作、换机位、改光向或添加道具。
- 每个 Job / Segment 必须独立完整，不能假设模型记得上一段。

导演设计、H3 编译、质量审查、Runner 执行是四层，不互相冒充。

---

## 能力抽象层：DICI

领域导演不再把 ComfyUI 节点、Tela 模板、工作流文件名或模型参数写进创作文件。导演只写 `task/capability-requests.json`：要什么能力、`hard/preferred/optional`、输入哪些资产、产出什么标准物、交给谁继续消费。

```bash
python scripts/h3av.py capability list
python scripts/h3av.py capability resolve --request task/capability-requests.json --out task/capability-resolution.json --strict
```

解析器只从 `core/abstraction/capability-catalog.json` 选择已登记实现，并明确返回 `satisfied / degraded / blocked / unknown / needs_confirmation`。`hard_blocked=true` 时不得编译或生成。解析器同时读取工程锁定引擎与 `continuity_capabilities`：`video.condition.*` 按真实引擎投影，CF 缺 `image_keyframe` 的硬首帧直接 `blocked`，不做引擎中立的乐观判断。`h3av config generate` 会读取 resolution：存在请求却没有 resolution、`hard_blocked` 或引擎不一致都直接失败。换图片模型、换 CF 工作流、换 Tela 模板只增加或更新实现，不改导演文件；脚本无法兑现硬要求时报告缺失能力，不静默降级。

状态分四维：`technical` / `evidence` / `executable` / `policy`。`READY / GENERATED / FAILED / NOT_RUN` 仍属执行生命周期，不混进能力状态。详见 `core/abstraction/README.md` 与 `references/capability-abstraction/status-semantics.md`。

---

## 执行：引擎锁定、能力事实与成片字幕

新工程默认按 **Capability-aware Tela-first** 选引擎：runtime、hardware、weights、templates 四道能力门全过才默认 Tela；AMD、无 CUDA、sm_75/80、缺权重或模板的机器落 ComfyUI，并把没过的门写入 `task/build-config.json` 的 `engine_route`。显式指定永远优先；显式 Tela 在 build 时也要过四道门，不可用就失败，不会静默改 ComfyUI。

- 引擎在导演设计前确认，并写入 `project.json.engine` 与 `engine_lock`；构建与运行不再默认 ComfyUI。
- 时长以 `tools/engine_limits.py` 为唯一事实源：ComfyUI 单段 15 秒；Tela `single_pass` 651 帧 / 27.125 秒；Tela `windowed_long_video` 单 Job 可任意长，当前工程防呆上限 600 秒。
- 成片字幕：**短剧默认开启；舞蹈与动作反推默认关闭**。字幕只从 `scene.lines` 生成 SRT / ASS，在合并（含超分）后烧录为 `*.subtitled.mp4`；没有台词行不产出。
- Tela 官方超分默认不执行，显式 `--upscale` 才启用。
- CLI 是唯一执行入口：`python scripts/h3av.py project run <工程>`。一键启动只把菜单选择转成 CLI 命令，不维护第二套生成逻辑。

执行许可不只长在 CLI 外壳上：`h3av build/run`、`project run`、`task start`，以及工程目录里的 `task/build.py` 与 `run_all.py`，都会过同一个引擎退役守卫。直接执行 `python run_all.py` 不是受支持的绕过路径。

---

## 快速开始

```bash
git clone https://github.com/LoveRain1997/H3-AutoVideo-Skillpack.git
python scripts/h3av.py status || python scripts/h3av.py init   # 幂等；只写用户目录
python scripts/h3av.py doctor                                  # 环境检查
python scripts/h3av.py compat                                  # 版本支持范围
```

只写故事、设计或提示词时，不需要先装 ComfyUI / Tela。真正要出片时，再按任务能力与真实环境决定执行方案；不虚构能力，不静默降级。

| 想做什么 | 入口 |
|---|---|
| 一键启动（交互菜单） | 双击工程根 / 工程内的 `一键启动.bat` |
| 跑工程（构建 + 生成） | `python scripts/h3av.py project run <工程>` |
| 引擎扫描 / 设置 | `python scripts/h3av.py engines scan` / `engines set` |
| 备份 / 还原 | `project backup` / `restore` / `inspect` |
| 逐段生成 / 重跑 / 段范围 | `project task`、`project task rerun` |

### 测试按改动选，不默认全量

```bash
python tools/test_impact.py          # 列出本次 diff 建议测试
python tools/test_impact.py --json   # 机器可读
python tools/test_impact.py --run    # 直接跑建议测试
```

只映射明确相关的测试；没有映射时不会把“不知道”扩大成全量。文档改动只跑清单/版本/doctor；发版也不自动等于全量，只有跨模块合同、路由、runner、引擎行为等风险改动才建议全量。

---

## 用户空间

用户资料存在本机用户目录（`~/.h3-autovideo`，或 `H3AV_HOME` 指定位置），不进入公开仓库：

| 类别 | 位置 | 权限 | 用途 |
|---|---|---|---|
| 个人资料 | `H3AV_HOME/profile/` | 用户读写；本包只写初始化模板 | 长期创作习惯与偏好 |
| 私人知识 | `H3AV_HOME/knowledge/` | **只读登记** | 自己的提示词范例、写作规范、知识目录 |
| 项目资料 | 用户自建工程目录 | 读写 | 该工程的素材、配置、提示词、产物 |
| 公开 Skill | 本仓库 | 只读（升级时整体替换） | 规则、模板、脚本；不含个人内容 |

```bash
python scripts/h3av.py knowledge register <目录>     # 只读登记（哈希指纹）
python scripts/h3av.py knowledge search 关键词...     # 按关键词检索
python scripts/h3av.py knowledge verify              # 重算指纹、报告漂移
```

访问策略固定：知识只读、项目可读写、官方 Skill 只读、模型目录只读、缓存可读写、密钥类目录拒绝访问。

---

## 文档导航

| 想知道什么 | 读哪里 |
|---|---|
| 第一次进入任务、完整路由与场景边界 | [AGENT_START_HERE.md](AGENT_START_HERE.md) |
| 可直接复制的用户启动模板与独立审查模板 | [USER_PROMPT_TEMPLATES.md](USER_PROMPT_TEMPLATES.md) |
| 用户输入怎么答、哪些技术项不用填 | [USER_INPUT_GUIDE.md](USER_INPUT_GUIDE.md) |
| 用词口径：IR、编译、合同、门禁、回执 | [TERMINOLOGY.md](TERMINOLOGY.md) |
| 四条路线的产物合同 | `core/quality/route-units.json`、`core/quality/deliverables.md` |
| 导演主权、批次规划、G1 / G2 / G3 | `core/quality/director-sovereignty.md`、`core/quality/prompt-self-audit.md` |
| 完整上下文与整体创作 | `core/quality/whole-work-first.md` |
| H3 提示词完整性 | `core/quality/h3-prompt-integrity.md` |
| 引擎安装与能力 | `TELA_SETUP_GUIDE.md`、`COMFYUI_SETUP_GUIDE.md`、`templates/tela/profiles.json` |

## 项目结构（摘要）

```text
SKILL.md / AGENT_START_HERE.md   入口与路由
core/quality/                   质量、合同与权限制度（唯一权威）
skills/                         各业务线与专项 Skill
scripts/h3av.py                 CLI 唯一执行入口
launcher/entry.py               单入口启动壳
templates/                      工程 / 工作流 / 启动脚本模板
runner/run_all.py               生成 Runner（工程内会放一份副本）
dance-quality-system/           舞蹈编排与镜头的可机检质量系统
```

升级：`git pull --ff-only` → 重跑安装脚本 → `python scripts/h3av.py doctor` 校验版本与清单指纹。
