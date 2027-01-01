---
name: h3-autovideo-skillpack
description: 专业 AI 视频创作与生产 Skillpack，覆盖舞蹈 MV、短剧、动作迁移与 Galgame 路线；负责导演判断、专业方法调用与公共 CLI 工程执行。
---

# H3 AutoVideo 创作与生产入口

开始前先调用 [意图路由](skills/intent-router/SKILL.md) 识别业务路线与输入成熟度。单输入按 [单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口) 判断是否需要推敲与跨领域机会；已有工程或明确创意 Brief 直接进入对应路线。无工程仅在用户要联合试排时按 [无工程 H3 联合试排](skills/intent-router/SKILL.md#无工程的-h3-联合试排) 执行。

**三个入口原则**
1. 人定方向，AI 可以把方向发展成专业方案，但用户方向始终有效，AI 有权提出不同意见。
2. 路线表优先于关键词猜测，真实参考、BGM、脚本和已有工程优先于模板假设。
3. 工具用于验证事实和工程执行，不替代导演判断；跨领域候选只用于导航，`cross_domain_navigation` 不是清单，不自动触发生图、音乐或视频生成。

## 创作流程（按阶段读取）

- 基础创作问题、输入分级、创作模式与访谈：读 [创作访谈协议](references/creator-interview-protocol.md) 的 §2A.1、§2A、§3.1、§2A.2；用户明确不访谈时，只跑 §2A.1，随后按 §2A 自问潜在创意机会，必要时提醒用户可选 §2A.2，不做强交互。
- 整片设计与分镜推进读 [整片优先](core/quality/whole-work-first.md)；知识入口与读取方式读 [知识使用协议](references/agent-knowledge-use-protocol.md)，按 [阅读合同](core/quality/route-reading-contract.json) 实态化、按需展开，不把 L1 摘要当正文，不因候选导航引入未获授权的素材、分支或生成任务。
- **导演母稿是唯一艺术权威**：自然语言母稿 `task/director-manuscript.md` 承载故事、分镜、镜头、动作、运镜、声音与美学取舍；路由元数据、Job 工程字段只服务执行，不替导演决定艺术内容。
- 导演决策与权限边界见 [导演主权](core/quality/director-sovereignty.md)；整片/阶段/镜头/生产的专业质量判断按相关业务 Skill 与质量协议执行，不设独立艺术评分器。

## 定位与权限

Skillpack 可以位于 Git 仓库、资产库/共享盘或任意安装根目录；相邻路径不必位于同一目录。阅读顺序：
1. 当前用户材料、`materials/`、`INPUT_MANIFEST.json` 与开放补料优先于模板。
2. 只有用户材料缺失时，才用 `python scripts/h3av.py status`（只读）确认当前根目录、阶段与可用入口。
3. 实际使用公共命令前先探测：`python scripts/h3av.py status`；没有 BGM、图片、视频素材或指定能力时，不据此阻断后续方案。
4. 配置 `H3AV_SKILLPACK_ROOT` 时以它优先；跨机器、下载 skill、压缩包或目录改名时，不依赖旧机器的绝对路径。
5. 未获用户授权不探本机图像/视频模型；环境探测只报告可用性，不替代创作决策。

**权限边界**：只改导演母稿、创作数据与原生提示词；不得改公共 Python、Schema、校验器或测试来换 PASS，不得伪造阅读/审核回执或谎报未运行的检查。需要改变公共结构时，选用已有的合法替代路线，不自行造新字段或旁路。

**逐 Job 渐进式创作**：先完成整片导演母稿，再逐 Job 读取当前上下文（母稿、前后提示词原文、音乐事实、实际参考图/成片、按问题检索的专业知识）→ 独立成文 → 落笔自检并修正 → 保存或追加到 `prompts/prompts-master.md` → 恢复下一 Job 上下文。禁止一次性批量套写全部 Job 或让脚本代写艺术正文；全部完成后可用 `task split-prompts` 机械切分，详见[整片优先 · 渐进式创作](core/quality/whole-work-first.md)。

## 阶段恢复与执行

- 每个新会话/压缩前发现 `task/reading-receipt.json`、`task/agent-progress.md`、`STAGE` 文件或 `task_context.json.stage`：从 `task advance` 返回的当前阶段与下一步 resume。
- 推荐顺序：`status`（看环境/阶段）→ 选题与输入绑定 → `task advance P --json`（确认当前阶段、下一步、`task`、`section_queries`）→ 只读查询来源用 `task next P --json --brief` → 按阶段写入并 `--scope` 推进。`task advance` 推进失败时按其说明修复，不自创替代流程。
- 每阶段以统一方式完成：读输入/参考 → 评估质量/可行性 → 写 `task/director-manuscript.md` → 运行 `python scripts/h3av.py check --project P --stage <阶段>` → 保存产物后用 `task advance` 或阶段交付入口推进。
- `knowledge search --semantic "<完整专业问题>"` 用于创意/经验问题；精确术语用 `knowledge search <术语>`；需要能力事实用 `capability list --id`，不把语义命中当 Provider 能力权威。

## 业务与阶段执行

先读 [路由表](AGENT_ROUTE_GUIDE.md) 确定业务、阶段边界与交付范围。业务 Skill 各自定义本路线的方法与阶段阅读，不跨路线加载无关长文；只有进入对应阶段、遇到具体问题或需要诊断时才打开深层参考。

- 舞蹈：`dance-director` → `dance-choreography` → `h3-camera-director` → `h3-multimodal-prompt`。
- 短剧：`drama-director` → `h3-camera-director` / `h3-multimodal-prompt`；不默认每部短剧都要配乐。
- 动作迁移与翻拍：`video-reverse` → `intent-router` → `motion-transfer` 相关 Skill；保留原片证据与真实素材约束。
- Galgame：`galgame-director` → `h3-multimodal-prompt`；非故事模式另按路由规则判断。

命令入口：[操作手册](SKILL_OPERATIONS.md)、[使用教程](USAGE.md)。收到成片/验收请求时按 [审核政策](REVIEW_POLICY.md) 执行，未真实观看/听取的范围不得写成已验收。
