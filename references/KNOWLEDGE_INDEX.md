# H3 AutoVideo 知识总索引（L0–L3 · 四态 · 默认隔离）

> 这是知识导航入口，不是正文。索引只给**能力描述、适用条件、排除条件、依赖与文件入口**；AI 先读索引，再按当前导演问题/镜头需要读取对应原文。
> 机器可读的同一份注册表在 `core/quality/route-reading-contract.json` 的 `progressive.knowledge_architecture` 与 `progressive.knowledge_entries`；本文件与注册表必须一致（`python scripts/h3av.py knowledge check --repo` 会做事实核对）。

## 0. 分析问题入口（先问问题，再读原文）

索引不是知识，命中也不代表已经读过。按当前分析问题找到入口后，仍按阅读协议读取适用的完整原文；不要把“查过索引”当成“已经理解”。

| 分析问题 | 先看哪里 | 产出到哪 |
|---|---|---|
| 人物前倾还是摄影机推进，如何选择竖屏机位、处理跨镜曝光漂移 | [物理摄影机与运镜](physical-camera-and-movement.md) 的机位、朝向、竖屏反推案例与光色连续性 | 导演母稿、分镜摄影路径、提示词画面证据 |
| 这场戏为什么存在，转折和观众认知怎么变 | `skills/drama-director/references/short-drama-directing.md` 五步分析、`references/film-directing-knowledge/DIRECTING.md` | `director_intent`、Scene 功能与节拍 |
| 人物关系怎么用空间表达 | `references/film-directing-knowledge/BLOCKING.md` 空间基线、多人关系与三角形、遮挡 | `blocking`、调度取舍 |
| 多人对话怎么站、怎么切、谁挡谁 | `references/film-directing-knowledge/BLOCKING.md` 多人关系与三角形、`skills/h3-camera-director/SKILL.md` | `blocking`、`camera_design`、`edit_relation` |
| 打斗为什么像站桩发光，动作怎么受力 | `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` 完整攻防链、Hit & Run、反模式 | `combat_events`、Shot、`action_previsualization` |
| 打戏运镜为什么像普通跟拍，没有专业武打感 | `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` §2.2.7 武打运镜，`skills/h3-camera-director/references/trajectory-and-review.md` §10–11 | `camera_design`、`camera_events`、Shot 镜头正文 |
| 对白为什么没有戏，表演怎么落到身体 | `references/film-directing-knowledge/ACTING.md` 目标/障碍/策略、可见行为、表演残留 | `dialogue`、`performance_events` |
| 这个镜头为什么应该存在，空间允许怎么拍 | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` 摄影动机、切点、导演试演，`skills/drama-director/references/short-drama-directing.md` 镜头层 | Shot、`edit_relation`、`camera_design` |
| 快切、闪切、负片、半色调、故障、VHS/印刷、千禧Y2K或图形化后期风格怎么写，短切片有什么收益/代价，哪些交给参考或后期 | `references/film-directing-knowledge/POST-PRODUCTION-VFX.md` 三层执行路径、术语表、短切片收益与代价（§7）、检索别名（§10） | 剪辑/图形设计、需读知识引用、成片后期清单 |
| 关灯后如何保持真人摄影感，怎么选无衣人体轮廓、保留服装暗影或实心纯黑剪影 | `references/film-directing-knowledge/LIGHTING-REVEAL.md` §0 选择光影目标，§5 真实逆光无衣人体轮廓验收写法、保留服装暗影候选与实心剪影原句 | `art-direction`、`storyboard` 任务拆分、cut/keyframe 绑定、亮场/暗场独立提示词 |
| 慢歌为什么跳成匀速摆拍，卡点 LoRA 怎么配合动作速度曲线 | `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` 四类卡点、慢起快收、动静反差、局部/延迟/反拍、剪辑卡点与动作阶段词 | `dance-composition` 节奏、`storyboard` 动作时间轴、H3 动作动力学提示词 |
| 文案、台词、旁白、歌词、提示词正文或评审写得空、飘、像 AI 腔 | `references/writing-anti-ai-slop.md` §2 生成时默认写法（落笔即用），§3–§5 中文 A–F 模式与英文提示词空词、按文案类型落点，§6–§7 自检与改法 | 直接从初稿写成的文案/提示词/台词/评审，或复改、检测式审阅的模式清单与改法 |
| 这段戏在当前引擎和时长下能不能做 | `TELA_SETUP_GUIDE.md`、现有能力与连续性规则 | 能力请求、动作预演、未决项 |

## 使用范围

路线决定交付物。镜头可同时描述内容、媒介、风格、摄影、动作、特效、叙事功能及连续性，按依赖与失败代价决定深化程度。Hero 表示观看功能，Hit & Run 可用于动作、摄影或剪辑。技法与案例分开选，使用前者不授权后者的画风或实体。

`knowledge context --project P --shot ID` 按真实时间轴 ID 定位，舞蹈用 shots[].id。只对本镜采用的模块读取 files 给出的 start_line 至 end_line，按 reading page 的游标续完，定位失败先重查章节。审核依据的 direction_scope 给出来源指针、授权模块和章节摘要。文件存在、读取、独立审核与模型实测分别记证。证据等级从候选机制、单例实测、同条件复现到跨工程验证逐步积累；记录引擎版本、输入摘要、参数、实测差异、失败原因假设、修复和反例。不可把文本案例当已验证成片。

## 1. 四层（L0–L3）

| 层 | 名称 | 管什么 | 默认状态 |
|---|---|---|---|
| L0 | 核心执行层 | 路由、参考图权责、连续性、交付合同、审核机制（路线阅读合同的 `current` 来源与核心 Skill） | `required` |
| L1 | 业务导演层 | 舞蹈/MV、短剧、动作迁移、Galgame、音乐及共享导演判断 | `required`（只限当前路线兼容模块） |
| L2 | 专业技法层 | 高速摄影、复杂编舞、武打攻防、特效导演、特效后期剪辑与图形风格、Hero 构图、情绪蒙太奇、微表情、多人调度、电影构图、视觉母题、跨镜视觉尺度与色彩叙事、前后景/负空间、去 AI 味写作 | `available`（可检索，不进上下文） |
| L3 | 特殊风格与案例层 | 水墨武侠、重型机甲特摄、魔导奇幻、克苏鲁与超现实、维多利亚（预留）、Hit & Run 原始案例、各类参考提示词案例 | `excluded`（默认隔离） |

**共享能力不等于共享风格，知识可用不等于默认读取。** 通用技法即使来自某个特殊案例，也只把技法本身放进 L2；案例的角色、场景、法阵、怪物、数值与美术元素留在 L3。

## 2. 四态与项目/镜头声明

| 状态 | 含义 | 怎么写 |
|---|---|---|
| `required` | 当前路线默认必读范围（L0 + 当前路线 L1）；阶段强绑定仍以阅读计划 `current` 为准 | 路线合同决定；不需要手写 |
| `selected` | 项目已选 | 来自 `knowledge_policy.select` 或[短剧明确需求](agent-knowledge-use-protocol.md)；镜头 `knowledge_refs` 只引用项目有效选择 |
| `available` | 可检索但不进入当前上下文；不是推荐全读 | 不写任何字段；用 `knowledge search` 按问题定位 |
| `excluded` | 明确排除，不得主动加载或检索命中 | `knowledge_policy.exclude` / `exclude_layers`；或路由不兼容；L3 未选择时默认即为此态 |

项目级示例（普通日常舞蹈，明确不要特效/幻想/战斗）：

```json
"knowledge_policy": {
  "select": ["L2.micro_expression"],
  "exclude": ["L2.combat_melee", "L2.vfx_directing", "L2.mobile_casting", "L2.multi_stage_energy", "L2.visual_scale_escalation"],
  "exclude_layers": ["L3"],
  "note": "用户明确日常写实、无特效无幻想"
}
```

镜头级示例（项目允许克苏鲁风格，但只有部分镜头使用；单镜头只接收本镜 `knowledge_refs`）：

```json
// task/storyboard.json -> segments[].shots[] 或 task/drama/drama-plan.json -> scenes[].shots[]
{"shot_id": "SEG02-SH04", "knowledge_refs": ["L2.high_speed_camera", "L2.explosive_momentum"]}
```

- 项目 `select` 只代表“本片可能用到”；**未写入该镜 `knowledge_refs` 的 L2/L3 不会注入该镜**。
- 典型镜头表（奥黛丽 MV 例）：贵族书房开场=`L2.hero_composition`/`L2.micro_expression`（不注入克苏鲁实体）；普通旋裙=`L2.complex_choreography`/`L2.explosive_momentum`；镜面异常=项目级风格 + 本镜声明；精神闪避=`L2.high_speed_camera`+`L2.explosive_momentum`；最终空座=`L2.front_mid_back_negative_space`/`L1.performance_directing`（不注入高速摄影与持续特效）。

## 3. 优先级覆盖（低优先级不得覆盖高优先级）

1. 用户明确要求与禁止项
2. 参考图视觉权责与项目锁定
3. 当前场景及镜头导演意图
4. 已选定的特殊风格知识（L3）
5. 已选定的通用专业技法（L2）
6. 历史案例与经验建议（L3 案例/复盘）

例：用户要求保持图 1 的白天自然光，即使选择了克苏鲁风格也不得自动变成黑夜；用户明确不要特效，即使参考了 Hit & Run 的高速摄影，也不得生成能量冲击波。

## 4. L1 · 业务导演层（按路线）

| ID | 能力 | 适用 / 加载条件 | 排除条件 | 文件入口 |
|---|---|---|---|---|
| `L1.directing_judgment` | 全片判断：Spine、戏剧块、支点、类型合同、视点、导演声明 | 舞蹈/短片/动作迁移/Galgame 设计 | — | `references/film-directing-knowledge/DIRECTING.md`、`GLOSSARY.md` |
| `L1.camera_directing` | 物理机位、运动纪律、摄影/剪辑/声音联合设计 | 设计机位、光线、切点、声音 | — | `references/physical-camera-and-movement.md`、`film-directing-knowledge/CAMERA-EDIT-SOUND.md` |
| `L1.performance_directing` | 目标/障碍/策略/潜台词转可见行为 | 角色表演、情绪转折 | — | `references/film-directing-knowledge/ACTING.md` |
| `L1.space_blocking` | 空间基线、关系线、走位、遮挡 | 站位与空间调度 | — | `references/film-directing-knowledge/BLOCKING.md` |
| `L1.continuity` | 入态出态、交接、资产状态与参考帧继承 | 跨镜头连续性 | — | `references/segment-continuity-and-handoff.md`、`continuity-evidence.md`、`ASSET-STATES.md` |
| `L1.dance_directing` | 身体机制、支撑、节拍、衣料惯性、舞句空间 | 舞蹈 / 动作迁移 | 非舞蹈路线默认不加载 | `references/dance-motion-system.md` 等 4 篇（见 `film-directing-knowledge/README.md`） |
| `L1.dance_motion_library` | Rev.1.14 主动作库：身体机制/动作链/摄影范本 | 舞蹈路线按乐句检索并回读条目 | 不要求全文预读 | `references/source-library/dance-motion-chain-h3-Rev1.14.md` |
| `L1.drama_directing` | 短片叙事、场面、声音、视觉美术方向 | 短剧 / 动作迁移 | 非短剧路线默认不加载 | `skills/drama-director/references/*.md` |
| `L1.music_directing` | 作词、曲式、编曲、演唱、曲风、配乐 | 音乐路线 | 视频路线默认不加载（跨路线可检索） | `skills/music-director/references/*.md` |

## 5. L2 · 专业技法层（按镜头需求选择）

| ID | 能力 | 适用 / 加载条件 | 排除条件 | 依赖 | 文件入口（章节） |
|---|---|---|---|---|---|
| `L2.lighting_reveal` | 光影揭示与剪影反差：真实逆光无衣人体轮廓、保留服装暗影、实心剪影、暗场原句与硬切 | 需要靠照明状态改变显隐服装/轮廓信息，或用户明确提到光影揭示/剪影反差 | 普通日常舞蹈且无照明叙事；用户明确全程看清服装/不要暗场/不要闪；无实景逆光条件 | — | `references/film-directing-knowledge/LIGHTING-REVEAL.md` |
| `L2.slow_rhythm_accents` | 慢歌卡点与节奏层次：动作/停顿/运镜/剪辑四类卡点、慢起快收、动静反差、局部/延迟/反拍、剪辑卡点与卡点 LoRA 动作动力学 | 慢歌被写成匀速摆拍、需要慢而准的落点与卡点 LoRA 配合、用户提到慢歌卡点/节奏层次 | 快节奏纯炫技、无音乐驱动或用户明确要求完全匀速/冥想式流动 | — | `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` |
| `L2.dance_vfx` | 舞蹈特效触发、消退与曝光 | 明确选择舞蹈特效 | 未授权特效 | — | `references/film-directing-knowledge/DANCE-VFX.md` |
| `L2.high_speed_camera` | Tracking Burst、Whip Pan、Impact Cut、Camera Lag、Reacquisition、Speed Contrast | 高速运动镜头、目标出画后重新捕捉、快慢反差 | 普通静态镜头；明确不要高速运镜 | — | `skills/h3-camera-director/references/trajectory-and-review.md` §11 |
| `L2.explosive_momentum` | 爆发、制动、换位、动量继承、快速回脸 | 复杂动作、重拍爆发、双人接力 | 普通舒缓舞句 | — | `film-directing-knowledge/DANCE-SPACE.md` §9 |
| `L2.moving_hero` | Moving Hero：运动中高潮构图与视觉锚点 | 动态 Hero：旋裙、回眸、走秀高潮 | 固定机位静态构图 | — | `trajectory-and-review.md` §11 |
| `L2.emotional_montage` | 动作与情绪交叉剪辑、切点后重建空间 | 情绪特写与动作互切、情绪蒙太奇 | 单镜头无剪辑 | — | `CAMERA-EDIT-SOUND.md` §3 |
| `L2.visual_scale_escalation` | 特效能量的多阶段尺度蓄放（局部蓄能→结构成形→尺度扩大→释放→衰减） | 视觉高潮需要特效能量的多阶段蓄放 | 明确不要特效/超常尺度 | `L2.vfx_directing` | `VFX-DIRECTING.md` §1.1 |
| `L2.visual_scale_progression` | 跨镜头视觉尺度控制：人物内部→身体/道具→空间/建筑→环境/天空→回到人物；正常参照、每镜一级跃迁、高潮后回收（不依赖特效） | 视觉高潮设计、跨镜尺度递进 | 明确不需要跨镜尺度设计或仅单镜任务 | — | `film-directing-knowledge/VISUAL-NARRATIVE.md` §3 |
| `L2.color_narrative` | 跨镜头色彩叙事：色彩基线、事件触发的色彩转折、母题色与色温/光比推进 | 跨镜色彩推进或色彩/光比转折 | 单镜任务；参考图/用户已锁定色彩且无跨镜需求 | — | `film-directing-knowledge/VISUAL-NARRATIVE.md` §4 |
| `L2.cinematic_composition` | 电影级构图：视觉中心与层级、非对称平衡、多层框景、尺度反差、叙事负空间、动态几何、不完整对称、光影构图 | 摄影设计需要决定画面为什么这样取景 | 简单正拍/空镜/极简构图同样合法；不强制每镜使用多种手法 | — | `film-directing-knowledge/COMPOSITION.md` |
| `L2.front_mid_back_negative_space` | 前中后景、负空间、遮挡层次（通用构图） | 摄影设计、空间层次 | 不强制每镜使用 | — | `film-directing-knowledge/COMPOSITION.md` §2、`BLOCKING.md` §4 |
| `L2.complex_choreography` | 独舞/双人/群舞空间谱、路径、支撑与镜头关系 | 复杂编舞、群舞调度 | 普通单人或静态舞句 | — | `film-directing-knowledge/DANCE-SPACE.md` |
| `L2.combat_melee` | 六阶段攻防链、Hit & Run 连续攻防循环、八类动作、兵器/机甲实体与战损 | 武打、近身对抗、群战、连续攻防 | 普通对话、日常舞蹈、无对抗项目 | — | `film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` |
| `L2.vfx_directing` | 六层特效、因果、遮挡可读性、冲击帧边界、声音派生 | 明确存在能量/魔法/爆炸/冲击特效 | 用户明确不要特效；日常写实 | — | `film-directing-knowledge/VFX-DIRECTING.md` |
| `L2.post_production_vfx` | 剪辑节奏、参考视频后期继承、负片/半色调/故障/VHS/印刷/图形色场等可见风格、短切片收益与代价、检索别名及成片后期边界 | 明确或语义需要快切/闪切/蒙太奇、高密度卡点、VHS/印刷/故障/图形化后期风格、千禧Y2K等，或需说明源视频后期继承/改写 | 用户明确不要特效或后期图形风格；普通写实文戏、日常舞蹈；只有“高级感/电影感”泛化词 | — | `film-directing-knowledge/POST-PRODUCTION-VFX.md` |
| `L2.mobile_casting` | 移动施法：位移、施法、瞄准、释放并行与反作用 | 明确存在施法/法器/超自然释放 | 无施法/超自然能力 | `L2.vfx_directing` | `VFX-DIRECTING.md` §1.1 |
| `L2.multi_stage_energy` | 多阶段能量释放：蓄能→成形→扩大→释放→衰减 | 明确存在能量特效或多阶段蓄放 | 无能量特效 | `L2.vfx_directing` | `VFX-DIRECTING.md` §1.1 |
| `L2.micro_expression` | 15 条微表情原文条目与转译要求 | 情绪特写、微表情、舞者神态 | 无人物表情需求 | — | `references/human-performance-expression-library.md` |
| `L2.hero_composition` | Hero 构图与开场英雄关键帧 | 开场英雄特写、Hero 构图 | 未启用 Hero 构图 | — | `film-directing-knowledge/OPENING-HERO-KEYFRAME.md` |
| `L2.multi_actor_blocking` | 多人关系线、三角形调度、遮挡层次 | 多人对话、群戏、主次调度 | 单人镜头 | — | `BLOCKING.md` §2.3、§4 |
| `L2.visual_motif` | 视觉母题与母题变奏：建立→变奏→回收、业务迁移、母题缺席 | 需要全片视觉母题、母题变奏或回收设计 | 不强制填写/不设固定数量；不强制每镜使用视觉母题 | — | `film-directing-knowledge/VISUAL-NARRATIVE.md` §1 |
| `L2.anti_ai_slop` | 去 AI 味写作：§2 按任务提供短指引（故事、短剧、互动、歌曲、舞蹈、迁移、画面、发布、交付和编辑）、复改/审阅用中文 A–F 模式、英文提示词空词与句式模式、按文案类型落点与落笔后自检 | 写作阶段按需取对应业务的口吻与边界；复改或检测式审阅 AI 腔 | 无文字产出；逐字原文/锁定台词不动；不靠 AI 检测器评分或判断作者身份 | — | `references/writing-anti-ai-slop.md` |

> 构图（`COMPOSITION.md`）、视觉母题/尺度/色彩叙事（`VISUAL-NARRATIVE.md`）为 L2 通用技法，按镜头需求选择；克苏鲁与超现实（`style-packs/cosmic-horror.md`）为 L3 风格包，默认隔离、须项目显式选择。

## 6. L3 · 特殊风格与案例层（默认隔离，必须显式选择）

| ID | 类型 | 能力 | 加载条件 | 排除条件 | 依赖 | 文件入口 |
|---|---|---|---|---|---|---|
| `L3.ink_wash_wuxia` | 风格 | 水墨武侠摄影美学、世界规则、材质与节奏 | 明确要求水墨武侠/写意武侠 | 未 `select` 即隔离；明确不要武侠 | — | `references/style-packs/ink-wash-wuxia.md` |
| `L3.heavy_mecha_tokusatsu` | 风格 | 重型机甲特摄：尺度、轴线、战损、暴雨反馈 | 明确要求重型机甲/特摄 | 未 `select` 即隔离；明确不要机甲 | — | `references/style-packs/heavy-mecha-tokusatsu.md` |
| `L3.magitek_fantasy` | 风格 | 魔导奇幻：符文武器、法阵、护盾、能量代价 | 明确要求魔导/魔法机械奇幻 | 未 `select` 即隔离；明确不要魔法 | `L2.vfx_directing` | `references/style-packs/magitek-fantasy.md` |
| `L3.cosmic_horror` | 风格 | 克苏鲁与超现实：空间/时间/尺度/因果/认知异常、现实侵蚀、假性恢复、理性抵抗；恐怖来自世界，人物保持真实优雅理性 | 用户或项目明确要求克苏鲁/超现实心理不安，且 `knowledge_policy.select` 显式选择 | 未 `select` 即隔离；明确不要恐怖/超现实/心理惊悚；日常/写实项目 | — | `references/style-packs/cosmic-horror.md` |
| `L3.victorian_romanticism` | 风格（预留） | 维多利亚/古典浪漫室内、肖像光线与服饰 | 明确要求且已随包 | 未随包提供 | — | 未随包（`status: planned`） |
| `L3.hit_and_run_case` | 案例（未随包） | 月轮/新月/金色法阵、墓园/魔女/巨兽、非欧几何/认知侵蚀等原始案例元素 | 用户提供该案例并明确要求借鉴 | 默认隔离；不得由通用技法反推 | — | 未随包（`status: not_packaged`） |
| `L3.action_vfx_reference_patterns` | 案例 | 武打/特效/特摄参考提示词与复盘 | 需对照原始参考写法且项目已选 | 默认隔离；不得复制角色/场景/数值 | — | `references/source-library/action-vfx-reference-patterns.md` |
| `L3.jushen_gaoda_case` | 案例 | 巨神高达 63 条语料机制索引 | 需目标水平参照且项目已选 | 默认隔离 | — | `references/source-library/jushen-gaoda-case-index.md` |
| `L3.video_reverse_t2va_13` | 案例 | 13 支视频历史反推提示词与对照 | 视频反推探索且项目已选 | 默认隔离；不是现行模板 | — | `references/source-library/video-reverse-t2va-13.md` |
| `L3.hero_action_cases` | 案例 | Hero 动作/开场迭代案例与复盘（G6、俯拍伸手回撤） | 明确借鉴该案例机制 | 默认隔离；不照搬初始姿势 | — | `references/source-library/hero-actions/` 两篇 |

## 7. Hit & Run 知识归属（吸收但隔离）

| 知识内容 | 归属 | 加载条件 |
|---|---|---|
| 摄影机超越与重新捕捉 | `L2.high_speed_camera` | 高速运动镜头 |
| 爆发、制动、换位 | `L2.explosive_momentum` | 复杂动作 |
| Moving Hero | `L2.moving_hero` | 动态 Hero 设计 |
| 动作与情绪交叉剪辑 | `L2.emotional_montage` | 有对应叙事需求 |
| 多级视觉尺度递进 | `L2.visual_scale_progression`（跨镜通用）+ `L2.visual_scale_escalation`（特效蓄放分支） | 视觉高潮设计 |
| 前中后景与负空间 | `L2.front_mid_back_negative_space`（通用构图） | 摄影设计 |
| 连续攻防与接触反馈 | `L2.combat_melee` | 武打或战斗 |
| 移动施法 | `L2.mobile_casting`（L2 专业分支） | 明确存在施法 |
| 多阶段能量释放 | `L2.multi_stage_energy`（L2 专业分支） | 明确存在能量特效 |
| 月轮、新月、金色法阵 | `L3.hit_and_run_case` / 对应 L3 风格包 | 对应风格或项目授权 |
| 墓园、魔女、巨兽 | `L3.hit_and_run_case` | 明确借鉴该案例 |
| 非欧几何、认知侵蚀 | `L3.cosmic_horror`（已随包）/ `L3.hit_and_run_case`（原始案例未随包） | 超现实或克苏鲁需求（项目显式选择风格） |

舞蹈/MV 的迁移写法（速度反差、动量继承、重拍定势、快速回脸）只在 `L2` 条目/`DANCE-SPACE.md §9` 中描述技法本身，不携带月轮、法阵、墓园、魔女、巨兽等原始案例元素。

## 8. 命令与诚实边界

- `python scripts/h3av.py knowledge browse --route R [--project P]`：查看四层索引、四态、默认导航（L1）与条件技法/隔离风格；不返回正文。
- `python scripts/h3av.py knowledge search --library all "术语" [--project P]`：定位原文行号；`--project` 下 `excluded` 条目直接跳过并列出 `excluded_skipped`。
- `python scripts/h3av.py knowledge context --project P [--shot ID]`：按项目 `knowledge_policy` 与镜头 `knowledge_refs` 输出每镜注入清单、未注入的项目已选知识及问题。
- `python scripts/h3av.py knowledge check [--repo] [--project P]`：事实检查——索引入口/文件存在、路由兼容、依赖可解析、排除项未加载、L3 未被列为全局必读/默认导航、镜头未注入未授权风格。
- 脚本只约束 Skill 自己构建的上下文、阅读计划、检索与结构化镜头引用；**不能证明外部 AI 从未自行读取其他文件**，也不按关键词判断画面是否“克苏鲁”或是否有艺术质量，不强制每镜使用视觉母题，不以 Token 数作为艺术质量指标。