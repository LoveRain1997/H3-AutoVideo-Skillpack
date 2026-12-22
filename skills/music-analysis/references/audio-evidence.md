# 音乐证据与歌词切分 — audio-evidence

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。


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

## 4A. 音乐解释交给导演，不只交鼓点表

除了可测的拍点，音乐分析必须保留可被导演解释的音乐结构：段落与功能、乐句边界与重复/回归、配器与音色变化、动态弧线、长音/切分/留白、高潮与呼吸位置、歌词情绪事件。区分“实测事实”与“音乐解释”；不要把分析压缩成 BPM 和 kick/snare 列表。

导演如何用旋律、切分、长音、留白、乐句重复、配器变化与动态触发表演、摄影和剪辑，见 [mv-directing.md](../../../core/quality/mv-directing.md) §2。分析层不决定镜头，也不要求每个拍点都切镜。

## 4. Onset/card-point rules

- `audio_probe.py` RMS envelope answers where broad energy rises/falls.
- `onset_probe.py` provides more precise onset candidates for cuts, hits, freezes, camera bursts and dance peaks.
- Strong and hard onset quantiles are candidate event anchors, not commands to create a new action on every onset.
- A large edit, Hero peak or important camera arrival should be reconciled to a real accent when the music supports it. If no onset supports it, mark it as an unaligned artistic decision rather than fabricating evidence.
- A dense onset cluster is not automatically a sequence of hard cuts; use movement quality and music phrasing to choose the visual response.

