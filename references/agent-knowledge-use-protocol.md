# Agent 知识使用协议（把资料变成可追溯决策）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../REVIEW_POLICY.md)。

适用对象：所有阅读本 Skillpack 的 AI Agent。目的：防止「文件存在 ≠ 读过、读过摘要 ≠ 理解、理解原则 ≠ 能应用」三层断裂。

**读本文件的时机**：所有路线先执行 §0 的通用读取协议。§1–§5 的三层证据、`knowledge_trace` 与动作库规则，主要适用于舞蹈 / 动作迁移 / 短剧；其他路线不因这些字段被强制套用动作库流程。

**动作库（仅舞蹈路线）的定位**：`source-library/dance-motion-chain-h3-Rev1.14.md` 是供 AI 阅读、理解、检索、选择、组合、改编和创作的**知识来源**，不是动作白名单或许可清单。它提供身体机制知识，不拥有否决用户创作意图的权限：**用户当前的创作要求和明确边界优先于动作库条目**。

## 0.0 知识分层、按需加载与风格隔离（HR-00）

**原则：共享能力不等于共享风格，知识可用不等于默认读取。**

> 命名区分：本节 L0–L3 是「知识分层」（该不该读）；下文 §1 的 L1 索引 / L2 摘要 / L3 原文是「证据深度」（读得多深）；`core/quality/director-intent.md` 审核用的 L0 通用事实 / L1 任务类型 / L2 风格适配 / L3 项目专项是「评审视角」。三者不是同一维度，引用时写明语境。
 知识容量增长时，普通任务实际读取量不随知识库规模线性增长；索引与正文分离，以 `reading plan` / `task next` 返回的 `knowledge_navigation`（或 `knowledge browse --route R [--project P]`）作为索引入口（能力/适用条件/排除条件/文件入口），再按问题读原文；需要补充说明或按关键词定位时再打开 `references/KNOWLEDGE_INDEX.md`，不重复走两套导航。

| 层 | 内容 | 默认状态 |
|---|---|---|
| L0 核心执行 | 路由、参考图权责、连续性、交付合同、审核机制（路线合同 `current` 与核心 Skill） | `required` |
| L1 业务导演 | 舞蹈/MV、短剧、动作迁移、Galgame、音乐及共享导演判断 | `required`（仅当前路线兼容） |
| L2 专业技法 | 高速摄影、复杂编舞、武打攻防、特效导演、后期剪辑与图形风格（快切/闪切/负片/半色调/故障/VHS/印刷/图形色场）、Hero 构图、情绪蒙太奇、微表情、多人调度、电影构图、视觉母题、跨镜视觉尺度控制、色彩叙事、前后景/负空间 | `available`（默认只可检索） |
| L3 特殊风格与案例 | 水墨武侠、重型机甲特摄、魔导奇幻、克苏鲁与超现实、维多利亚（预留）、Hit & Run 案例、参考提示词案例 | `excluded`（默认隔离） |

四态：`required`（当前路线必读范围，阶段强绑定仍以阅读计划 `current` 为准）、`selected`（导演显式选择加载）、`available`（默认只可检索）、`excluded`（明确排除，不得主动加载或检索命中）。

- **项目级选择/排除**：`task/creative_context.json` 的可选 `knowledge_policy`（`select` / `exclude` / `exclude_layers` / `note`）。普通日常舞蹈且用户明确不要特效/幻想时，应把克苏鲁、机甲、武打、魔法特效等写入排除（或 `exclude_layers: ["L3"]`），而不是让 AI 读完再自行判断不用。
- **短剧需求交接**：意图路由先对照用户原句，在 `task/creative_context.json` 现有 `user_requirements` 中保留 `requirement_id / statement / evidence_excerpt`。明确要拍出交锋（如夺刀后反制）用 `kind=require_onscreen_combat`，明确要拍出影响动作或状态的特效用 `require_causal_vfx`。否定、只讲述往事、舞剑展示、纯装饰效果不据此归类。两类要求各自派生项目已选知识，无需重复填写 select。与排除冲突先澄清。设计将要求落到对应场景和镜头时间内的事件，同类只有一项要求时自动关联，多项时用事件 `requirement_refs` 引用各自的 `requirement_id`。脚本核对关联与时间覆盖，导演逐项核实原意。
- **导演语义选择责任**：知识可用不等于自动进上下文。进入设计前，主导演必须按 Scene/Shot 从原文和用户意图判断专业知识是否适用（例如是否真的发生实质攻防或特效因果，是否出现高密度快剪、蒙太奇、负片/半色调、故障/VHS/印刷/图形棚等可见后期语言，而不仅是出现词语、兵器或舞台表演），再通过 `knowledge browse --route R` 或 `task.drama_direction` 查模块入口并写入现有 `knowledge_policy.select` / `knowledge_refs`。不要求导演或用户先背模块 ID 或说出术语；不由 Python 按关键词判定，不新增第二套判断 JSON。选择知识只表示应读取和判断，不强制生成完整事件表；文戏、武戏和日常戏共存时只让相关 Scene/Shot 加载对应知识。
- **短剧事件**：按阅读合同 `progressive.drama_direction`，已写入攻防或特效事件就按需交付相应非风格章节。设计阶段默认只给章节定位（`task.drama_direction.chapters`），正文用 `task next --section capabilities`、`reading page` 或 `advance --details` 按需读完整技法段；Job 只在时间相交时收到自检段，显式排除优先。摘录不修改授权、阅读登记或艺术结论。
- **镜头级隔离**：项目允许某种风格，不代表每个镜头都使用。镜头 `knowledge_refs`（舞蹈 `task/storyboard.json` `segments[].shots[]`；短剧 `task/drama/drama-plan.json` `scenes[].shots[]`；动作迁移 `master/transfer-plan.json` `segments[]`；Galgame `task/galgame/story-master.json` `scenes[]`）必须是项目有效选择的子集。导演阶段可了解全片风格，单镜头生成只接收本镜声明的 L2/L3 模块；未声明的风格不注入。同一镜头还可写可选 `still_design`（`facts` / `composition` / `narrative` / 可选 `motif`）作为分镜静帧的三层画面意图，由导演撰写并原样传入 `storyboard_preview` packet 的 `director_still_context`；它是导演设计，不是强制字段、审美评分或脚本判断项。
- **优先级覆盖**：① 用户明确要求与禁止项 ＞ ② 参考图视觉权责与项目锁定 ＞ ③ 当前场景及镜头导演意图 ＞ ④ 已选定特殊风格知识 ＞ ⑤ 已选定通用专业技法 ＞ ⑥ 历史案例与经验建议。低优先级知识不得覆盖高优先级创作授权（歌词/脚本里的气氛词不能诱导背景黑化、添加未授权特效，与视觉权限污染同类）。
- **工具**：`knowledge browse --route R [--project P]` 看四层索引与四态；`knowledge search ... [--project P]` 跳过 excluded；`knowledge context --project P [--shot ID]` 看镜头级注入清单；`knowledge check --repo|--project P` 做事实检查（索引入口/文件存在、路由兼容、依赖可解析、排除项未被加载、L3 未被列为全局必读/默认导航、镜头未注入未授权风格）。
- **诚实边界**：脚本只约束 Skill 构建的上下文、阅读计划、检索与结构化引用，**不能证明外部 AI 从未自行读取其他文件**，也不按关键词判断画面是否克苏鲁或是否有艺术质量；不以 Token 数作为艺术质量指标。

## 0. 通用读取协议（所有路线）

读取策略是工作口径，不是新增 JSON 字段：

| 策略 | 含义 | 允许的结论 |
|---|---|---|
| `FULL_UNIT` | 完整覆盖本次用户指定的创作单元 | 可对该单元作整体判断 |
| `FULL_CORPUS` | 首次导入或知识库版本更新时完整覆盖可复用知识库 | 可声明该版本的全库覆盖已完成 |
| `TARGETED` | 只读与当前具体问题相关的原文范围 | 只能对读到的范围作判断 |
| `SAMPLED` | 按业务明确规定的采样方式覆盖资料 | 必须说明采样方法和未检查范围 |
| `NOT_APPLICABLE` | 本任务不需要该来源 | 不加载、不追问、不建虚假记录 |

**范围判定**：当前创作单元的全部用户物料用 `FULL_UNIT`；Skill 取执行卡及适用原文章节；仅明确执行全库导入或版本审计时用 `FULL_CORPUS`；日常创作按问题 `TARGETED`；案例和探索性比较才允许 `SAMPLED`；与任务无关的资料是 `NOT_APPLICABLE`。不得用“按需读取”把必需物料降成片段，也不得用“完整”把全部业务资料都塞进上下文。

**三级知识加载与文档时机**：

| 级别/阶段 | 加载范围 | 不做什么 |
|---|---|---|
| 全局知识（项目入口） | 根入口 `SKILL.md`、必要原则与 `references/user-intent-to-director.md` 意图转译 | 不在入口通读全库教材或 `USER_INPUT_GUIDE.md` |
| 路线专业（路线确定） | 对应路线导演 `SKILL.md` 与阅读计划 `current` 的整片/权责/提示词核心合同 | 不把别的路线合同或 `USER_INPUT_GUIDE.md` 列为当前必读 |
| 专项知识（创作问题/能力/提示词/验收出现） | 按下方问题入口与章节交付只读对应小节；工程执行只查必要 CLI 帮助/合同；结果验收读验收职责与相关专业知识 | 不为每个 Job 重复读取整套知识，也不新增缓存系统掩盖重复调用 |

**先发现问题，再寻知识（示例：用户只说“让她崩溃地哭出来”）**：先由 AI 把“情绪崩溃”拆成具体专业子问题——① 崩溃前她在压抑什么（目标/障碍/潜台词）；② 情绪是瞬间决堤还是强忍后破防（节拍与转折时机）；③ 眼神、视线方向与头部姿态怎么失控或回避；④ 呼吸、抽泣与停顿的节奏（身体先于心理）；⑤ 手和身体的小动作（擦拭、攥紧、蜷缩、手头事务中断）；⑥ 崩溃后残留的余韵（不是哭完立刻恢复平静）；⑦ 机位距离与景别给多少面部/身体信息（克制还是逼近）；⑧ 环境声、静默或音乐什么时候进入或退出。然后带着这些问题去定位对应专业章节，而不是把“崩溃”当一个关键词扔进搜索框就照抄第一条。

**专业知识发现与定位（问题入口 → 章节交付 → 已知词检索）**：
1. **问题入口（非术语需求首选）**：`references/KNOWLEDGE_INDEX.md` §0「分析问题入口」把普通语言创作问题（人物行为不自然、舞蹈缺乏发展、多人位置难表达、镜头缺表达力、音画缺联系、身份易漂移、长镜头难生成、视觉反差不明显等）映射到专业领域与具体章节标题；能力候选按 `KNOWLEDGE_INDEX.md`「能力发现四层入口」从 `knowledge browse --route R --stage design --brief "<需求>"` 的 `capability_navigation.domains` 逐层展开。`reading plan` / `task next` 的 `knowledge_navigation` 与 `knowledge browse --route R [--project P]` 同时给出四态边界：按当前路线加载 L1，按问题/镜头需求在项目 `knowledge_policy.select` 与镜头 `knowledge_refs` 中选 L2，L3 风格/案例默认隔离（`excluded` 不主动加载）。
2. **章节直接交付（确定专业问题后的主路径）**：用通用命令 `python scripts/h3av.py knowledge chapter --path <文件> [--locator "<完整标题含 #>"] [--route R] [--project P]`。不传 `--locator` 先返回大纲（精确标题、起止行、字数），选定后传 `--locator` 直接拿该节完整正文、行号与 sha256；标题写错时返回 `LOCATOR_UNRESOLVED` 和相近候选标题供立即重试。`excluded`（含 L3 默认隔离）知识不会交付正文；若作品确需某 L3 风格，须由用户/导演授权写入 `knowledge_policy.select`。此命令所有专业领域共用，不为每个领域建专用加载器；也可直接打开文件按行号阅读或用 `reading page` 续读。
3. **`knowledge search` 的正确定位（已知名称的精确工具）**：它是**词面子串匹配**（多词按空白分别匹配），适合查**已经知道名称**的技术、机位/运镜、动作、方法、案例、情绪条目或模型限制，不适合理解创作意图或识别专业问题。已明确术语时可用 `knowledge search "<术语>" --library all [--project P]` 或指定库（camera/performance/drama/dance/continuity/music/combat/post_vfx/lighting_reveal/slow_accents 等）、`knowledge search --motion` 查动作编号；常见口语名可先查原文检索别名表（如 `POST-PRODUCTION-VFX.md` §10），`knowledge search --director` 只搜 L1 导演案例。
4. **0 命中六步恢复（搜索失败不终止学习）**：① 把口语词换成 1–2 个专业词或拆短词面重查；② 回到 `KNOWLEDGE_INDEX.md` §0 判断该问题属于哪个专业分类（摄影/表演/编舞/光色/声音/连续性…）；③ 查该分类的上位概念或相邻概念（如“剪影变色”→“逆光/曝光/明暗对比”，“走路别扭”→“重心/步态/调度”）；④ 直接对候选文件运行 `knowledge chapter --path <文件>` 看大纲并读相关章节标题所在节；⑤ 仍无则先用 AI 自身专业知识与作品上下文完成设计，并明确标注该部分来自导演自身判断；⑥ 只有确认仓库确实未覆盖且对后续项目有复用价值时，才向用户建议是否登记为新知识（普通创作不因此中断，也不为学习过程产出学习报告）。
5. **知识必须影响设计（六种结果之一，不产学习报告）**：读完一个章节后，它应当在设计中产生至少一种可指出的变化——① 选定或替换一个具体机位/景别/运动起止；② 改写一个动作顺序、动力或连接方式；③ 改变调度位置、遮挡关系或人物进出时机；④ 调整光色/构图/曝光的变化过程；⑤ 改变剪辑切点、声音进出或重音落点；⑥ 明确排除一个原本要用但会破坏意图的手法。只写进上下文却一个决定都没改的知识属于无效加载；核对落点是母稿/分镜/提示词里对应设计的差异，不是新建“读书笔记 JSON”。独立评审根据完整作品判断有效性，不强制全文预读、不加知识数量门槛。

共享反推案例保留历史提示词和证据限制，不是现行语法标准。使用 `references/source-library/video-reverse-t2va-13.md` 时，先区分原片已证实事实、历史反推推断和当前导演改编；按当前参考权责替换身份、服装、环境和声音，时间窗与 Shot 结构由现行模式及实际能力决定。不得把儿童日常表演移植到成人化/性感设计，不从案例引入未经授权的外貌、素材或声轨。

**特殊场景有效提示词**：只在用户要求沉淀或维护知识库时，把可独立理解的最短原句放回对应技法小节，用效果词作标题，注明来源、判效人、关键输入条件、认可范围和失效表现。原文、推测和未验证改写分开。复用时先比对目标与输入条件，只取获认可的维度；例如只认可逆光时，编舞另选。保留旧版适用范围，新版本按实际复核结果更新。沿用原有分层和授权，项目私有信息不入库，不新增台账或默认阅读项。

**艺术机会探索（舞蹈/短剧）**：当任务开放、首稿同质化或某个舞句/戏剧块缺乏表达时，先用 `knowledge browse --route R --project P`（或 `knowledge_navigation`）查看可用的专业机会（L2 按需，L3 默认隔离；被排除的条目不可加载），从所需观看效果出发比较身体/空间、摄影、表演、声音和剪辑机制，而不是只检索已想出的风格/动作。实际采用的原文按现有协议读取并在原计划落实；若需要 L3 风格/案例，先由用户/导演明确授权并写入项目 `knowledge_policy.select`。可把案例的起点、刺激、身体/摄影响应、落幅和失败修正作为整体学习单元；保留有效机制而换掉原片身份与环境。历史反推、用户反馈、真实渲染和教学推演分别标明，不把文档当实拍证明。无需额外台账、阅读配额或自动识图。

**截断续读**：工具返回截断、目录、摘要或搜索片段时，不算读完。先用 task next 首屏 agent_head 的分区查询和 read_source（替换 PATH）读取实际原文；reading page --text 默认60行，续读命令在正文之前。如果宿主实际截断正文，先从最后真正读到的范围补齐，不能把工具生成的下一页游标当作已收到全部本页的证明。从最后一个成功读取的行号、章节或稳定锚点继续；覆盖完成前不得声称完整。只要来源仍可访问，AI 就自行续读，不把未读清单交给用户代办；确实不可访问时才说明缺口并降低结论范围。

**证据链（复用现有文件，不新建台账）**：

- 声明：来源写 `task/creative_context.json` 的 `sources[]`，只用现有 `source_id / kind / path / content_class / declared_coverage / read_ranges / role / notes`；不新增 `knowledge_sources[]`。
- 用 task advance 的来源路径定位适用资料。按需用 reading plan、reading page 或 task next P --section sources --json 取得原文。阅读登记仅供追踪来源版本，不影响推进或运行。
- 可核对事实：项目有 v2 上下文并走 `h3av check` 时，`tools/creative_context_resolver.py` 读取真实文件，把 `source_sha256 / byte_length / total_lines / verified_coverage` 写入 `computed.source_integrity`；`gate_status` 输出这些事实。
- 采用库条目：舞蹈路线按 §3 写 `task/knowledge_trace.json`；动作迁移、短剧按各自 Skill 的现有追溯字段，不另建平行表。
- 边界：`declared_coverage` 仍只用 `full / partial / none / unknown`；`verified_coverage` 是脚本核对结果。两者都只证明范围与文件事实，不证明 AI 已理解或创作正确。

## 1. 三层证据模型

| 层 | 含义 | 允许做什么 | 禁止做什么 |
|---|---|---|---|
| L1 索引 | `KNOWLEDGE_SOURCE_INDEX.md`、目录、章节标题 | 决定下一步读哪个文件 | 据此声称"已参考该知识" |
| L2 摘要 | `dance-motion-system.md`、`references/*.md` 摘要 | 定位原文条目编号 | 据此声称"已读过该条目" |
| L3 原文 | `source-library/dance-motion-chain-h3-Rev1.14.md` 里条目的完整「入态/分解/H3/来源」 | 引用、比较、改编 | 只看标题/编号就当读过 |

**L3 证据只适用于声明采用的库条目。** 写了 `chain` 编号的动作必须有 L3 证据。原创连接、动作变奏、综合编排不要求冒充库条目：它们在 `dance-composition.json` 里用 `description` 写清身体机制，来源标 original / adapted 即可。

## 2. 决策链（在哪一步用）

舞蹈路线：完整导入需求、参考图、音频与适用动作原文（按下述版本规则）→ 整体理解与综合创作（音乐、人物、服装、空间、镜头与动作知识在同一次判断里交叉，直接设计一支完整的舞；**不设独立预选清单阶段**）→ 写分镜 → 合同检查 → 最后分段，由 AI 整合写出完整 H3 提示词（`skills/h3-multimodal-prompt/SKILL.md`）。阶段见根 `SKILL.md`，详细产物见 `AGENT_ROUTE_GUIDE.md` 对应路线；短剧路线的对应链见 `skills/drama-director/SKILL.md`。

**阶段模式按整支舞的动作、风格和衔接需求查找原文，保留条目、出处与应用位置；目录或摘要只用于定位。** 不得以目录、摘要或关键词搜索结果替代实际采用的完整适用原文；不要求预读全库。

**表演素材库按需调用**：任务涉及人物情绪表演、面部特写、微表情、角色魅力或舞者神态时，导演按 performance 库定位 `references/human-performance-expression-library.md` 的完整适用条目（必要时全文），按动机与情境挑选，不无条件套用全部内容——性感舞蹈不必调用悲伤情绪链，开心角色不套委屈隐忍，离别场景可取情绪递进与强忍委屈，愤怒冲突可选爆发型或克制型。素材进入现有自由文本字段（编舞的 `motions[].description` / `visual_event`，短剧的 `performance_events.visible_behavior` 等），不新增字段、不另立填表流程。素材库的面部/微表情词汇只用于表演构思与关键帧生图；编译 H3 视频提示词时改写为视线方向、头部朝向、呼吸与停顿、手部/身体动作等非五官的可执行过程，不写五官/脸型/肤色/面部描写。

本文件规定通用读取（§0）、证据要求（§1）与记录字段（§3），不重复各业务创作流程。

## 3. 知识溯源记录（task/knowledge_trace.json）

每声明采用一条库条目，记录：

```json
{
  "source_file": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
  "locator": "### A13 展袖开臂链",
  "source_line": "《宅舞vs抖舞》左屏 10-12s",
  "read_status": "full_entry",
  "candidates_considered": ["A13", "A2"],
  "decision": "A13",
  "reason": "开场需从回眸姿态展开双臂，A13 入态=双臂体前交叉最接近首帧",
  "adaptation": "展袖幅度收小以保留矿洞空间锚定",
  "used_in": "SEG01 b0-b4"
}
```

- `read_status` 只能是 `full_entry` / `summary_only` / `unavailable`。非 `full_entry` 的条目不得作为最终稿依据。
- `candidates_considered` 可选：确有多个合适方案、比较能帮导演决策时才记录真实比较；一个最合适的来源可以直接选用，不设数量下限，也不要求跨章节各选一条。
- `decision` 必须指向库的真实原编号，`source_line` 必须来自实际条目。动作权威仍是 dance-composition.json；现有 check_composition.py 的 SOURCE-READ / SOURCE-LINE / SOURCE-QUOTE 校验的是 motions[].source 与真实条目的对应关系，不是对 knowledge_trace 自述的理解认证。最终 H3 正文不写库编号，审计按实际动作和时间窗对照原文；audit-basis 的 adopted_motion_read_plan 提供已采用条目完整范围与条目哈希。
- 不要求每一段、每个动作都有一条 trace 记录；只有 `dance-composition.json` 里声明了 `chain` 的动作需要对应条目。

## 3.1 Guidance / Pressure 的读取矩阵（不新增读取枚举）

两种 Grilling 模式共用已有阅读级别，无需登记回执。

| 任务模式 | 目标 Skill | 相关知识 | 执行实现 |
|---|---|---|---|
| Guidance 探索 | 目标 Skill 完整核心指令（FULL_UNIT） | 索引和与当前候选方向有关的完整知识单元；确定方向后再扩展 | 尚未进入执行时不加载全部节点/脚本；讨论能力时读能力说明 |
| 正式创作 | 当前路线规定的完整 Skill 与必读物料 | 该路线规定的完整知识范围；舞蹈按当前阅读合同取原文 | 按任务阶段读取实际执行能力 |
| Pressure 局部审计 | 被审查 Skill FULL_UNIT | 方案引用的每个知识单元 FULL_UNIT | 涉及执行的 Schema、目录、代码、Checker 和相关测试 FULL_UNIT |
| Pressure 全库审计 | 被审查 Skill FULL_UNIT | 目标知识库 FULL_CORPUS | 只审与审计目标有关的执行实现 |

`reading-receipt.json` 证明当前阶段来源身份（哈希 + 行数），**不证明 AI 理解正确或创作正确**；`task/knowledge_trace.json` 记录实际采用的来源，不是完整阅读回执。两者职责不得混用。

## 4. 降级规则（诚实优先）

| 情况 | 处理方式 |
|---|---|
| 原文库缺失 | 输出 `unverified_draft`，禁止标 final；在 trace 标 `unavailable`；原创编排仍可进行 |
| 某舞种动作库未随包 | 明确降级为通用编舞，标 `downgrade`，不得假称来自 Rev.1.14 |
| 只有一个候选适用 | 直接选用，无需解释 |
| 用户当前创作要求与库条目冲突 | 以用户要求为准，按原创或改编处理，在 trace 记录取舍 |

## 5. 诚实信号（出现即退回）

- 说"已参考 Rev.1.14"但声明了 `chain` 的动作在 trace 里没有条目编号与来源曲，或编号、行号、引句与库对不上。
- H3 正文出现库编号（`chain C10` 之类）；编号只留在设计文件与追溯记录里。
- 相机写多个行为堆叠（lateral slide + backward drift + close approach + arc）却各自没有触发与落幅。一个镜头里可以有多个摄影行为，前提是每个都有明确触发；镜头数量本身不是问题。
- 把案例里的 BPM、画幅、镜头、姿势、场景当成当前项目默认值。

以下**不是**问题，不触发退回：原创或综合编排的动作词；同一动作链在多段重复；连续多段都有旋转；固定机位或长停留；用户点名的大跳、一字马、转圈、拉远。这些由独立 AI 艺术评审结合完整作品判断。

