---
name: music-analysis
description: Measure a real audio file into a trustworthy music timeline (BPM, downbeat, lyric boundaries) and cut legal segments for H3 generation without splitting lyrics. Use for any dance MV with music or lyrics, before segment planning.
---

# Skill: Music Evidence, Rhythm Analysis and Song Segmentation

## Goal
Turn an actual source audio file into a trustworthy music timeline and, when required, legal audio segments for H3 generation. Separate measured evidence from estimates and preserve lyric integrity.

## 0. 与全片先行的关系

- `cuts_manifest.json` 只给**时间事实**（段界、拍点、切片），不给音乐理解；编舞依据必须是本 Skill 从真实音频得出的乐句、情绪曲线、高潮、留白与切点判断。
- 歌词与歌词分析是独立权威：人物走位与情绪走向以歌词为准，`lyric_events` 未被对齐时如实写明，不许拿"纯舞蹈"掩盖没分析过歌词。
- 本 Skill 的产出（音乐结构表）写进 `task/`，并登记到 `task/creative_context.json`。

## 1. Decide the audio task

- **Music supplied for dance creation**: analyze tempo/onsets/phrases/lyrics and construct rhythm data.
- **Need segmented audio assets for multi-segment H3 generation**: run the lyric-aware song-splitting pipeline and produce `cuts_manifest.json` plus exact audio slices.
- **Reference-video reverse engineering**: read supplied audio/onsets or measure timing; do not cut the source recording by default.
- **No source audio**: skip music analysis entirely. Never invent an audio track, BPM, first beat, lyric events or drum hits.

## 2. Acquire lyrics/timing when relevant

Priority:
1. User-supplied SRT with sentence-level timestamps.
2. User-supplied lyrics text without timestamps → local forced alignment to the original text, especially Japanese/Korean/Russian or precision-critical tasks.
3. No lyrics/SRT → ASR may produce a draft where language support is reliable; human correction is mandatory before lyric-safe cutting.

Important limitations:
- Singing ASR is weaker than speech ASR, especially slow classical, opera,戏腔, choir and heavy accompaniment.
- Chinese/English ASR drafts need proofreading for wrong characters, hallucinated interlude syllables and merged long lines.
- Japanese or other languages must not be pushed through an unreliable auto-ASR route and then treated as valid. Use the local forced-alignment route or request a corrected SRT.
- If the track is instrumental, do not invent lyrics. If non-lyric speech exists, align/recognize it only as required by the requested deliverable.

## 3. Analyze the rhythm honestly

Separate:
- RMS envelope: broad loudness/energy contour; not precise beat placement.
- Onset detection: precise transient/accent timestamps for beat/cut/impact alignment.
- BPM/beat grid: a theoretical regular grid, not actual kick/snare events.
- Drum events: detected from actual separated drum audio and reported with confidence; never derived by simply labeling every beat as a kick or snare.

BPM is credible only when the onset intervals are reasonably regular, autocorrelation is stable, and the spectrum contains a regular low-frequency kick/grid. Compare half-time and double-time candidates; verify the first-downbeat phase. Keep the chosen interpretation consistent through the whole song.

For free-tempo rubato, irregular onset spacing, weak tempo confidence or solo tremolo material: do not output a fake BPM, time signature or metronomic grid. Use strong onsets and lyric-event positions instead.

## 4. Onset/card-point rules

- `audio_probe.py` RMS envelope answers where broad energy rises/falls.
- `onset_probe.py` provides more precise onset candidates for cuts, hits, freezes, camera bursts and dance peaks.
- Strong and hard onset quantiles are candidate event anchors, not commands to create a new action on every onset.
- A large edit, Hero peak or important camera arrival should be reconciled to a real accent when the music supports it. If no onset supports it, mark it as an unaligned artistic decision rather than fabricating evidence.
- A dense onset cluster is not automatically a sequence of hard cuts; use movement quality and music phrasing to choose the visual response.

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

- Default target is approximately 12.5 seconds, with normal segments in the 10–15 second range; adjust the lower bound for difficult songs when necessary. Do not exceed the applicable H3 single-segment maximum (normally 15 seconds for this workflow).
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

## 7. 分段工具集成（audio-lyric-splitter，本包 tools/ 内置）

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

切割规格（H3 业务默认）：每段目标 12.5s（10–15s，`--min/--max/--target` 按业务 profile 传入），**绝不切断唱句**、切点落气口并贴近节拍——
节拍对齐永远让位于"不切词"。ASR 草稿未人工校对禁止实切。

## DICI 能力接口

`creative.music_analysis` · 输入 `audio` · 输出 `music_analysis` · 不拥有镜头设计、模型路线选择。导演通过能力请求调用，不按脚本名点名；BPM/节拍/歌词事件是供编舞、镜头和提示词消费的创作事实，不是执行配置。
