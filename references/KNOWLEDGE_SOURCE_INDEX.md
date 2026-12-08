# Knowledge Source Index and Provenance

The rules in this Skillpack are organized from the following source materials. The version/source status matters: do not silently substitute a newer, older or incomplete copy.

## 1. Canonical dance motion library

**Source:** `LoveRain1997/h3-prompt-journal`

**File:** `case-studies/2026-10-dance-motion-chain-library/dance-motion-chain-h3.md`

**Version:** Rev.1.14 · 2026-11-28

**Pinned commit:** `3b490b876e1bfac328fb086e6a58e9b8c70482a1`

**URL:**
https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-10-dance-motion-chain-library/dance-motion-chain-h3.md

Role: knowledge source for the composing AI (not a permission list): canonical action-chain catalog, action numbering, genre vocabularies, chain entry/exit, motion-chain mechanics, time-window integrity, choreography-density and rotation-count history (empirical data, non-binding), dance-camera synchronization, action archive format and finished references.

Status in this Draft: version notes, structure, core rules and selected chain examples were inspected. The complete large action file and every report were not fully reproduced inside this archive. Import the original file unchanged as required by `SOURCE_IMPORT_REQUIRED.md`.

## 2. Physical camera position library

Repo/file: `case-studies/2026-10-physical-camera-position-library/README.md`

Pinned commit: same repository commit above.

URL:
https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-10-physical-camera-position-library/README.md

Role: 25 physical viewpoint types and the principle “describe the physical conditions that create the view, not an angle effect label.”

## 3. Camera movement discipline

File: `case-studies/2026-10-camera-movement-discipline-library/README.md`

URL:
https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-10-camera-movement-discipline-library/README.md

Role: movement triggers, one primary movement, physical path discipline, Hero Lock and anti-decorative movement rules.

## 4. Advanced camera combinations

File: `case-studies/2026-10-advanced-camera-combinations/prompt.md`

URL:
https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-10-advanced-camera-combinations/prompt.md

Role: ten composite physical camera paths. Recipes, not mandatory presets.

## 5. Video reconstruction and H3 writing

Repo: `LoveRain1997/video-to-h3-prompt` (main)

- SKILL: https://github.com/LoveRain1997/video-to-h3-prompt/blob/main/SKILL.md
- Film-type state machine: https://github.com/LoveRain1997/video-to-h3-prompt/blob/main/references/06-film-type-and-state-machine.md
- Onset/card points: https://github.com/LoveRain1997/video-to-h3-prompt/blob/main/references/07-onset-and-card-points.md
- Multi-image and segmentation: https://github.com/LoveRain1997/video-to-h3-prompt/blob/main/references/08-multi-image-and-segmentation.md
- JSON to MV methodology: https://github.com/LoveRain1997/video-to-h3-prompt/blob/main/references/10-json-to-mv-methodology.md
- Official H3 bridge: https://github.com/LoveRain1997/video-to-h3-prompt/blob/main/references/12-h3-writing-official-bridge.md
- Official base guide bundled in the repo: `references/base-en.txt`
- Official full-reference guide bundled in the repo: `references/ref-en.txt`

Role: evidence-based video reconstruction, A/B/C camera state-machine triage, onset alignment, multi-reference semantics, H3 mode structure, segment clocks and JSON→H3 prompt compilation.

## 6. Audio lyric splitter

Repo: `LoveRain1997/audio-lyric-splitter` (main)

- SKILL: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/SKILL.md
- Troubleshooting: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/references/troubleshooting.md
- Audio analysis: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/scripts/analyze_audio.py
- Lyric alignment: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/scripts/align_lyrics_local.py
- Song cutting: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/scripts/cut_by_lyrics.py
- Drum events: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/scripts/detect_drum_events.py
- BPM lock: https://github.com/LoveRain1997/audio-lyric-splitter/blob/main/scripts/lock_bpm.py

Role: lyric-aware song segmentation, forced alignment, BPM phase/confidence, DP cut selection, cuts_manifest and drum-event evidence.

## 7. Production case studies

- Song-style classical dance six segments: https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-09-song-style-classical-dance-six-segment/README.md
- Baifeng Mengchen classical dance six segments: https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-10-baifeng-mengchen-classical-dance-six-segment/README.md
- Yueyoukui in-place guofeng dance 17 segments: https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-11-yueyoukui-in-place-guofeng-dance-mv-17-segment/README.md
- INDEX music-dance theatre 21 segments: https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-11-index-music-dance-theatre-21-segment/README.md

Role: validated multi-segment architecture, Picture/audio division, phrase-aware segment plans, hand-off states, hero-action diversity, no-lip-sync and style-specific constraints.

## 8. Director decision rules (short drama)

**Source:** `LoveRain1997/h3-prompt-journal`, subdirectory `lapian-research/`

**URL:** https://github.com/LoveRain1997/h3-prompt-journal/tree/main/lapian-research

**Vendored unchanged (2026-12-04); archived 2026-12-07 to `research-archive/drama-lapian-research/` (out of the active references path, non-normative research evidence only):** `01_拍摄技巧总纲.md` (558 IF→THEN director rules in 11 intent groups, 57 scene blueprints, 36 supplementary rules), `视频分析报告/198文戏为什么耐看_拉片分析.md`, `视频分析报告/193韩立陆元镇深意_拉片分析.md`. Per-file SHA-256 is recorded in that folder's `README.md`.

Role: research evidence for the drama route — blocking as narrative language, props and foreground as performance, axis semantics, lens and shot-size grammar, rhythm. Read on demand when the director has a concrete open question; it is NOT an active pipeline step and does not decide shots. `skills/drama-director/SKILL.md` cites it at most through technique_refs/decisions with line-level sources; the old decision cards and rule/case/blueprint indexes were retired.

Status: the three source files above are included in the package; 57 scene blueprints are part of `01_拍摄技巧总纲.md`. The other 43 analysis reports, the casebook HTML and the frame sequences stay in the source repository. The former `DR-*` ids (index aliases in the retired `rule-index.json`) are legacy-only; migrated plans keep them in `legacy_decisions` for history.

## 9. Source precedence

1. User's current explicit task instructions and supplied assets.
2. Current pinned dance motion library version and its direct action entry. For the drama route the equivalent authority is the vendored lapian corpus above, cited by `rule_id`.
3. Official H3 prompt-writing guide for syntax/field contracts.
4. The current relevant audio/video Skill and measured source data.
5. Production case studies and empirical heuristics.
6. General model knowledge only for gaps, clearly marked as inference.

When a case study conflicts with a newer user rule or the current action library, the newer authoritative instruction wins. Do not turn one case's 9:16, BPM, pose, lighting or camera move into a global default.

> **完整性状态（2026-12-04 更正）**：`references/source-library/dance-motion-chain-h3-Rev1.14.md`（约 636 KB）**已随包交付**——动作库原文可用，允许按 Rev.1.14 选链并写真实 `source_id`（如 `Rev1.14-A3`）。
>
> 但需区分三件事，不能用一个 `available` 概括：
> 1. **主动作库**：完整导入 ✅（上述文件）。
> 2. **D 系案例报告库**：Rev1.14 文件头标注当时仅首批 30/57 份完整报告入库，**并非全部**。
> 3. **当前任务条目**：使用前必须检索确认具体条目存在且完整（入态/分解/H3/来源齐全）。
>
> 完整性检查：主动作库文件缺失/版本不符 → 报告"动作知识库不完整"并降级为 `derived:<证据>`；具体条目缺失 → 明确告知用户该条不可检索，不得假称完整引用。

## 10. Tela execution engine (execution knowledge, not creative knowledge)

**Source:** `sfumato-ai/tela` — https://github.com/sfumato-ai/tela

**Pinned revision:** `06425f8` (release v0.4.26, `H3_VERSION 0.4.26`)

Files read: `README.md` (Getting Started, benchmarks, the "ComfyUI-Tela (Coming Soon)" section), `docs/cli.md` (Model Directory & Weights, the Ref2VA / NVFP4 recipe tables, "Persistent Server · `tela serve`", Core Flags, Environment Variables), `LICENSE`, `comfyui/README.md`, and the server, option-parsing and geometry code under `native/apps/h3/` and `native/src/engine/`.

Role: the engine facts behind the Tela lane — the four subcommands, model directory resolution, weight file names per precision scheme (NVFP4 for `sm_120`/`sm_121`, INT4 for `sm_86`/`sm_89`/`sm_120`/`sm_121`), the `/v1/*` HTTP contract, the `17k+5` frame grid and 32-pixel size grid, the exact 24 fps guide-video constraint, LoRA modes on pre-quantized checkpoints (`:branch` / `:ref`), and the licence terms.

Consumed by: `TELA_SETUP_GUIDE.md`, `skills/python-script-generator/references/tela-engine.md`, `templates/tela/profiles.json` (the single list of weight files, read by `tools/tela_env.py`).

Status: the facts above were read from the pinned revision. The sampling recipes in `templates/tela/*.json` are taken from the official documentation and have **not** been verified on a real GPU. Tela changes quickly: when a weight file name, flag or endpoint changes, update `templates/tela/profiles.json` and `tela-engine.md` together and record the new pinned revision here. Tela itself is never modified or vendored by this package.

