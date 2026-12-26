# 音乐证据与歌词切分 — segmentation

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。

## 5. cuts_manifest time discipline

Keep three time concepts separate:

1. Global source time: original song/video timeline.
2. Segment-local time: time relative to the current segment; used in H3 body timeline.
3. Relative beat index: beat number within the measured rhythmic grid; not a seconds value.

For a segment with global start `S`, local time is `global_time - S`. A segment-local clock starts at zero, but the original beat phase does not reset. Use provided local values; do not recompute or round them from BPM.

Manifest fields may include:
- `meta`: source, SRT, BPM confidence/evidence, beat/bar/phrase interval, first downbeat, duration, segmentation bounds, accent legend.
- `segments[]`: `seg`, `start`, `end`, `length`, `cut`, `file`, `lyric_events`, `beats`, `drum_events`.
- `beats[]`: `{local, global, k, accent}`; accent groups may include phrase, downbeat, onbeat and offbeat.
- `lyric_events[]`: `{text, local_start, local_end, global_start, global_end}`.
- `drum_events[]`: `{local, time, type, confidence, strength, beat_index, grid_offset}`.

Treat these fields according to the producer's schema; do not silently rename or reinterpret them.

## 6. Song splitting: strict priority order

When actual audio slicing is requested:

- Default audio packaging target is approximately 12.5 seconds, with normal default segments in the 10–15 second range when no creative segmentation is supplied; adjust the lower bound for difficult songs when necessary. This is an analysis/cutting default, **not a cap on director design**: a director may design 1-second, 30-second, 60-second or longer units as long as cut points obey lyric/beat rules and the audio slice matches the chosen unit; execution layers automatically handle windowing/stitching.
- Use a planning/dry-run pass before cutting. Inspect each proposed cut and verify zero lyric cuts.
- Legal cut points cannot fall inside a lyric sentence's open interval. An exact sentence boundary may be legal.
- In a wide breath gap (gap at least 0.15 s), leave a small guard from both phrase edges (default ~0.06 s) to avoid clipping consonants or tails.
- Dynamic programming may optimize segment length and prefer downbeats, but **not cutting words outranks beat alignment and segment uniformity**.
- If every gap is shallow/continuous, do not pretend a shallow point is a true breath. Mark it as a shallow/continuous cut if a user-approved split is still necessary.
- A short final lyric line should be merged into an adjacent segment where possible rather than cut mid-phrase to satisfy a target duration.
- After cutting, use ffprobe to check each duration, total duration, sentence integrity and audio continuity.
- MP3 encoded container duration may exceed the requested range by roughly 26–31 ms because of frame padding/delay; record this rather than “fixing” it by arbitrary trimming.

## 7. Drum-event detection

The canonical splitter workflow separates a drums stem (e.g. Demucs), detects onsets, groups events by spectral characteristics and classifies kick/snare/hihat/other with confidence. The method is heuristic, not ground truth. Weak events may be missed; non-typical transients remain `other`. Do not inflate event counts or promote `other` to kick.

When the actual toolkit/dependencies are not available, report the drum layer as unmeasured. Never invent drum events from a BPM grid.

## 8. Rhythm-to-choreography mapping

- **先看整段音乐解释，再决定动作与镜头**：旋律、切分、长音、留白、配器变化、乐句重复与动态弧线都可以触发导演响应；下面的拍点对应只是可选择的技法，不是“每拍→一个动作/一次切镜”的映射。完整规则见 [mv-directing.md](../../../core/quality/mv-directing.md) §2。

- Phrase accents: phrase changes, choreography motif return, major pose/line, segment or visual transition.
- Downbeats: foot landing, hip hit, arm arrival, direction change or main action completion.
- Onbeats: secondary body or weight-shift actions.
- Offbeats: head, wrist, finger, shoulder details and inertia.
- Do not create a new major action on every beat.
- **Sub-beat subdivision is a choreography grid, not new music evidence.** At 85.71 BPM one beat is 0.7 s; the director may design wrist, finger, shoulder, gaze or weight changes on half-beats inside that beat. Keep three things separate: measured onsets are real audio events; the BPM grid is a theoretical beat position; the half-beat grid is a choreography time grid and does not mean a new drum hit exists. Use subdivision to keep slow music visually alive without inventing onsets.
- Lyrics may inform emotion, phrasing and lip-sync timing when requested; lyric nouns do not become props, costumes or scenery.

## 9. No-music behavior

If there is no supplied music reference:
- Set `music_status = unavailable` or equivalent.
- Omit BPM, beat grid, onset, drum and lyric fields rather than filling them with estimates.
- Use elapsed-time action phrases and physical action completion to plan dance.
- Do not claim that choreography hits a song beat.
- Only author a background-music description if the user asks for generated/selected music; do not assume “no file” means “must be silent” or “must invent a song”.

## 10. 分段工具集成（audio-lyric-splitter，本包 tools/ 内置）

歌词可有可无——按可用输入选路径：

| 输入 | 路径 |
|---|---|
| 逐句 SRT | 直接 `tools/audio-lyric-splitter/scripts/cut_by_lyrics.py`（--plan 预检 → 实切） |
| 歌词文本无时间轴 | `tools/audio-lyric-splitter/scripts/transcribe_lyrics.py` 本地 faster-whisper ASR 出时间轴草稿 → 用用户原文逐句校对 → 切 |
| 只有音频 | ASR 草稿 → **人工校对（硬要求）** → 切；强伴奏先 `tools/audio-lyric-splitter/scripts/separate_voice.py`（本地 demucs）分离人声 |
| 纯音乐无歌词 | `tools/audio-lyric-splitter/scripts/analyze_audio.py` 测 BPM/首拍 → 按乐句/间奏结构分段（manifest 无 lyric_events） |
| 没有音乐 | 不跑分段；不编造 bpm/歌词/<Audio N>（纯文本节奏设计） |

产出 `cuts_manifest.json` 合同：`meta`（bpm/beat_sec/bar_sec/first_downbeat_sec/…）+
`segments[]`（`beats[{local,global,k,accent}]` 段内节奏点、`lyric_events[{text,local_start,
local_end,…}]` 字位）。该 manifest 直接喂 python-script-generator（segments 与
`{id, audio_file, seconds}` 对齐（Runner 合同字段是 seconds，不是 duration），beats/lyric_events 进 H3 提示词的卡点与字位描述）。

切割规格（H3 业务默认打包）：未指定创作分段时每段目标 12.5s（10–15s，`--min/--max/--target` 按业务 profile 传入）；**这只是音频分析打包默认，不是导演设计秒数上限**——导演按内容/音乐设计 1 秒、30 秒、60 秒或更长单元时，切点仍**绝不切断唱句**、落气口并贴近节拍，执行层用窗口化/拼接承接。节拍对齐永远让位于"不切词"。ASR 草稿未人工校对禁止实切。

