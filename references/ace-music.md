# ACE Music V1 Flash 音乐适配卡

本文件是**模型适配层（Model Adapter）**文档，不是音乐创作知识：创作原理与手法见 `skills/music-director/SKILL.md` 及其 `references/` 六篇知识。换模型时新增对应适配卡，不重写通用音乐知识。

依据：[官方提示词指南 PROMPTING.md](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/PROMPTING.md)、[官方 HTTP API](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/API.md)、[官方 CLI 与工作流文档](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/skills/acemusic/references/workflows.md)、本机安装的 `acemusic` CLI（版本与可用参数以 `audio ace-capabilities` 只读探测为准；适配层已在 0.3.2 与 0.4.3 发布版核对）、本 Skillpack 适配器（`h3av audio render --backend ace` → `tools/audio_production.py`）与实测记录。以下示例均为原创；用户已有母带且只要编舞时直接进入 `music-analysis`，不重新生成。

## 从需求到声音

只要歌词时交付歌词即止。只要提示词时交付 caption 与可选 lyrics。要生成歌曲时确定演唱语言、叙事人称、记忆点和时长。只要纯音乐时描述中明确 instrumental，省略歌词参数。用户没指定的编曲由导演作出选择并简述依据。不要让用户填写底层参数。

caption 优先用具体英文听觉描述。写明流派、声音质感、主导乐器、鼓组与律动、能量转折、空间和收尾。用可听见的演奏与制作方式表达情绪，不靠艺术家名字或一串否定句。歌词按实际演唱语言，一行一个能唱完的短句。方括号标段落，可在短横线后写编曲动作。和声可用圆括号，重复副歌要重写歌词。控制描述与歌词合计在 4096 字符内。速度、拍号、乐句切点只是目标，需核对实际结果。

**写 caption 前先看内置示例**：`acemusic examples` 列出编号，`acemusic examples <编号>` 读原文（安装目录 `acemusic/data/examples.json` 是同一批 200 条，也可用 `acemusic run --example <编号>` 直接试听风格）。训练示例中位约 350 字符、p90 约 570，常见结构是：年代与具体子流派 → 人声特质与唱法 → 主奏乐器与律动 → 逐段编配与能量变化 → 制作/混音质感 → 速度；约六成写段落编排、三成写混音/质感、一成半带年代标签。挑 1–2 条最接近目标的示例做锚点再改写，不要只写两三句骨架——那会塌成最泛的通用音色。短钩子（如 12 秒舞蹈片段）同样要写年代/子流派与编配，否则模型的内部 plan 容易把它改写成通用的童趣/广告配乐；导演已定稿的 caption 可用 `music_control.plan_caption` 固定，见下文“适配器落点”。

## 正向示例

以下每条约 350–550 字符，按“年代与子流派 → 人声 → 主奏乐器与律动 → 逐段编配 → 制作/混音 → 速度”组织；用户需求改变时换掉对应维度，不要只替换几个同义词。

**舞曲或舞蹈 MV**。Late-2000s Mandarin dance-pop revival, 122 BPM 4/4, light swing on the hats. Bright young female lead, close in the verse, double-tracked in the chorus. Muted funk guitar, rubber synth bass, four-on-the-floor kick with finger snaps on two and four, glockenspiel answering the vocal hook. Verse stays bass and one pad chord; pre-chorus adds a sidechained synth swell; chorus opens wide with saw chords and handclaps; a two-beat drum fill and a clean bell ring close it. Modern polished mix, dry vocal up front, tight low end.

```text
[Verse 1 - Close vocal]
天台的风 吹乱了发梢
我把昨天 折成一只鸟

[Chorus - Wide synth chords]
向着光 跳到天亮
让心跳 点燃整座广场
向着光 跳到天亮
我就是 自己的方向
```

**高燃战斗**。Instrumental cinematic battle score, early-2000s hybrid orchestral trailer style, 140 BPM 4/4. Low cellos and basses pulse in staccato eighths under tight breakbeat drums; horns answer in short rising three-note phrases; choir enters only in the last third. Intro holds back to low strings and a single anvil hit; each cycle adds one layer — snare rolls, brass stabs, then full taiko ensemble on the final charge with cymbal swells. Huge room reverb on percussion, dry close strings, heavy sub. End on one sharp dry orchestral hit with no tail.

**煽情告别**。Instrumental chamber-ballad cue, late-1990s film-score intimacy, 72 BPM in 4/4 with rubato. A felt upright piano plays a sparse descending motif with long rests; solo cello takes the melody after the farewell line, muted and close; a small string section swells once in the middle eight, then settles to a quiet suspended chord. Warm tape-like room tone, close piano with soft pedal noise, cello slightly behind the beat, plenty of silence left in the centre for dialogue. Fade on a single sustained piano note.

**游戏探索**。Instrumental nocturnal fantasy exploration loop, 90 BPM gentle 6/8, modern indie-game score with 1990s RPG synth warmth. Muted harp arpeggios trade a four-bar motif with a breathy bamboo flute; soft analog pad drone underneath, sparse wooden percussion halfway through. First half stays close and dry, then a gentle swell of strings opens the second half before returning to the opening texture. Very low tape hiss, wide soft reverb, no sudden peaks so it can loop cleanly. 试听循环接缝，必要时先剪接处理，浏览器 loop 只保证重复播放。

**看图配乐与歌曲封面**。把画面中可见的空间、材质、运动、人物关系转成音色、混响与速度。例如雨夜空站可用稀疏电钢琴和远处金属打击。ACE 接收文字，不把图片路径当音频输入。反向制作封面时从已选歌词和段落取一个主体、一个动作、一处环境，按 IMAGE_GEN.md 的现有绘图流程另行生成。只要封面时不启动 ACE。

---

# ACE 适配证据（能力分级）

## 证据分级定义

| 等级 | 含义 | 判定标准 |
|---|---|---|
| **接受参数** | 模型/接口接收该字段并纳入处理 | 官方接口文档或 API 字段表明确接受；请求里确实传入 |
| **理解意图** | 输入的语义被模型转化为自身计划并影响输出 | 有实测证据显示输出跟随该语义，而非仅仅"收到文本" |
| **稳定执行** | 同一输入在多条件下可预期地复现/保持 | 官方说明复现条件 + 本地多次实测一致 |
| **精确控制** | 能确定性地把某个数值/结构落到输出 | 需要显式参数或可验证的强控制；实测数值与目标高度一致 |

"文档写了"只到"接受参数"；"提示词写了"不等于"精确控制"。

## 证据总表

| 能力/字段 | 等级 | 证据来源 | 事实与限制 |
|---|---|---|---|
| caption（风格/人声/乐器/情绪/制作/速度文字） | 接受参数 + 理解意图 | 官方 PROMPTING + 本地实测 | 模型读 `# Caption` + `# Lyric`，先生成 **plan**（tempo / key / metre / duration / language / 自己重写的 caption），之后一切跟随 plan。官方建议：具体子流派、可听描述；避免矛盾（如 slow + high-energy）与艺术家名 |
| 歌词 + 段落标签（`[Verse]`/`[Chorus]`/`[Bridge]`/`[Outro]` 等） | 接受参数 + 稳定执行（结构） | 官方 PROMPTING + 本地实测 | 段落标签与 `- 编曲注释` 是训练格式；无歌词行的标签=器乐段；重复副歌需每次写全；空歌词或只有标签 → `[Instrumental]` |
| 括号内和声/气声/ad-libs | 接受参数（语义效果一般） | 官方 PROMPTING + 实测 | 写法正确会被当背景人声/拟声词；具体"在哪个字后进和声"控制有限 |
| 括号内编曲 cue（如"抽空到纯钢琴"） | 理解意图（不稳定） | 本地实测 | bridge 未抽空到纯钢琴、outro 未变轻反成高能收尾；视为"建议"而非保证，关键结构需在后续结构标签与配器描述中加强或人工剪辑 |
| duration（`--duration` 秒，0.08–600） | 接受参数 + 稳定执行 | 官方 CLI/API + 本地实测 | 请求 200 s → 实际 199.32 s；官方说明模型可略早于请求结束；歌词量与时长要匹配（过密会赶/漏，过短留长器乐段） |
| seed（`--seed`） | 接受参数 + 稳定执行 | 官方 PROMPTING + 本地实测 | 同 prompt 不同 seed = 不同歌曲；复现需相同 weights/backend/precision/concurrency。近似满意时先换几个 seed 再重写 prompt |
| bpm / keyscale / timesignature | 显式控制条件 | 官方 API 与适配器 | 以 `--plan` 文件传入，拍号只传分子。核对实测节拍，条件被接受不保证精确控制。|
| language / plan_caption / plan_caption_prompt | language 未接入；plan_caption 已接入（`music_control.plan_caption` → `--plan-caption-file` / `--plan-caption-prompt`） | 安装版 `run --help` 与 `options.py` 校验；本地实测见下 | 模型每次生成都会重写 plan 里的 caption（实测 12 秒钩子被改写成 “children's TV theme / marimba” 一类通用描述）；导演定稿的 caption 用 `plan_caption` 固定后替换 plan 描述，`use_in_prompt` 时 plan 后的乐谱/音乐 token 也只读该描述。是否被音频遵循仍按实际试听核对（UNVERIFIED） |
| ABC / Score / Cover / Retake | 按目标选择 | 适配器与运行回执 | 记录输入来源、实际传参和输出。Cover 另查 SheetSage2；听感与控制效果需另行验收。|
| 输出格式与响度 | 稳定执行 | 官方 API.md + 本地实测 | 48 kHz 立体声 FLAC；官方做 −16 LUFS 响度匹配（实测 −16.0 LUFS，true peak −0.6 dBFS） |
| 歌曲标题 | 实测行为 | 本地实测 | 未指定标题时 ACE library 自动用**首句歌词**做标题；不是错误 |
| 提示词否定句（no drums…） | 理解意图（不可靠） | 官方建议 + 经验 | 官方建议写"要什么"而非否定/矛盾描述；本地未做系统对照实验 |
| 语言检测 | 接受参数（自动） | 官方 PROMPTING + 本地实测 | 从歌词检测语言写入 plan；约 30 种语言。caption 用英文、歌词用目标语言是最稳组合 |
| 主题/角色一致性跨多首 | 未验证 | — | 单次生成独立进行；跨歌曲的同一角色声线一致性本地未验证 |

## 本 Skillpack 适配器实际传什么

`python scripts/h3av.py audio render --project P --backend ace --prompt "<caption>" [--lyrics-file lyrics.txt | --lyrics TEXT] --seconds N --seed S`，授权后追加 `--execute`。执行层实际调用：

```text
bin/acemusic.exe run --json --duration <seconds> [--lyrics-file -] --seed <seed> -o <out> -- <caption>
```

- 歌词（UTF-8）经 stdin 传入。旧路线**不传** bpm / keyscale / timesignature / language / plan_caption / abc / score；带 `--control-file` 时适配器按需生成 `ace-plan.txt` 并以 `--plan` 传入结构化字段（见下节“适配器落点”）。

- 设计意图里的 BPM、调性、拍号只写进 caption 文字时属于"模型输入的意图建议"，结果必须以实测为准；要用 plan 字段下发须走下方“适配器落点”。
- 生成请求保存在候选目录 `music-request.json`，结果保存在 `result.json`；候选原文件 `original.flac`，不自动批准、不覆盖旧候选。
- 候选目录：`audio/candidates/<key>/`。只交付歌曲可直接交付选定 FLAC 与歌词文本。

## ACE 原生控制接口

以下以安装版 `acemusic --help` / `<子命令> --help` / `ps --json` / `hardware --json` / `plan --from` 的实际输出与安装包源码为准，不按版本号写死，也不来自官方文档推断；升级或更换安装版后先跑 `audio ace-capabilities` 复核。

| 能力 | ACE CLI 实际接口（0.3.2 / 0.4.3 核对） | 说明 / 证据等级 |
|---|---|---|
| BPM / 调性 / 拍号 / 语言 / 时长 | `run` 没有 `--bpm` 等独立参数；走两步：`acemusic plan … -o plan.txt` → 编辑文本 plan → `run … --plan plan.txt` | 计划文件为 `key: value` 文本（`#` 开头行忽略；删掉某行表示交给模型自选），字段为 `bpm`、`caption`、`duration`、`keyscale`、`language`、`timesignature`。`plan --from <song>` 可回写资料库歌曲的 plan（不生成音乐）。实测示例值：`bpm: 103`、`keyscale: E♭ major`、`timesignature: 4`、`duration: 200`。`run --help`：`--plan` 表示 “fixes its fields”。是否被严格执行须生成后实测（P2.2 / P3） |
| 描述覆盖 | `--plan-caption` / `--plan-caption-file` 替换 plan 的 caption；`--plan-caption-prompt` 在 plan 后改用给定描述 | 已见于 `run --help` / `plan --help`；实际效果未验证 |
| ABC 乐谱 | `--abc` 先写 ABC 乐谱再生成；`--score <abc 文件>` 让音乐跟随 ABC 乐谱；`--score-output` / `--score-format {abc,midi,musicxml}` | CLI 能力已确认；生成质量与遵循度未验证（P2.3） |
| Cover（参考翻唱） | `--cover <资料库歌曲或音频文件>` | CLI 能力已确认；只接收单个参考音频，没有原生的保留/改写控制参数；输入限制、控制边界与节奏保真分层见「Cover 参考翻唱：控制边界与节奏保真分层」 |
| 整曲一次渲染 | `--whole-song`（所有 music token 之后一次渲染） | CLI 能力已确认；对稳定性/时长的影响未验证 |
| 局部重生成 | `retake --at <秒> --seed <新 seed> <song>`：保留前缀并重生成后半段 | 已见于 `retake --help`；可用于副歌/结尾返修（P2.8 版本比较） |
| 乐谱导出/转写 | `score <song> --format {abc,midi,musicxml}` | 可用于“生成事实”的客观证据（P2.9） |
| 格式 | `--format <格式>`，默认由输出扩展名决定，否则 flac；`--duration` 上限 600 s | 支持格式集合由安装版 `run --help` 的 possible values 列出（0.4.x 含 flac/mp3/wav/m4a/opus/ogg），不按版本号写死 |
| 服务与状态 | `ps --json` → `{"running": bool, "host": "http://127.0.0.1:23765"}`；`hardware --json` 给出 GPU 显存总量/空闲量与推荐启动配置；`serve --port`（默认取 `ACEMUSIC_HOST` 或 23765 起首个空闲端口）；`service start/stop`、`pause`、`stop`、`resume` | `ps --json` 返回 `running` 与 `host`；`hardware --json` 的推荐后端/精度随显卡变化（以本机输出为准，不照抄示例值） |
| 会拉起服务的命令 | `list`、`show` 在服务未运行时自动在后台启动服务并预热（`list --json` 实测输出 “Starting ACE Music in the background… / Ready · Startup 56.0s”） | **检查状态只用 `ps --json`**，不要用 `list` / `show` 探测（会占显存）；`plan --from <song>` 在服务已运行时才免启动 |


### 适配器落点（`tools/ace_adapter.py`）

- 能力探测：`python scripts/h3av.py audio ace-capabilities`（只跑已安装 acemusic 的 `--version` / `run --help` / `plan --help` / `retake --help`，**不启动服务、不加载模型**）→ 返回 `ace-controls/v1`：`version`、各控制接口 `supported` 与 `evidence`、`verification.plan_fields_enforced = "UNVERIFIED"`。`run` 带 `--control-file` 时适配器会再次探测，安装版缺少 `--plan` 或 plan 字段表时直接拒绝，不静默降级成 caption 文字。
- 控制意图：`--control-file` 读取 JSON 顶层 `music_control`：
  - `tempo.target_bpm`（数字，安装源码校验范围 `0.08..300`）→ plan `bpm`
  - `tonality.target`（如 `E-flat major`、`F# minor`、`Bb maj`）→ 归一为安装版拼写 `E♭ major` / `F♯ minor` → plan `keyscale`
  - `meter.target`（`N/D`，如 `4/4`；已安装源码只消费分子且要求 `1..32` 拍）→ plan `timesignature`（分子字符串）
  - `language.target`（2–3 位小写代码，如 `zh`、`ja`）→ plan `language`
  - `plan_caption.text`（导演定稿的英文 caption）→ 写成 `plan-caption.txt` 并传 `--plan-caption-file`，替换模型在 plan 里重写的描述；`plan_caption.use_in_prompt: true` 时追加 `--plan-caption-prompt`，让 plan 之后的乐谱与音乐 token 也只读该描述（此时描述与歌词连同 `# Caption` / `# Lyric` 标题行须 ≤4096 字符，prepare 阶段提前拒绝而不是让 CLI 截断歌词）。文本按安装版规则折叠为单行、≤2048 字符，拒绝 `N/A` 等占位词与 `</think>` 等模型标记；原文与哈希记入 `ace_controls.plan_caption` 与候选 `result.json.ace_plan_caption_sha256`，`cached()` 校验 `plan-caption.txt` 未变。
  - 每块可带 `priority: required|preferred`（省略按 `preferred` 记录，仅用于后续对账，不改写目标）。
  - 只下发明确给出的块；缺失的块不写进 plan 文件、不补默认 BPM/调性/拍号；`{}` 或未知字段/取值直接报错。
- 候选与来源绑定：`prepare()` 把 `music_control`（导演目标 + priority）与 `ace_plan`（提交字段、priority、`unspecified`、`plan_sha256`、`ace_version`）写入 `music-request.json`；两者都进入候选 `key`（缓存身份），因此改控制字段就是新候选。`launch()` 在候选暂存目录写 `ace-plan.txt`（UTF-8、`\n` 行尾）并传 `acemusic run … --plan ace-plan.txt`；`publish()` 把 `ace_plan_sha256` 记入 `result.json`；`cached()` 额外校验 plan 文件存在且哈希未变，被改动即报“候选缓存已变化”。
- 兼容：不带 `--control-file` 时请求字典、命令行、缓存 key 与旧版完全一致；短剧逐集队列里音乐项若带 `music_control` 也走同一路径。
- 已从安装版 `options.py` / `lm/conditions.py` / `lm/stages.py` / `step15/pipeline.py` 读到的格式事实（不依赖官方文档）：bpm `0.08..300`；keyscale 以 `B♭ major`、`F# minor` 形式写入 plan；timesignature 只取 `/` 前分子、`1..32`；language 为 2–3 位代码、训练语言表含 `zh/ja/ko/en`；传 `--score` 时乐谱的 key/metre/tempo 作为默认 plan 值、显式给出的值优先；`plan_caption` 最长 2048 字符且会替换 plan 的 caption，`plan_caption_prompt` 在 plan 之后用同一描述重建用户提示词。

### Score / Score Output / Cover / Retake / Whole Song（`tools/ace_adapter.py` + `audio_production.py`）

- 能力探测扩展：`audio ace-capabilities` 另读 `score --help` / `sheetsage2 --help`，新报告 `score`、`score_output`、`cover`、`whole_song`、`plan_caption`、`plan_caption_prompt`、`abc`、`song_score`、`sheet_sage2`；`plan_caption` 需要 `run --help` 同时列出 `--plan-caption` 与 `--plan-caption-file` 才算支持，旧版 CLI 缺参数时 prepare 直接报“不静默降级”。证据分级沿用 `DISCOVERED` → `INTEGRATED` → `EXECUTION_VERIFIED` / `CONTROL_OBSERVED` / `CONTROL_VERIFIED`，未做真实生成验证的继续标 `UNVERIFIED`（`verification.score_following` / `cover_preservation` / `retake_continuity` / `whole_song_equivalence` / `score_output_matches_audio` / `plan_caption_following` 均为 `UNVERIFIED`）。不支持的接口在校验阶段直接报“不静默降级”，不会退回成 Caption 文字。
- `music_control` 新增块（与 的 `tempo` / `tonality` / `meter` / `language` 同一 JSON，不另建计划文件）：
  - `score: {source, purpose?, priority?}`：工程内 `.abc` 文件，确定性锚点校验（必须有 `K:` 头，且 `K:` 后至少一个含音符并以 `|` 收尾的完整小节，对应安装版 `completed_abc_prefix` 要求）。乐谱头 `K:` / `M:` / `Q:` 只提取为 `score.metas` 用于记录与冲突提示（与安装版 `score_metas` 同规则）；显式 plan 字段优先，差异记入 `ace_plan.conflicts.overridden_by_music_control`；Caption 文本不解析。生成时随候选保存为 `score.abc` 并传 `--score`。
  - `write_score: {priority?}` → 传 `--abc`（先让模型写 ABC 再生成）。
  - `score_output: {format: abc|midi|musicxml}` → 传 `--score-output <候选目录>/score-output.<fmt>` 与 `--score-format`；`publish()` 要求该文件实际存在并记 `result.json.score_output = {file, format, sha256}`，缺失即报错（不静默忽略）；`cached()` 校验其哈希。
  - `reference_audio: {source, preserve?, allow_changes?, priority?}`：工程内参考音频，复制为 `reference-audio.<ext>` 随候选保存并传 `--cover`；`preserve` / `allow_changes` 只记录为导演意图并附 `UNVERIFIED` 提示（安装版只有 `--cover` 固定参考条件，无独立保留/改写参数）。执行前校验源文件哈希，被改即报错；请求时长超过参考音频时长（ffprobe 实测）直接拒绝（安装源码限制）。`publish()` / `cached()` 校验随候选保存的参考文件哈希。
  - `plan_caption: {text, use_in_prompt?, priority?}` → 导演定稿的 caption 写入 `plan-caption.txt` 并传 `--plan-caption-file`（`use_in_prompt: true` 时追加 `--plan-caption-prompt`）。什么时候用：模型每次重写 plan 描述，短句或中文童趣歌词容易把计划带偏成通用/童趣配乐——凡导演已按上文配方写好完整 caption，都把它同时作为 `prompt` 与 `plan_caption.text` 下发，锁住 plan 描述与后续 token 条件。`use_in_prompt` 会触发 CLI 的严格 4096 字符检查（含标题行），长歌词时在 prepare 阶段提前拒绝。
  - `whole_song: {priority?}` → 传 `--whole-song`（全曲 music token 写完后一次渲染）。**成品交付默认写这个块**：官方论文对比流式与整曲渲染的 SongBench 差异（0.014）在噪声内，但开发者说明非流式安静段更干净，流式在长人声歌上曾出现蜂鸣（issue #17）；显存/时长吃紧或只要草稿时可省略，回到流式。
  - 只写给出的块：控制字段为空时不生成 `ace-plan.txt`；只有非 plan 控制时 `request.ace_controls` 记录限制/警告/标志与输入哈希，同样进入候选 key。`limitations` 记录如 `6/8` 只下发分子 `6`、分母 `8` 未受结构化控制；`warnings` 记录 `required` 字段已提交但遵循度 `UNVERIFIED`、`preserve/allow_changes` 非原生参数等。
- `audio retake --project P --song <ACE 曲库歌曲> --at <秒> [--seed N] [--parent-candidate <key>] [--execute]`：默认只返回命令预览（`NOT_RUN`）。安装源码 `timeline.py Timeline.fork` 的语义是保留前缀 latent 与 PCM、切点之后仅重叠最多 256 帧原 PCM 再重生成后续；`--at` 会被 CLI 向下取整到内部 token 边界（0.3.x 源码为 25 帧/秒偶数帧，0.4.x 文档为 80 ms 音乐 token，跨版本以实际输出为准）；**不是任意局部区间替换或中段编辑**（0.4.x 起另有 `replace --from --to` 可重写/插入/剪切指定区间，当前适配层未封装），预览与回执中的 `retake.not_supported` / `resolution` / `verification: UNVERIFIED` 如实标注。`--parent-candidate` 校验父候选存在及文件哈希并在回执记录 `retake.parent = {key, sha256}`；新候选写入独立目录，不覆盖原文件。
- `audio score --project P --song <ACE 曲库歌曲> --format abc|midi|musicxml [--execute]`：调用 `acemusic score` 导出/转写曲库歌曲乐谱到 `audio/scores/<key>/score.<fmt>`，回执 `source: ace_library`、`verification: UNVERIFIED`。这是曲库侧转录，既不是候选音频的转录，也不是模型输出 Score。
- 三类 Score 在数据里保持分开：输入 Score（`ace_controls.score`）、模型输出 Score（`result.json.score_output`）、曲库/音频转录 Score（`audio/scores/.../result.json`）；最终权威仍是实际音频。

## Cover 参考翻唱：控制边界与节奏保真分层

`reference_audio`（→ `--cover <参考音频>`）是 ACE 唯一原生的参考翻唱入口。它只接收**单个**参考音频文件，没有原生的“保留旋律 / 保留节奏 / 保留编曲”硬参数；`preserve` / `allow_changes` 只是导演意图的记录，不会改变模型条件，也不进入模型 plan。请求时长不能超过参考音频时长（适配器 prepare 阶段按 ffprobe 实测拒绝）。

- **模型收到了什么**：参考音频作为一个整体条件进入生成；旋律、调性、速度、音色、编配各自被保留多少，当前未验证（`cover_preservation: UNVERIFIED`），生成后必须用实测与试听核对。
- **BPM 相同 ≠ 节奏对齐**：Cover 不承诺保留原曲的第一拍位置、重音分布、切分和乐句边界。生成后即便实测 BPM 与源曲一致，首拍相位、小节划分、鼓点位置和句尾停顿仍可能不同；编舞与剪辑不能按“同 BPM 即同拍点”直接套用源曲时间轴。
- **来源绑定**：候选保存 `reference-audio.<ext>` 并校验哈希；源文件被改即拒绝执行，换参考音频就是新候选。
- **没有多参考拼接**：一张 Cover 只能给一个参考音频。需要两首及以上素材（串烧、动机引用、副歌嫁接）时，ACE 没有多参考拼接接口；要么由导演写成一份全新编曲（统一原创母带），要么先生成或剪辑出目标母带再进入视频路线（策略选择见 `skills/music-director/SKILL.md`「多源翻拍：先定音乐策略与时间轴」，编曲机制见 `skills/music-director/references/arrangement-production.md` §4A）。

### 节奏保真分层（技术能力视角，不是打分或 JSON 字段）

这一层只回答“源曲或目标的节奏信息能有多少进入结果、靠什么证据成立”，供导演选策略时判断该信哪一层；策略选择与三种时间轴不在此重复。

| 层 | 节奏信息 | 当前能力与证据 |
|---|---|---|
| 导演目标 | 声明的 BPM / 拍号 / 乐句结构 | 仅 `music_control.tempo/meter` 以 plan 字段下发；是否遵循 `UNVERIFIED` |
| 源条件 | 源曲作为 Cover 参考音频输入 | 接受参数（`--cover`）；保留程度 `UNVERIFIED` |
| 生成观测 | 生成音频实测 BPM、首拍、onset、段落 | 生成后测量（`audio music-analyze`，BPM 为 ESTIMATED，带半倍速/倍速候选） |
| 作品时间轴 | 定稿母带的实际拍点、重音、乐句与切点 | 以定稿母带实测结果为准，进入 `music-analysis` 与视频路线 |
| 运行时 | H3 实际生成帧数、时长与校准后的成片时间 | 生成后由 Job 对齐/局部变速修正（`tools/job_audio_alignment.py`），不回写母带 |

不能把“提交了 bpm / 写了 caption / 选了 Cover”当作任何一层已成立；“精确控制”只在有显式参数且实测高度一致时才成立。生成后实测节奏与源曲或目标不符时，回到音乐导演改策略或重编母带，视频侧按母带重映射，不靠调提示词补救。

## 统一运行时资源管理

公共协调实现在 `tools/resource_runtime.py`，独立 Audio Runtime（`audio_production.py` / `audio_batch.py`）与视频 Runner（`runner/run_all.py` 的 `run_one()`）共用同一套 GPU 租约；证据写进候选 `result.json` 与 Runner 日志。

- **Audio Doctor 多维只读状态**：`audio doctor` 默认不启动模型/服务、不申请租约，每个后端报告 `dimensions`：`config`（CONFIGURED / NOT_CONFIGURED）、`files`（PRESENT / MISSING）、`runtime_env`（READY / INVALID / NOT_CHECKED）、`cli`（AVAILABLE / UNAVAILABLE）、`service`（RUNNING / STOPPED / UNKNOWN / NOT_APPLICABLE）、`model`（LOADED / UNLOADED / UNKNOWN）、`inference`（NOT_RUN 直到真实推理验证）、`gpu_resource`（AVAILABLE / BUSY / UNAVAILABLE / UNKNOWN）。报告另有 `gpu_task_fit: UNKNOWN` 说明：设备 `AVAILABLE` 只表示探测到可见 GPU 且当前有可用显存（例如空闲显存只有约 2970 MiB 时），**不代表足以运行 ACE**；任务是否足够在生成申请租约时按后端需求与 `--min-free-mb` 判断。`audio doctor --deep` 额外读取已安装 ACE CLI 帮助（仍不启动服务）。ACE 服务状态只用 `ps --json`；探测失败返回 UNKNOWN，不伪造 STOPPED；不使用会自动拉起服务的 `list` / `show` 做健康检查。
- **GPU 资源协调**：读 `nvidia-smi` CSV，支持多卡、`CUDA_VISIBLE_DEVICES` 过滤与 `H3AV_GPU_DEVICE` 指定；无 `nvidia-smi` 为 UNAVAILABLE（非 NVIDIA 且 `min_free_mb=0` 仍可继续），探测失败为 UNKNOWN。策略 `auto` / `wait` / `fail_fast` / `parallel`（`--gpu-policy` 或 `H3AV_RESOURCE_POLICY`；等待上限 `--gpu-wait-seconds` 或 `H3AV_GPU_WAIT_S`，默认 0 即立即返回）。多卡按可用显存从高到低尝试，占用时尝试下一张卡；`parallel` 仅在用户显式选择时跳过独占锁，仍检查显存并记录 `exclusive:false`。资源不足只等待或明确报错，**不自动降分辨率、缩短视频、切模型、结束外部进程或卸载他人模型**。
- **跨进程锁**：每张卡一个 `$H3AV_HOME/leases/gpu-<index>.lock`（无卡时 `gpu-any.lock`），互斥有效性由操作系统文件锁（Windows `msvcrt.locking` / POSIX `fcntl.flock`）判定而非 PID；进程崩溃后锁自动释放，下一调用者回收并在证据标 `stale_recovered`。元数据写在锁字节之前的固定区域，Windows 字节锁不阻挡只读查看。现有 `$H3AV_HOME/audio.lock` 继续只承担音频任务互斥，两者不循环等待。
- **服务生命周期**：`ace_session` 只停止“本次自己拉起且原本未运行”的 ACE 服务；执行前已运行记 `external` 并保持运行；`ACEMUSIC_HOST` 记 `external-host-env`；`H3AV_KEEP_ACE_SERVICE=1` 保留自启服务（`kept_by_policy`）；探测失败或 busy/generating 不强停。连续 ACE 候选在 `audio_batch.execute()` 中整组共用一个服务会话，不逐个关闭再预热。Tela CLI 记 `ephemeral_child`，Tela server 与 ComfyUI 服务记 `external`，本层不关闭。
- **回执证据**：`resource` 记录 `backend` / `policy` / `min_free_mb` / `waited` / `waited_seconds` / `device` / `device_name` / `gpu_status` / `gpu_probe_error` / `exclusive` / `lease`（路径、token、`stale_recovered`、`released`）/ `acquired_at` / `released_at` / `gpu_after`；`service` 记录 `ownership` / `started_before` / `service_started_by_skill` / `gpu_device` / `wait_seconds` / `warmup_seconds` / `warmup_inference_seconds` / `inference_seconds` / `release_policy` / `release_action` / `end_status` / `error` / `started_at` / `ended_at`。Runner 在 `run_one()` 用 `resource_runtime.guard_generation()` 包住提交/等待/下载段，同格式证据写入日志。

## 候选评审、试听反馈与四层意图对账

实现集中在 `tools/music_review.py`，沿用现有候选目录（`audio/candidates/<key>/result.json`、`music-request.json`），不新建第二套候选库、审批门禁或审美评分脚本；所有命令不启动模型、不申请 GPU 租约、不启动服务。

- **候选回执扩展（兼容旧格式）**：`audio music-analyze --project P --candidate <key>` 在现有候选目录写 `analysis.json`，并把绑定信息写入 `result.json.review.technical_analysis`（`file`、`sha256`、`audio_sha256`、`analyzed_at`、`summary`、`methods`）；原有顶层字段与 `status: UNREVIEWED` 不变。`review` 还包含 `listening.feedback` 时间轴反馈、`decisions`/`decision` 候选决策、`intent_baseline` 导演意图基线与 `last_review` 摘要。旧候选缺少 `review` / `music-request.json` 时仍可评审、写反馈、做决策，缺失输入在快照里标为不可用。
- **复用现有分析能力（D02/D03）**：`audio music-analyze` 调用现有 `tools/audio-lyric-splitter/scripts/analyze_audio.py`（纯 numpy+scipy）估算 BPM/候选 BPM/半倍速试验，并复用 `edit_plan.py` 同款 `ffmpeg -af ebur128=peak=true` 测响度/真峰值；不新增音频分析器。分析脚本所在解释器默认与当前 Python 相同；若当前解释器缺少 numpy/scipy，会明确报依赖错误并可用环境变量 `H3AV_ANALYSIS_PYTHON` 指向已安装 numpy/scipy 的 Python（不自动安装依赖）。分析结果记录方法与可信度：BPM 标 `ESTIMATED`，附 `bpm_candidates`、`tested_half_double` 与方法说明，不把估算当绝对事实；响度标 `MEASURED`（工具差异可能小幅偏差）。分析绑定 `audio_sha256` 且 `analysis.json` 自身哈希记入回执；音频哈希变化、分析文件被改/缺失或回执 SHA 不一致时，旧分析在快照中为 `STALE`（`AUDIO_CHANGED` / `ANALYSIS_FILE_CHANGED` / …），不会继承为当前证据；`analyze_candidate` 拒绝音频与回执 SHA 不一致的候选，分析期间音频变化则作废。
- **四层分离（D04）**：快照 `layers` 固定四层：
  1. `director_target`（Music Director）：当前 `music-plan.json` / `director_intent` 解析结果（含 `intent_sha256`、`intent_dependency_sha256`、`inherited`、错误信息）与候选生成时记录的 `music-request.json.music_control` 目标/优先级；
  2. `submitted`（ACE Adapter）：`music-request.json.ace_plan.fields/priorities`、`ace_controls`（含 `plan_caption` 文本与哈希）、`ace-plan.txt` / `plan-caption.txt` 哈希校验、score/reference/whole_song 等实际提交参数；
  3. `model_plan`（ACE 模型内部计划 / Score 产物）：从 ACE `run` 输出捕获模型内部计划（按顺序取首个可用来源：0.4+ `run --json` 结果对象的 `plan` 字段、旧版日志的 `Plan: {...}` 行、会话 `events.jsonl` 的 `metadata` 事件），写候选 `model-plan.json`（记录 `source` 与 `session_id`，快照投影为 `captured_from` / `session_id`）并把文件哈希登记进 `result.json.model_plan`；快照同时标 `captured` 与 `receipt_registered`，只有已登记哈希且文件未变时才是正式证据。未捕获时如实 `captured: false`、`fields: null`，`ace-plan.txt` 是提交文件、**不能冒充模型内部计划**；`score_output` 记录产物存在性与哈希，有输入乐谱时还记录 `input_score_sha256` / `matches_input_score` / `provenance`（与输入字节相同不能算模型独立生成），仍不证明音频遵循度；
  4. `generation_facts`（实际音频分析 + 试听证据）：实际音频 SHA256、分析摘要、试听状态，均绑定当前音频哈希。
- **项目明确容差，不设全局 BPM 阈值**：速度对账计算导演目标 → 提交 bpm → 模型计划 bpm（若捕获）→ 实测 BPM 的差值链（`reconciliation.tempo_bpm.chain`，如目标 104 / 提交 104 / 模型计划 103 / 实测 102，偏差 −1.923%）。只有项目母稿在 `acceptance_criteria.tempo.max_abs_percent` 明确声明正数容差、且实测值绑定当前音频时，才给出 `WITHIN_PROJECT_TOLERANCE` / `OUTSIDE_PROJECT_TOLERANCE` 与 `required_satisfied: true/false`；否则为 `OBSERVED_NO_PROJECT_TOLERANCE`（或 `UNVERIFIED`），`required_satisfied: null`。同一偏差在不同业务（独立流行/舞蹈卡点/短剧配乐/循环 BGM/指定旋律演奏）意义不同，由音乐导演按业务解释。`acceptance_criteria` 非法时记录 `tolerance.error`，不静默套用阈值。
- **required 控制项（D09）**：从候选 `music_control` 中提取 `priority: required` 的块，汇总到 `reconciliation.required_controls` / `required_summary`（`ALL_REQUIRED_VERIFIED` / `HAS_DEVIATION` / `UNVERIFIED_REQUIRED_CONTROLS` / `NO_REQUIRED_CONTROLS`）。除带项目容差且实测的 tempo 外，其余 required 项（调性/拍号/语言/乐谱/参考等）当前脚本不测量，保持 `verification: UNVERIFIED`、`required_satisfied: null`；生成成功不判通过。
- **带时间轴试听反馈（D05/D10）**：`audio music-feedback --project P --candidate <key> --start 42 --end 63 --note "副歌旋律满意但演唱力度不足" --reviewer user --capability audio_capable`（`--end` 省略表示至结尾；起止需有限、`end > start` 且不超过候选时长）。每条反馈绑定当前 `audio_sha256` 与 `capability`；只有 `--capability audio_capable` 的条目算已试听证据（`audition_verified: true`）。`text_only` / `metadata_only` / `unknown` 的条目保留为备注但 `audition_verified: false`，`listening.status` 仍为 `UNVERIFIED`，不能假装完成试听。音频变化后旧反馈进入 `stale_entries`（`AUDIO_CHANGED`），不计入当前证据。
- **多候选事实比较（D06）**：`audio music-compare --project P --candidates A B [C ...]`（至少两个）只整理数值事实与差异：实测 BPM、时长、LUFS、真峰值、候选决策、试听状态、技术分析状态、意图复核提示；数值行给出每个候选值、最小值/最大值/极差及相对首候选差值。旋律/演唱/编曲统一为“待试听”占位、`artistic_review.status: UNVERIFIED`，脚本不计算艺术分数、排名或采用建议；采用与艺术解释归音乐导演/用户确认。
- **候选采用与返修决策（D07/D08）**：`audio music-decision --project P --candidate <key> --decision adopt|keep|retake|reject --reason "..." [--reviewer ...] [--at 秒]` 追加到 `review.decisions` 并更新 `review.decision` 与顶层 `status`（`ADOPTED` / `KEPT` / `RETAKE_REQUESTED` / `REJECTED`），同时记录决策时的分析/试听状态证据。它只是记录，不新增通过门禁，不阻止采用；音频变化后旧决策在快照中标 `valid: false` / `stale_reason: AUDIO_CHANGED`。`retake` 决策可带 `--at`：明确写“保留前 at 秒前缀、重生成之后全部内容；不是任意区间精确局部编辑”，并把当前反馈按切点标为 `fully_in_kept_prefix` / `spans_cut_boundary` / `inside_regenerated_suffix`，避免把任意时间区间反馈误当局部编辑。`audio retake --parent-candidate` 产生的子候选在快照 `provenance` 中保留 `origin: retake`、`parent_candidate {key, sha256}`、retake 语义与 `verification: UNVERIFIED`，父子关系可追溯且不覆盖父候选。
- **导演意图变更复核（D11）**：`audio music-review` 首次运行记录 `review.intent_baseline`（`intent_sha256` 与 `intent_dependency_sha256`）。之后母稿或上游继承依赖变化时，快照 `intent_recheck.recheck_required: true`（`INTENT_CHANGED` / `UPSTREAM_DEPENDENCY_CHANGED`），提示复核候选是否仍匹配当前创作目标，**不强制重新生成**；`--ack-intent` 在人工复核后把当前意图记为新的基线。母稿非法/不可读时快照保留 `layers.director_target.error`（如 `E_DIRECTOR_INTENT_INVALID`）并提示无法确认，不静默降级为“未声明”。
- **无副作用与审核边界（D12–D14）**：`music-analyze` 只调用本地分析脚本与 ffmpeg；`music-review` / `music-feedback` / `music-decision` / `music-compare` 不调用子进程、不启动模型或服务、不申请 GPU/文件锁。脚本只验文件、哈希、schema、计数与项目明确容差；不新增固定审美评分、关键词质量判断或重复质量门禁。离线测试见 `tests/test_music_review.py`；模型内部计划捕获、真实试听与真实生成后的控制遵循度集中在真机验证，仍有未验证项见下节。

## 控制证据与交接

BPM 估算可能出现半速或倍速，结合结构与人工听感判断。Score 文件与输入字节相同不能证明模型生成乐谱。旋律控制的单次观测不外推到其他歌曲。Retake 以实测前缀和实际输出判断。

- **交接边界**：`audio music-source` 目前只有 `dance|drama|game` 三个目标；动作迁移没有专门音乐交接命令，音乐替换需确认混音主带并保持视频时间轴不变。短剧对白避让、Galgame 循环接缝与动作节奏匹配均需在具体业务工程中结合真实素材与试听复核。

### SheetSage2 与 MERT

- **能力发现（只读，不启动服务/不下载）**：`audio ace-capabilities` 新增顶层 `optional_components.schema="ace-optional-components/v1"`、`models_dir`、`sheet_sage2`：`status`（`PRESENT` / `INCOMPLETE` / `MISSING`）、`present`、`path`、`files`（config/weights 的存在与字节数）、`config_info`、`version`（模型无显式版本时 null）、`revision`、`fingerprint`（配置与权重大小组合的短哈希，不重复读大权重）、`license`（`label=CC BY-NC 4.0`、`non_commercial=true`、`acknowledgement_required=true`）、`authorization`（需用户安装前确认、工具不自动下载）、`install_hint` 与 `background`。`runtime` 同时给出 `sheetsage2_installed` / `sheetsage2_model_status`。
- **唯一事实源与投影关系**：SheetSage2 的磁盘/安装/版本/指纹/许可事实只以 `optional_components.sheet_sage2` 为权威（来自模型目录只读探测）；`runtime.sheetsage2_installed` / `runtime.sheetsage2_model_status` 只是它的兼容投影，不构成独立证据。Cover 当前能否真正使用只以 `runtime.sheetsage2_available` 为权威（来自 `ps --json`：`true` / `false` / `null`，不启动服务）；`cover.dependencies[].availability` 与 `component_status` 是派生摘要，不另作判断。其他文档只引用本节，不重复定义 SheetSage2 状态规则。
- **Cover 依赖与拒绝边界**：`controls.cover.dependencies[].availability` 仅按 `runtime.sheetsage2_available` 与 `optional_components.sheet_sage2` 派生：`true` → `AVAILABLE`；`false` → `MISSING`；`null` 且磁盘 `present=true` → `INSTALLED_UNVERIFIED`（磁盘完整、服务未运行：不等于可用，也不触发提前拒绝，启动服务后由实际运行状态判定）；`null` 且磁盘 `status=MISSING` → `MISSING`；其余 → `UNKNOWN`。`prepare` 只在服务明确报告 `sheetsage2=false`，或服务未运行（`null`）且磁盘未发现完整组件时提前拒绝，均不静默降级成普通生成。缺少组件只阻塞 Cover。

## 操作事实与已知限制（当前环境实测）

- **`examples` 可用，`show <内置编号>` 不可用**：`acemusic show 52` 这类内置示例编号会报 `No song matches`，并可能触发生效服务的拉起/模型预热（实测卡在预热 173 s+）。要读回自己生成的计划，请用 `acemusic show <run 输出的真实 id>`；看服务状态用 `ps --json`（running/readiness）。
- **首次启动/预热可长达数分钟**：在 `audio render --execute` 前告知用户；预热期间不要误判为卡死。
- **服务归属**：`ace_session`（`tools/resource_runtime.py`）只停止"本次自己启动且原本未运行"的服务，执行前已运行或 `ACEMUSIC_HOST` 指定的服务记外部归属并保持原样。外部已有 ACE 服务不要擅自 `service stop`；用户手动管控。`H3AV_KEEP_ACE_SERVICE=1` 可保留自建服务供连续任务复用。
- 生成前核对空闲显存，资源争用时分批执行，保留用户已锁定的画质与模型。
- **`audio doctor` 现状**：只读多维状态（配置/文件/环境/CLI/服务/模型/推理/GPU），不启动服务或模型；`inference: NOT_RUN` 与 `gpu_resource` 独立展示，不代表推理已验证，不要把它当"可生成"证明。ACE 状态只用 `ps --json`，失败返回 UNKNOWN。
- **安装版本决定可用接口与质量上限**：CLI 版本、可用 flags、模型与可选组件以 `audio ace-capabilities` / `audio doctor` / `acemusic download --dry-run --json` 的只读探测为准，不按版本号写死、也不手填路径。适配层已封装并在 0.3.2 与 0.4.3 核对的控制：plan / plan_caption / score / cover / whole_song / retake / score_output；模型内部计划捕获同时接受 0.4+ `run --json` 的 `plan` 字段、旧版 `Plan:` 日志行与会话 `events.jsonl` 回退；可执行文件、设置文件与曲库目录按平台与 `XDG_CONFIG_HOME` / `XDG_DATA_HOME` / ACE `settings.json` 解析（`bin/acemusic.exe` 与 `bin/acemusic` 均可，语言模型目录接受任意 `lm-*` 精度）。上游 0.4.x 新增但适配层**尚未封装**的接口：`run --style / --voice`、`--hissyfilter` 与 `--no-think`、`replace`（重写/插入/剪切指定区间）、`remix` / `rerender` / `reference` / `separate`；其中 `--hissyfilter` 与 `--style/--voice` 依赖 `acemusic setup --audio-encoder` 的可选模型，升级 CLI 不会自动下载，使用前先用 `download --dry-run` 确认。Flash 本地版人声与高频细节弱于线上更大模型，底噪属当前质量水平；要更高人声/母带质量属于模型上限问题，靠提示词与参数解决不了，交付时应如实说明。
- **候选数量**：正式交付先跑 2–4 个不同 seed 的候选再试听择优（官方评测每 prompt 取 2 个候选中音素错误更低者，best-of-8 可把 SongBench 从 6.58 提到 6.74）；先换 seed，再决定是否重写提示词或改用 `--abc` / 乐谱。
- **`h3av reading plan --skill` 等 CLI 仅覆盖原 5 个独立 Skill**：music-director 已注册（见 `USAGE.md`）；旧命令行为以实际 CLI 为准。

## 适配新模型的写法（约定）

以后接入其他音乐模型时，在本目录新增一张适配卡（或放 `references/`），只写：输入字段表（哪些能传、哪些只是文字）、证据等级与来源、已知限制与运维事实、本 Skillpack 调用方式与候选回执格式。**不要把通用词曲编唱知识复制进适配卡，也不要把某平台的规范当通用音乐规范。**

## 执行与交接

P 是工作目录。使用 USAGE.md 的 ACE 命令。默认预览，用户授权后生成。先确认音频可解码、时长、实际演唱、歌词遗漏、重音、结尾与使用范围。候选不自动批准。正式使用时登记 music 并保留原始音频、歌词与输入。候选版更换 seed，避免覆盖。

- 舞蹈：用户要求一条龙时，在同一工程使用选定母带与实测分析结果继续 music-analysis → dance-director → 编舞与镜头 → 构建。逐句对齐，确认真实鼓点，不直接拿标称 BPM 切段。视频生成需在授权范围内。
- 短剧：明确要配乐才设置 production_prompt，主题曲或画内演唱可加 production_lyrics。确认后绑定 audio_asset_id。画外配乐可避让对白；不把歌当角色试音。
- 游戏：按场景状态复用 bgm_file，过场音效使用 sfx_file。切换时复核循环点、读档和音量。仅指 Web Launcher。
- 评审：生成后按 `skills/music-director/references/review-and-audit.md` 核对设计意图 / 模型输入 / 生成事实；实际听感未执行标 `UNVERIFIED`。
