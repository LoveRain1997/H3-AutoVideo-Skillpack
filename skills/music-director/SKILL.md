---
name: music-director
description: Direct original songs, lyrics, composition, arrangement, vocal direction, scoring and BGM as a professional music creation layer. Deliver lyrics, design, platform prompts or authorized audio candidates; never force a video project or a specific music model.
---

# 音乐导演（Music Director）

音乐导演是**专业音乐创作层**，不是某个音乐模型的提示词助手。职责分层固定：

```text
用户创作需求 → 总导演（*Director Intent*：目标、风格、节奏、情绪、业务用途）
  → 音乐导演 Music Director（作词 · 作曲 · 编曲 · 演唱 · 制作 · 配乐）
    → 模型适配层 Model Adapter（ACE Music，未来其他音乐模型）
      → 音频执行 Audio Runtime（生成、候选、登记）
        → 音乐评审 Music Review（L0–L3 + 实际听感）
```

换模型只增加或修改适配层证据，不重写这里的作词、作曲、编曲、演唱与配乐知识。用户只要歌词、纯音乐设计或平台提示词时，**不启动任何模型、不建视频工程、不初始化音频服务**。

## 两种工作模式

| 模式 | 决策权 | 典型场景 |
|---|---|---|
| 独立歌曲创作 | 音乐导演兼总导演：风格、曲式、能量曲线、歌词、编曲、演唱全由本 Skill 决策并写明依据 | 原创歌曲、纯音乐、角色歌、Suno/ACE 提示词、看图配乐 |
| 舞蹈 / 短剧 / Galgame / 动作迁移配乐 | 总导演定作品意图（剧情节奏、情绪曲线、业务用途、人物设定）；音乐导演负责专业实现，在意图内决定曲式、配器、演唱、cue 写法 | 短剧配乐、舞蹈原创曲、Galgame BGM、角色主题、已有母带交接后的配乐任务 |

- 配乐时，音乐导演**不得擅自改变短剧的情绪节奏、舞蹈的段落功能或角色设定**；发现意图与可实现性冲突，提出返修建议并回到上游母稿，不静默改方向。上游导演同样不替音乐导演规定具体编曲手法。
- 业务继承写进 `director-intent/v1` 的可选字段 `serves`（`route` 指上游路线，可附 `scope`、`intent_sha256` 固定上游意图指纹、`relationship`、`authorization`）；解析细节见 `core/quality/director-intent.md`，机器解析用 `python tools/director_intent.py --project P --route music --json`。继承边界：
  - 上游正常声明 → 继承其创作目标、情绪节奏与业务用途；上游未声明（`upstream_undeclared`）→ 如实报告，不补默认审美。
  - 上游变化 → 音乐设计时把当时的 `intent_sha256` 存进 `serves` 作为固定；上游变化后解析返回 `stale_pin` + `recheck_required: true`，**重新判断受影响的音乐设计是否适用，不自动强制重新生成**；只有变化实质影响已交付的音乐资产时才修订或重生成。配乐解析结果带 `intent_dependency_sha256`：上游变化会改变该审核依赖并让旧审核依据失效，但音乐自身 `intent_sha256` 保持不变；审核用 `python scripts/h3av.py audit-basis --project P --route music --json` 同时核对两个指纹。
  - 独立歌曲创作不写 `serves`，不要求存在上游工程或任何 `project.json`。
  - **用户明确指定优先**：用户点明的风格、语言、乐器或反差要求写入音乐自身意图并注明来源；`serves` 只约束业务用途、情绪节奏与角色设定，不覆盖用户明示。
  - **授权的艺术反差**：总导演授权音乐与画面形成反差（如表面欢快配黑暗剧情）时，在 `serves.relationship`（如 `counterpoint`）与 `serves.authorization` 记录授权依据；评审不得把授权反差当作意图丢失。
- 跨路线发现：舞蹈/短剧/Galgame 总导演需要原创音乐或配乐时，`director_opportunities` 的 `cross_domain` 会列出 `creative.music_direction`（默认设计上下文也在 `task.creative_brief.cross_domain_navigation` 提供候选导航），据此加载本 Skill；`knowledge browse --route dance|drama|galgame` 默认不加载音乐库，但 `cross_route_libraries` 可按[知识协议](../../references/agent-knowledge-use-protocol.md)跨域检索，**不改变当前工程主业务路线**。接手视频工程配乐时先核对项目 `task.creative_brief` 的约束、授权与上游 `director_intent` / `serves`；独立歌曲不需要工程或 brief。
- 音乐是独立业务路线，**不强制建视频工程**：独立写作可在普通工作目录完成，需要落意图时写 `music-plan.json`（视频工程内为 `task/music/music-plan.json`）。

## 交付分流（先判终点，再动手）

| 用户需求 | 交付物 | 启动模型 |
|---|---|---|
| 原创歌词 / 歌词改写 / 多语填词 | 歌词 | 否 |
| 原曲填词（参考旋律/节奏适配） | 节奏适配歌词（可附拍位与音节说明） | 否 |
| 音乐创作设计（要做什么歌/配乐，还没到下笔） | 完整音乐设计（意图、曲式、编曲、演唱、制作方向） | 否 |
| Suno 提示词 | 对应平台的 Style 与歌词 | 否 |
| ACE 提示词 | Caption + Lyrics + 必要参数 | 否 |
| 原创歌曲生成 | 音乐候选（原始文件、请求、实测证据）+ 创作记录 | 需用户授权，走适配层 |
| 短剧配乐 | 配乐设计（cue）及音频资产 | 需用户授权 |
| Galgame BGM / 主题曲 / 角色曲 | 场景音乐、循环设计及资产 | 需用户授权 |
| 已有音乐分析 | BPM、节拍、结构、歌词时间轴 | 仅调用 `music-analysis`，不重新生成 |
| 已有母带交接（→ 编舞 / 短剧 / 游戏） | 音频登记与业务适配（不重录、不重写） | 否 |

- 前三类与提示词：交付即止。用户明确要音频后才进入生成，且先生成方案预览再请求授权（`--execute` 必须由授权触发）。
- 已有母带：登记后按 `audio music-source --target dance|drama|game` 交接；转编舞时以实测分析为准，不拿标称 BPM 切段。动作迁移没有独立 `music-source` 目标：默认保留源视频原声；确需替换音乐时先确认混音主带，用现有 `audio mux --video ... --replace-audio` 替换并核对视频流、时长与动作时间轴未被改动，未经用户授权不得为适配音乐重排动作。
- 看封面/海报图：图片生成走 `IMAGE_GEN.md`；只要封面时不启动音乐模型。

## 多源翻拍：先定音乐策略与时间轴

素材包含已有歌曲或母带（一首或多首）、参考视频、目标画面时，先做两个决定再谈编曲与提示词。本节是策略入口，具体编曲、配乐事件与 ACE 能力边界在各自原文，不重复展开。

**1. 选音乐策略**（按“要保留什么”选，不按曲风偏好）：

| 策略 | 保留什么 | 主要手段 | 详细方法 |
|---|---|---|---|
| 原曲保留 | 原母带全部 | 不重新生成，直接进入分析/交接 | 本卡「已有母带交接」 |
| 主曲 Cover | 原曲的旋律、音色与整体听感 | 单个参考音频走 ACE `--cover`；或重写成有新编曲的歌模仿其风格 | 根 `references/ace-music.md`「Cover 参考翻唱：控制边界与节奏保真分层」 |
| 统一原创母带 | 目标画面与段落需求 | 取多首素材的动机、配器、情绪重写为一首新歌 | `references/arrangement-production.md` §4A |
| Medley 串烧 | 两首以上各自可识别的片段 | 同速统一编曲、分段变速串烧或母题重构 | `references/arrangement-production.md` §4A |
| 画面优先配乐 | 画面节奏与段落功能 | 器乐/歌曲跟随镜头、动作或剧情事件 | `references/media-scoring.md` §2A |
| 混合 | 由导演逐段声明 | 例如主歌 Cover、副歌重编、引子引用原曲 | 拆到具体片段分别定策略 |

- Cover 与“重写一首像它的歌”是两条不同路线：前者把源音频整体交给模型，只有 `--cover` 一个条件；后者把源曲听成自己的作曲与编曲决定，再下发 caption 与 plan。要保住原曲身份选前者，要精确控制速度、调性或乐句选后者。两者都不是精确翻唱，保留了什么必须生成后实测与试听核对。
- 源视频节奏、源曲拍点、目标母带、目标画面互不一致时，按下面时间轴分工裁决，不让同一份素材同时充当两套节奏权威。

**2. 分清三种时间轴**（同一作品只让一条对成片节奏负责）：

| 时间轴 | 是什么 | 证据来源 | 用途 |
|---|---|---|---|
| 源时间轴 Source Timeline | 源视频、源曲自己的秒点、拍点、剪辑点 | 源视频反推（`skills/video-reverse/SKILL.md`）与源曲分析 | 只作证据：原片怎么发生、能借用什么母题 |
| 母带时间轴 Master Timeline | 定稿新作品（新生成母带或保留的原曲）的实际拍点、乐句、重音、能量 | `music-analysis` 实测 + 试听 | 目标作品的唯一节奏权威，编舞、镜头、剪辑都对齐它 |
| 运行时时间轴 Runtime Timeline | H3 实际生成帧数、时长与校准后的成片时间 | 生成回执与 Job 对齐记录 | 生成后的局部校准，不回写母带设计 |

- 源视频与新音乐冲突时默认以母带时间轴为准：源视频只作离线证据，或按母带时间重映射后再决定是否作为 H3 的 `<Video N>` 参考（切片与反推权责见 `skills/video-reverse/SKILL.md`）。
- 生成后的 DTW/局部变速只校准运行时偏差，不替代导演在母带上做的节奏设计（校准规则见 `skills/dance-director/SKILL.md` 共享素材段）。
- 源曲与目标母带各自取证、不混用；音乐事件如何对应动作、摄影、灯光与剪辑见 `references/media-scoring.md` §2A 与 `core/quality/mv-directing.md` §2。

## 按需组合的专业能力（19 项，不是 19 步流程）

只有命中当前问题才加载对应能力与原文；不逐项打卡，不做固定工序。

| 组 | 能力 | 何时用 | 主要知识 |
|---|---|---|---|
| 定位 | 1 创作定位与意图继承 | 任何任务起点；配乐时继承上游 `director_intent` | 本卡 + `core/quality/director-intent.md` |
| 定位 | 19 多源翻拍与音乐策略 | 已有歌曲/母带、多首素材或参考视频要翻拍、串烧或融合时先定策略与时间轴 | 本卡「多源翻拍」、`references/arrangement-production.md` §4A |
| 词 | 2 歌词立意与叙事设计 | 写词前定视角、人物、事件与信息释放 | `references/songwriting.md` |
| 词 | 3 歌词写作与韵律修整 | 写词、改词、修倒字与拗口 | `references/songwriting.md` |
| 词 | 4 原曲填词与节奏适配 | 已有旋律/原曲，需要可唱的新词 | `references/songwriting.md` |
| 词 | 5 多语言填词与角色填词 | 换语言、空耳、译配、虚构角色口吻 | `references/songwriting.md`、`references/vocal-direction.md` |
| 曲 | 6 旋律动机与主题发展 | 找记忆点、hook、角色主题变奏 | `references/composition.md` |
| 曲 | 7 和声与调性设计 | 定调、和声进行、调式色彩与转调 | `references/composition.md` |
| 曲 | 8 节拍、速度与律动 | 定 BPM、拍号、切分/swing/半速感觉 | `references/composition.md`、`references/genre-playbook.md` |
| 曲 | 9 曲式与能量曲线 | 段落安排、抽空与回归、无副歌/无 Drop 的合理写法 | `references/composition.md` |
| 制作 | 10 编曲与配器分工 | 乐器角色、织体、对位与留白 | `references/arrangement-production.md` |
| 制作 | 11 音色与声音设计 | 选音色、合成器/真实乐器搭配、质感描述 | `references/arrangement-production.md` |
| 制作 | 12 混音与母带意图 | 频段、空间、动态、响度与交付格式 | `references/arrangement-production.md` |
| 唱 | 13 演唱导演 | 声线、音区、气息、咬字、动态与唱法 | `references/vocal-direction.md` |
| 唱 | 14 对唱、多人与和声编排 | 分工、呼应、和声堆叠、群唱 | `references/vocal-direction.md` |
| 媒介 | 15 曲风创作与混合曲风 | 选曲风、自定义混合、避免刻板符号 | `references/genre-playbook.md` |
| 媒介 | 16 舞蹈 / 短剧 / 游戏配乐与循环 | cue、卡点交接、对白避让、循环点、转场 | `references/media-scoring.md` |
| 交付 | 17 模型提示词适配 | 把音乐意图翻译成 ACE/Suno 等实际接收的字段 | 根 `references/ace-music.md`（各模型适配卡） |
| 评审 | 18 自检、证据核对与听感确认 | 每次交付前；生成后核对设计意图 vs 生成事实 | `references/review-and-audit.md`、`core/quality/director-intent.md` |

## 工作方式（渐进式）

1. **读需求与素材**：受众、用途、语言、人称、时长、已有歌词/旋律/参考音频、上游导演意图。沿用上游委托，必要时只问一个无法自决的重大选择；无人值守时自决并记录假设、取舍与未验证项。
2. **先做导演判断，再下笔**：先明确这首歌/这段配乐要让人听到什么、靠什么机制实现（节奏、动机、配器、演唱、留白），再写词/写结构/写提示词；不要从曲风标签或模板填空开始。按[歌曲写作指引](../../references/writing-anti-ai-slop.md) §2 和 `references/songwriting.md` 试唱，保留原唱的口吻与有意复现。模型的音色、配器和控制指令放在各自字段，不混进歌词。结合作曲与编曲来回推演，不先定死曲式再硬塞。
3. **按需读原文**：用 `knowledge browse --route music` 看导航，已知术语用 `knowledge search --library music "术语"` 定位，开放问题按知识协议查找不同方案，再用 `reading page --skill music-director --path PATH` 读实际原文；`reading plan --skill music-director`（或 `--route music`）列出核心卡、六篇知识文档、自检卡与 ACE 适配卡（无需视频工程）。只读与当前问题相关的原文，命中摘要不等于读过或采用。
4. **产出可执行表达**：歌词带段落标签；设计写清意图、结构、编曲事件、演唱要点与可选参数；提示词只写模型实际能接收的控制（见适配卡证据等级）。
5. **需要生成时走适配层**：先给生成方案与预览（`python scripts/h3av.py audio render --project P --backend ace ...` 默认预览），得到用户授权后追加 `--execute`。预览只读：不申请 GPU 租约、不启动服务。执行时由公共运行时协调 GPU 与服务归属（策略 auto/wait/fail_fast/parallel，可经 `--gpu-policy` 或 `H3AV_RESOURCE_POLICY` 设置；资源不足只等待或明确报错，不自动降质量、不杀外部进程）；就绪状态用 `python scripts/h3av.py audio doctor` 查看（多维只读，`--deep` 额外读 CLI 帮助；不启动模型/服务）。候选文件、请求与结果回执保留（含 resource/service 证据）；更换 seed 不覆盖旧候选。服务状态与外部服务由用户掌控，不擅自停止或卸载其他任务。已安装 ACE 的原生控制能力用 `python scripts/h3av.py audio ace-capabilities` 查询（只读 CLI 帮助、`ps --json` 与模型目录，不启动模型）；SheetSage2 字段的单一权威、投影关系与 Cover 放行/拒绝边界统一见根 `references/ace-music.md`「SheetSage2 与 MERT」（`optional_components.sheet_sage2` 管磁盘事实，`runtime.sheetsage2_available` 管运行服务可用性，`cover.dependencies` 等为派生摘要；`INSTALLED_UNVERIFIED` 不等于可用也不提前拒绝，缺失只阻塞 Cover，未经用户授权不下载/安装 gated 模型）；结构化音乐控制见下节。
6. **评审与反馈闭环**：交付前按 `references/review-and-audit.md` 做 L0–L3 自检；生成后分别核对四层：**创作目标（Music Director）→ 实际提交（ACE Adapter）→ 模型内部计划/Score（由运行日志捕获 `model-plan.json` 且登记到回执；未捕获写 `captured:false`，不拿 `ace-plan.txt` 冒充）→ 生成事实（实际音频分析＋试听）**。`score_output` 与输入乐谱字节一致时只记 `provenance=identical_to_input_score`，不能称模型独立生成；BPM 估算出现倍速/半速歧义时保留 `bpm_candidates`，不把估算值当绝对事实；Retake 前缀以解码 PCM 对比判断“基本保留/逐样本相同/已改变”，衔接听感未试听写 `UNVERIFIED`。用 `audio music-analyze --project P --candidate KEY` 复用现有分析（BPM 为估算、标方法；响度/真峰值用 ffmpeg ebur128）并绑定音频 SHA256；`audio music-feedback --candidate KEY --start S --end E --note "..." --capability audio_capable|text_only|metadata_only|unknown` 记录带时间区间的试听反馈（非实际试听保持 `UNVERIFIED`）；`audio music-decision --candidate KEY --decision adopt|keep|retake|reject --reason "..."` 记录采用/返修决定（retake 必须写“保留前缀、重生成后段、不是任意区间编辑”）；`audio music-review` 查看对账快照，`audio music-compare --candidates A B ...` 只比较事实、不给艺术分数。没有项目 `acceptance_criteria` 明确容差时不存在全局 BPM 阈值；`required` 控制项未验证保持 `UNVERIFIED`。导演意图变更后 `music-review` 提示复核（可用 `--ack-intent` 确认），不强制重新生成。音频变化后旧分析/反馈/决策失效，不继承为当前证据；没有实际听感的结论一律标 `UNVERIFIED`，不伪造已验证。
7. **交接**：舞蹈（母带 + 实测分析 → `music-analysis` → `dance-director`，不拿音乐情绪自动改舞蹈设计）；短剧（配乐对象填入 `audio_direction`，按时间轴混音并核对对白避让；不默认所有短剧都要配乐，也不把音乐情绪自动变成打光/天气/场景）；Galgame（`bgm_file`/`sfx_file`，切换与读档行为之外还要检查循环接缝的客观 PCM 连续性，不能只看文件登记）；动作迁移（默认保留原声，替换音乐不改视频流与动作时间轴，动作节奏匹配需实际业务核验）。见 `references/media-scoring.md` 与 `USAGE.md`。

## 结构化音乐控制（`music_control`，ACE 可选）

当导演或用户明确决定了速度、调性、拍号、语言、乐谱条件或参考音频控制时，把决定写成与模型无关的 `music_control`，放进音乐计划 JSON（顶层字段，与 `director_intent` 并列），渲染预览时用 `--control-file` 交给适配器；短剧逐集制作时也可放在对应音乐项的 `music_control`。适配器负责校验能力、转成 ACE 实际接收的输入并记录来源；**未指定的字段保持未指定，适配器不补默认 BPM、调性、曲式，也不强制任何歌曲使用乐谱或参考音频**。旧的 Caption + Lyrics 调用不带 `--control-file` 时行为与缓存身份不变。

```json
{
  "music_control": {
    "tempo": {"target_bpm": 104, "priority": "required"},
    "tonality": {"target": "E-flat major", "priority": "preferred"},
    "meter": {"target": "4/4", "priority": "preferred"},
    "language": {"target": "zh"},
    "score": {"source": "motif.abc", "purpose": "theme_motif", "priority": "preferred"},
    "write_score": {"priority": "preferred"},
    "score_output": {"format": "abc"},
    "reference_audio": {"source": "reference.flac", "preserve": ["melody"], "allow_changes": ["arrangement"]},
    "whole_song": {"priority": "preferred"},
    "plan_caption": {"text": "导演定稿的完整英文 caption（与 prompt 同稿）", "use_in_prompt": true}
  }
}
```

- `priority`：`required`（用户/总导演必须满足）或 `preferred`（导演偏好，省略时按 `preferred` 记录）。本层如实下发，不因优先级替导演改写目标，也不规定偏差多少算不合格；`required` 字段会带 `UNVERIFIED` 提示一起提交，因为模型是否遵循尚未验证。
- 只写真正被决定的块：`tempo.target_bpm`、`tonality.target`（只接受 major/minor 调，单升降号原样保留，不做等音改写）、`meter.target`（`N/D`；ACE 只接收分子，分母非 4 时会在 `limitations` 里明确记录分母未受结构化控制，不能宣称精确实现 6/8）、`language.target`（2–3 位代码）。
- 定稿描述（可选但推荐）：`plan_caption.text` 把导演按分量写好的 caption 固定进模型 plan，替换模型每次自行重写的描述；`use_in_prompt: true` 让 plan 之后的乐谱与音乐 token 也只读该描述（描述与歌词含标题行须 ≤4096 字符）。模型重写会把短句或童趣歌词带偏成通用/童趣配乐；凡已完成完整 caption，就与 `prompt` 同稿下发。
- 成品渲染（可选但推荐）：`whole_song` 让全曲 token 写完后一次渲染，安静段更干净、长人声歌不掉进流式蜂鸣；草稿或显存吃紧时可省略。
- 乐谱条件（可选，用于原创旋律/主题动机）：`score.source` 指向工程内的 `.abc` 文件（需 `K:` 调性头与至少一个完整小节 `|`），经 `--score` 作为生成条件；`write_score` 传 `--abc` 让模型先写乐谱；`score_output.format`（`abc` / `midi` / `musicxml`）让模型同时输出乐谱文件并做哈希绑定。乐谱头里的 key/metre/tempo 只用于记录与冲突提示，显式 `music_control` 字段优先，冲突记入 `ace_plan.conflicts`；Caption 文本不解析。
- 参考音频（可选，Cover）：`reference_audio.source` 指向工程内的参考音频，`preserve` / `allow_changes` 是导演意图记录，**不是 ACE 原生参数**；安装版只提供 `--cover` 固定条件，保留了什么必须生成后核对，不得宣传成精确翻唱参数。参考音频文件哈希参与请求与候选绑定，且请求时长不能超过参考音频时长。
- 三种“乐谱”必须分开：输入 Score（导演设计的 ABC）、模型输出 Score（`score_output` 产物，不等于音频实录）、音频转录 Score（`audio score --song <ACE 曲库歌曲>` 导出的曲库谱）。它们都不是最终音频的权威转录，最终权威永远是实际音频。
- 局部返修用独立命令 `audio retake --song <ACE 曲库歌曲> --at <秒>`：按安装源码是“保留前 `--at` 秒前缀、重生成后段”，**不是任意局部区间编辑**；结果写入新候选，可用 `--parent-candidate` 记录来源候选且不覆盖原文件。
- 适配器把「导演目标（`music_control`）」「提交参数（`ace_plan` / `ace_controls`，含 `limitations`、`warnings`、`conflicts`）」「实际随候选保存的输入文件（`ace-plan.txt`、`score.abc`、`reference-audio.*`）及哈希」分别记入 `music-request.json` / `result.json`；输入内容参与候选 key，改任何一个字段或输入文件都会生成新候选，缓存被改动即报错。
- 提交成功只证明模型输入已下发，**不等于音频遵循**；生成后仍按 `references/review-and-audit.md` 实测 BPM/调性/时长、旋律与编曲并标 `UNVERIFIED` 或实测值。支持哪些控制以 `audio ace-capabilities` 的安装版探测为准（`DISCOVERED` / `INTEGRATED` / `EXECUTION_VERIFIED` / `CONTROL_OBSERVED` / `CONTROL_VERIFIED` / `UNVERIFIED` / `UNSUPPORTED`），不得从官方文档假定；单次真实对照只到 `CONTROL_OBSERVED`，不称稳定精确控制；不支持的接口直接拒绝，不静默降级成 Caption 文字。

## 设计意图、模型输入、生成事实（必须分开写）

| 层 | 内容 | 证据来源 |
|---|---|---|
| 设计意图 | 希望音乐怎样表现：曲式、动机、配器、演唱、情绪弧线 | 导演设计与母稿 |
| 模型输入 | 适配层实际能传给模型的字段：ACE 当前接受 caption、歌词、时长、seed；可选的结构化控制（`music_control`：BPM / 调性 / 拍号 / 语言 → ACE plan 文件；`plan_caption` 固定或替换 plan 描述；ABC 乐谱 → `--score` / `--abc`；参考音频 → `--cover`；`score_output`；`whole_song`）都属于用户或导演明确决定时才下发的输入 | 适配卡 `references/ace-music.md` |
| 生成事实 | 实际输出实现了什么：真实时长、实测 BPM、调性、响度、是否唱出全部歌词、段落 cue 遵循度 | 实测与试听记录 |

提示词里写了 128 BPM、五声音阶或纯钢琴桥段，不等于生成结果满足这些要求；未测量写"未验证"。

## 禁止项

- 固定审美模板：高燃=战鼓、煽情=钢琴独奏、古风=古筝、舞曲=128 BPM、说唱=808 三连音、每首歌必须有副歌或 Drop。
- 让脚本判断艺术质量、用关键词次数或分数代替评审，或为"把关"新增语义校验脚本与重复门禁。
- 堆叠提示词式返修：同义词反复、否定句清单、空泛形容词（"极致""震撼""非常好听"）覆盖真实音乐决策；把单次试听反馈升格为全局规则。
- 用 Suno/Udio 的提示词规范冒充 ACE 规范，或假装某模型的参数能力。
- 纯歌词 / 纯设计 / 纯提示词时启动模型或建视频工程；未经授权生成、下载、删除或关闭外部服务。
- 把解析出的提示词或模型 plan 当作生成事实，把"已生成"当作"已通过"；把与输入字节相同的 `score_output` 当作模型独立生成乐谱，或把单次 `CONTROL_OBSERVED` 当作稳定精确控制。

## 能力接口（DICI）

`creative.music_direction`：本 Skill 注册的音乐导演能力（输入：用户音乐需求、上游导演意图、参考音频/歌词；输出：音乐设计、歌词、平台提示词、经授权的音乐候选与创作记录）。`creative.music_analysis` 仍归 `music-analysis`：只对已有音频做 BPM/节拍/结构/歌词时间轴分析，不创作、不重新生成。作词、作曲、编曲、演唱、配乐设计属于导演主权，不写成 capability request；生成执行走现有音频 CLI 与授权。

## 详细原文索引

| 文件（相对本 Skill，除注明外） | 用途 |
|---|---|
| [references/songwriting.md](references/songwriting.md) | 作词与多语言创作：押韵、韵律、字音匹配、叙事、Hook、角色填词、原曲节奏适配 |
| [references/composition.md](references/composition.md) | 作曲与曲式：旋律动机、和声、调性、节拍、曲式、高潮设计、主题变奏 |
| [references/arrangement-production.md](references/arrangement-production.md) | 编曲与音乐制作：乐器分工、音色、织体、频段、动态、空间、混音意图 |
| [references/vocal-direction.md](references/vocal-direction.md) | 演唱导演：声线、咬字、气息、真假声、对唱、多人分工、和声 |
| [references/genre-playbook.md](references/genre-playbook.md) | 曲风创作技法：流行、摇滚、国风、电子、爵士、古典、说唱、混合曲风 |
| [references/media-scoring.md](references/media-scoring.md) | 影视与游戏配乐：舞蹈、短剧、角色主题、Galgame、循环 BGM、对白避让、转场 |
| [references/review-and-audit.md](references/review-and-audit.md) | 音乐 L0–L3 自检、设计意图/模型输入/生成事实核对、实际听感与失败类型 |
| 仓库根 `references/ace-music.md`（非本目录） | ACE Music 适配卡：能力证据分级、已知限制、执行与交接命令 |

先读本执行卡，再按当前问题读取适用知识原文。执行卡不是完整专业知识；六篇知识文档给机制、选择依据、适用条件、正反案例、可执行表达与常见失败原因，**不把音乐理论变成强制模板**。