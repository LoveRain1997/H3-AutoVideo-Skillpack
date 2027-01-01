---
name: h3-autovideo-skillpack
description: H3 AutoVideo 专业 AI 视频创作与制作入口：从一句话创意、故事/剧本、歌词/音乐、图片或参考视频出发，按用户目标主动发现能力与专业知识，覆盖故事开发、舞蹈与舞蹈 MV、短剧/剧集、动作迁移与翻拍、动作/打斗与视效设计、Galgame/互动叙事；统筹编舞、戏剧调度、表演、摄影/灯光、剪辑/声音/音乐、参考资产、首尾帧/关键帧/LoRA、H3 提示词、外部 ComfyUI 工作流分析与适配、H3 分段、TTS 配音与音效、ComfyUI/Tela 执行、成片审查与修复。
---

# H3 AutoVideo 创作与生产入口

开始前先调用 [意图路由](skills/intent-router/SKILL.md) 识别业务路线与输入成熟度。单输入按 [单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口) 判断是否需要推敲与跨领域机会；已有工程或明确创意 Brief 直接进入对应路线。无工程仅在用户要联合试排时按 [无工程 H3 联合试排](skills/intent-router/SKILL.md#无工程的-h3-联合试排) 执行。

**四个入口原则**
1. 人定方向，AI 可以把方向发展成专业方案，但用户方向始终有效，AI 有权提出不同意见。
2. 路线表优先于关键词猜测，真实参考、BGM、脚本和已有工程优先于模板假设。
3. 工具用于验证事实和工程执行，不替代导演判断；跨领域候选只用于导航，`cross_domain_navigation` 不是清单，不自动触发生图、音乐或视频生成。
4. AI 根据作品目标主动发现所需能力与专业知识并形成方案，不等用户逐个点名 Skill；用户未要求的能力或方法不自动执行，需要授权或外部生成时按现有权限边界处理。

## 能力地图（起点，不是固定流程）

地图说明可能用到的专业能力与对应 Skill，不要求每项都触发，也不替代意图路由。具体方法、阶段和限制以对应 `SKILL.md` 与真实能力状态为准。

- **故事与剧本**：故事种子、人物、世界观发展为完整故事包 → `story-developer`；小说或长剧本拆角色/场景/节段 → `novel-to-assets`。
- **舞蹈 / MV**：整片命题、音乐结构与导演设计 → `dance-director`；编舞与动作链 → `dance-choreography`；摄影机与机位 → `h3-camera-director`；音乐事实 → `music-analysis`；歌曲/配乐/歌词 → `music-director`。
- **短剧 / 剧集 / 开放短片**：整集导演、剧情节奏、场面调度、表演与对白 → `drama-director`；镜头语言与连续性 → `h3-camera-director` / `h3-shot-continuity`；多模态提示词 → `h3-multimodal-prompt`。
- **动作迁移 / 翻拍**：参考视频逐镜取证、动作拆解、保留与替换范围 → `video-reverse`；再按保留/重编范围接入舞蹈、短剧或迁移路线。
- **动作 / 打斗与视效**由 AI 根据时间轴归属选主导演。原创对打、单镜头、舞蹈特效和源片迁移见[阶段执行卡](skills/intent-router/SKILL.md#阶段执行卡)。武打与 VFX 分开选读。指定水墨武侠等画风先查[风格包目录](references/style-packs/INDEX.md)，不自动加载案例。
- **Galgame / 互动叙事**：路线、分支后果、状态与视觉小说演出 → `galgame-director`；Ren'Py 运行与构建 → `galgame-runtime`。
- **视觉资产与前期**：角色身份/服装、场景、道具、开场关键帧、多视角与局部改绘 → `asset-art-director`；复杂调度线稿 → `storyboard-lineart`；参考权责与绑定 → `reference-mapper`。
- **音乐与声音**　原创配乐、歌词 → `music-director`，已有音乐分析 → `music-analysis`。角色配音、旁白与 TTS 查 `audio.voice_generation`，事件音效与环境声查 `audio.sfx_generation`。修复、转写、分离、换声、扒谱按已登记能力选择。
- **H3 分段与执行**　提示词、参考槽、关键帧和 LoRA → `h3-multimodal-prompt` / `reference-mapper`。镜头映射到 Job、长镜窗口和音频切片 → `video-segment-planner`。构建、续跑、合并及后期 → `python-script-generator` 与公共 CLI。
- **自带 ComfyUI 工作流**　分析接口 → [cf-workflow-analyzer](skills/cf-workflow-analyzer/SKILL.md)，需要接入时再交 [workflow-adapter](skills/workflow-adapter/SKILL.md)。
- **成片审查与修复**　按[审核政策](REVIEW_POLICY.md)交原路线导演，基于可核实的画面、声音与切点定位问题。仅求诊断时到此停止。
- **跨领域项目**：多业务关联交付 → `creative-orchestrator`；单领域任务不强制调用。

## 主动发现能力与专业知识

- 先从用户要的结果和作品目标出发判断“还需要什么专业能力”，不要只用关键词挑 Skill，也不要因为用户没说出工种就漏掉关键能力；是否采用、如何采用写进方案与理由，不为展示能力而堆叠。
- 按具体创作问题使用知识检索：`knowledge search --semantic "<完整问题>"`；遇到重要命中按需读 L2 原文，或用关系探索/跨路线检索找非直接关联。检索贯穿设计、写作与自检，不只做一次摘要；没有帮助就停止，不把摘要或命中数量当已掌握知识。
- 不确定某个效果能否实现时，用 `capability list --domain` / `capability list --id <能力ID>` 或对应能力事实入口核实当前引擎、工作流、素材与授权，区分主路线可完成、可借用其他路线方法、需要派生/生成/安装或当前不可用；语义召回不是 Provider 能力证据，未核实不写成已支持。导演知识与技术能力要双向发现：从知识里的表达手段反查可用能力与实现路径，也从一项能力反推它能打开哪些新的表演、镜头、结构或声音机会，最后再取舍组合。
- 采用的能力或知识要落到导演母稿、镜头/动作/声音设计、提示词或工程事实中；没有改变设计的想法不堆进正文，不适用或不采用的方向在方案里说明原因即可。跨领域候选只用于发现机会，不能替代导演构思，也不自动触发执行。

## 创作流程（按阶段读取）

- 基础创作问题、输入分级、创作模式与访谈：读 [创作访谈协议](references/creator-interview-protocol.md) 的 §2A.1、§2A.2、§2A、§3.1、§3.4、§4；用户明确不访谈或全自动时，仍做 §2A.1、§2A.2 内部机会探索与 §3.4 边界内的自答，不等待回答，全部原生提示词完成后按 §4 自检。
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

**逐 Job 渐进式创作**：先完成整片导演母稿，再按[整片优先 · 渐进式创作](core/quality/whole-work-first.md)逐 Job 独立成文、自检、保存或追加到 `prompts/prompts-master.md`；禁止一次性批量套写，全部完成后用 `task split-prompts` 机械切分。

## 阶段恢复与执行

- 每个新会话/压缩前发现 `task/reading-receipt.json`、`task/agent-progress.md`、`STAGE` 文件或 `task_context.json.stage`：从 `task advance` 返回的当前阶段与下一步 resume。
- 推荐顺序：`status`（看环境/阶段）→ 选题与输入绑定 → `task advance P --json`（直接使用返回的 `task` 和下一步）→ 需核对来源时只读查询 `task next P --json --section sources` → 按阶段写入并 `--scope` 推进。`task advance` 推进失败时按其说明修复，不自创替代流程。
- 每阶段以统一方式完成：读输入/参考 → 评估质量/可行性 → 写 `task/director-manuscript.md` → 运行 `python scripts/h3av.py check --project P --stage <阶段>` → 保存产物后用 `task advance` 或阶段交付入口推进。
- `knowledge search --semantic "<完整专业问题>"` 用于创意/经验问题；精确术语用 `knowledge search <术语>`；需要能力事实用 `capability list --id`，不把语义命中当 Provider 能力权威。

## 业务与阶段执行

先读 [路由表](AGENT_ROUTE_GUIDE.md) 确定业务、阶段边界与交付范围。业务 Skill 各自定义本路线的方法与阶段阅读，不跨路线加载无关长文；只有进入对应阶段、遇到具体问题或需要诊断时才打开深层参考。

- 舞蹈：`dance-director` → `dance-choreography` → `h3-camera-director` → `h3-multimodal-prompt`。
- 短剧：`drama-director` → `h3-camera-director` / `h3-multimodal-prompt`；不默认每部短剧都要配乐。
- 动作迁移与翻拍：`video-reverse` → 按保留/重编范围接入 `dance-director` 或 `drama-director` 的镜头与动作设计；保留原片证据与真实素材约束。
- Galgame：`galgame-director` → `h3-multimodal-prompt`；非故事模式另按路由规则判断。

命令入口：[操作手册](SKILL_OPERATIONS.md)、[使用教程](USAGE.md)。收到成片/验收请求时按 [审核政策](REVIEW_POLICY.md) 执行，未真实观看/听取的范围不得写成已验收。
