# ACE Music V1 Flash 音乐适配卡

本文件是**模型适配层（Model Adapter）**文档，不是音乐创作知识：创作原理与手法见 `skills/music-director/SKILL.md` 及其 `references/` 六篇知识。换模型时新增对应适配卡，不重写通用音乐知识。

依据：[官方提示词指南 PROMPTING.md](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/PROMPTING.md)、[官方 HTTP API](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/API.md)、本地 acemusic 0.3.2 CLI、本 Skillpack 适配器（`h3av audio render --backend ace` → `tools/audio_production.py`）与本机实测记录（2026-12-19）。以下示例均为原创；用户已有母带且只要编舞时直接进入 `music-analysis`，不重新生成。

## 从需求到声音

只要歌词时交付歌词即止。只要提示词时交付 caption 与可选 lyrics。要生成歌曲时确定演唱语言、叙事人称、记忆点和时长。只要纯音乐时描述中明确 instrumental，省略歌词参数。用户没指定的编曲由导演作出选择并简述依据。不要让用户填写底层参数。

caption 优先用具体英文听觉描述。写明流派、声音质感、主导乐器、鼓组与律动、能量转折、空间和收尾。用可听见的演奏与制作方式表达情绪，不靠艺术家名字或一串否定句。歌词按实际演唱语言，一行一个能唱完的短句。方括号标段落，可在短横线后写编曲动作。和声可用圆括号，重复副歌要重写歌词。控制描述与歌词合计在 4096 字符内。速度、拍号、乐句切点只是目标，需核对实际结果。

## 正向示例

**舞曲或舞蹈 MV**。Mandarin electro pop, 124 BPM in 4/4. Clear female lead, steady four-on-the-floor kick and elastic synth bass. A restrained verse opens into a bright chorus with handclaps on beats two and four. Finish on a clean downbeat.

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

**高燃战斗**。Instrumental cinematic drum and bass. Low cellos pulse under tight breakbeats. Brass answers in short rising phrases, then full taiko accents land on the final charge. End with a single dry hit.

**煽情告别**。Instrumental chamber score. A felt piano leaves long spaces between notes. Solo cello takes up the melody after the farewell, strings swell once and settle into a quiet suspended chord. Keep the centre open for dialogue.

**游戏探索**。Instrumental nocturnal fantasy exploration, gentle 6/8 pulse. Muted harp and bamboo flute exchange a four-bar motif over a soft drone. Return to the opening harmony and texture at the end. 试听循环接缝，必要时先剪接处理，浏览器 loop 只保证重复播放。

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

## 证据总表（截至 2026-12-19）

| 能力/字段 | 等级 | 证据来源 | 事实与限制 |
|---|---|---|---|
| caption（风格/人声/乐器/情绪/制作/速度文字） | 接受参数 + 理解意图 | 官方 PROMPTING + 本地实测 | 模型读 `# Caption` + `# Lyric`，先生成 **plan**（tempo / key / metre / duration / language / 自己重写的 caption），之后一切跟随 plan。官方建议：具体子流派、可听描述；避免矛盾（如 slow + high-energy）与艺术家名 |
| 歌词 + 段落标签（`[Verse]`/`[Chorus]`/`[Bridge]`/`[Outro]` 等） | 接受参数 + 稳定执行（结构） | 官方 PROMPTING + 本地实测 | 段落标签与 `- 编曲注释` 是训练格式；无歌词行的标签=器乐段；重复副歌需每次写全；空歌词或只有标签 → `[Instrumental]` |
| 括号内和声/气声/ad-libs | 接受参数（语义效果一般） | 官方 PROMPTING + 实测 | 写法正确会被当背景人声/拟声词；具体"在哪个字后进和声"控制有限 |
| 括号内编曲 cue（如"抽空到纯钢琴"） | 理解意图（不稳定） | 本地实测 | 2026-12-19 实测：bridge 未抽空到纯钢琴、outro 未变轻反成高能收尾；视为"建议"而非保证，关键结构需在后续结构标签与配器描述中加强或人工剪辑 |
| duration（`--duration` 秒，0.08–600） | 接受参数 + 稳定执行 | 官方 CLI/API + 本地实测 | 请求 200 s → 实际 199.32 s；官方说明模型可略早于请求结束；歌词量与时长要匹配（过密会赶/漏，过短留长器乐段） |
| seed（`--seed`） | 接受参数 + 稳定执行 | 官方 PROMPTING + 本地实测 | 同 prompt 不同 seed = 不同歌曲；复现需相同 weights/backend/precision/concurrency。近似满意时先换几个 seed 再重写 prompt |
| bpm / keyscale / timesignature（精确速度/调性/拍号） | 接受参数 + 单次控制观测（CONTROL_OBSERVED） | 官方 API + `--plan` 文件实测（Batch A/B/E） | CLI `run` 无独立 `--bpm` 参数；Batch A 起适配器把显式控制写入 `ace-plan.txt` 并以 `--plan` 传入。Batch E 真机：同 Caption/Lyrics/Seed 下，未指定 BPM 时模型自选 120；指定 `tempo 104 required` 后模型计划 104、实测 105.25（+1.20%，项目 3% 容差内）；6/8 只传分子 6（模型计划 timesignature=6），分母未受控。单次结果只记 CONTROL_OBSERVED，不能声称稳定精确控制 |
| language / plan_caption / plan_caption_prompt | 仅 HTTP API 字段；本地适配器未接入 | 官方 API.md | 可用于固定/替换 plan 里的语言与描述；本地未验证 |
| `--abc`（先写 ABC 谱）/ `--score`（按 ABC 谱演唱/编曲）/ `--cover` / `retake` | 已接入适配器；真实生成已验证输入下发与产物；Score 旋律遵循为单条件 `CONTROL_OBSERVED` | 官方 PROMPTING + API.md + Batch B/E/F 实测 | `--abc` / `--score` / `--score-output` / `--cover` / `--whole-song` / `retake` 均由适配器按需下发。Batch E：原创 ABC 动机生成成功，模型计划 90 BPM 而估算 BPM 181（存在半速/倍速歧义），旋律遵循度未验证；`--score-output` 在有输入 `score.abc` 时写出的文件与输入字节完全一致，不能当作模型独立生成乐谱；SheetSage2 安装后 Cover 实测成功。Batch F：2 seed 受控对照中，Score 条件音频经本地 SheetSage2 转写均出现完整 14/14 动机音高类序列（3/4 次），无 Score 基线 0 次，仅记 `CONTROL_OBSERVED`；Cover 成品与参考的转写旋律序列相似度 0.95（人声）/0.88（器乐），听感与艺术质量仍 `UNVERIFIED` |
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

## 已安装版本的原生控制接口（2026-12-19 对照本机 `E:\ACE-Music\bin\acemusic.exe` 0.3.2 实测）

以下均来自本机安装版的 `--help` / `ps --json` / `hardware --json` / `plan --from` 实际输出，不来自官方文档推断。

| 能力 | 本机 0.3.2 实际接口 | 说明 / 证据等级 |
|---|---|---|
| BPM / 调性 / 拍号 / 语言 / 时长 | `run` 没有 `--bpm` 等独立参数；走两步：`acemusic plan … -o plan.txt` → 编辑文本 plan → `run … --plan plan.txt` | 计划文件为 `key: value` 文本（`#` 开头行忽略；删掉某行表示交给模型自选），字段为 `bpm`、`caption`、`duration`、`keyscale`、`language`、`timesignature`。`plan --from <song>` 可回写资料库歌曲的 plan（不生成音乐）。实测示例值：`bpm: 103`、`keyscale: E♭ major`、`timesignature: 4`、`duration: 200`。`run --help`：`--plan` 表示 “fixes its fields”。是否被严格执行须生成后实测（P2.2 / P3） |
| 描述覆盖 | `--plan-caption` / `--plan-caption-file` 替换 plan 的 caption；`--plan-caption-prompt` 在 plan 后改用给定描述 | 已见于 `run --help` / `plan --help`；实际效果未验证 |
| ABC 乐谱 | `--abc` 先写 ABC 乐谱再生成；`--score <abc 文件>` 让音乐跟随 ABC 乐谱；`--score-output` / `--score-format {abc,midi,musicxml}` | CLI 能力已确认；生成质量与遵循度未验证（P2.3） |
| Cover（参考翻唱） | `--cover <资料库歌曲或音频文件>` | CLI 能力已确认；输入限制未验证（P2.3） |
| 整曲一次渲染 | `--whole-song`（所有 music token 之后一次渲染） | CLI 能力已确认；对稳定性/时长的影响未验证 |
| 局部重生成 | `retake --at <秒> --seed <新 seed> <song>`：保留前缀并重生成后半段 | 已见于 `retake --help`；可用于副歌/结尾返修（P2.8 版本比较） |
| 乐谱导出/转写 | `score <song> --format {abc,midi,musicxml}` | 可用于“生成事实”的客观证据（P2.9） |
| 格式 | `--format {flac,mp3,wav}`，默认由输出扩展名决定，否则 flac；`--duration` 上限 600 s | 已确认 |
| 服务与状态 | `ps --json` → `{"running": bool, "host": "http://127.0.0.1:23765"}`；`hardware --json` 给出 GPU 显存总量/空闲量与推荐配置；`serve --port`（默认取 `ACEMUSIC_HOST` 或 23765 起首个空闲端口）；`service start/stop`、`pause`、`stop`、`resume` | 本机实测：`ps --json` 返回 `host=http://127.0.0.1:23765`；`hardware --json` 返回 RTX 5080 15.9 GiB 总显存 / 14.0 GiB 空闲、推荐 `vllm` + `int8` |
| 会拉起服务的命令 | `list`、`show` 在服务未运行时自动在后台启动服务并预热（`list --json` 实测输出 “Starting ACE Music in the background… / Ready · Startup 56.0s”） | **检查状态只用 `ps --json`**，不要用 `list` / `show` 探测（会占显存）；`plan --from <song>` 在服务已运行时才免启动 |

本机安装布局：`E:\ACE-Music\{bin,config,data,models,runtime}`；`bin\acemusic.exe` 为调度入口。适配器（`audio_production.py`）默认只传 `run --json --duration --lyrics-file --seed -o -- <caption>`；Batch A 起按需追加 `--plan`，Batch B 起按需追加 `--score` / `--abc` / `--score-output` / `--score-format` / `--cover` / `--whole-song`，并可调用 `retake` / `score` 子命令。

### 适配器落点（`tools/ace_adapter.py`，Batch A：P2.2 + P2.4）

- 能力探测：`python scripts/h3av.py audio ace-capabilities`（只跑已安装 acemusic 的 `--version` / `run --help` / `plan --help` / `retake --help`，**不启动服务、不加载模型**）→ 返回 `ace-controls/v1`：`version`、各控制接口 `supported` 与 `evidence`、`verification.plan_fields_enforced = "UNVERIFIED"`。`run` 带 `--control-file` 时适配器会再次探测，安装版缺少 `--plan` 或 plan 字段表时直接拒绝，不静默降级成 caption 文字。
- 控制意图：`--control-file` 读取 JSON 顶层 `music_control`：
  - `tempo.target_bpm`（数字，已安装 0.3.2 源码校验范围 `0.08..300`）→ plan `bpm`
  - `tonality.target`（如 `E-flat major`、`F# minor`、`Bb maj`）→ 归一为安装版拼写 `E♭ major` / `F♯ minor` → plan `keyscale`
  - `meter.target`（`N/D`，如 `4/4`；已安装源码只消费分子且要求 `1..32` 拍）→ plan `timesignature`（分子字符串）
  - `language.target`（2–3 位小写代码，如 `zh`、`ja`）→ plan `language`
  - 每块可带 `priority: required|preferred`（省略按 `preferred` 记录，仅用于后续对账，不改写目标）。
  - 只下发明确给出的块；缺失的块不写进 plan 文件、不补默认 BPM/调性/拍号；`{}` 或未知字段/取值直接报错。
- 候选与来源绑定：`prepare()` 把 `music_control`（导演目标 + priority）与 `ace_plan`（提交字段、priority、`unspecified`、`plan_sha256`、`ace_version`）写入 `music-request.json`；两者都进入候选 `key`（缓存身份），因此改控制字段就是新候选。`launch()` 在候选暂存目录写 `ace-plan.txt`（UTF-8、`\n` 行尾）并传 `acemusic run … --plan ace-plan.txt`；`publish()` 把 `ace_plan_sha256` 记入 `result.json`；`cached()` 额外校验 plan 文件存在且哈希未变，被改动即报“候选缓存已变化”。
- 兼容：不带 `--control-file` 时请求字典、命令行、缓存 key 与旧版完全一致；短剧逐集队列里音乐项若带 `music_control` 也走同一路径。
- 已从安装版 `options.py` / `lm/conditions.py` / `lm/stages.py` / `step15/pipeline.py` 读到的格式事实（不依赖官方文档）：bpm `0.08..300`；keyscale 以 `B♭ major`、`F# minor` 形式写入 plan；timesignature 只取 `/` 前分子、`1..32`；language 为 2–3 位代码、训练语言表含 `zh/ja/ko/en`；传 `--score` 时乐谱的 key/metre/tempo 作为默认 plan 值、显式给出的值优先；`plan_caption` 最长 2048 字符且会替换 plan 的 caption。

### Batch B：Score / Score Output / Cover / Retake / Whole Song（`tools/ace_adapter.py` + `audio_production.py`）

- 能力探测扩展：`audio ace-capabilities` 另读 `score --help` / `sheetsage2 --help`，新报告 `score`、`score_output`、`cover`、`whole_song`、`abc`、`song_score`、`sheet_sage2`；证据分级沿用 `DISCOVERED` → `INTEGRATED` → `EXECUTION_VERIFIED` / `CONTROL_OBSERVED` / `CONTROL_VERIFIED`，未做真实生成验证的继续标 `UNVERIFIED`（`verification.score_following` / `cover_preservation` / `retake_continuity` / `whole_song_equivalence` / `score_output_matches_audio` 均为 `UNVERIFIED`）。不支持的接口在校验阶段直接报“不静默降级”，不会退回成 Caption 文字。
- `music_control` 新增块（与 Batch A 的 `tempo` / `tonality` / `meter` / `language` 同一 JSON，不另建计划文件）：
  - `score: {source, purpose?, priority?}`：工程内 `.abc` 文件，确定性锚点校验（必须有 `K:` 头，且 `K:` 后至少一个含音符并以 `|` 收尾的完整小节，对应安装版 `completed_abc_prefix` 要求）。乐谱头 `K:` / `M:` / `Q:` 只提取为 `score.metas` 用于记录与冲突提示（与安装版 `score_metas` 同规则）；显式 plan 字段优先，差异记入 `ace_plan.conflicts.overridden_by_music_control`；Caption 文本不解析。生成时随候选保存为 `score.abc` 并传 `--score`。
  - `write_score: {priority?}` → 传 `--abc`（先让模型写 ABC 再生成）。
  - `score_output: {format: abc|midi|musicxml}` → 传 `--score-output <候选目录>/score-output.<fmt>` 与 `--score-format`；`publish()` 要求该文件实际存在并记 `result.json.score_output = {file, format, sha256}`，缺失即报错（不静默忽略）；`cached()` 校验其哈希。
  - `reference_audio: {source, preserve?, allow_changes?, priority?}`：工程内参考音频，复制为 `reference-audio.<ext>` 随候选保存并传 `--cover`；`preserve` / `allow_changes` 只记录为导演意图并附 `UNVERIFIED` 提示（安装版只有 `--cover` 固定参考条件，无独立保留/改写参数）。执行前校验源文件哈希，被改即报错；请求时长超过参考音频时长（ffprobe 实测）直接拒绝（安装源码限制）。`publish()` / `cached()` 校验随候选保存的参考文件哈希。
  - `whole_song: {priority?}` → 传 `--whole-song`。
  - 只写给出的块：控制字段为空时不生成 `ace-plan.txt`；只有非 plan 控制时 `request.ace_controls` 记录限制/警告/标志与输入哈希，同样进入候选 key。`limitations` 记录如 `6/8` 只下发分子 `6`、分母 `8` 未受结构化控制；`warnings` 记录 `required` 字段已提交但遵循度 `UNVERIFIED`、`preserve/allow_changes` 非原生参数等。
- `audio retake --project P --song <ACE 曲库歌曲> --at <秒> [--seed N] [--parent-candidate <key>] [--execute]`：默认只返回命令预览（`NOT_RUN`）。安装源码 `timeline.py Timeline.fork` 的语义是保留前缀 latent 与 PCM、切点（25 帧/秒，需偶数帧）之后仅重叠最多 256 帧原 PCM 再重生成后续；**不是任意局部区间替换或中段编辑**，预览与回执中的 `retake.not_supported` / `resolution` / `verification: UNVERIFIED` 如实标注。`--parent-candidate` 校验父候选存在及文件哈希并在回执记录 `retake.parent = {key, sha256}`；新候选写入独立目录，不覆盖原文件。
- `audio score --project P --song <ACE 曲库歌曲> --format abc|midi|musicxml [--execute]`：调用 `acemusic score` 导出/转写曲库歌曲乐谱到 `audio/scores/<key>/score.<fmt>`，回执 `source: ace_library`、`verification: UNVERIFIED`。这是曲库侧转录，既不是候选音频的转录，也不是模型输出 Score。
- 三类 Score 在数据里保持分开：输入 Score（`ace_controls.score`）、模型输出 Score（`result.json.score_output`）、曲库/音频转录 Score（`audio/scores/.../result.json`）；最终权威仍是实际音频。
- 真机预览（2026-12-19，`E:\ACE-Music` 0.3.2）：`music_control` 同时给出 `tempo 104 required`、`E-flat major`、`6/8`、`score=motif.abc`、`score_output abc`、`reference_audio=reference.wav(3s)` 时，`audio render` 预览返回 `NOT_RUN`、`ace_plan.conflicts`（乐谱头 `E minor/4/4` 被显式字段覆盖 `keyscale, timesignature`）、`limitations`（6/8 分母未受控）、`warnings`（required UNVERIFIED、reference_audio 非原生）与 `flags.cover=true`；预览未创建候选/日志目录，`acemusic ps --json` 仍为 `running:false`。
- 无 GPU 测试覆盖（`tests/test_audio_production.py` 类 `AceControlBatchB`）：B01 短 ABC 动机传入与 `--score/--abc/--score-output` 命令；B02 Score + Plan 冲突、6/8 分母限制、`required` 警告、调性写法边界；B03 Score Output 缺失报错/哈希绑定与 `audio score`；B04 参考音频越界、时长上限、命令传递、执行前篡改与回执哈希；B05 retake 预览/语义/父候选/执行不覆盖原候选；B06 `--whole-song`；B07 旧 Caption + Lyrics 路线不变；B08 各能力不支持时明确报错不静默降级；B09 输入乐谱被修改导致 key 变化与候选缓存失效；B10 预览不启动服务、不写候选或日志。真实生成与控制遵循度仍待授权后实测。

## Batch C：统一运行时资源管理（P2.5–P2.7）

公共协调实现在 `tools/resource_runtime.py`，独立 Audio Runtime（`audio_production.py` / `audio_batch.py`）与视频 Runner（`runner/run_all.py` 的 `run_one()`）共用同一套 GPU 租约；证据写进候选 `result.json` 与 Runner 日志。

- **Audio Doctor 多维只读状态**：`audio doctor` 默认不启动模型/服务、不申请租约，每个后端报告 `dimensions`：`config`（CONFIGURED / NOT_CONFIGURED）、`files`（PRESENT / MISSING）、`runtime_env`（READY / INVALID / NOT_CHECKED）、`cli`（AVAILABLE / UNAVAILABLE）、`service`（RUNNING / STOPPED / UNKNOWN / NOT_APPLICABLE）、`model`（LOADED / UNLOADED / UNKNOWN）、`inference`（NOT_RUN 直到真实推理验证）、`gpu_resource`（AVAILABLE / BUSY / UNAVAILABLE / UNKNOWN）。报告另有 `gpu_task_fit: UNKNOWN` 说明：设备 `AVAILABLE` 只表示探测到可见 GPU 且当前有可用显存（例如本机曾仅有约 2970 MiB），**不代表足以运行 ACE**；任务是否足够在生成申请租约时按后端需求与 `--min-free-mb` 判断。`audio doctor --deep` 额外读取已安装 ACE CLI 帮助（仍不启动服务）。ACE 服务状态只用 `ps --json`；探测失败返回 UNKNOWN，不伪造 STOPPED；不使用会自动拉起服务的 `list` / `show` 做健康检查。
- **GPU 资源协调**：读 `nvidia-smi` CSV，支持多卡、`CUDA_VISIBLE_DEVICES` 过滤与 `H3AV_GPU_DEVICE` 指定；无 `nvidia-smi` 为 UNAVAILABLE（非 NVIDIA 且 `min_free_mb=0` 仍可继续），探测失败为 UNKNOWN。策略 `auto` / `wait` / `fail_fast` / `parallel`（`--gpu-policy` 或 `H3AV_RESOURCE_POLICY`；等待上限 `--gpu-wait-seconds` 或 `H3AV_GPU_WAIT_S`，默认 0 即立即返回）。多卡按可用显存从高到低尝试，占用时尝试下一张卡；`parallel` 仅在用户显式选择时跳过独占锁，仍检查显存并记录 `exclusive:false`。资源不足只等待或明确报错，**不自动降分辨率、缩短视频、切模型、结束外部进程或卸载他人模型**。
- **跨进程锁**：每张卡一个 `$H3AV_HOME/leases/gpu-<index>.lock`（无卡时 `gpu-any.lock`），互斥有效性由操作系统文件锁（Windows `msvcrt.locking` / POSIX `fcntl.flock`）判定而非 PID；进程崩溃后锁自动释放，下一调用者回收并在证据标 `stale_recovered`。元数据写在锁字节之前的固定区域，Windows 字节锁不阻挡只读查看。现有 `$H3AV_HOME/audio.lock` 继续只承担音频任务互斥，两者不循环等待。
- **服务生命周期**：`ace_session` 只停止“本次自己拉起且原本未运行”的 ACE 服务；执行前已运行记 `external` 并保持运行；`ACEMUSIC_HOST` 记 `external-host-env`；`H3AV_KEEP_ACE_SERVICE=1` 保留自启服务（`kept_by_policy`）；探测失败或 busy/generating 不强停。连续 ACE 候选在 `audio_batch.execute()` 中整组共用一个服务会话，不逐个关闭再预热。Tela CLI 记 `ephemeral_child`，Tela server 与 ComfyUI 服务记 `external`，本层不关闭。
- **回执证据**：`resource` 记录 `backend` / `policy` / `min_free_mb` / `waited` / `waited_seconds` / `device` / `device_name` / `gpu_status` / `gpu_probe_error` / `exclusive` / `lease`（路径、token、`stale_recovered`、`released`）/ `acquired_at` / `released_at` / `gpu_after`；`service` 记录 `ownership` / `started_before` / `service_started_by_skill` / `gpu_device` / `wait_seconds` / `warmup_seconds` / `warmup_inference_seconds` / `inference_seconds` / `release_policy` / `release_action` / `end_status` / `error` / `started_at` / `ended_at`。Runner 在 `run_one()` 用 `resource_runtime.guard_generation()` 包住提交/等待/下载段，同格式证据写入日志。
- **离线与无副作用探测覆盖**：`tests/test_resource_runtime.py` 对应 C01–C14。本轮不授权真实音乐生成，实际音乐控制与听感仍为 `UNVERIFIED`。

## Batch D：候选评审、试听反馈与四层意图对账（P2.8–P2.9）

实现集中在 `tools/music_review.py`，沿用现有候选目录（`audio/candidates/<key>/result.json`、`music-request.json`），不新建第二套候选库、审批门禁或审美评分脚本；所有命令不启动模型、不申请 GPU 租约、不启动服务。

- **候选回执扩展（兼容旧格式）**：`audio music-analyze --project P --candidate <key>` 在现有候选目录写 `analysis.json`，并把绑定信息写入 `result.json.review.technical_analysis`（`file`、`sha256`、`audio_sha256`、`analyzed_at`、`summary`、`methods`）；原有顶层字段与 `status: UNREVIEWED` 不变。`review` 还包含 `listening.feedback` 时间轴反馈、`decisions`/`decision` 候选决策、`intent_baseline` 导演意图基线与 `last_review` 摘要。旧候选缺少 `review` / `music-request.json` 时仍可评审、写反馈、做决策，缺失输入在快照里标为不可用。
- **复用现有分析能力（D02/D03）**：`audio music-analyze` 调用现有 `tools/audio-lyric-splitter/scripts/analyze_audio.py`（纯 numpy+scipy）估算 BPM/候选 BPM/半倍速试验，并复用 `edit_plan.py` 同款 `ffmpeg -af ebur128=peak=true` 测响度/真峰值；不新增音频分析器。分析脚本所在解释器默认与当前 Python 相同；若当前解释器缺少 numpy/scipy，会明确报依赖错误并可用环境变量 `H3AV_ANALYSIS_PYTHON` 指向已安装 numpy/scipy 的 Python（不自动安装依赖）。分析结果记录方法与可信度：BPM 标 `ESTIMATED`，附 `bpm_candidates`、`tested_half_double` 与方法说明，不把估算当绝对事实；响度标 `MEASURED`（工具差异可能小幅偏差）。分析绑定 `audio_sha256` 且 `analysis.json` 自身哈希记入回执；音频哈希变化、分析文件被改/缺失或回执 SHA 不一致时，旧分析在快照中为 `STALE`（`AUDIO_CHANGED` / `ANALYSIS_FILE_CHANGED` / …），不会继承为当前证据；`analyze_candidate` 拒绝音频与回执 SHA 不一致的候选，分析期间音频变化则作废。
- **四层分离（D04）**：快照 `layers` 固定四层：
  1. `director_target`（Music Director）：当前 `music-plan.json` / `director_intent` 解析结果（含 `intent_sha256`、`intent_dependency_sha256`、`inherited`、错误信息）与候选生成时记录的 `music-request.json.music_control` 目标/优先级；
  2. `submitted`（ACE Adapter）：`music-request.json.ace_plan.fields/priorities`、`ace_controls`、`ace-plan.txt` 哈希校验、score/reference/whole_song 等实际提交参数；
  3. `model_plan`（ACE 模型内部计划 / Score 产物）：Batch E 起从 ACE `run` 运行日志的 `Plan: {...}` 行捕获模型内部计划，写候选 `model-plan.json` 并把文件哈希登记进 `result.json.model_plan`；快照同时标 `captured` 与 `receipt_registered`，只有已登记哈希且文件未变时才是正式证据。未捕获时如实 `captured: false`、`fields: null`，`ace-plan.txt` 是提交文件、**不能冒充模型内部计划**；`score_output` 记录产物存在性与哈希，有输入乐谱时还记录 `input_score_sha256` / `matches_input_score` / `provenance`（与输入字节相同不能算模型独立生成），仍不证明音频遵循度；
  4. `generation_facts`（实际音频分析 + 试听证据）：实际音频 SHA256、分析摘要、试听状态，均绑定当前音频哈希。
- **项目明确容差，不设全局 BPM 阈值**：速度对账计算导演目标 → 提交 bpm → 模型计划 bpm（若捕获）→ 实测 BPM 的差值链（`reconciliation.tempo_bpm.chain`，如目标 104 / 提交 104 / 模型计划 103 / 实测 102，偏差 −1.923%）。只有项目母稿在 `acceptance_criteria.tempo.max_abs_percent` 明确声明正数容差、且实测值绑定当前音频时，才给出 `WITHIN_PROJECT_TOLERANCE` / `OUTSIDE_PROJECT_TOLERANCE` 与 `required_satisfied: true/false`；否则为 `OBSERVED_NO_PROJECT_TOLERANCE`（或 `UNVERIFIED`），`required_satisfied: null`。同一偏差在不同业务（独立流行/舞蹈卡点/短剧配乐/循环 BGM/指定旋律演奏）意义不同，由音乐导演按业务解释。`acceptance_criteria` 非法时记录 `tolerance.error`，不静默套用阈值。
- **required 控制项（D09）**：从候选 `music_control` 中提取 `priority: required` 的块，汇总到 `reconciliation.required_controls` / `required_summary`（`ALL_REQUIRED_VERIFIED` / `HAS_DEVIATION` / `UNVERIFIED_REQUIRED_CONTROLS` / `NO_REQUIRED_CONTROLS`）。除带项目容差且实测的 tempo 外，其余 required 项（调性/拍号/语言/乐谱/参考等）当前脚本不测量，保持 `verification: UNVERIFIED`、`required_satisfied: null`；生成成功不判通过。
- **带时间轴试听反馈（D05/D10）**：`audio music-feedback --project P --candidate <key> --start 42 --end 63 --note "副歌旋律满意但演唱力度不足" --reviewer user --capability audio_capable`（`--end` 省略表示至结尾；起止需有限、`end > start` 且不超过候选时长）。每条反馈绑定当前 `audio_sha256` 与 `capability`；只有 `--capability audio_capable` 的条目算已试听证据（`audition_verified: true`）。`text_only` / `metadata_only` / `unknown` 的条目保留为备注但 `audition_verified: false`，`listening.status` 仍为 `UNVERIFIED`，不能假装完成试听。音频变化后旧反馈进入 `stale_entries`（`AUDIO_CHANGED`），不计入当前证据。
- **多候选事实比较（D06）**：`audio music-compare --project P --candidates A B [C ...]`（至少两个）只整理数值事实与差异：实测 BPM、时长、LUFS、真峰值、候选决策、试听状态、技术分析状态、意图复核提示；数值行给出每个候选值、最小值/最大值/极差及相对首候选差值。旋律/演唱/编曲统一为“待试听”占位、`artistic_review.status: UNVERIFIED`，脚本不计算艺术分数、排名或采用建议；采用与艺术解释归音乐导演/用户确认。
- **候选采用与返修决策（D07/D08）**：`audio music-decision --project P --candidate <key> --decision adopt|keep|retake|reject --reason "..." [--reviewer ...] [--at 秒]` 追加到 `review.decisions` 并更新 `review.decision` 与顶层 `status`（`ADOPTED` / `KEPT` / `RETAKE_REQUESTED` / `REJECTED`），同时记录决策时的分析/试听状态证据。它只是记录，不新增通过门禁，不阻止采用；音频变化后旧决策在快照中标 `valid: false` / `stale_reason: AUDIO_CHANGED`。`retake` 决策可带 `--at`：明确写“保留前 at 秒前缀、重生成之后全部内容；不是任意区间精确局部编辑”，并把当前反馈按切点标为 `fully_in_kept_prefix` / `spans_cut_boundary` / `inside_regenerated_suffix`，避免把任意时间区间反馈误当局部编辑。`audio retake --parent-candidate` 产生的子候选在快照 `provenance` 中保留 `origin: retake`、`parent_candidate {key, sha256}`、retake 语义与 `verification: UNVERIFIED`，父子关系可追溯且不覆盖父候选。
- **导演意图变更复核（D11）**：`audio music-review` 首次运行记录 `review.intent_baseline`（`intent_sha256` 与 `intent_dependency_sha256`）。之后母稿或上游继承依赖变化时，快照 `intent_recheck.recheck_required: true`（`INTENT_CHANGED` / `UPSTREAM_DEPENDENCY_CHANGED`），提示复核候选是否仍匹配当前创作目标，**不强制重新生成**；`--ack-intent` 在人工复核后把当前意图记为新的基线。母稿非法/不可读时快照保留 `layers.director_target.error`（如 `E_DIRECTOR_INTENT_INVALID`）并提示无法确认，不静默降级为“未声明”。
- **无副作用与审核边界（D12–D14）**：`music-analyze` 只调用本地分析脚本与 ffmpeg；`music-review` / `music-feedback` / `music-decision` / `music-compare` 不调用子进程、不启动模型或服务、不申请 GPU/文件锁。脚本只验文件、哈希、schema、计数与项目明确容差；不新增固定审美评分、关键词质量判断或重复质量门禁。离线测试见 `tests/test_music_review.py`；模型内部计划捕获、真实试听与真实生成后的控制遵循度在 Batch E 集中真机验证，仍有未验证项见下节。

## Batch E：真实生成与跨业务验收发现（2026-12-20）

本轮在仓库外验收目录完成真实 ACE 0.3.2 生成、分析与交接；大型音频、日志与测试夹具不进入仓库。

- **模型内部计划与 Score 来源**：真实运行日志出现 `Plan: {...}` 行，适配器自动捕获为候选 `model-plan.json` 并登记哈希；E01/E02/E03/E04/E05/E09 均捕获到模型计划。E05 同时给出输入 `score.abc` 与 `score_output=abc` 时，ACE 写出的 `score-output.abc` 与输入字节完全相同（SHA 相同），因此证据层标 `provenance=identical_to_input_score`，不能把它当作模型独立生成的乐谱。
- **Plan 控制与 BPM 估算**：同 Caption/Lyrics/Seed/模型版本下，未指定 BPM 的基准组模型计划 BPM 120、实测 120；指定 `tempo 104 required` 组模型计划 104、实测 105.25（+1.202%），项目 `acceptance_criteria.tempo.max_abs_percent=3.0` 时评审判 `WITHIN_PROJECT_TOLERANCE`；6/8 组模型计划 `timesignature=6`，实测 101.25，但分母 8 未受结构化控制，required meter 保持 `UNVERIFIED`。均为单次 `CONTROL_OBSERVED`，不是稳定控制。E04/E05 的实测 BPM 出现 181 / 179.75（半速候选 90.5 / 89.88），说明估算器存在倍速/半速歧义，必须结合 `bpm_candidates` 与业务判断，不把估算值当绝对事实。
- **Cover 依赖 SheetSage2**：真实 `--cover` 执行因未安装 SheetSage2 转写模型失败（ACE 日志提示 `acemusic setup --sheetsage2`）；能力发现 `audio ace-capabilities` 现在只读附带 `runtime`（`service_running` / `sheetsage2_available`，来自 `ps --json`，不启动服务），`cover.dependencies` 标出 `sheet_sage2`；服务明确报告 `sheetsage2=false` 时 `prepare` 提前拒绝，不静默降级成普通生成。未获用户授权不得自动安装 gated 模型。
- **Retake 前缀行为**：对 E01 的 ACE 曲库歌曲执行 `retake --at 12` 生成子候选并记录父候选；解码 PCM 对比显示 0–12s 相关系数 0.99999999、相对 RMS 差约 −31.8 dB、最大绝对差 0.019，属于“重新编码/重建后内容基本保留，不是逐样本相同”；12s 后内容显著不同（20–30s 相关系数 0.025），12.0–12.5s 差异逐步上升存在声学过渡。衔接听感仍 `UNVERIFIED`。
- **资源协调与设备绑定**：修复 `audio render` 未把 `--min-free-mb` 转发给批次执行的问题；实测 `--min-free-mb 15000 --gpu-policy fail_fast` 在可用显存不足时明确拒绝且不启动服务，`wait` 策略等待后返回同样错误。Skill 自启 ACE 时以租约物理 GPU 为权威，通过 `CUDA_VISIBLE_DEVICES=<lease device>` 固定逻辑设备并写 `gpu_device` / `gpu_device_verified=true`；外部运行服务仅复用、保留 `ownership: external` 与 `release_action: none_external`，其 `gpu_device:"cuda"` 保持未验证，不硬绑到租约。缓存命中（服务已停止时重复对同一候选执行）不新申请租约、不重新预热。
- **跨业务交接实测**：舞蹈交接 `audio music-source --target dance` 复用现有分析器并输出绑定源 SHA 的分析文件；短剧用真实 10s 配乐 cue 进入两场声音时间轴，混音记录包含配乐、合成对白、环境声与音效，`ducking_active=true`，对白区间自动避让；环境声素材耗尽时拒绝续播而不是自动循环，20s 素材续播源偏移正确；Galgame `--target game` 产出 WAV 节点可用，启动器 API 验证同曲跨节点不重启、换曲切换、无 `bgm_file` 停止、音效一次性播放与读档恢复语义，但 10s cue 首尾 PCM 连续性不足（末帧非零、尾 100ms 能量显著高于首 100ms），存在循环接缝风险，听感未验证；动作迁移默认保留源视频原声（`drop_audio` 才去声），已有混音主带经 `audio mux --video --replace-audio` 替换后视频流哈希与时长不变，未修改动作时间轴；动作节奏与新音乐是否匹配仍 `UNVERIFIED`。
- **交接边界**：`audio music-source` 目前只有 `dance|drama|game` 三个目标；动作迁移没有专门音乐交接命令，音乐替换需确认混音主带并保持视频时间轴不变。短剧对白避让、Galgame 循环接缝与动作节奏匹配均需在具体业务工程中结合真实素材与试听复核。

## Batch F：可选组件、真实创作质量与能力闭环（2026-12-20）

本轮先完成 F01 可选组件安装与发现，再用真实生成检验 Score 旋律遵循、Cover 与规划有效性；真实试听、干净 AI 会话与 Suno 6.1 对照按实际证据单列，不把未执行项写成通过。

### F01：SheetSage2 / MERT 可选组件（只阻塞 Cover）

- **本机安装事实**：经用户授权执行 `acemusic setup --sheetsage2 --source modelscope --json`（未启动 ACE 推理服务）。模型位于 `E:\ACE-Music\models\sheetsage2`：`SheetSage2\model.safetensors` 228,738,564 字节、`MERT-v2-FullSong\model.safetensors` 2,529,812,848 字节；`SheetSage2\config.json` 记录 `base_model_revision=ef3b0e441d17b9f6ecd3b031d8d6d2d8f25fc683`、`tokenizer_schema_version=v1`；`LICENSE` 为 CC BY-NC 4.0（非商业）；setup 另建 `models\sheetsage2\.venv` 运行依赖。普通歌曲/Plan/Score/Retake 不依赖该组件。
- **能力发现（只读，不启动服务/不下载）**：`audio ace-capabilities` 新增顶层 `optional_components.schema="ace-optional-components/v1"`、`models_dir`、`sheet_sage2`：`status`（`PRESENT` / `INCOMPLETE` / `MISSING`）、`present`、`path`、`files`（config/weights 的存在与字节数）、`config_info`、`version`（模型无显式版本时 null）、`revision`、`fingerprint`（配置与权重大小组合的短哈希，不重复读大权重）、`license`（`label=CC BY-NC 4.0`、`non_commercial=true`、`acknowledgement_required=true`）、`authorization`（需用户安装前确认、工具不自动下载）、`install_hint` 与 `background`。`runtime` 同时给出 `sheetsage2_installed` / `sheetsage2_model_status`。
- **唯一事实源与投影关系**：SheetSage2 的磁盘/安装/版本/指纹/许可事实只以 `optional_components.sheet_sage2` 为权威（来自模型目录只读探测）；`runtime.sheetsage2_installed` / `runtime.sheetsage2_model_status` 只是它的兼容投影，不构成独立证据。Cover 当前能否真正使用只以 `runtime.sheetsage2_available` 为权威（来自 `ps --json`：`true` / `false` / `null`，不启动服务）；`cover.dependencies[].availability` 与 `component_status` 是派生摘要，不另作判断。其他文档只引用本节，不重复定义 SheetSage2 状态规则。
- **Cover 依赖与拒绝边界**：`controls.cover.dependencies[].availability` 仅按 `runtime.sheetsage2_available` 与 `optional_components.sheet_sage2` 派生：`true` → `AVAILABLE`；`false` → `MISSING`；`null` 且磁盘 `present=true` → `INSTALLED_UNVERIFIED`（磁盘完整、服务未运行：不等于可用，也不触发提前拒绝，启动服务后由实际运行状态判定）；`null` 且磁盘 `status=MISSING` → `MISSING`；其余 → `UNKNOWN`。`prepare` 只在服务明确报告 `sheetsage2=false`，或服务未运行（`null`）且磁盘未发现完整组件时提前拒绝，均不静默降级成普通生成。缺少组件只阻塞 Cover。
- **未来 EXE 整合包**：按 `optional_components.sheet_sage2` 的组件名、`used_by=["cover"]`、`required=false`、`path/files/version/revision/fingerprint/license` 作为可选非商业组件清单字段，不并入基础运行时强制安装；安装仍需用户明确授权。
- **F01 真实 Cover 验证（2026-12-20，seed 7070，30 秒，bossa nova 曲风 + 新英文歌词）**：候选 key `373af373d766eecd99b665630f0f2eb9677f116f16fcfd52fa0d36ddcbd3c78a`；执行日志出现 `Getting the song's score (SheetSage2 transcribes songs that have none)…`，随后正常生成，无 `BLOCKED`。结果 29.68 s、48 kHz 立体声 FLAC、实测 BPM 126（估算）、−16.0 LUFS、真峰值 −1.5 dBFS；模型计划 `bpm=122 / G major / 4/4 / en`，并把曲风改写为 Bossanova 吉他加轻声女声。候选保存了 `reference-audio.flac`（sha256 与参考 E01 一致）、`original.abc`（SheetSage2 对参考音频的转写，634 字节）与替换后的英文歌词（参考原歌词为中文城市流行）。用本地 SheetSage2 分别转写参考与 Cover 成品：人声旋律音高类序列相似度 0.95、器乐旋律 0.88、全旋律 0.916、和弦序列 0.79，调性均为 G major；这只是音频转写代理证据，实际唱词/发音、听感与艺术质量仍 `UNVERIFIED`，需真实试听。
- **F02 两种子 Score 对照（2026-12-20，25 秒纯器乐，同 Caption/Seed/模型，唯一差异为 `--score`）**：无 Score 基线（seed 20260404 `af3a8f70…`、seed 20260405 `7213205d…`）模型计划分别为 `83 BPM / A major`、`136 BPM / A major`，实测 BPM 175（半倍速 87.5）、141.5；Score 条件候选（seed 20260404 `dd46a667…`、seed 20260405 `c38d4143…`）模型计划均为 `90 BPM / E minor / 4/4`，实测 181（半倍速候选 90.5）。对四个实际音频用本地 SheetSage2 转写旋律并对原创 14 音动机做音高类序列匹配：Score 候选分别出现 **3 次、4 次完整 14/14 匹配**（总转写 63、57 个音），基线最佳仅 5/14、4/14 且无完整匹配；同时 `audio score` 对 Score 条件曲库歌曲返回的是输入 `score.abc` 字节副本（sha256 `488388…`），不能当独立音频转写。结论仅 `CONTROL_OBSERVED`（2 seed、1 动机、1 caption 条件的受控观测），不称稳定 `CONTROL_VERIFIED`；音色、节奏感、编曲与艺术质量仍需试听，尚未执行 `adopt` 或 `FINAL_ACCEPTED`。

## 操作事实与已知限制（当前环境实测）

- **`examples` 可用，`show <内置编号>` 不可用**：`acemusic show 52` 这类内置示例编号会报 `No song matches`，并可能触发生效服务的拉起/模型预热（实测卡在预热 173 s+）。要读回自己生成的计划，请用 `acemusic show <run 输出的真实 id>`；看服务状态用 `ps --json`（running/readiness）。
- **首次启动/预热可长达数分钟**：在 `audio render --execute` 前告知用户；预热期间不要误判为卡死。
- **服务归属**：`ace_session`（`tools/resource_runtime.py`）只停止"本次自己启动且原本未运行"的服务，执行前已运行或 `ACEMUSIC_HOST` 指定的服务记外部归属并保持原样。外部已有 ACE 服务不要擅自 `service stop`；用户手动管控。`H3AV_KEEP_ACE_SERVICE=1` 可保留自建服务供连续任务复用。
- **显存争用**：本机 RTX 5080 16GB 同时跑 Tela 视频渲染与 ACE 会争抢显存（Tela 曾占 14.6 GB）。Batch C 已接入公共 GPU 租约与策略（见上节），不杀其他任务、不降分辨率/时长/模型。缺少 `nvidia-smi` 的环境资源状态为 UNAVAILABLE，需 `min_free_mb=0` 才可继续；探测失败为 UNKNOWN，不当作显存充足或停止。
- **`audio doctor` 现状**：只读多维状态（配置/文件/环境/CLI/服务/模型/推理/GPU），不启动服务或模型；`inference: NOT_RUN` 与 `gpu_resource` 独立展示，不代表推理已验证，不要把它当"可生成"证明。ACE 状态只用 `ps --json`，失败返回 UNKNOWN。
- **`h3av reading plan --skill` 等 CLI 仅覆盖原 5 个独立 Skill**：music-director 已注册（见 `USAGE.md`）；旧命令行为以实际 CLI 为准。

## 实测样例（2026-12-19，《起雾的车窗》）

| 项 | 设计意图 / 请求 | 生成事实 |
|---|---|---|
| 输入 | caption 791 字符（英文）+ 歌词 1167 字符（51 行，含段落标签）＝1958 ≤ 4096；请求 200 s、seed 1219、目标 104 BPM | ACE plan 自行重写为 "polished Mandopop ballad with strong city pop influences…saxophone melody…"，bpm 103、E♭ major、4/4、200 s |
| 实际文件 | — | 199.32 s，48 kHz 立体声 FLAC，−16.0 LUFS，true peak −0.6 dBFS |
| 速度 | 文字目标 104 BPM | librosa 实测 102.0 BPM（拍距 0.588 s，小节 2.35 s，全程一致） |
| 歌词 | 51 行按段落顺序 | Whisper 转写核对：全部唱出、顺序正确；标题自动取首句歌词 |
| 段落标签 | `[Verse 1 - …]`、`[Chorus - …]` 等 | 被原样接受；段落顺序与重复有效 |
| 括号内编曲 cue | bridge 抽空为纯钢琴、outro 变轻 | **未兑现**：bridge 未抽空（仅短暂抽空后回满），outro 反而高能收尾（约 3:03 最后高潮，3:13 乐队硬收） |
| 可用的编舞/剪辑事实 | — | 约 0:09.4 鼓贝斯进入；0:18.8 抽空入主歌 1；1:05.3 副歌 1；1:53.0→1:55.9 抽空约 2.9 s；2:14.1 桥段；2:33.5→2:35.9 抽空约 2.4 s（全曲最强）；2:54.7–3:03.5 器乐过门；3:13.5 硬收，尾音到约 3:16 |

结论：ACE 对 caption + 段落标签的**全局风格与结构意图理解较好**，但数值（BPM）不精确跟从文字，细粒度编曲 cue 遵循不稳定。提示词/设计里写了什么，必须在生成后实测核对；未测项标"未验证"。

## 适配新模型的写法（约定）

以后接入其他音乐模型时，在本目录新增一张适配卡（或放 `references/`），只写：输入字段表（哪些能传、哪些只是文字）、证据等级与来源、已知限制与运维事实、本 Skillpack 调用方式与候选回执格式。**不要把通用词曲编唱知识复制进适配卡，也不要把某平台的规范当通用音乐规范。**

## 执行与交接

P 是工作目录。使用 USAGE.md 的 ACE 命令。默认预览，用户授权后生成。先确认音频可解码、时长、实际演唱、歌词遗漏、重音、结尾与使用范围。候选不自动批准。正式使用时登记 music 并保留原始音频、歌词与输入。候选版更换 seed，避免覆盖。

- 舞蹈：用户要求一条龙时，在同一工程使用选定母带与实测分析结果继续 music-analysis → dance-director → 编舞与镜头 → 构建。逐句对齐，确认真实鼓点，不直接拿标称 BPM 切段。视频生成需在授权范围内。
- 短剧：明确要配乐才设置 production_prompt，主题曲或画内演唱可加 production_lyrics。确认后绑定 audio_asset_id。画外配乐可避让对白；不把歌当角色试音。
- 游戏：按场景状态复用 bgm_file，过场音效使用 sfx_file。切换时复核循环点、读档和音量。仅指 Web Launcher。
- 评审：生成后按 `skills/music-director/references/review-and-audit.md` 核对设计意图 / 模型输入 / 生成事实；实际听感未执行标 `UNVERIFIED`。