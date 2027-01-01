---
name: music-director
description: Direct original songs, lyrics, composition, arrangement, vocal direction, scoring and BGM as a professional music creation layer. Deliver lyrics, design, platform prompts or authorized audio candidates; never force a video project or a specific music model.
---

# 音乐导演（Music Director）

音乐导演是**专业音乐创作层**，不是某个音乐模型的提示词助手：`用户需求 → 总导演 Director Intent → 音乐导演（作词/作曲/编曲/演唱/制作/配乐）→ 模型适配层 → 音频执行 → 音乐评审`。换模型只改适配层证据，不重写作词、作曲、编曲、演唱与配乐知识。用户只要歌词、纯音乐设计或平台提示词时，**不启动模型、不建视频工程、不初始化音频服务**。

## 两种工作模式

- **独立歌曲创作**：音乐导演兼总导演，风格、曲式、能量曲线、歌词、编曲、演唱全由本 Skill 决策并写明依据（原创歌曲、纯音乐、角色歌、Suno/ACE 提示词、看图配乐）。
- **舞蹈/短剧/Galgame/动作迁移配乐**：总导演定作品意图（剧情节奏、情绪曲线、用途、人物设定），音乐导演在意图内负责专业实现。不得擅自改变短剧情绪节奏、舞蹈段落功能或角色设定；发现冲突提出返修建议并回上游母稿，上游同样不替音乐导演规定编曲手法。

业务继承写进 `director-intent/v1` 可选字段 `serves`（`route`、可附 `scope`/`intent_sha256`/`relationship`/`authorization`）；解析见 `core/quality/director-intent.md`，用 `python tools/director_intent.py --project P --route music --json`。上游未声明（`upstream_undeclared`）如实报告，不补默认审美；上游变化使 `intent_sha256` 失配时返回 `stale_pin` + `recheck_required: true`，重新判断受影响设计但不自动强制重生成；审核用 `h3av audit-basis --project P --route music --json` 核对。独立歌曲不写 `serves`，不要求工程。用户明确指定的风格、语言、乐器或反差要求写入自身意图并注明来源；授权艺术反差记 `serves.relationship`（如 `counterpoint`）与 `authorization`，评审不得当意图丢失。接手视频工程配乐时先核对 `task.creative_brief`、授权与上游 `director_intent`；跨域候选见 `knowledge browse --route dance|drama|galgame` 的 `cross_route_libraries`（不改变主业务路线）。音乐可独立在普通工作目录完成，需要落意图时写 `music-plan.json`（工程内 `task/music/music-plan.json`）。

## 交付分流（先判终点，再动手）

| 需求 | 交付 | 启动模型 |
|---|---|---|
| 原创/改写/多语歌词、原曲填词 | 歌词（可附拍位与音节说明） | 否 |
| 音乐创作设计 | 完整设计（意图、曲式、编曲、演唱、制作） | 否 |
| Suno / ACE 提示词 | Style+Lyrics 或 Caption+Lyrics+参数 | 否 |
| 原创歌曲/短剧配乐/Galgame BGM/主题曲 | 候选音频或 cue 资产 + 创作记录 | 需用户授权 |
| 已有音乐分析 | BPM、节拍、结构、歌词时间轴 | 仅 `music-analysis` |
| 已有母带交接 | 音频登记与业务适配（不重录、不重写） | 否 |

前三类与提示词交付即止；要音频才先生成方案预览再请求授权（`--execute` 必须由授权触发）。已有母带登记后按 `audio music-source --target dance|drama|game` 交接；转编舞以实测分析为准，不拿标称 BPM 切段。动作迁移默认保留源视频原声；确需替换用 `audio mux --video ... --replace-audio` 并核对视频流、时长与动作时间轴未改。只要封面走 `IMAGE_GEN.md`，不启动音乐模型。

## 多源翻拍：先定音乐策略与时间轴

先按“要保留什么”选策略，再谈编曲与提示词：

| 策略 | 保留什么 | 手段与原文 |
|---|---|---|
| 原曲保留 | 原母带全部 | 不重新生成，直接分析/交接 |
| 主曲 Cover | 原曲旋律、音色与整体听感 | 单参考音频走 ACE `--cover`（`references/ace-music.md`）；或重写成有新编曲的仿风格歌 |
| 统一原创母带 | 目标画面与段落需求 | 多首动机/配器/情绪重写为一首（`references/arrangement-production.md` §4A） |
| Medley 串烧 | 两首以上可识别片段 | 同速统一编曲、分段变速或母题重构（同上） |
| 画面优先配乐 | 画面节奏与段落功能 | 器乐/歌曲跟随镜头、动作或剧情事件（`references/media-scoring.md` §2A） |
| 混合 | 逐段声明 | 如主歌 Cover、副歌重编、引子引用，拆片段分别定策略 |

Cover 与“重写一首像它的歌”是两条路线：前者把源音频整体交模型，只有 `--cover` 一个条件；后者把源曲听成自己的作曲与编曲决定再下发 caption 与 plan。两者都不是精确翻唱，保留了什么须生成后实测与试听核对。

同一作品只让一条时间轴对成片节奏负责：**源时间轴**（源视频/源曲秒点、拍点、剪辑点，只作证据）→ **母带时间轴**（定稿新作品实测拍点、乐句、重音、能量，是编舞/镜头/剪辑的唯一节奏权威）→ **运行时时间轴**（H3 实际帧数、时长与校准后成片时间，只做局部校准，不回写母带设计）。源视频与新音乐冲突时默认以母带为准；源视频只作离线证据或按母带重映射后再决定是否作 `<Video N>` 参考（切片权责见 `skills/video-reverse/SKILL.md`）。生成后的 DTW/局部变速只校准运行时偏差；源曲与目标母带各自取证、不混用。

## 按需组合的专业能力（不是固定工序）

| 组 | 能力 | 何时用 | 知识 |
|---|---|---|---|
| 定位 | 创作定位与意图继承 | 任何任务起点；配乐继承上游 | 本卡、`core/quality/director-intent.md` |
| 定位 | 多源翻拍与策略 | 已有歌曲/母带/参考视频要翻拍、串烧或融合 | 本卡、`references/arrangement-production.md` §4A |
| 词 | 立意、写作、韵律修整、原曲填词、多语/角色填词 | 写词、改词、译配、倒字拗口 | `references/songwriting.md`、`references/vocal-direction.md` |
| 曲 | 动机发展、和声调性、节拍速度、曲式能量 | 找 hook、定调、BPM、段落安排 | `references/composition.md`、`references/genre-playbook.md` |
| 制作 | 编曲配器、音色设计、混音母带意图 | 乐器角色、织体、频段、空间、动态 | `references/arrangement-production.md` |
| 唱 | 演唱导演、对唱/多人/和声 | 声线、音区、气息、咬字、分工 | `references/vocal-direction.md` |
| 媒介 | 曲风/混合曲风、舞蹈/短剧/游戏配乐与循环 | cue、卡点交接、对白避让、循环点、转场 | `references/genre-playbook.md`、`references/media-scoring.md` |
| 交付 | 模型提示词适配 | 翻译成 ACE/Suno 实际接收字段 | 根 `references/ace-music.md` |
| 评审 | 自检、证据核对与听感确认 | 每次交付前；生成后对账 | `references/review-and-audit.md` |

## 工作方式（渐进式）

1. **读需求与素材**：受众、用途、语言、人称、时长、已有歌词/旋律/参考音频、上游意图。沿用上游委托；必要时只问一个无法自决的重大选择；无人值守时自决并记录假设、取舍与未验证项。
2. **先做导演判断再下笔**：先明确要让人听到什么、靠什么机制实现（节奏、动机、配器、演唱、留白），不从曲风标签或模板填空开始；按 [歌曲写作指引](../../references/writing-anti-ai-slop.md) §2 与 `references/songwriting.md` 试唱，保留原唱口吻与有意复现。模型音色、配器和控制指令放各自字段，不混进歌词；作曲与编曲来回推演，不先定死曲式再硬塞。
3. **按需读原文**：用 `knowledge browse --route music` 看导航，已知术语用 `knowledge search --library music "术语"` 定位，再用 `reading page --skill music-director --path PATH` 读实际原文；`reading plan --skill music-director` 列出核心卡、六篇知识文档、自检卡与 ACE 适配卡。命中摘要不等于读过或采用。
4. **产出可执行表达**：歌词带段落标签；设计写清意图、结构、编曲事件、演唱要点与可选参数；提示词只写模型实际能接收的控制。
5. **需要生成走适配层**：先 `python scripts/h3av.py audio render --project P --backend ace ...` 预览，获授权后追加 `--execute`；预览只读，不申请 GPU 租约、不启动服务。执行时由公共运行时协调 GPU 与服务归属（策略 auto/wait/fail_fast/parallel，可经 `--gpu-policy` 或 `H3AV_RESOURCE_POLICY` 设置；资源不足只等待或明确报错，不自动降质量、不杀外部进程）；`audio doctor` 只读检查，不启动模型。候选文件、请求与回执保留；换 seed 不覆盖旧候选。原生控制用 `audio ace-capabilities` 只读探测；SheetSage2/MERT 边界见 `references/ace-music.md`，`INSTALLED_UNVERIFIED` 不等于可用，缺失只阻塞 Cover，未授权不下载 gated 模型。
6. **评审闭环**：按 `references/review-and-audit.md` 做 L0–L3 自检，生成后分开核对：**创作目标 → 实际提交（`ace_plan`）→ 模型内部计划/Score（回执记录，未捕获写 `captured:false`）→ 生成事实（实测＋试听）**。`score_output` 与输入字节一致只记 `provenance=identical_to_input_score`；BPM 倍速/半速歧义保留 `bpm_candidates`；Retake 前缀以解码 PCM 对比；未试听写 `UNVERIFIED`。用 `audio music-analyze` 复用现有分析并绑定 SHA256；`audio music-feedback` 记录带时间区间试听反馈；`audio music-decision` 记录 adopt/keep/retake/reject（retake 必须说明“保留前缀、重生成后段，不是任意区间编辑”）；`audio music-review` 对账，`audio music-compare` 只比事实。无项目容差时不存在全局 BPM 阈值；`required` 未验证保持 `UNVERIFIED`；意图变更提示复核不强制重生成；音频变化后旧证据失效。
7. **交接**：舞蹈（母带+实测→`music-analysis`→`dance-director`，音乐情绪不自动改舞蹈）；短剧（配乐对象填入 `audio_direction`，按时间轴混音核对对白避让；不默认所有短剧都要配乐，不把音乐情绪变成打光/天气/场景）；Galgame（`bgm_file`/`sfx_file`，检查循环接缝 PCM 连续性）；动作迁移默认保留原声，替换音乐不改视频流与动作时间轴。

## 结构化音乐控制（`music_control`，ACE 可选）

导演明确决定速度、调性、拍号、语言、乐谱条件或参考音频时，把决定写成与模型无关的 `music_control`，放音乐计划 JSON 顶层（短剧也可放对应音乐项），预览用 `--control-file` 交适配器。未指定字段保持未指定，适配器不补默认 BPM、调性、曲式，不强制任何歌用乐谱或参考音频；旧 Caption+Lyrics 不带该参数时行为与缓存身份不变。`priority` 为 `required` 或 `preferred`（省略按 preferred），如实下发不替导演改写目标，也不规定偏差阈值。块：`tempo.target_bpm`、`tonality.target`（仅 major/minor，升降号保留不做等音改写）、`meter.target`（`N/D`，ACE 只收分子，分母非 4 记 limitations，不宣称精确 6/8）、`language.target`（2–3 位代码）、`score`（工程内 `.abc`，需 `K:` 与完整小节）、`write_score`、`score_output`（abc/midi/musicxml）、`reference_audio`（`preserve`/`allow_changes` 只记意图，不是 ACE 原生参数；`--cover` 固定条件，保留内容须生成后核对；参考音频哈希参与绑定且请求时长不超参考时长）、`whole_song`、`plan_caption`（`text` 与 `prompt` 同稿固定模型 plan 描述，`use_in_prompt:true` 让后续也读它，描述与歌词含标题行 ≤4096 字符）。三种乐谱分开：输入 Score、模型输出 Score、音频转录 Score；最终权威永远是实际音频。局部返修 `audio retake --song <ACE 曲库歌曲> --at <秒>` 只保留前缀重生成后段，不是任意区间编辑，写新候选不覆盖原文件。适配器把导演目标、提交参数（含 `limitations`/`warnings`/`conflicts`）、实际输入文件与哈希分别记入 `music-request.json`/`result.json`；输入变化生成新候选，缓存被改即报错。提交成功不等于音频遵循；支持哪些控制以 `audio ace-capabilities` 的实际探测状态为准，单次对照只到 `CONTROL_OBSERVED`，不得称稳定精确控制。

## 设计意图、模型输入、生成事实（必须分开写）

| 层 | 内容 | 证据来源 |
|---|---|---|
| 设计意图 | 曲式、动机、配器、演唱、情绪弧线 | 导演设计与母稿 |
| 模型输入 | 实际能下发的字段（caption/歌词/时长/seed；可选 `music_control`、`plan_caption`、ABC、`--cover`、`score_output`、`whole_song`） | 适配卡 `references/ace-music.md` |
| 生成事实 | 真实时长、实测 BPM、调性、响度、歌词完整度、cue 遵循度 | 实测与试听记录 |

提示词写了 128 BPM 或纯钢琴桥段不等于生成结果满足，未测量写“未验证”。

## 禁止项

固定审美模板（高燃=战鼓、煽情=钢琴独奏、古风=古筝、舞曲=128 BPM、说唱=808 三连音、每歌必有副歌/Drop）；脚本判断艺术质量或用关键词/分数代替评审；堆叠同义词、否定清单、空泛形容词的提示词式返修；拿 Suno/Udio 规范冒充 ACE 或假装模型能力；纯歌词/设计/提示词时启动模型或建视频工程；未经授权生成、下载、删除或关闭外部服务；把解析出的提示词或模型 plan 当生成事实、把“已生成”当“已通过”、把与输入字节相同的 `score_output` 当独立生成、把单次 `CONTROL_OBSERVED` 当稳定精确控制。

## 能力接口（DICI）

`creative.music_direction`：输入用户音乐需求、上游导演意图、参考音频/歌词；输出音乐设计、歌词、平台提示词、经授权的候选与创作记录。`creative.music_analysis` 归 `music-analysis`：只分析已有音频，不创作、不重生成。作词、作曲、编曲、演唱、配乐设计属导演主权，不写成 capability request；生成执行走现有音频 CLI 与授权。

## 详细原文索引

| 文件（相对本 Skill，除注明外） | 用途 |
|---|---|
| [references/songwriting.md](references/songwriting.md) | 作词与多语言：押韵、韵律、叙事、Hook、角色填词、原曲节奏适配 |
| [references/composition.md](references/composition.md) | 作曲与曲式：动机、和声、调性、节拍、曲式、高潮、主题变奏 |
| [references/arrangement-production.md](references/arrangement-production.md) | 编曲制作：乐器分工、音色、织体、频段、动态、空间、混音意图 |
| [references/vocal-direction.md](references/vocal-direction.md) | 演唱导演：声线、咬字、气息、真假声、对唱、多人、和声 |
| [references/genre-playbook.md](references/genre-playbook.md) | 曲风技法：流行、摇滚、国风、电子、爵士、古典、说唱、混合曲风 |
| [references/media-scoring.md](references/media-scoring.md) | 影视与游戏配乐：舞蹈、短剧、角色主题、Galgame、循环 BGM、对白避让、转场 |
| [references/review-and-audit.md](references/review-and-audit.md) | 音乐 L0–L3 自检、三层对账、实际听感与失败类型 |
| 根 `references/ace-music.md` | ACE Music 适配卡：证据分级、限制、执行与交接命令 |

先读本执行卡，再按当前问题读适用原文；执行卡不是完整专业知识，不把音乐理论变成强制模板。
