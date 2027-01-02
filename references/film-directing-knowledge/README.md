# 电影导演知识层（Film Directing Knowledge）

> 这是 H3 AutoVideo 的**判断层**，不是第二套工作流，也不是新的数据源。
>
> 它只回答：这场戏/这支舞该往哪里想、为什么这样选择、什么情况下这个选择不成立。最终设计仍写进现有产物：短剧 `task/director-manuscript.md`（艺术唯一权威）+ `task/drama/drama-plan.json`（最小执行合同）；舞蹈 `task/director-manuscript.md`（艺术唯一权威）+ `task/storyboard.json`（`storyboard/v2` 最小执行合同）+ `task/reference-map.json` 的 `creative_direction`；执行仍以 H3 多模态提示词为唯一权威。

## 1. 权威链（从上到下，不能倒置）

```text
用户意图与约束
  → 业务线导演 Skill（drama-director / dance-director / h3-camera-director）
  → 本知识层：提供术语、判断、例外与反例
  → 现行产物：唯一艺术权威 `task/director-manuscript.md` + 最小执行合同（短剧 `drama-plan`、舞蹈 `storyboard/v2`、动作迁移 `transfer-plan` 等）+ AI 直接编写的 H3 提示词
  → H3 多模态提示词：执行权威
  → Runner / 引擎
```

本知识层**不产出** JSON、不新增 Gate、不改写提示词、不替代导演。导演读完它之后，仍要在自己的业务产物里作出选择，并留下理由。

## 2. 判断层索引（L1 业务导演 / L2 专业技法）

本目录是判断层索引：按**能力 + 适用条件 + 排除条件**选择文件，不要求整目录通读；具体镜头级授权见 `../KNOWLEDGE_INDEX.md`。L3 特殊风格与案例（`../style-packs/`、`../source-library/`）默认隔离，不在本目录默认加载范围内。

| 层 | 文件 | 管什么 | 加载条件 / 排除条件 |
|---|---|---|---|
| L1 | `GLOSSARY.md` | 统一词义、英文原名、适用边界 | 术语对齐时读；不提供万能公式 |
| L1 | `DIRECTING.md` | Spine、戏剧块、支点、类型合同、视点、形式、全片声明、§5A 艺术构思 | 设计阶段全片判断；按需读 §5A，不要求整篇背 |
| L1 | `BLOCKING.md` | 空间基线、走位、关系线、遮挡、位移触发 | 需要空间调度时；多人细分见 `L2.multi_actor_blocking` |
| L1 | `ACTING.md` | 表演与情绪导演：目标、障碍、动作、调整、潜文本 | 有角色表演/情绪转折时 |
| L1 | `CAMERA-EDIT-SOUND.md` | 镜头家族、光线、视觉分句、切点、声音桥 | 设计机位/剪辑/声音时；交叉剪辑细分见 `L2.emotional_montage`，构图细分见 `L2.cinematic_composition`，前后景/负空间见 `L2.front_mid_back_negative_space` |
| L2 | `COMPOSITION.md` | 电影级构图：视觉中心与层级、非对称平衡、多层框景、尺度反差、叙事负空间、动态几何、不完整对称、光影构图 | `L2.cinematic_composition`（及 `L2.front_mid_back_negative_space`）：摄影设计需要决定画面为什么这样取景时；不强制每镜使用多种手法 |
| L2 | `LIGHTING-REVEAL.md` | 写实逆光无衣人体轮廓与保留服装暗影、实心剪影、轮廓控制、硬切接镜 | `L2.lighting_reveal` 按显隐目标选读 §0；项目验收的无衣人体轮廓写法、保留服装暗影候选与实心剪影原句见 §5 |
| L2 | `GUOFENG-WUDAO.md` | 古风宅舞与东方审美融合编舞（Guofeng Wudao / Eastern-Aesthetic Otaku Dance）：古风是审美属性、宅舞是编舞体系；轻快连续舞句、弹性制动、手臂手位与碎步重心、母题重复变奏、参考动作语汇提取与按目标音乐重组、摄影剪辑创作机会与常见错误模式 | `L2.guofeng_wudao`：古风/国风/古风宅舞被做成慢速挥袖、站姿摆拍、只写上半身、古典舞化或 POSE 依次摆拍时按需读取；融合比例由作品决定，不设固定舞种配额或门禁，明确要求纯中国古典舞/慢板时排除 |
| L2 | `GENERATIVE-DIRECTING.md` | 生成式导演思维（Generative Directing）：只教怎么产生想法——从一句话找戏眼的四个问题（对所有作品通用）、按作品性质选创作驱动力、可迁移的创意发生器（信息差/潜台词/利益博弈/反预期/道具赋意/视听隐喻/留白/时间编排/主观体验/跨领域迁移，专业方法指向各领域文件）、同一句话先给多个方向、借机制不借标签 | `L2.generative_directing`：用户只给一句话/文案需要先产方向，或想不出这场戏/舞蹈/动画还能怎样更有意思时读 §01 并挑 1–3 节；不规定时长、镜数、比例、配额，不是检查表，不写 JSON、不设评分；已有明确专业问题时直接读对应领域文件 |
| L2 | `ANIME-2D-DIRECTING.md` | 纯 2D 动画导演：动画摄影台语法与三档防伪 3D 松紧、芝居作画五法、高速作画的主动形变四阶与抽帧/冲击、预备-动作中-结果的动作蒙太奇与跨镜跨段连续性、三大流派审美差异与起承转结/間/角色语 | `L2.anime_2d_directing`：仅用户明确要纯 2D 动画（赛璐璐/手绘/剧场版日漫/美漫 2D/2D 国漫）时读；三渲二、3DCG、真人写实排除；已剔除强制联网、固定镜数/配额、60-30-10 色彩比与每缝交接卡 |
| L2 | `REALISM-DIRECTING.md` | 写实导演：写实是可信而非纹理密度；人物/摄影/光照/材质/运动/表演/影像质感七个写实维度逐镜取舍；过度纹理化的减法；动漫与插画角色真人化保留识别点与年龄感；写词后三问 | `L2.realism_directing`：真人实拍质感、写实风影像或角色真人化被写成堆砌毛孔/锐化/颗粒，或皮肤僵硬、材质发假时按需读取；纯 2D 动画、插画与风格化作品排除 |
| L2 | `SLOW-SONG-ACCENTS.md` | 慢歌卡点与节奏层次：动作/停顿/运镜/剪辑四类卡点、慢起快收、动静反差、局部/延迟/反拍、音乐层映射、剪辑卡点与重音动作阶段写法 | `L2.slow_rhythm_accents`：慢歌被写成匀速摆拍、需要慢而准的动作落点与节奏层次时按需调用；不强制每拍都动或都切，也不依赖特定插件 |
| L2 | `DAMPED-KINETIC-CHOREOGRAPHY.md` | 动态摄影、运动动力学与时间编舞（Dynamic Cinematography, Motion Dynamics & Temporal Choreography）：运动独立语言与七维设计、人物与摄影技法、多层协同与组合方法、提示词表达与精度层次；含 H3 基准 BENCH_MOTION_15S_6SHOT A–F 六组逐字完整提交提示词与效果/未实现记录 | `L2.damped_kinetic_choreography`：人物与摄影运动语言设计、速度/间距/轨迹/多层关系/关键姿态/运动渲染设计，动作机械、速度平、摄影单调、画面忙乱、节奏平淡、翻拍偏差等问题诊断；阻尼、停驻、匀速或静止都是平等可选的艺术语言，不设默认运动公式 |
| L2 | `CHOREOCINEMATOGRAPHY.md` | 舞蹈摄影机编舞（Choreocinematography）：主体近距物理距离优先于焦段替代、选择性人体构图与负空间、动态构图、摄影机围绕舞者的运动短语、舞蹈设计不止姿态串、音乐同步不止时间戳、失败诊断与启发式自检 | `L2.choreocinematography`：舞蹈 MV/动作迁移中每镜全身+重复推拉环绕+拍点硬切、镜头远离舞蹈、主体近距/局部构图/摄影机编舞不足时按需读取；不设景别/运镜/切点配额，用户明确要远景固定舞台记录时排除 |
| L2 | `VISUAL-NARRATIVE.md` | 视觉母题（建立→变奏→回收）、跨镜头视觉尺度控制、跨镜头色彩叙事 | `L2.visual_motif` / `L2.visual_scale_progression` / `L2.color_narrative`：需要全片母题、视觉高潮尺度或色彩推进时；不强制每镜、不设固定数量 |
| L1 | `DANCE-SPACE.md` | 舞句空间谱、进入离开区域、搭档与镜头关系；§9 动量继承/速度反差 | 舞蹈/动作迁移路线；§9 仅在 `L2.explosive_momentum` 被选择时作为技法加载 |
| L1 | `ASSET-STATES.md` | 身份/稳定状态/运行时状态/世界资产四层与参考帧继承 | 涉及资产状态/换装/连续镜头时 |
| L2 | `OPENING-HERO-KEYFRAME.md` | 导演式英雄特写开场的判断、两条创作路径、双角色接线与审查 | `L2.hero_composition`：仅启用开场英雄特写或 Hero 构图时；不做封面图生成，不新增资产系统 |
| L2 | `COMBAT-CHOREOGRAPHY.md` | 六阶段攻防链、Hit & Run 连续攻防循环、八类动作、兵器/机甲实体与战损 | `L2.combat_melee`：仅武打/群战/近身对抗；普通对话、日常舞蹈排除 |
| L2 | `VFX-DIRECTING.md` | 六层特效、因果、世界规则、遮挡可读性、冲击帧边界、移动施法/多阶段蓄放 | `L2.vfx_directing` 及专业分支 `L2.mobile_casting` / `L2.multi_stage_energy` / `L2.visual_scale_escalation`：仅明确存在特效/施法/能量时；用户明确不要特效即排除 |
| L2 | `POST-PRODUCTION-VFX.md` | 剪辑节奏、参考视频后期继承、负片/半色调/故障/VHS/印刷/图形色场等可见风格、短切片收益与代价、技法识别与成片后期边界 | `L2.post_production_vfx`：明确或语义需要快切/闪切/图形化后期风格、千禧Y2K/VHS/印刷等，或需说明源视频后期继承/改写时；普通写实文戏、日常舞蹈、只有泛化“高级感”时排除 |

**不默认加载**：L3 风格包（`../style-packs/ink-wash-wuxia.md`、`heavy-mecha-tokusatsu.md`、`magitek-fantasy.md`、`cosmic-horror.md` 及预留的 victorian）与案例库（`../source-library/action-vfx-reference-patterns.md`、`jushen-gaoda-case-index.md` 等）默认隔离，须项目 `knowledge_policy.select` 显式选择，且只在声明该知识的镜头 `knowledge_refs` 中进入上下文。

### Hit & Run 知识归属

| 知识内容 | 归属 | 加载条件 |
|---|---|---|
| 摄影机超越与重新捕捉 | `L2.high_speed_camera`（`skills/h3-camera-director/references/trajectory-and-review.md §11`） | 高速运动镜头 |
| 爆发、制动、换位 | `L2.explosive_momentum`（`DANCE-SPACE.md §9`、`trajectory-and-review.md §11`） | 复杂动作 |
| Moving Hero | `L2.moving_hero` | 动态 Hero 设计 |
| 动作与情绪交叉剪辑 | `L2.emotional_montage`（`CAMERA-EDIT-SOUND.md §3`） | 有对应叙事需求 |
| 多级视觉尺度递进 | `L2.visual_scale_progression`（`VISUAL-NARRATIVE.md §3`，跨镜通用）+ `L2.visual_scale_escalation`（`VFX-DIRECTING.md §1.1`，特效蓄放分支） | 视觉高潮设计 |
| 前中后景与负空间 | `L2.front_mid_back_negative_space`（通用构图知识） | 摄影设计 |
| 连续攻防与接触反馈 | `L2.combat_melee`（`COMBAT-CHOREOGRAPHY.md`） | 武打或战斗 |
| 移动施法 | `L2.mobile_casting`（L2 专业分支） | 明确存在施法 |
| 多阶段能量释放 | `L2.multi_stage_energy`（L2 专业分支） | 明确存在能量特效 |
| 月轮、新月、金色法阵 | `L3.hit_and_run_case` / 对应 L3 风格包 | 对应风格或项目授权 |
| 墓园、魔女、巨兽 | `L3.hit_and_run_case` | 明确借鉴该案例 |
| 非欧几何、认知侵蚀 | `L3.cosmic_horror`（已随包）/ `L3.hit_and_run_case`（原始案例未随包） | 超现实或克苏鲁需求（项目显式选择风格） |

**不能因为某种通用技法来自一个特殊风格案例，就让 AI 必须读取整个案例。**

### 共享原理的唯一归属（跨领域只查这一处，领域文件只写差异）

同一个原理被短剧、舞蹈、动作迁移、Galgame 反复用到时，共享原理只以上表对应文件为权威，其他文件只保留“本领域怎么用、哪里不适用”的差异；跨领域时先读归属文件，再读领域文件的差异段，不重复阅读同义段落。

| 共享原理 | 唯一权威 | 领域差异写在哪 |
|---|---|---|
| 运动质感：加速/减速、惯性余势、重心、先行与重叠、运动中停顿、时间省略 | `DAMPED-KINETIC-CHOREOGRAPHY.md`（技法与时间编舞） | `DANCE-SPACE.md §9`、`physical-camera-and-movement.md`、`dance-motion-system.md`、`trajectory-and-review.md §11` |
| 摄影机运动与机位语法 | `CAMERA-EDIT-SOUND.md`（镜头家族/视觉分句）+ `physical-camera-and-movement.md`（物理机位与运动） | `CHOREOCINEMATOGRAPHY.md`（舞蹈）、`GENERATIVE-DIRECTING.md §05`（跨领域借用）、`h3-camera-director/references/viewpoint-and-coverage.md` |
| 表演、情绪与微表情 | `ACTING.md`（潜文本/目标/调整）+ `../human-performance-expression-library.md`（可写进提示词的可见表达） | `ACTING.md §8`（反预期表演）、`drama-director/references/short-drama-directing.md`、`h3-multimodal-prompt/references/dance.md` |
| 空间、走位与遮挡 | 短剧 `BLOCKING.md`；舞蹈 `DANCE-SPACE.md`；多人细分 `L2.multi_actor_blocking` | `BLOCKING.md §7`（地位跷跷板）、`COMPOSITION.md §7`（压迫构图）、`dance-choreography/references/composition-workflow.md` |
| 节奏与剪辑 | `CAMERA-EDIT-SOUND.md`（切点/交叉剪辑）+ `SLOW-SONG-ACCENTS.md`（慢歌卡点） | `dance-director/references/directing-and-continuity.md`、`CAMERA-EDIT-SOUND.md §10`（节奏与悬念） |
| 声音与情绪 | `CAMERA-EDIT-SOUND.md`（声音桥）+ `drama-director/references/audio-direction.md` | `../dual-track-audio.md`、`VISUAL-NARRATIVE.md §10`（声音先行）、`ACTING.md §8`（停顿） |
| 视觉母题、色彩与审美 | `VISUAL-NARRATIVE.md`（母题/尺度/色彩）+ `COMPOSITION.md`（构图） | `asset-art-director/references/character-design-sheet.md`（四柱审美参考与画风分档）、`drama-director/references/visual-art-direction.md` |
| 身份锁定与资产状态 | `ASSET-STATES.md` + `../reference-mapper`（权威与绑定） | `asset-art-director`（生图阶段锚点）、`h3-multimodal-prompt/references/modes-and-references.md` |
| 从一句话到戏眼的创作构思 | `GENERATIVE-DIRECTING.md §01`（四个问题）+ `DIRECTING.md`（Spine/支点） | 各业务导演 Skill 的“从一句话到怎么拍”把问题落到本路线 |

## 3. 业务线怎么调用

| 阶段 | 短剧 | 舞蹈 | 只读本层哪一部分 |
|---|---|---|---|
| P0 意图与分类 | 判定为叙事型短剧 | 判定为音乐驱动舞蹈 | 不需要读；由 `intent-router` 决定 |
| P0A 主题判断 | Spine、戏剧块、Narrative Beat、Fulcrum、人物目标 | 视觉命题、音乐戏剧结构、舞蹈发展、记忆点 | `DIRECTING.md` + `GLOSSARY.md` |
| P1 风格基准 | 类型合同、视点、封闭/开放形式、摄影机家族 | 视觉语法、镜头与身体关系、声音策略 | `DIRECTING.md` + `CAMERA-EDIT-SOUND.md`；需要构图/母题/色彩叙事时按需 `COMPOSITION.md` / `VISUAL-NARRATIVE.md` |
| P2 人物与资产 | 身份、服装状态、表演状态、道具、声音 | 舞者身份、服装状态、身体能力 | `ASSET-STATES.md` + 现有 `reference-mapper` |
| P3 空间调度 | 场景基线、关系线、位置、支撑、遮挡、路径 | 舞者空间变化、支撑、搭档关系、镜头协同 | `BLOCKING.md`（短剧）/ `DANCE-SPACE.md`（舞蹈） |
| P4 分镜与表演 | 观看目的、表演拍、可见信息、焦点、剪辑理由；可选开场英雄特写与 `still_design` 三层画面意图；武打/特效/特摄场次写攻防链与特效事件 | 舞句、动作路径、镜头揭示、段间交接；可选开场英雄特写与 `still_design` | `ACTING.md` + `CAMERA-EDIT-SOUND.md` + `COMPOSITION.md` + `VISUAL-NARRATIVE.md` + `OPENING-HERO-KEYFRAME.md` + `CHOREOCINEMATOGRAPHY.md` + 按需 `LIGHTING-REVEAL.md` + `SLOW-SONG-ACCENTS.md` / `DAMPED-KINETIC-CHOREOGRAPHY.md` / `COMBAT-CHOREOGRAPHY.md` / `VFX-DIRECTING.md` |
| P5 提示词 | 直接写成 Ref2VA 六段式 | 直接写成现有舞蹈提示词字段 | 各卡片的 H3 落点 |
| 落笔取舍 | 设计与正文对齐 | [落笔提示](../../core/quality/prompt-self-audit.md) | 独立评审按需调用 |

**调用纪律**：先判断，再落 Schema，最后写提示词。不要在写提示词时临时翻术语，把“概念”直接塞进正文；正文只写当前镜头真正需要看到和听到的东西。

## 4. 与 OmniAiLab 的关系

- 术语名称、概念分类与部分方法线索来自 **OmniAiLab AI Director v2.4.0**（作者 OmniAiLab，开发者 Mochiball，仓库 `https://github.com/tomatoparkdao/omniailab-ai-director`，源提交 `5b75e76a9cf5ddb450be41153b1ebb09d90108b0`）。
- 本目录中的解释、适用条件、例外和 H3 映射，是 **H3 AutoVideo 自己的操作化改写**，不是 OmniAiLab 原文的逐段复制。
- OmniAiLab 仓库根有 MIT `LICENSE`，但 `VERSION` 与部分文件末尾另有“未经授权禁止复制、传播或二次分发”的声明。为避免两种声明冲突，本目录**只保留术语名、概念指向与来源链接，不整表、整章搬运原文**；需要读原文时回到源仓库。
- 如果未来要引入大段原文，必须先单独确认授权范围，并在文件头保留完整版权与许可声明；在此之前不做全文镜像。

## 5. 明确不引入

以下内容不属于本知识层，也不得借“融合”之名进入现有流程：

1. OmniAiLab 的 CINEDANCE 16 段提示词结构；
2. Seedance 的固定提示词规定；
3. 米制三维坐标、固定间距、固定朝向角作为全业务线硬规则；
4. 生成后用 AI 审查实际视频；
5. 第二套导演 JSON、第二套分镜格式、第二套审核总分；
6. 无署名批量复制整个知识库。

## 6. 使用顺序（索引先行、按需读取、默认隔离）

1. 先读 `../KNOWLEDGE_INDEX.md` 的层级/状态/适用条件，确定本任务真正需要的模块；不是每个任务都要读完全部文件。
2. 术语没对齐时查 `GLOSSARY.md` 的相关条目；L1 导演判断按实际阶段问题读 `DIRECTING.md` / `BLOCKING.md` / `ACTING.md` / `CAMERA-EDIT-SOUND.md` / `DANCE-SPACE.md` / `ASSET-STATES.md` 的对应小节。
3. L2 技法按镜头需求选择（如高速摄影、Moving Hero、复杂编舞、交叉剪辑、微表情、多人调度、电影构图、视觉母题、跨镜视觉尺度、色彩叙事）：先在项目 `knowledge_policy.select` 声明，再在镜头 `knowledge_refs` 声明；未选择的 L2 只保持 `available` 可检索，不进入上下文。
4. 只有明确存在武打/近身对抗才读 `COMBAT-CHOREOGRAPHY.md`；只有明确存在特效/施法/能量才读 `VFX-DIRECTING.md` 及对应专业分支。普通文戏、日常舞蹈不读，也不写 `combat_events` / `vfx_events`。
5. 需要设计开场视觉入口时读 `OPENING-HERO-KEYFRAME.md`（`L2.hero_composition`），再决定是否启用 `opening_hero_keyframe`。
6. **L3 风格包与案例默认隔离**：`references/style-packs/`（含已随包的 `cosmic-horror.md`）与 `references/source-library/` 里的特殊风格/案例只有项目 `knowledge_policy.select` 显式授权且镜头 `knowledge_refs` 声明时才加载；不得因为选了某个 L2 技法就带入某个案例的角色、场景、法阵、怪物或数值。
7. **需要设计运动质感、动态摄影、速度曲线、多层运动协同、关键姿态或时间编舞时**按需检索 `DAMPED-KINETIC-CHOREOGRAPHY.md`（`L2.damped_kinetic_choreography`）；先定作品想要的运动语言，再从 02 技法库与 03 创作方法里选组合。设计相关 H3 运动效果时主动读 `04 H3 实证知识与完整提示词库` 中对应组的完整提交原文（区分其中已验证与未实现的部分）进行改写；弹簧式摄影机轨迹、F 组大幅推近特写与亚秒控制不要当成已验证保证。**古风/国风舞蹈被写成慢速挥袖、古典舞化、站姿摆拍或只写上半身时**按需检索 `GUOFENG-WUDAO.md`（`L2.guofeng_wudao`），先辨明古风是审美属性、宅舞是编舞体系，再按音乐主拍设计连续舞句、弹性制动与参考动作重组。舞蹈 MV 的画面像动作记录、每镜全身+重复推拉环绕+拍点硬切、镜头逃离舞蹈、主体近距/选择性构图/摄影机编舞不足时，按需检索 `CHOREOCINEMATOGRAPHY.md`（`L2.choreocinematography`），把距离、局部构图、动态构图、摄影机运动短语与舞蹈音乐性一起设计。
7a. **用户只给一句话、或想不出这场戏/这支舞/这段动画还能怎样拍得更有意思时**，读 `GENERATIVE-DIRECTING.md`（`L2.generative_directing`）§01 四个问题与 §03 创意发生器，按作品性质挑 1–2 条方向；它只负责产生想法，具体专业方法回各自文件（表演 `ACTING.md §8`、空间与利益 `BLOCKING.md §7`、构图 `COMPOSITION.md §7`、视听 `VISUAL-NARRATIVE.md §9–10`、剪辑声音 `CAMERA-EDIT-SOUND.md §10`、2D 动画 `ANIME-2D-DIRECTING.md`）。不是检查表，不设固定时长/镜数/比例。
7b. **用户明确要纯 2D 动画（赛璐璐、手绘、剧场版日漫、美漫 2D、2D 国漫）时**，读 `ANIME-2D-DIRECTING.md`（`L2.anime_2d_directing`）：二维摄影台语法、芝居作画、形变与蒙太奇、流派审美与跨段连续性；三渲二、3DCG 与真人写实不读，专业层面不套用纯 2D 的防伪 3D 限制。
7c. **写实质感、自然摄影写实或动漫角色真人化被写成堆砌纹理词时**，读 `REALISM-DIRECTING.md`（`L2.realism_directing`）：按七个写实维度判断这镜缺的是光、镜头、运动还是表演，删掉无来源的质感形容词；角色真人化保留识别点与年龄感。纯 2D 动画按 7b，不套写实维度。
8. 优先级：用户明确要求与禁止项 ＞ 参考图视觉权责与项目锁定 ＞ 当前场景/镜头导演意图 ＞ 已选 L3 风格 ＞ 已选 L2 技法 ＞ 历史案例建议。低优先级不得覆盖高优先级授权（如用户要求参考图白天自然光，即选克苏鲁风格也不得改黑夜；用户不要特效，即选高速摄影也不得生成能量冲击波）。
9. 把判断写进现有 Schema 字段，写不进去的说明现有 Schema 缺字段，先改 Schema，不另起一份 JSON；最后才写 H3 提示词，除 §12 已验证的少量英文组合短语外，提示词里不出现导演术语名，只出现观众能看到、听到的事实。

---

来源：OmniAiLab AI Director v2.4.0 · MIT + 文件尾声明（以源仓库为准）· 本目录为操作化改写，非原文镜像。
`COMBAT-CHOREOGRAPHY.md` 与 `VFX-DIRECTING.md` 不属于 OmniAiLab 改写，来自 H3 AutoVideo 武打/特效/特摄实战材料整理（用户提供的参考提示词与复盘，见 `references/source-library/action-vfx-reference-patterns.md`）；同样只做判断层，不新增母稿、门禁或资产库。
