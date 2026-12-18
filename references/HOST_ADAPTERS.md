# 宿主适配层（Host Adapters）—— 可选自动化，不承载核心逻辑

> **普通 Skill 是第一优先级兼容对象。** Portable Core（`scripts/h3av.py`）在任何能跑 Python 的 Agent 里独立可用。宿主 Hook 只是把原生生命周期事件映射到 Core 的五个通用事件上，避免每家重复实现用户知识库、初始化器或更新器。

## 阶段阅读与中断恢复

宿主只需发现唯一根 SKILL.md。DSH 的根与各子 Skill 都有 SKILLPACK_ROOT，子 Skill 本地 references 随卡片安装，仅用于宿主方便打开；脚本、schema、跨 Skill 引用与最新原文统一以完整源仓库为权威。Windows/Shell 入口共用 `python scripts/h3av.py install-dsh`，显式安装才写宿主目录；预检所有目标文件，有任何冲突则不复制本批并返回非零。旧卡片与用户修改无法可靠区分时保留旧文件，用户核对后移到 skills 目录外的备份再重跑；不自动覆盖、不删文件、不下载。没有 Hook 时直接使用同一 CLI。

视频工程先 inspect。新工程从 intake 开始，使用 task next --json 自动获取 stage_context，按 continue_command 续读当前核心原文；按需使用 reading plan/page，将返回的 text 交给当前模型。每页保留原路径、阶段和 next_cursor；继续时不重复传起止行。宿主截断 JSON 时缩小 max-bytes，重取同一页。游标过期时重新定位文件。主机可以自行按需查询 on_demand，不预取 deferred 或 excluded。各阶段 reading open --stage 默认提供有界正文并登记来源，恢复时 task next 重算实际合同，再决定能否继续。旧全文回执退役，按当前来源合同重新登记。

## 原生项目入口（P4）

在完整源仓库工作时，Codex/Cursor 使用 AGENTS.md，Claude Code 使用 CLAUDE.md 导入 AGENTS.md，Gemini CLI 使用 GEMINI.md 导入 AGENTS.md。入口只负责启动、恢复和权限边界；根 SKILL.md、task next 和实际合同才是创作及执行权威。没有复制导演知识，没有全局常驻长文。宿主原生指令属于上下文，不是硬性执行门禁。当前宿主 AI 自身就是执行者；不要因为 Skill 中出现某宿主名字而寻找、安装、启动或登录其他 AI/CLI，不访问其配置、凭据或缓存。G1/G2/G3 默认当前 AI 自审，已有原生独立能力可增强；外部适配器仅明确授权时调用。

外部工作区（用户工程目录或其已授权上级）可显式建立一份轻量导航桥：

```bash
python scripts/h3av.py host status --host codex --workspace P
python scripts/h3av.py host attach --host codex --workspace P
python scripts/h3av.py host attach --host codex --workspace P --apply
```

host 取 codex / cursor / claude / gemini / generic；Codex 与 Cursor 共用 AGENTS.md，避免重复注入，Claude/Gemini 各用原生项目上下文文件。status 和默认 attach 仅预览；--apply 只独占创建缺失入口，不改既有文件。CONFLICT 返回建议正文供用户手工合并，禁止自动覆盖或删除。入口含当前本地根路径，机器迁移后重新检查；本地路径不要提交到共享仓库。已在源仓库则使用版本化入口，不写入本机路径。关闭/移除入口由用户决定。没有 Shell 的普通模型可由宿主将同一入口和实际阶段正文交给模型，不能假装执行 CLI。

验证宿主接入：重启或重新加载当前工作区，在新会话提出实际 H3 任务，观察是否读取唯一根 SKILL.md，是否调用 task next 并处理 PARTIAL；检查无关任务不触发 H3。文件存在或 host status PRESENT 不证明宿主真实加载。宿主无权限访问外部源仓库时，须显式授权；不自动扩大权限。

参考官方文档：[Codex AGENTS.md](https://developers.openai.com/codex/guides/agents-md)、[Claude Code memory](https://code.claude.com/docs/en/memory)、[Cursor Rules](https://cursor.com/docs/rules)、[Gemini CLI project context](https://geminicli.com/docs/cli/gemini-md/)。

## 五个通用事件（Core 定义，宿主只映射）

| 通用事件 | 工作 | 调用 Core |
|---|---|---|
| `session_start` | 检查初始化状态、GitHub 版本（缓存 24h） | `h3av.py status` / `update --check` |
| `skill_invoke` | 补建空私人库（如缺失），按授权加载当前方向相关知识（去重，不每步注入） | `h3av.py status` / `private init` / `private search` / `knowledge search` |
| `before_execution` | 检查环境、模型、执行权限 | `h3av.py doctor`（Tela 另见状态机） |
| `after_file_change` | 维护知识索引与文件指纹 | `h3av.py knowledge verify` |
| `session_end` | 保存必要状态与诊断；有可复用经验时按策略建议保存，明确同意才落私人库（不写私人正文进公开日志） | Core 状态文件 / `private save` |

## 普通 Skill（无 Hook）

首次调用时由 `SKILL.md` 的"定位与恢复"执行 `h3av.py status || init`；之后每次轻量 `status`。**能力边界**：Agent 未调用本 Skill 时无法后台检测 GitHub——这不是缺陷，是通用 Skill 的正常边界，下次调用时补检即可。

## DSH（可选插件）

如需会话级自动化，安装独立 Host Adapter 插件，把 DSH 原生事件映射到通用事件：

- `agent/created` → `session_start`
- `agent/pre-step` → `skill_invoke`（⚠️ 瀑布式 Hook：必须调用 `next()` 并保留其他插件已注入的消息，不能覆盖原始消息）
- `tools/pre-execute` → `before_execution`（守卫：禁改官方 Skill、禁写私人资料进公开仓库、禁未确认下载）
- `tools/post-execute` → `after_file_change`
- `agent/turn-stopping` → `session_end`

第一版**不使用** `system-prompt/assemble` 重写系统提示词（权威变换，易影响其他插件）；用独立上下文注入消息。

## Codex / Claude Code 等

各宿主把 SessionStart / PreToolUse 等原生事件映射到同样的五个通用事件。Core 命令与用户数据目录完全一致——**跨宿主迁移不重建知识库**。Claude Code 事件名例如 SessionStart、PreToolUse、PostToolUse、Stop；Codex 按其插件 Hook 合同映射。每个适配层只做"事件转发 + 调用 Core"，零业务逻辑。

## 关闭适配层

任何宿主关闭 Hook 后，普通 Skill 路径仍完整可用：初始化、个人知识、版本检查、诊断、执行——全部由 `h3av.py` 在被调用时完成。验收要求：装了 Hook 是增强，不是前提。

升级 0.30.0：先备份用户工程与宿主修改，更新完整源仓库；执行 install-dsh，若冲突先核对并把旧副本移出 skills 目录，再重跑。不要删除用户自定义 Skill 或整个宿主目录。重启后核对 `python scripts/h3av.py skill-source` 与 SKILLPACK_ROOT。非 DSH 宿主直接使用源仓库根入口，无需安装全部子卡。旧阅读回执、引擎锁和执行回执不自动升级，详见 USAGE.md。

## 独立评审交接（按宿主真实可用工具）

`python scripts/h3av.py review prepare --project P --route drama` 生成或复用完整原文投喂，返回当前请求哈希、提示词清单和正文保存位置；不发起网络请求、不创建独立会话。过期投喂用显式 `--refresh` 替换，旧回执随哈希失效。

有真实独立上下文工具的宿主，创作 Agent 在提交生成前调用该工具一次（不是在自己上下文里切换角色）。给评审者的任务只包含完整投喂和评审要求，不附创作对话历史、不暗示结论。优先让评审只读输入并返回正文，由主 Agent 原样保存到 task/art-review.md，不授予改提示词、生成或安装权限。保留派发前的 request_sha256，不得在返回后重新取值。拿到真实子会话标识后才执行 `review write --project P --reviewer REAL_SESSION_ID --request-sha256 HASH_FROM_PREPARE`；未取得响应、上下文被截断、工具不可用，保持 PENDING。不得自动写 skip。用户明确豁免仍走现有 skip 命令。

- Claude Code：使用当前宿主实际暴露的独立 Agent/Subagent 工具（[官方说明](https://code.claude.com/docs/en/how-claude-code-works)），不要使用继承整段创作历史的 fork 作为独立审查。
- Codex 或其它具有多 Agent 工具的宿主：使用实际工具 schema 创建新的 reviewer 上下文；若没有该能力，不猜命令。OpenAI API 的 [multi-agent](https://developers.openai.com/api/docs/guides/agents-api/multi-agent) 是单独的可选宿主能力，并非普通 CLI 自动拥有。
- DSH：仅使用部署版本已经暴露的独立会话 API；没有适配实现则 PENDING，不凭 Hook 名称宣称成功。

`review status --project P` 只检查本地记录；REVIEWED 表示当前投喂/正文/提示词的内容完整性，不是签名认证，也不是审美通过。G2/G3 可按既有审计规则使用同样的独立上下文原则，但本命令不调度 G2/G3、不合并成片评审、不自动补签过去的生成。无新审美准入门槛、无新增持久化产物。
