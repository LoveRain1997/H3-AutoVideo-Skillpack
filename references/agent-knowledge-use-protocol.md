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
- **镜头级隔离**：项目允许某种风格，不代表每个镜头都使用。镜头 `knowledge_refs`（舞蹈 `task/storyboard.json` `segments[].shots[]`；短剧 `task/drama/drama-plan.json` `scenes[].shots[]`；动作迁移 `master/transfer-plan.json` `segments[]`；Galgame `task/galgame/story-master.json` `scenes[]`）必须是项目有效选择的子集。导演阶段可了解全片风格，单镜头生成只接收本镜声明的 L2/L3 模块；未声明的风格不注入。同一镜头还可写可选 `still_design`（`facts` / `composition` / `narrative` / 可选 `motif`）作为分镜静帧的三层画面意图，由导演撰写，写正式关键帧/多格分镜生图提示词时直接读取；它是导演设计，不是强制字段、审美评分或脚本判断项。
- **优先级覆盖**：① 用户明确要求与禁止项 ＞ ② 参考图视觉权责与项目锁定 ＞ ③ 当前场景及镜头导演意图 ＞ ④ 已选定特殊风格知识 ＞ ⑤ 已选定通用专业技法 ＞ ⑥ 历史案例与经验建议。低优先级知识不得覆盖高优先级创作授权（歌词/脚本里的气氛词不能诱导背景黑化、添加未授权特效，与视觉权限污染同类）。
- **工具**：`knowledge browse --route R [--project P]` 看四层索引、四态与紧凑 `related_map`（加 `--around <知识ID...>` 只看指定种子的关系邻域，不输出全目录）；`knowledge search ... [--project P]` 词面定位章节且跳过 `excluded` 与 `incompatible`；`knowledge chapter` 按精确标题读大纲或正文；`knowledge context --project P [--shot ID]` 看镜头级注入清单；`knowledge check --repo|--project P` 做事实检查（索引入口/文件存在、路由兼容、`requires` 硬依赖与 `related` 指针可解析、排除项未被加载、L3 未被列为全局必读/默认导航、镜头未注入未授权风格）。
- **诚实边界**：脚本只约束 Skill 构建的上下文、阅读计划、检索与结构化引用，**不能证明外部 AI 从未自行读取其他文件**，也不按关键词判断画面是否克苏鲁或是否有艺术质量；不以 Token 数作为艺术质量指标。

### 跨专业借用的边界

交付路线决定主导演、母稿与验收。通用艺术方法可跨专业借用，按[总索引](KNOWLEDGE_INDEX.md#跨专业组合)和 related 挑一段原文，写回本路线的动作、声音或镜头。条件技术须另核 Provider、模式、实际接线和授权。借用方法不导入另一条路线的字段、默认工作流或通过结论。显式排除、案例隔离与技术不兼容仍有效。

### 五种按需发现路径（任选或组合，不是五道必经流程）

专业知识从五处进入；按当前创作问题选择起点，不强制同时走完，不设最低读取数量或先后门禁。Python 只提供现有索引、关系、能力目录和章节原文，不按用户原话匹配关键词，也不替 AI 判定哪条知识适用。

| 路径 | 什么时候从这里进 | 现有入口 | 读完后要落到 |
|---|---|---|---|
| **任务驱动** | 已知当前要做舞蹈、短剧、翻拍/动作迁移或 Galgame，需要知道这项工作可能涉及哪些专业维度 | 根 `SKILL.md`、当前导演 `SKILL.md`、`task.creative_brief` 的 `cross_domain_navigation`、本索引 §0 与领域入口 | 在整片设计里判断编舞、音乐、摄影、剪辑、表演、声音、参考权责、连续性等哪些真的需要；不因目录存在就全部加载 |
| **创作问题与机会驱动** | 用户只说体验结果（“感染力”“高级感”“冲击力”“自然”“搞笑”“电影感”），或导演发现画面平、动作飘、没戏、节奏散；也包括用户只说“随机创作一支优秀的 MV / 做一部有创意的短剧”、还没有任何问题信号，但导演主动寻找作品机会 | `KNOWLEDGE_INDEX.md` §0 的人物/关系/动作/节奏/光影/声音/剪辑问题表与九个专项章节入口；`knowledge search` / `knowledge chapter` | 把体验词翻译成可分析的专业问题（如“笑点为什么在切镜里丢了”“慢歌为什么只剩匀速摆拍”），也把创作机会转成专业问题（如摄影机能否成为舞蹈表达的一部分、能否建立有辨识度的动作母题、用光影/剪辑/表演角色信息差创造价值），再读对应原文并把结论写进母稿与镜头。不是第六种路径，问题修复与机会发现共用这一个入口 |
| **知识关联** | 已找到一个相关知识点，想知道它的协同、替代、权衡或失败经验 | `knowledge browse --route R --around <知识ID...>`（关系邻域）、现有 Knowledge Graph、`related` / `requires` 关系 | 按当前镜头目标选择邻域里真正有用的机制；不把整张关系图当必读清单 |
| **能力驱动** | 导演已有设计，需要找一种动画、生成、参考、分析或交付能力来实现 | `knowledge browse --brief` / `capability list --domain "<领域>"` → `owner_skills` → `capability list --id <ID>` | 先有作品目标再选能力；用所属专业 Skill 核对适用与不适用条件、组合方式及本机实现状态，不为使用目录中的能力而改创作目标 |
| **Provider 驱动** | 已选定具体实现或模式（如 H3 Ref2VA / FL2VA / I2VA、ACE-Step、Qwen3-TTS、Qwen Image、Tela / ComfyUI） | `capability list --id <ID>` 或显式 `--use` 后的选择结果（含 `owner_skills`、实现 `notes`、`direction_source/direction_locator`）；通用导航查 `KNOWLEDGE_INDEX.md`「Provider 技术知识直达」，模式专属入口在所属专业 Skill（如 `h3-multimodal-prompt`） | 读所选实现对应的技术原文与字段/输入边界，再写提示词或执行配置；不用全库盲搜，也不必重读其他 Provider 的文档 |

**同一目录如何产生不同设计（AI 的召回责任）**：`knowledge browse --brief` 与 `cross_domain_navigation` 返回的是路线目录，不随 brief 变化；专业差异发生在 AI 把委托翻译成问题并选择原文之后。

| 委托 | AI 先拆出的创作问题与机会 | 按需查的专业入口（示例） | 设计应出现的方向差异 |
|---|---|---|---|
| 雨夜庭院，两名剑客决斗 | 兵器接触的发力、重心与攻防节奏；低照度雨夜如何看清动作；复杂动作过程是否需要动作分解宫格；击打/雨声与剪辑重音如何配合 | `L2.combat_melee` / `COMBAT-CHOREOGRAPHY.md`（§2.2 动作链与 §2.2.7 武打运镜）、`LIGHTING-REVEAL.md`、`KEYFRAME-DIRECTING.md`，按需考虑 `action_previsualization` | 高信息密度提示词；用正式动作分解宫格/首尾关键帧控制交锋节点；重点写支撑脚、兵器轨迹、接触停顿与镜头随招式加速；不加载午睡类留白模板 |
| 一只猫在午后窗台打盹 | 微动作与呼吸如何可见；窗光在毛色/窗台/尘埃上的缓慢变化；留白、观察视角和自然环境声如何形成松弛感 | `ACTING.md` / 表演观察、`LIGHTING-REVEAL.md`、`COMPOSITION.md`，不需要 `L2.combat_melee` 或动作分解宫格 | 低密度、较长镜头或少量切点；重点写光的移动、耳朵/尾巴的细小反应与窗台空间；不调用武打动作链、兵器接触或高密度动作提示词 |

若设计没有因委托产生这种差异，问题不在 CLI 输出，而在 AI 没有完成问题拆解、知识选择和应用。

**创作环境与知识发现**（同一套现用入口，不要求所有环境都调用工程命令）：

| 创作环境 | 怎么发现知识 |
|---|---|
| 无工程创作（纯自然语言创作、提示词试排） | AI 直接读当前专业 Skill、`KNOWLEDGE_INDEX.md` 与对应知识原文；可选用 `capability list` / `knowledge chapter` 查事实，不要求先建工程或先存在 `task.creative_brief` / `task.commands` |
| 已有工程 | 结合 CLI 返回的 `task.creative_brief`（候选不是需求清单）、`current_sources` 与 `task.commands` 查客观状态，再用同一套问题/关系/能力/Provider 入口补专业知识 |
| 已有完整设计 | 只补真实专业缺口，不重做已完成判断，也不因候选导航重复加载全部知识 |
| 已进入生成 / 提示词编译 | 读当前 Job 所选 Provider / 模式的专用技术原文与字段边界，不重查全目录；执行事实以当前工程和 `capability list --id` 为准 |

Provider 技术知识只约束“怎么实现”，不反客为主改变导演意图；能力目录登记或文档存在只说明技术路径，本机是否可用、是否已验证仍以 `capability list --id` 与实测记录为准。读后若知识没有改变任何设计或技术选择，不必为凑登记而读下一项。通用 Provider 导航只在 `KNOWLEDGE_INDEX.md` 维护一份，具体实现的技术入口由 `capability-catalog.json` 实现条目与所属专业 Skill 承担；本协议只定义发现方法，不重复维护 Provider 清单。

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

**专业知识发现与定位（先分对象 → 五源意图召回 → 章节交付 → 已知词检索）**：

1. **先分清五类对象：创作知识与执行/检查工具各就各位**

   检索或路由不把执行工具、检查脚本推到创作设计前面。「丰富运镜」「更有压迫感」的答案首先是导演设计，检查器只在设计落地后验证事实。

   | 对象 | 作用 | 例子 | 正确入口 |
   |---|---|---|---|
   | 创作知识 | 学习原理与机制 | 摄影透视与焦段、身体重心与动力、潜台词机制 | `knowledge browse` L1/L2 卡 → `knowledge chapter` |
   | 创作方法 | 形成「怎么选」的专业判断 | 景别与叙事距离、蓄力—爆发—回收、对峙与一击定局 | `knowledge chapter` 方法小节 + `--around` 关系邻域 |
   | 创作案例 | 理解有效机制与失败反例 | 导演试演案例、历史提示词与复盘（L3 默认隔离） | 索引定位后按权责读原文；案例借鉴机制不照搬身份场景 |
   | 执行能力 | 实现已经成立的设计 | H3 各模式、Tela/ComfyUI、ACE、TTS、MOSS、线稿/首尾帧控制 | `h3av capability list`（`--domain` 展开领域、`--id` 查详情）与工程内 `cross_domain_navigation` |
   | 检查工具 | 验证客观结构与证据 | 提示词语法合同、参考槽绑定核对、连续性/成片检查 | `task advance` 或 `h3av check` 在工程边界自动运行；不负责告诉你「怎么拍得更有表达」 |

2. **五源创作意图召回（共用同一套知识入口，不设五个流程、不产项目中间 JSON）**

   召回扩大创作选择空间，不替 AI 选定唯一答案。用户不懂术语时由 AI 做语义拆解；Python 只按显式 ID 或精确标题交付索引与章节，不做「用户词面 → 固定艺术模板」的路由映射。也不生成 `knowledge_graph.json`、`intent_recall.json`、`creative_opportunities.json` 等工程文件。

   | 召回来源 | 什么时候发生 | 共用的现有入口 |
   |---|---|---|
   | 业务路线召回 | 确定主路线进入设计时 | 当前路线兼容的 L1 `required` 导演知识（路线导演 Skill 与 `task advance` 上下文），构成主骨架 |
   | 显性意图召回 | 用户明确点名机制或画面（如一镜到底、关灯纯黑剪影） | AI 理解原意后查 `references/KNOWLEDGE_INDEX.md` §0 问题入口或 `knowledge chapter` 取对应章节，辨别实现机制再写设计 |
   | 隐含意图召回 | 用户只说外行体验词（压迫感、情绪张力、自然一点）时 | AI 先把体验词拆成多个专业子问题（参照上方“让她崩溃地哭出来”的八问拆法；如「压迫感」拆为对手后退与空间占位、机位高度与焦段透视、前景遮挡与人物尺度、回应延迟、环境声衰减与沉默、光影明暗分离、延迟反应镜头），再从 `knowledge browse` 的 L1/L2 卡与下方关系邻域找方法，由 AI 选择极简克制或高密度方案 |
   | 关系扩展召回 | 已从索引/问题入口选中若干相关知识 ID 时 | `python scripts/h3av.py knowledge browse --route R [--project P] --around <知识ID...> [--depth 1或2]`：只返回这些种子的关系邻域（紧凑 JSON，不带全目录，不自动注入正文） |
   | 设计缺口召回 | 构思、写词或审稿中发现具体毛病（台词截断、持物换手穿帮、站桩发光、慢歌匀速摆拍）时 | 用同一个 `--around <当前相关EID>` 查 `failures`/`alternatives`/`tradeoffs` 邻域；已知具体术语时再用 `knowledge search` 定位根因小节 |

   工程内 `reading plan` / `task next` 的 `knowledge_navigation` 与 `knowledge browse --route R [--project P]` 同时给出四态边界：按当前路线加载 L1，按问题/镜头需求在项目 `knowledge_policy.select` 与镜头 `knowledge_refs` 中选 L2，L3 风格/案例默认隔离。执行能力的跨领域候选由 `cross_domain_navigation` 提供，创作知识的跨领域协同由下面的 `related` 提供，两者不混用。

3. **轻量关系字段 `related`（唯一机器来源在现有注册表，创作关联与硬依赖分开）**

   - **存放位置**：`core/quality/route-reading-contract.json` 的 `progressive.knowledge_entries[eid].related`（L1/L2 按需声明，L3 隔离条目不作关系源也不作关系目标）；`references/KNOWLEDGE_INDEX.md` 不复制维护关系表。默认 `knowledge browse` 附带紧凑 `related_map`（只列已按四态过滤的目标 ID 或章节指针）；`--around` 返回带来源种子 `from`、关系类型 `relations` 和价值说明 `notes` 的候选列表及现成 `path`/`locator`。
   - **四种关系语义（字段键固定这四种，其它说明写进 `note`）**：

     | 键 | 职责 | `note` 怎么写 |
     |---|---|---|
     | `synergy` | 能共同增强当前效果的知识（含主技法的支持与跨域互补，不要求硬绑定） | 两者怎样配合放大效果，什么条件下其中一个已足够 |
     | `alternatives` | 实现相近观看目标的替代表达手法 | 什么情形下换这条路更好、与主手法气质差在哪 |
     | `tradeoffs` | 需要比较保留与牺牲的艺术/技术取舍对象 | 选 A 得到什么、失去什么，何时选 B |
     | `failures` | 常见失败机制与根因/解决知识 | 「失败现象 → 根因 → 改法方向」 |

   - **项格式**：ID 目标写 `"L2.micro_expression"` 或 `{"id": "L2.micro_expression", "note": "..."}`（运行时附目标首个文件 `path` 与可用 `locator`）；精确章节指针写 `{"path": "仓库相对路径.md", "locator": "## 完整标题", "note": "..."}`（`note` 必填，用于指向声景、光线、连续生成机制等未单列为知识卡的小节）。
   - **与 `requires` 的铁律分界**：`requires` 是前置依赖硬门禁——项目 `select` 或镜头 `knowledge_refs` 引用了某知识而未同时声明其 `requires`，`resolve` / `shot_context` 会报 `E_KNOWLEDGE_DEPENDENCY_MISSING` 并拒绝注入。因此协同、替代、取舍和失败经验**一律只写 `related`，绝不写进 `requires`**。
   - **四态优先、隔离、去重与静态校验**：`--around` 和 `related_map` 只从 `ka.resolve` 的 `required/selected/available` 状态取目标；`excluded`（项目排除或未 `select` 的 L3）与 `incompatible`（路线不兼容）以及未随包提供的条目，无论通过 ID 还是通过 `path` 指针关联都一律过滤（报告 `skipped_unavailable_targets` 计数，不泄露其正文定位价值）。同一目标被多个种子或多种关系指向时只出现一次并合并 `relations/notes/from`；`--depth 2` 只沿知识 ID 边走且用已访问集合防环，种子自身不列入候选。静态完整性由 `knowledge check --repo` 在 `ka.check_repo` 中强制核对（悬空/自环 ID、L3 目标、路线无交集、空关系列表、无效 `locator` 均报 `E_KNOWLEDGE_RELATED_INVALID`）。
   - **召回 ≠ 采用 ≠ 授权注入**：关系候选不是必读清单，不设关联数量下限或跨域配额。AI 只挑对当前作品有用的线索用 `knowledge chapter` 读正文；若决定让某镜头正式注入 L2/L3 模块，仍按现有规则写入项目 `knowledge_policy.select` 与镜头 `knowledge_refs`。

4. **章节直接交付（确定专业问题后的主路径）**：用通用命令 `python scripts/h3av.py knowledge chapter --path <文件> [--locator "<完整标题含 # 或章节号如 §2/2.1>"] [--route R] [--project P]`。不传 `--locator` 先返回大纲（精确标题、起止行、字数），选定后传 `--locator` 直接拿该节完整正文、行号与 sha256；`--locator` 接受 `references/KNOWLEDGE_INDEX.md` 反引号里的完整标题字符串，也接受纯章节号 `§2`/`2.1`（按标题数字前缀确定性匹配，不走关键词）；标题写错时返回 `LOCATOR_UNRESOLVED` 和相近候选标题供立即重试。`excluded`（含 L3 默认隔离）知识不会交付正文；若作品确需某 L3 风格，须由用户/导演授权写入 `knowledge_policy.select`。此命令所有专业领域共用，也可直接打开文件按行号阅读或用 `reading page` 续读。

5. **`knowledge search` 的正确定位（已知名称的词面定位器）**：它是**词面子串匹配**（多词按空白分别匹配），适合查**已经知道名称**的技术、机位/运镜、动作、方法、案例或模型限制，不适合理解创作意图或识别专业问题。检索命中只来自 `required/selected/available` 状态的章节：`excluded`（无论是否传 `--project`）与当前路线 `incompatible` 的条目一律跳过并在 `excluded_skipped`/`incompatible_skipped` 列出 ID；每条命中标 `kind_hint`（`creative_method` 创作方法原文 / `case` 案例参照），同分下 L1 通用方法排在 L2 特定技法之前。已明确术语时用 `python scripts/h3av.py knowledge search "<术语>" --library all [--project P]` 或指定库（camera/performance/drama/dance/continuity/music/combat/post_vfx/lighting_reveal/slow_accents 等），`knowledge search --motion` 查动作编号；`knowledge search --director` 只搜 L1 导演案例。命中后用 `knowledge chapter --path PATH --locator "命中 heading"` 读完整小节。

6. **0 命中六步恢复（搜索失败不终止学习）**：① 把口语词换成 1–2 个专业词或拆短词面重查；② 回到 `references/KNOWLEDGE_INDEX.md` §0 判断该问题属于哪个专业分类（摄影/表演/编舞/光色/声音/连续性…），或从已知相邻知识 ID 走 `--around` 关系邻域；③ 查上位或相邻概念（如“剪影变色”→“逆光/曝光/明暗对比”，“走路别扭”→“重心/步态/调度”）；④ 直接对候选文件运行 `knowledge chapter --path <文件>` 看大纲选节；⑤ 仍无则先用 AI 自身专业知识与作品上下文完成设计，并标明该部分来自导演自身判断；⑥ 确认仓库未覆盖且有复用价值时，才向用户建议登记新知识（普通创作不中断，也不写学习报告）。

7. **知识必须影响设计（六种结果之一，不产学习报告）**：读完一个章节后，它应当在设计中产生至少一种可指出的变化——① 选定或替换一个具体机位/景别/运动起止；② 改写一个动作顺序、动力或连接方式；③ 改变调度位置、遮挡关系或人物进出时机；④ 调整光色/构图/曝光的变化过程；⑤ 改变剪辑切点、声音进出或重音落点；⑥ 明确排除一个原本要用但会破坏意图的手法。只进上下文却不改变任何设计决定的知识属于无效加载；核对落点是母稿/分镜/提示词里的差异，不是“读书笔记 JSON”。独立评审根据完整作品判断有效性，不强制全文预读、不加知识数量门槛。

共享反推案例保留历史提示词和证据限制，不是现行语法标准。使用 `references/source-library/video-reverse-t2va-13.md` 时，先区分原片已证实事实、历史反推推断和当前导演改编；按当前参考权责替换身份、服装、环境和声音，时间窗与 Shot 结构由现行模式及实际能力决定。不得把儿童日常表演移植到成人化/性感设计，不从案例引入未经授权的外貌、素材或声轨。

**特殊场景有效提示词**：只在用户要求沉淀或维护知识库时，把可独立理解的最短原句放回对应技法小节，用效果词作标题，注明来源、判效人、关键输入条件、认可范围和失效表现。原文、推测和未验证改写分开。复用时先比对目标与输入条件，只取获认可的维度；例如只认可逆光时，编舞另选。保留旧版适用范围，新版本按实际复核结果更新。沿用原有分层和授权，项目私有信息不入库，不新增台账或默认阅读项。

**艺术机会探索（舞蹈/短剧）**：当任务开放、首稿同质化或某个舞句/戏剧块缺乏表达时，先用 `knowledge browse --route R --project P`（或 `knowledge_navigation`）查看可用的专业机会（L2 按需，L3 默认隔离；被排除的条目不可加载），从所需观看效果出发比较身体/空间、摄影、表演、声音和剪辑机制，而不是只检索已想出的风格/动作。实际采用的原文按现有协议读取并在原计划落实；若需要 L3 风格/案例，先由用户/导演明确授权并写入项目 `knowledge_policy.select`。可把案例的起点、刺激、身体/摄影响应、落幅和失败修正作为整体学习单元；保留有效机制而换掉原片身份与环境。历史反推、用户反馈、真实渲染和教学推演分别标明，不把文档当实拍证明。无需额外台账、阅读配额或自动识图。

**截断续读**：工具返回截断、目录、摘要或搜索片段时，不算读完。先用 task next 首屏 agent_head 的分区查询和 read_source（替换 PATH）读取实际原文；reading page --text 默认60行，续读命令在正文之前。如果宿主实际截断正文，先从最后真正读到的范围补齐，不能把工具生成的下一页游标当作已收到全部本页的证明。从最后一个成功读取的行号、章节或稳定锚点继续；覆盖完成前不得声称完整。只要来源仍可访问，AI 就自行续读，不把未读清单交给用户代办；确实不可访问时才说明缺口并降低结论范围。

**证据链（复用现有文件，不新建台账）**：

- 声明：来源写 `task/creative_context.json` 的 `sources[]`，只用现有 `source_id / kind / path / content_class / declared_coverage / read_ranges / role / notes`；不新增 `knowledge_sources[]`。`read_ranges[]` 只写 `start_line` / `end_line`，`range_sha256 / char_count / source_sha256` 由 `creative_context_resolver` 按实际文件回填并核对，不手算哈希。
- 用 task advance 的来源路径定位适用资料。按需用 reading plan、reading page 或 task next P --section sources --json 取得原文。阅读登记仅供追踪来源版本，不影响推进或运行。
- 可核对事实：项目有 v2 上下文并走 `h3av check` 时，`tools/creative_context_resolver.py` 读取真实文件，回填 `read_ranges` 哈希字段，把 `source_sha256 / byte_length / total_lines / verified_coverage` 写入 `computed.source_integrity`；`gate_status` 输出这些事实。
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

**表演素材库按需调用**：任务涉及人物情绪表演、面部特写、微表情、角色魅力或舞者神态时，导演按 performance 库定位 `references/human-performance-expression-library.md` 的完整适用条目（必要时全文），按动机与情境挑选，不无条件套用全部内容——性感舞蹈不必调用悲伤情绪链，开心角色不套委屈隐忍，离别场景可取情绪递进与强忍委屈，愤怒冲突可选爆发型或克制型。素材进入现有自由文本字段或自然语言导演母稿（编舞的 `motions[].description` / `visual_event`，短剧的表演自然语言与 H3 提示词；不写入已删除的 `performance_events.visible_behavior` 字段），不新增字段、不另立填表流程。素材库的面部/微表情词汇只用于表演构思与关键帧生图；编译 H3 视频提示词时改写为视线方向、头部朝向、呼吸与停顿、手部/身体动作等非五官的可执行过程，不写五官/脸型/肤色/面部描写。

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

