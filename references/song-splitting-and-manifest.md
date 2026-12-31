# Song Splitting and cuts_manifest Rules

## When to split

Only cut audio when the task requires separate audio slices for independently generated H3 video segments. A reverse-engineering job that analyzes an existing video does not automatically cut the source audio/video.

## Lyric-first pipeline

1. Use user-provided sentence-level SRT if available.
2. If lyrics text exists without timestamps, use the local forced-alignment path to align the supplied original text.
3. If no lyrics exist, ASR may produce a draft only when language support is reliable; singing ASR must be human-proofread before cuts are planned.
4. Separate vocals first when strong accompaniment prevents reliable recognition/alignment.
5. For instrumental music, there are no lyric events; do not fabricate them.

## Legal cuts

- Default audio packaging target ~12.5 s, normal default range 10–15 s only when no creative segmentation is supplied; this is an audio-analysis packaging default, not a cap on director design. A director may design 1 s, 30 s, 60 s or longer units; execution selects ordinary short single_pass, unified long-shot windowed/Extend, or AddGuide stitching per locked engine (ComfyUI single window 15 s; Tela ordinary short clips within 124 frames, longer takes use windowed_long_video; no single-window long video).
- First run `--plan` and review the complete boundary proposal; do not cut immediately.
- A cut cannot lie inside a lyric sentence open interval. Exact sentence boundaries are allowed.
- Prefer a real breath or phrase gap. In a gap ≥0.15 s, leave approximately 0.06 s guard from phrase edges to protect word onset/tail.
- Do not call continuous low-level singing a breath. Mark a shallow cut honestly if user-approved necessity makes it unavoidable.
- Dynamic programming may prefer downbeats and even durations, but no-cut-lyrics is the highest priority.
- After cutting, verify actual segment duration, total-duration sum, lyric integrity and audio continuity with ffprobe.

## cuts_manifest time fields

Global source time and segment-local time must never be confused:

`local = global - segment.start`

Do not reset the music beat phase just because the segment clock resets to zero. Reuse existing local event times rather than re-computing them from rounded BPM.

Typical `meta` fields: `source`, `srt`, `bpm`, `beat_sec`, `bar_sec`, `phrase_sec`, `first_downbeat_sec`, `min_sec`, `max_sec`, `target_sec`, `total_duration`, `segment_count`, `accent_legend`, `note`.

Typical `segments[]` fields: `seg`, `start`, `end`, `length`, `cut`, `file`, `lyric_events`, `beats`, `drum_events`.

`beats[]`: `{local, global, k, accent}`. Accent classes may include `phrase`, `downbeat`, `onbeat`, `offbeat`.

`lyric_events[]`: `{text, local_start, local_end, global_start, global_end}`.

`drum_events[]`: `{local, time, type, confidence, strength, beat_index, grid_offset}`.

## Drum events

The reference splitter pipeline separates a drum stem, detects onsets, classifies events by spectral features and records confidence. The result is heuristic, not ground truth. Keep uncertain events as `other`; never invent kick/snare labels from BPM grid positions.

## Acoustic/codec notes

MP3 re-encoding can create a small container-duration offset from frame padding/delay (reported in the source workflow around 26–31 ms). Record and validate it; do not “correct” by arbitrarily trimming meaningful audio.

## Edge cases

- If no clean phrase boundary exists, prefer a slightly shorter segment or a user-visible shallow cut rather than cutting a lyric.
- A short final line should be merged into an adjacent segment if possible.
- Full-arrangement instrumentals may not appear as low-energy gaps; use lyric/SRT gaps and musical arrangement evidence.
- If a segment has zero drum events, distinguish true drum drop-out from detection failure by examining the separated drum stem/RMS.
