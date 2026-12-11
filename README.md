# H3 AutoVideo Skillpack

> **面向 MiniMax H3 的多模态创作与自动执行技能包。** AI 负责理解素材、导演设计与提示词；模型执行由 **ComfyUI** 或 **Tela** 引擎完成；Runner 负责提交、监控、续跑与取回产物。

**舞蹈 MV · 短剧视频 · 动作迁移 · Galgame 视觉小说** ｜ 另含图片分析、音乐分析、参考图权责映射与提示词校验。

**仓库**：<https://github.com/LoveRain1997/H3-AutoVideo-Skillpack> ｜ **版本**：见 [VERSION.json](VERSION.json)（`python scripts/h3av.py version`）

---

## 这个项目是什么

它不是一个提示词模板，也不是另一个推理引擎。它把创作决策、用户知识、H3 提示词、工作流适配与生成执行组织成一条可追溯流程：

```text
用户素材与创作意图
        ▼
AI Skillpack：识别意图 → 分析素材 → 导演 / 编舞设计（唯一权威母稿）
        ▼
结构化产物：reference-map / music-analysis / composition / director-plan / H3 prompts
        ▼
构建：build-config.json → build.py → project.json（引擎视图 / 参数账本 / 参考解析）
        ▼
执行：Runner → ComfyUI 或 Tela → 分段产物 → 合成 / 工程台预览
```

Galgame 走独立运行链，不经过视频 Runner：`小说 → Canon 与路线 → 角色/场景锚点 → galgame.json → 浏览器本地游玩`。

## 四种创作模式

| 模式 | 主要输入 | 核心设计过程 | 主要产物 |
|---|---|---|---|
| **Dance MV** | 人物/场景参考图、音乐、可选歌词 | 音乐证据 → 动作链 → 摄影机设计 → 分段交接 → 提示词审核 | 分段 H3 prompts、视频段、合成 MV |
| **Drama** | 小说/剧本、角色/场景参考 | 原文事实账本 → 剧情节拍 → 空间调度 → 文字版镜头计划 → 逐 Job 提示词 | director-plan、视频段 |
| **Motion Transfer** | 参考视频、目标角色/场景参考图 | 五通道取证 → 动作因果重建 → ≤15 秒分段 → 定制提示词 | 反推报告、迁移提示词 |
| **Galgame** | 小说/剧本、角色与场景视觉设定 | Canon → 角色/场景 Bible → 路线图 → 节点分支 | galgame.json、本地可玩小说 |

摄影机设计以 Shot Timeline 协同编排（动作与机位同设计，不先编舞再补机位）；反推不是重新创作，保留源动作、时序与非对称，多人异步逐人分写。另有 **image_only** 路线：只分析图片和参考关系，不虚构图中没有的动作。

---

## 用户空间

用户资料存在本机用户目录（`~/.h3-autovideo`，或 `H3AV_HOME` 指定位置），**不进入公开仓库**。三类资料严格分开：

| 类别 | 位置 | 权限 | 用途 |
|---|---|---|---|
| 个人资料 | `H3AV_HOME/profile/` | 用户读写；本包只写初始化模板 | 长期创作习惯与偏好 |
| 私人知识 | `H3AV_HOME/knowledge/` | **只读登记** | 自己的提示词范例、写作规范、知识目录 |
| 项目资料 | 用户自建工程目录 | 读写 | 该工程的素材、配置、提示词、产物 |
| 公开 Skill | 本仓库 | 只读（升级时整体替换） | 规则、模板、脚本；不含个人内容 |

### 1. `profile/creative-preferences.md` — 长期创作习惯

`h3av.py init` 首次运行时创建该文件模板，供你记录输出语言、默认镜头语言倾向、常用风格等长期偏好。包内已预留 `profile_version` 标记与示例键（`output.language`、`camera.motivated_camera_movement`），但**这些键的自动消费尚未启用**：AI 可以在创作时把它当参考读，不会自动改写 Skill 行为。

### 2. `knowledge/` — 私人知识只读登记

把自己的提示词范例、写作规范、知识目录登记进来；原文件保持只读、不被复制进仓库、不被改写：

```bash
python scripts/h3av.py knowledge register <目录>     # 只读登记（哈希指纹）
python scripts/h3av.py knowledge search 关键词...     # 按关键词检索
python scripts/h3av.py knowledge verify              # 重算指纹、报告漂移
```

访问策略固定：知识只读、项目可读写、官方 Skill 只读、模型目录只读、缓存可读写、密钥类目录拒绝访问。

---

## 快速开始

```bash
git clone https://github.com/LoveRain1997/H3-AutoVideo-Skillpack.git
python scripts/h3av.py status || python scripts/h3av.py init   # 幂等；只写用户目录
python scripts/h3av.py doctor                                  # 环境检查
python scripts/h3av.py compat                                  # 版本支持范围
```

实际生成需要本机装好执行引擎（ComfyUI 或 Tela、模型与权重）；只写提示词 / 管理工程则不需要。

新工程默认按 **Capability-aware Tela-first** 选引擎：runtime（Tela ≥0.4.31）、hardware（NVIDIA sm_86/89/120/121）、weights（可用 Ref2VA 权重）、templates（`tela-video-ref2va.json`）四道门全过才默认 Tela；AMD、无 CUDA、sm_75/80、缺权重或模板的机器落 ComfyUI，并把没过的门写进 `task/build-config.json` 的 `engine_route`。用户显式指定永远优先；但显式 Tela 在 build 时也要过四道门，不可用就失败，不会静默改 ComfyUI；两者都不可用则要求用户指定，不擅自生成。旧工程不写 `engine` 仍保留 `project.json` 的声明，已有 ComfyUI 工程不会被自动迁移。要重检并换引擎用 `project engine refresh`：默认只报告，`--yes` 确认后才更新配置，证据写 `task/engine-route/history.json`。

| 想做什么 | 入口 |
|---|---|
| 打开桌面工程台 | `python scripts/h3av_ui.py`；Windows 双击仓库根 `启动工程台.bat`（无黑框） |
| 打开某个工程 | 工程台里选择，或 `python scripts/h3av_ui.py --project <工程>` |
| 跑工程（构建 + 生成） | `python scripts/h3av.py project run <工程>`（工程内的 `H3AutoVideo.bat` 仅在 `H3AV_LAUNCHER_BATS=1` 下生成的旧工程里才有） |
| 引擎扫描 / 设置 | 工程台「设置」页，或 `python scripts/h3av.py engines scan` |
| 备份 / 还原 | 工程台项目页，或 `project backup/restore/inspect` |
| 逐段生成 / 重试 / 段范围 | `project task`、`project task rerun`；工程台「进度」页 |

CLI 是唯一执行入口，工程台只负责操作与呈现：界面里没有生成逻辑、不拼命令、不改工作流。更多命令用 `python scripts/h3av.py --help`、`project --help`。

**执行许可不只长在 CLI 外壳上**：`h3av build/run`、`project run`、`task start`、工程台按钮都会过 `engine_retire_gate.enforce()`；工程目录里的 `task/build.py` 与 `run_all.py` 也各自内嵌同一守卫。所以「直接执行 `python run_all.py`」不是受支持的绕过路径——工程已退役（`engine-policy.json` 声明 `retired`）时它会被拒绝，而不是照常起旧引擎。缺 `engine-policy.json` 的历史工程仍按 `parallel` 放行；策略文件写坏则一律拒绝（`E_ENGINE_POLICY_INVALID`），不会静默降级。规则见 `core/quality/engine-retirement.md`。

---

## 生成前的质量制度

写作权不外包：**提示词由主窗口的同一创作主体亲自写完，禁止 fan-out 子代理分批代写**。可以委派渲染、校验与独立审计，但不得委派提示词写作；上下文 / Token / 吞吐限制不能成为外包写作或降规格的理由，装不下就缩小本轮写作范围、下一轮在主窗口继续。完整制度见 `core/quality/director-sovereignty.md`。

批次以**剧情单元**为一级对象：同一场景、同一戏剧目的、连续行为因果尽量同批；转折、换场、时间跳跃作为边界。单批默认最多 5 个 Job、上下文不超过可用预算的 65%，复杂剧情可缩到 1–2 个 Job；达到上限时在完整 Beat / Shot / Job 边界拆分并建立状态交接，不删减表演与动作细节。

三道检查都在生成前，脚本只查格式、语义质量由独立 AI 审计：

| 阶段 | 谁做 | 时机 | 检查什么 |
|---|---|---|---|
| **G1 写作前** | 主窗口创作主体 | 每集一次 | 设计完整、时间轴覆盖全片、人物/表演/镜头/空间已设计；样板合格才继续逐批写 |
| **G2 每批审计** | 独立审计 AI | 每批一次 | 对照母稿切片：导演意图、微表情、动作过程、人物位置、镜头变化有无丢失 |
| **G3 全片一致性** | 独立审计 AI | 每集一次 | 先查全片状态账本与批次审计结果，有疑点再回查原文；跨集只查变化与交接 |

分级与输出格式见 `core/quality/prompt-self-audit.md`，九项内部结构与五大约束见 `core/quality/h3-prompt-integrity.md`。**没有"生成后用 AI 审视频"这一环**：生成后的确定性校验由脚本完成，艺术判断由用户确认。

---

## 项目结构（摘要）

```text
SKILL.md / AGENT_START_HERE.md   入口与路由
core/quality/                   质量与权限制度（唯一权威）
skills/                         各业务线与专项 Skill
scripts/h3av.py                 CLI 唯一执行入口
apps/h3av_ui/                   桌面工程台
launcher/entry.py               单入口启动壳（无参数开 UI / 带参数转 CLI）
templates/                      工程 / 工作流 / 启动脚本模板
runner/run_all.py               生成 Runner（工程内会放一份副本）
dance-quality-system/           舞蹈编排与镜头的可机检质量系统
```

完整目录与文档导航见 `AGENT_START_HERE.md` 与 `core/quality/README.md`。**升级**：`git pull --ff-only` → 重跑安装脚本 → `h3av.py doctor` 校验版本指纹。
