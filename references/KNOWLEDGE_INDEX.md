# 知识索引（总索引）

> 用途：只做知识 ID、主题、适用问题与文件入口的导航，不展开正文。具体判断与提示词写前先按当前问题读取原文；L1 摘要不是正文，`knowledge search --semantic` 返回的相似度不是能力或版本权威。

## 使用方式

- 不知道从哪读：先用 `python scripts/h3av.py knowledge search --semantic "<完整专业问题>" [--route <路线>]` 定位，再按需要 `--detail l2/l3` 读原文；精确术语用 `knowledge search <术语> --library all`。
- 已有一个专业主题：在下方按层级与主题直接找文件，或用 `knowledge chapter --path <文件> --locator '<完整标题>'` 读章节。
- 关系探索：`knowledge browse --route <路线>` 或 `--around <知识ID>`；四态、L1/L2/L3 与权限见 [Agent 知识使用协议](agent-knowledge-use-protocol.md)。
- 风格包（L3 默认隔离，需显式选择）：[风格包索引](style-packs/INDEX.md)；动作/视频案例库：[来源库索引](source-library/INDEX.md)。原始来源沿革与历史版本按 Git 历史恢复，不在运行时加载历史变更文档。

## 知识账本（按层级）

### L1

| ID | 主题 | 适用/加载条件（摘要） | 文件入口 |
| --- | --- | --- | --- |
| `L1.camera_directing` | 物理摄影机与摄影剪辑声音联合设计 | ['需要设计镜头、机位、光线、切点或声音关系'] | `references/physical-camera-and-movement.md`<br>`references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` |
| `L1.continuity` | 连续性与资产状态 | ['任何跨镜头连续性、参考权责与资产状态设计'] | `references/segment-continuity-and-handoff.md`<br>`references/continuity-evidence.md`<br>`references/film-directing-knowledge/ASSET-STATES.md` |
| `L1.dance_directing` | 舞蹈/MV 导演知识 | ['舞蹈或动作迁移路线设计阶段'] | `references/dance-motion-system.md`<br>`references/body-mechanics-and-costume-physics.md`<br>`references/dance-camera-synchronization.md`… |
| `L1.dance_motion_library` | 舞蹈动作链原文库 | ['舞蹈/动作迁移按乐句与身体任务检索并回读适用条目'] | `references/source-library/dance-motion-chain-h3-Rev1.14.md` |
| `L1.directing_judgment` | 导演判断与全片声明 | ['舞蹈/短片/动作迁移/Galgame 设计阶段需要全片判断与术语对齐'] | `references/film-directing-knowledge/DIRECTING.md`<br>`references/film-directing-knowledge/GLOSSARY.md` |
| `L1.drama_directing` | 短剧导演知识 | ['短剧或动作迁移路线设计阶段'] | `skills/drama-director/references/short-drama-directing.md`<br>`skills/drama-director/references/audio-direction.md`<br>`skills/drama-director/references/visual-art-direction.md`… |
| `L1.music_directing` | 音乐导演知识 | ['音乐独立创作或配乐任务'] | `skills/music-director/references/songwriting.md`<br>`skills/music-director/references/composition.md`<br>`skills/music-director/references/arrangement-production.md`… |
| `L1.performance_directing` | 表演与情绪导演 | ['有角色表演、情绪转折或潜台词需要落地'] | `references/film-directing-knowledge/ACTING.md` |
| `L1.space_blocking` | 空间调度与关系线 | ['需要安排人物站位、走位、空间关系与遮挡'] | `references/film-directing-knowledge/BLOCKING.md` |

### L2

| ID | 主题 | 适用/加载条件（摘要） | 文件入口 |
| --- | --- | --- | --- |
| `L2.anti_ai_slop` | 去 AI 味写作规范 | ['写 H3 提示词正文、短剧台词/旁白/动作行、小说、Galgame 节点文本、歌词、交付说明等任何文案前，需要按生成时默认写法从初稿起写事实与具体表达，避免先写空话、拔高、同义轮换或模板腔再删', '复改或检测… | `references/writing-anti-ai-slop.md` |
| `L2.choreocinematography` | 舞蹈摄影机编舞、主体近距与选择性人体构图 | ['舞蹈 MV 每镜全身居中、人物很小、镜头很远很平，画面像动作记录而不是舞蹈影像', '需要决定摄影机物理距离、选择性局部裁切、前景层次、动态构图，或摄影机如何围绕舞者运动', '反复使用同一种推拉/横移/环绕、… | `references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md` / `## 01 主体近距与选择性人体构图` |
| `L2.cinematic_composition` | 电影级构图 | ['摄影设计需要决定画面为什么这样取景（视觉中心、层次、平衡、留白、几何、光影构图）'] | `references/film-directing-knowledge/COMPOSITION.md` / `## 1. 先定视觉中心，再定平衡` |
| `L2.color_narrative` | 跨镜头色彩叙事 | ['需要跨镜头色彩推进、母题色或色彩/光比转折'] | `references/film-directing-knowledge/VISUAL-NARRATIVE.md` / `## 4. 跨镜头色彩叙事` |
| `L2.combat_melee` | 武打攻防与实体连续性 | ['武打、近身对抗、群战、连续攻防循环', '兵器/机甲实体与接触反馈'] | `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` |
| `L2.complex_choreography` | 复杂编舞与舞句空间 | ['复杂编舞、双人接力、群舞调度与舞句空间设计'] | `references/film-directing-knowledge/DANCE-SPACE.md` |
| `L2.damped_kinetic_choreography` | 动态摄影、运动动力学与时间编舞（Dynamic Cinematography, Motion Dynamics & Temporal Choreography） | ['需要为镜头设计人物动作、摄影机运动、空间相对关系、速度曲线、关键姿态、运动模糊/视差或跨镜动量，而不仅是动作顺序', '导演想探索持续流动、速度坡道、多层协同、弹性回摆、阻尼抵达、活态停驻、匀速或静止留白等不同… | `references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` / `## 01 专业认知` |
| `L2.dance_vfx` | 舞蹈特效 | ['项目明确选择舞蹈特效'] | `references/film-directing-knowledge/DANCE-VFX.md` |
| `L2.emotional_montage` | 动作与情绪交叉剪辑 | ['动作与情绪交叉剪辑、情绪蒙太奇、特写与主戏互切'] | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` / `## 3. 视觉分句与切点` |
| `L2.explosive_momentum` | 爆发、制动、换位与动量继承 | ['复杂动作、重拍爆发、快速换位或双人接力'] | `references/film-directing-knowledge/DANCE-SPACE.md` / `## 9. 速度反差、动量继承与快速切换（舞蹈 / MV 的 Hit & Run 迁移）` |
| `L2.front_mid_back_negative_space` | 前中后景与负空间 | ['摄影设计、空间层次或负空间构图'] | `references/film-directing-knowledge/COMPOSITION.md` / `## 2. 前中后景：每一层都要有工作`<br>`references/film-directing-knowledge/BLOCKING.md` / `## 4. 遮挡与画面层` |
| `L2.anime_2d_directing` | 纯 2D 动画导演：二维平面语法、芝居作画、形变与蒙太奇 | ['用户明确要纯2D动画、手绘赛璐璐、剧场版日漫、美漫2D或2D国漫，需要二维平面的运镜与作画演出设计', '2D动画一运镜就像违和3D、人物僵硬对称站桩、转身像木板、台词只动嘴，需要摄影台语法与芝居作画方法', '2D打斗或高潮需要作画形变、残影涂抹、冲击帧、抽帧爆发或预备/动作中/结果的蒙太奇剪辑', '2D动画跨段拼接出现动作重启、方向跳变、人物造型走样，需要相位切点、方向锚与接缝类型'] | `references/film-directing-knowledge/ANIME-2D-DIRECTING.md` |
| `L2.generative_directing` | 生成式导演思维 | ['用户只给一句话创意或一段文案，需要先产生多个有实质差异的创作方向再决定怎么拍', '想不出这场戏、这支舞或这段动画还能怎样拍得更有意思，需要一个可迁移的创意发生器（信息差、潜台词、利益博弈、反预期、道具赋意、视听隐喻、留白、时间编排、跨领域迁移）', '非文戏作品（舞蹈、动作、视觉艺术、氛围片、Galgame）需要把构思从人物冲突扩展到音乐、身体、形式、材料与观看方式', '需要把赛车、2D动画、偶像舞台、默剧或时尚等相邻领域的机制迁移进当前作品'] | `references/film-directing-knowledge/GENERATIVE-DIRECTING.md` |
| `L2.h3_voice` | H3 发声与可见口型 | ['需要把已设计的声音落实到 H3 画面或音轨'] | `skills/h3-multimodal-prompt/references/sound-and-language.md` / `## 7. Sound field separation` |
| `L2.hero_composition` | Hero 构图与开场英雄关键帧 | ['开场英雄特写、Hero 构图设计'] | `references/film-directing-knowledge/OPENING-HERO-KEYFRAME.md` |
| `L2.high_speed_camera` | 高速摄影与目标重新捕捉 | ['镜头存在高速位移、目标出画或遮挡后重新捕捉、快慢反差'] | `skills/h3-camera-director/references/trajectory-and-review.md` / `## 11. 高速动作摄影与目标重新捕捉（Hit & Run / 舞蹈 / MV 共享）` |
| `L2.lighting_reveal` | 光影揭示与剪影反差（真实逆光无衣人体轮廓、保留服装暗影或实心剪影） | ['用户明确提到光影揭示、写实逆光、关灯剪影、硬切剪影、纯黑剪影或 Light Reveal / Silhouette Contrast', '镜头设计需要靠视觉状态切换形成信息揭示/隐藏，或需要判断效果应由视频生… | `references/film-directing-knowledge/LIGHTING-REVEAL.md` / `## 0. 先做实现方式选择` |
| `L2.micro_expression` | 微表情与情绪表演链 | ['人物情绪表演、面部特写、微表情、角色魅力或舞者神态'] | `references/human-performance-expression-library.md` |
| `L2.mobile_casting` | 移动施法（专业分支） | ['明确存在施法、法器或超自然释放'] | `references/film-directing-knowledge/VFX-DIRECTING.md` / `### 1.1 移动施法、多阶段蓄放与高速残留` |
| `L2.moving_hero` | Moving Hero 动态 Hero 设计 | ['动态 Hero 设计：旋裙、回眸、走秀或运动中高潮构图'] | `skills/h3-camera-director/references/trajectory-and-review.md` / `## 11. 高速动作摄影与目标重新捕捉（Hit & Run / 舞蹈 / MV 共享）` |
| `L2.multi_actor_blocking` | 多人调度 | ['多人对话、群戏、双人以上主次调度'] | `references/film-directing-knowledge/BLOCKING.md` / `### 2.3 多人关系与三角形`<br>`references/film-directing-knowledge/BLOCKING.md` / `## 4. 遮挡与画面层` |
| `L2.multi_stage_energy` | 多阶段能量释放（专业分支） | ['明确存在多阶段蓄能或能量特效释放'] | `references/film-directing-knowledge/VFX-DIRECTING.md` / `### 1.1 移动施法、多阶段蓄放与高速残留` |
| `L2.musical_phrasing` | 身体动力与音乐分句 | ['动作或反应要利用音乐重音、反拍与停顿'] | `skills/dance-choreography/references/movement-and-continuity.md` / `## 表演命题、发展与动力连续性`<br>`skills/music-director/references/media-scoring.md` / `## 2A. 音乐事件与动作 / 摄影 / 灯光 / 剪辑的联合设计` |
| `L2.performance_sound` | 听点、发声与反应 | ['声音改变观众理解或镜中人的反应，需分清发声、倾听与主观声音'] | `references/film-directing-knowledge/CAMERA-EDIT-SOUND.md` / `## 4. 声音：先设计听点，再设计配乐` |
| `L2.post_production_vfx` | 特效后期剪辑与图形风格 | ['用户明确或语义上需要快切/闪切/蒙太奇/高密度卡点剪辑、负片/半色调/故障/VHS/印刷网点/图形色场/千禧Y2K/Hyperpop等后期或图形语言（不要求用户说出术语）', '参考视频源自带快速剪辑、闪切、负… | `references/film-directing-knowledge/POST-PRODUCTION-VFX.md` |
| `L2.guofeng_wudao` | 古风宅舞与东方审美融合编舞 | ['用户或作品涉及古风/国风/古典风舞蹈，尤其是古风宅舞、国风宅舞或东方审美舞蹈 MV', '古风舞蹈被写成慢速挥袖、站姿摆拍、只有上半身或古典舞身韵，动作慢悠悠、与快节奏音乐不符', '需要设计古风宅舞的连续舞句、手臂手位、碎步与重心转移、弹性制动、母题变奏或古风审美融合比例', '需要从姿态参考视频或舞蹈视频提取动作语汇、抵达过程、过渡关系与标志性母题并按目标音乐重组'] | `references/film-directing-knowledge/GUOFENG-WUDAO.md` / `## 01 核心判断：古风是审美属性，宅舞是编舞体系` |
| `L2.realism_directing` | 写实导演：可信维度而非纹理堆砌 | ['作品要求写实质感、真人实拍感或自然摄影写实，提示词却靠堆砌毛孔、锐化、胶片颗粒', '动漫或插画角色真人化，需保留角色识别点与年龄感、避免被写实要求推成成熟写实脸模', '写实画面皮肤僵硬、材质发假、光影无来源，需判断该补光、改镜头还是删质感词'] | `references/film-directing-knowledge/REALISM-DIRECTING.md` |
| `L2.slow_rhythm_accents` | 慢歌卡点与节奏层次 | ['慢歌/Ballad/抒情舞段被写成匀速柔软摆拍，需要动作落点、制动与节奏层次', '用户提到卡点、重拍、动作顿挫、慢歌卡点，需要设计慢歌编舞或剪辑节奏'] | `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` / `## 1. 四种可独立或叠加的卡点` |
| `L2.vfx_directing` | 特效导演与因果 | ['明确存在能量/魔法/爆炸/冲击等特效，需要特效因果、遮挡与冲击边界'] | `references/film-directing-knowledge/VFX-DIRECTING.md` |
| `L2.visual_motif` | 视觉母题与母题变奏 | ['需要全片视觉母题、母题变奏或母题回收设计'] | `references/film-directing-knowledge/VISUAL-NARRATIVE.md` / `## 1. 视觉母题（Visual Motif）是什么` |
| `L2.visual_scale_escalation` | 多级视觉尺度递进 | ['视觉高潮需要多级尺度递进'] | `references/film-directing-knowledge/VFX-DIRECTING.md` / `### 1.1 移动施法、多阶段蓄放与高速残留` |
| `L2.visual_scale_progression` | 跨镜头视觉尺度控制 | ['需要设计视觉高潮的尺度变化与回收'] | `references/film-directing-knowledge/VISUAL-NARRATIVE.md` / `## 3. 跨镜头视觉尺度控制` |

### L3

| ID | 主题 | 适用/加载条件（摘要） | 文件入口 |
| --- | --- | --- | --- |
| `L3.action_vfx_reference_patterns` | 武打/特效/特摄参考提示词案例 | ['需要对照原始参考提示词或复盘写法，且项目已显式选择该案例'] | `references/source-library/action-vfx-reference-patterns.md` |
| `L3.cosmic_horror` | 克苏鲁与超现实风格包 | ['用户或项目明确要求克苏鲁/宇宙恐怖/超现实心理不安风格，且在 knowledge_policy.select 显式选择'] | `references/style-packs/cosmic-horror.md` |
| `L3.heavy_mecha_tokusatsu` | 重型机甲特摄风格包 | ['用户或项目明确要求重型机甲/特摄风格'] | `references/style-packs/heavy-mecha-tokusatsu.md` |
| `L3.hero_action_cases` | Hero 动作/开场迭代案例 | ['明确要借鉴该 Hero 动作案例的机制或复盘'] | `references/source-library/hero-actions/G6-blade-skirt-one-hand-720.md`<br>`references/source-library/hero-actions/high-angle-pov-reach-overshoot-settle.md` |
| `L3.hit_and_run_case` | Hit & Run 原始案例元素（未随包） | ['用户提供 Hit & Run 原始案例并明确要求借鉴其专属元素'] |  |
| `L3.ink_wash_wuxia` | 水墨武侠风格包 | ['用户或项目明确要求水墨武侠/写意武侠风格'] | `references/style-packs/ink-wash-wuxia.md` |
| `L3.jushen_gaoda_case` | 巨神高达提示词语料索引 | ['需要目标水平参照与高密度结构机制，且项目已显式选择该案例'] | `references/source-library/jushen-gaoda-case-index.md` |
| `L3.magitek_fantasy` | 魔导奇幻风格包 | ['用户或项目明确要求魔导/魔法与机械并存的奇幻风格'] | `references/style-packs/magitek-fantasy.md` |
| `L3.victorian_romanticism` | 维多利亚/古典浪漫风格（预留） | ['用户明确要求维多利亚/古典浪漫风格，且该风格包已随包提供'] |  |
| `L3.video_reverse_t2va_13` | 共享视频反推提示词案例 | ['视频反推/案例探索需要对照历史反推写法，且项目已显式选择该案例'] | `references/source-library/video-reverse-t2va-13.md` |

## 知识库（source-library / style-packs / 动作/提示词知识包）

| 库 ID | 标题 | 文件入口 |
| --- | --- | --- |
| `action` |  | `references/source-library/action-vfx-reference-patterns.md`<br>`references/source-library/jushen-gaoda-case-index.md` |
| `camera` |  | `references/physical-camera-and-movement.md`<br>`references/film-directing-knowledge/CAMERA-EDIT-SOUND.md`<br>`references/film-directing-knowledge/DIRECTING.md`… |
| `choreocinematography` |  | `references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md` |
| `combat` |  | `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md`<br>`references/film-directing-knowledge/VFX-DIRECTING.md` |
| `continuity` |  | `references/segment-continuity-and-handoff.md`<br>`references/continuity-evidence.md`<br>`references/film-directing-knowledge/ASSET-STATES.md` |
| `damped_kinetic` |  | `references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` |
| `dance` |  | `references/dance-motion-system.md`<br>`references/body-mechanics-and-costume-physics.md`<br>`references/dance-camera-synchronization.md`… |
| `dance_vfx` |  | `references/film-directing-knowledge/DANCE-VFX.md` |
| `drama` |  | `skills/drama-director/references/short-drama-directing.md`<br>`skills/drama-director/references/audio-direction.md`<br>`skills/drama-director/references/visual-art-direction.md`… |
| `hero_actions` |  | `references/source-library/hero-actions/G6-blade-skirt-one-hand-720.md`<br>`references/source-library/hero-actions/high-angle-pov-reach-overshoot-settle.md` |
| `lighting_reveal` |  | `references/film-directing-knowledge/LIGHTING-REVEAL.md` |
| `music` |  | `skills/music-director/references/songwriting.md`<br>`skills/music-director/references/composition.md`<br>`skills/music-director/references/arrangement-production.md`… |
| `performance` |  | `references/human-performance-expression-library.md`<br>`references/film-directing-knowledge/ACTING.md` |
| `post_vfx` |  | `references/film-directing-knowledge/POST-PRODUCTION-VFX.md` |
| `slow_accents` |  | `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` |
| `style_packs` |  | `references/style-packs/ink-wash-wuxia.md`<br>`references/style-packs/heavy-mecha-tokusatsu.md`<br>`references/style-packs/magitek-fantasy.md`… |
| `writing` |  | `references/writing-anti-ai-slop.md` |

> 文件入口与领域分类是规则性的；不要用本索引替代对原文章节的阅读。
