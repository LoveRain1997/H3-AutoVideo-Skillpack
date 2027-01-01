# Knowledge Source Index and Provenance

The rules in this Skillpack are organized from the following source materials. The version/source status matters: do not silently substitute a newer, older or incomplete copy.

> **路径基准**：本文件各条的 `Source` / `File` / `Repo/file` / `URL` 字段指向外部源仓库的相对路径或地址（如 `references/flows/*`、`references/guides/*` 属于源仓库，不在本仓库内）；只有明确写在 `Status` 或 `阅读导航` 中、且以 `references/` 开头的路径才相对本仓库根目录。查找本仓库可打开的文件请用 `KNOWLEDGE_INDEX.md` 或 `knowledge browse`。

> **阅读导航（2026-12-20 HR-00）**：本文件记录**来源与证据**；按层选择知识请看 `KNOWLEDGE_INDEX.md`（L0–L3 分层、required/selected/available/excluded 四态、优先级与文件入口）。L3 风格包/案例默认隔离，索引与正文分离；`history/source` 的存在不构成默认读取理由。

## 1. Canonical dance motion library

**Source:** `LoveRain1997/h3-prompt-journal`

**File:** `case-studies/2026-10-dance-motion-chain-library/dance-motion-chain-h3.md`

**Version:** Rev.1.14 · 2026-11-28

**Pinned commit:** `3b490b876e1bfac328fb086e6a58e9b8c70482a1`

**URL:**
https://github.com/LoveRain1997/h3-prompt-journal/blob/3b490b876e1bfac328fb086e6a58e9b8c70482a1/case-studies/2026-10-dance-motion-chain-library/dance-motion-chain-h3.md

Role: knowledge source for the composing AI (not a permission list): canonical action-chain catalog, action numbering, genre vocabularies, chain entry/exit, motion-chain mechanics, time-window integrity, choreography-density and rotation-count history (empirical data, non-binding), dance-camera synchronization, action archive format and finished references.

Status: 主动作库已随包完整交付于 `references/source-library/dance-motion-chain-h3-Rev1.14.md`（完整性边界见 §9）；按 Rev.1.14 检索并使用真实条目。D 系案例报告库仍按 §9 的覆盖说明区分，不把部分报告当作全量。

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

## 7A. Knowledge duties inside the dance director system (2026-12-09)

These sources are not a reading checklist; each has a job in the director's decisions. Read the original when designing the whole work; record what was actually used. Do not paste rule text or ids into H3 bodies.

| Source | Duty in the director system |
|---|---|
| Rev1.14 A/B/C/D/K | Body mechanics and movement material (understood in full when a library chain is adopted, adapted with a stated reason, or replaced by original movement) |
| Rev1.14 E | Camera discipline: lead time, release-beat footwork, pre-framing, cut points and transitions, in-shot level change, occlusion reveal, arc/zoom combination |
| Rev1.14 G | Technical Hero and movement peaks |
| Rev1.14 H | Complete H3 prompt and finished-work exemplars |
| Rev1.14 I | Physical camera positions and viewpoint geometry (25 viewpoint types) |
| Rev1.14 J | Pose, local movement and portrait-style shot design |
| 01 拍摄技巧总纲 (`research-archive/drama-lapian-research/`) | Director rules by intent: narrative, psychological, spatial and camera choices. Apply the mechanism, not the drama props or scenes — e.g. spatial narrative becomes the depth relation between performer and lens; psychological shot size becomes the changing visual distance between viewer and performer |
| 05 拉片案例书 (source repo only, not vendored) | Real cases for shot combination and directing decisions. **Not in this package**: read it from the source repository when needed and say so; never claim it was consulted when it was not |
| 025 白凤蒙尘 | Chain, local close-up, occlusion reveal, in-segment editing and segment hand-off; one movement (hair swing revealing the eyes) carrying dance, expression and camera transition at once |
| 011 宋韵身韵 | Hero ladder by different mechanisms, character-led camera, short camera responses and absolute static lock — advanced camera work is not constant movement |
| 028 月有亏时 | In-place dance, image lock, full body mechanics and choreography under spatial limits |
| 029 INDEX 音乐舞台剧 | Two-picture authority split, local landing relay, identity vs motion-start separation, close-frame reconstruction |

The four cases are not templates to splice. Each teaches a different directing capability; the director chooses, adapts and combines them for the current work. Case URLs are in section 7.

## 8. Director decision rules (shared by drama and dance)

**Source:** `LoveRain1997/h3-prompt-journal`, subdirectory `lapian-research/`

**URL:** https://github.com/LoveRain1997/h3-prompt-journal/tree/main/lapian-research

**Vendored unchanged (2026-12-04); archived 2026-12-07 to `research-archive/drama-lapian-research/` (out of the active references path, non-normative research evidence only):** `01_拍摄技巧总纲.md` (558 IF→THEN director rules in 11 intent groups, 57 scene blueprints, 36 supplementary rules), `视频分析报告/198文戏为什么耐看_拉片分析.md`, `视频分析报告/193韩立陆元镇深意_拉片分析.md`. Per-file SHA-256 is recorded in that folder's `README.md`.

Role: director knowledge shared by the drama route and the dance director system (section 7A) — blocking as narrative language, props and foreground as performance, axis semantics, lens and shot-size grammar, rhythm. It does not decide shots by itself: the director reads it with a concrete intent or open question and records what was adopted through technique_refs / decisions with line-level sources; the old decision cards and rule/case/blueprint indexes were retired.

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

**Pinned revision:** `06425f8` 基线（v0.4.26）；现行兼容范围与实测版本以 `skills/python-script-generator/references/tela-engine.md` 与 `templates/tela/profiles.json` 为准（v0.4.27 真机冒烟、v0.4.31 `resolve-ref2va` 实测，并覆盖 ≥0.4.36 多引导槽语义）

Files read: `README.md` (Getting Started, benchmarks, the "ComfyUI-Tela (Coming Soon)" section), `docs/cli.md` (Model Directory & Weights, the Ref2VA / NVFP4 recipe tables, "Persistent Server · `tela serve`", Core Flags, Environment Variables), `LICENSE`, `comfyui/README.md`, and the server, option-parsing and geometry code under `native/apps/h3/` and `native/src/engine/`.

Role: the engine facts behind the Tela lane — the four subcommands, model directory resolution, weight file names per precision scheme (NVFP4 for `sm_120`/`sm_121`, INT4 for `sm_86`/`sm_89`/`sm_120`/`sm_121`), the `/v1/*` HTTP contract, the `17k+5` frame grid and 32-pixel size grid, the exact 24 fps guide-video constraint, LoRA modes on pre-quantized checkpoints (INT8/BF16 `:fold`; INT4/NVFP4 `:branch` / `:ref`), and the licence terms.

Consumed by: `TELA_SETUP_GUIDE.md`, `skills/python-script-generator/references/tela-engine.md`, `templates/tela/profiles.json` (the single list of weight files, read by `tools/tela_env.py`).

Status: the facts above were read from the pinned revision. The sampling recipes in `templates/tela/*.json` come from the official documentation; the Ref2VA / FL2VA / 单图视频 / 续接 paths were smoke-tested on a real RTX 5080 (see `tela-engine.md` 末节实测表), the 651-frame single-pass ceiling and 30/60 s seams are still unmeasured. Tela changes quickly: when a weight file name, flag or endpoint changes, update `templates/tela/profiles.json` and `tela-engine.md` together and record the new pinned revision here. Tela itself is never modified or vendored by this package.

## 11. Weight-mode coverage and NVFP4 hardware boundary

**Source 1:** `MiniMax/MiniMax-H3` model card — https://www.modelscope.ai/models/MiniMax/MiniMax-H3 （2026-11-21 读取）

Read: the checkpoint table and input-mode table. Facts used: `H3-Base-FL2VA` covers `t2va` plus first-frame / last-frame / both-frame generation (0, 1 or 2 input images), i.e. T2VA / I2VA / L2VA / FL2VA; `H3-Base-Ref2VA` covers `ref2va` (≤9 images, ≤3 video clips, ≤3 audio clips, 12 files total). A fused `fl2va + ref2va` trunk therefore serves all five modes with one checkpoint.

Consumed by: `templates/tela/profiles.json` (`local_inventory` note, `profiles.int8` label/quant_note), `skills/python-script-generator/references/tela-engine.md` §默认权重.

Boundary: this proves the two partitions' task coverage and that a merged trunk carries both; it does **not** prove per-mode quality or VRAM on this machine. Report measured figures only from local runs.

**Source 2:** NVIDIA — "Introducing NVFP4 for Efficient and Accurate Low-Precision Inference" — https://developer.nvidia.com/blog/introducing-nvfp4-for-efficient-and-accurate-low-precision-inference/ ；platform table in TensorRT Edge-LLM docs — https://nvidia.github.io/TensorRT-Edge-LLM/0.6.0/developer_guide/getting-started/supported-models.html （2026-12-09 读取）

Facts used: NVFP4 is introduced with the Blackwell architecture and its real kernels require Blackwell-class FP4 tensor cores; the platform table marks NVFP4 as `SM100+ (Blackwell and newer)` while FP16/INT4 work on all CUDA platforms and FP8 needs `SM89+`. So RTX 40 series (`sm_89`) and AMD (no CUDA compute capability) cannot run NVFP4 and use plain INT8 instead.

Consumed by: `templates/tela/profiles.json` (`runtime_compatibility.NVFP4`, `resolver.never_auto_note`, `vram_guidance._nvfp4_optional`), `TELA_SETUP_GUIDE.md` 权重表, `tools/tela_env.py` 的 `requires_cc` 判定与 `tests/test_tela_env.py` 的 16GB / 40 系 / AMD 用例.

**Source 3:** `jfar-z/MiniMax-H3-FL2VA-Ref2VA-Hybrid-NVFP4` — https://huggingface.co/jfar-z/MiniMax-H3-FL2VA-Ref2VA-Hybrid-NVFP4 （2026-12-09 读取）

Read: model card, file table, merge method, validation status. Facts used: `minimax_h3_hybrid_fl2va_ref2va_b25-49_nvfp4.safetensors` is 12,528,636,800 bytes, sha256 `ddd194e1675d53e51f96c3e0c9cda75b0108ad2b62a035eab9be06214236e7d7`; it keeps the FL2VA NVFP4 base and replaces the AdaLN projection weight/bias of blocks 25–49 with the Ref2VA tensors (50 replaced tensors, 1,082 FL2VA tensors retained, all 200 NVFP4 layers untouched); the publisher validated both Ref2VA reference-conditioning and FL2VA first/last-frame paths in ComfyUI with video+audio output.

Consumed by: `templates/tela/profiles.json` (`profiles.nvfp4_hybrid`，仅留作历史来源，`auto_select=false`)、`TELA_SETUP_GUIDE.md` §1 的“不可用”条目、`skills/python-script-generator/references/tela-engine.md` §ComfyUI 打包 NVFP4 验证状态.

Boundary: community experimental tensor-selection merge, not an official MiniMax release; validation is four cases at fixed seeds, so it does **not** establish that NVFP4 quality beats INT8. It was validated in **ComfyUI**, not in Tela. Tela 0.5.4 拒绝加载：`comfy_quant` 为 `{"format":"nvfp4"}`、`weight_scale` 是 CUTLASS 128x4 swizzled 布局，Tela 只接受线性 ModelOpt scale，报 `unsupported ComfyUI NVFP4 checkpoint`。因此它只能作 ComfyUI 用途与历史来源，不能作为 Tela 默认；Tela 侧 NVFP4 默认改用原生 `minimax-h3-ref2va-nvfp4`。


## Human performance and micro-expression library

**Source:** B站艾橘溪《AI微表情控制+MinimaxH3》workflow JSON, supplied by the user 2026-12-10.
**Local file:** `references/human-performance-expression-library.md`
**Role:** shared performance language for dance choreography and drama directing. The 15 original micro-expression entries are preserved verbatim from the workflow's `PrimitiveStringMultiline` nodes 54–74; director translations and cases are additions that never replace the source text. Consumed on demand when a task involves facial close-ups, emotional performance, subtext or dancer expression; never a machine keyword gate.

## Film directing judgment layer

**Source:** `tomatoparkdao/omniailab-ai-director` — https://github.com/tomatoparkdao/omniailab-ai-director

**Pinned commit:** `5b75e76a9cf5ddb450be41153b1ebb09d90108b0` (OmniAiLab AI Director v2.4.0; author OmniAiLab, developer Mochiball)

**Local file:** `references/film-directing-knowledge/README.md`（索引）

**Cards:**
- `DIRECTING.md` — P0A/P1 全片判断：Spine、戏剧块、支点、类型合同、视点与形式、导演声明
- `GLOSSARY.md` — 术语操作表：术语名、定义指向、本包落点
- `BLOCKING.md` — 短剧空间调度与舞蹈空间关系：场景基线、关系线、遮挡、位移触发
- `ACTING.md` — 表演与情绪导演：目标、障碍、动作、调整、潜文本与舞蹈表情
- `CAMERA-EDIT-SOUND.md` — 摄影/光线/剪辑/声音联合设计：镜头家族、视觉分句、切点、声音桥与 H3 落点
- `DANCE-SPACE.md` — 舞句空间谱：进入/离开区域、朝向、路径、支撑、搭档关系、镜头关系
- `ASSET-STATES.md` — 身份/稳定状态/运行时状态/世界资产四层，防止换装新建 Subject
- `COMPOSITION.md` — L2（`L2.cinematic_composition` / 部分 `L2.front_mid_back_negative_space`）：电影级构图——视觉中心与层级、非对称视觉平衡、多层框景、尺度反差、叙事负空间、动态几何构图、不完整对称与光影构图
- `VISUAL-NARRATIVE.md` — L2（`L2.visual_motif` / `L2.visual_scale_progression` / `L2.color_narrative`）：视觉母题的建立→变奏→回收、跨镜头视觉尺度控制、跨镜头色彩叙事

**Role:** 术语名、概念指向与导演判断线索来自该源；本包只做操作化改写，保留适用业务、条件、例外与 H3 字段落点，不整表搬运原文，不引入 CINEDANCE 16 段结构、Seedance 固定提示词、米制坐标/固定距离或生成后 AI 视频质检。该层不新增 JSON、Gate 或第二套工作流，最终权威仍是 `drama-plan.json` / `dance-composition.json` / `storyboard.json` 与 H3 提示词。

**License boundary:** 源仓库根为 MIT `LICENSE`，但 `VERSION` 与部分文件末尾另有“未经授权禁止复制、传播或二次分发”的声明。两种声明如何适用尚未由源方书面澄清；在澄清前，本包只保留术语名、短概念指向与来源链接，不复制整章、整表或大段原文。若未来引入大段原文，必须单独确认授权并在文件头保留完整版权与许可声明。

## Film directing judgment layer — lighting reveal supplement

**Source:** 用户提供的“光影揭示与剪影反差”导演视觉语言知识（2026-12-28；含用户对参考片段的亮场/暗场信息对比分析、术语体系与反误教边界）。

补充来源（2026-12-29）：用户提供的 H3 SEG01-B 0.2MP 暗场验证提示词及后续反馈。§5 保留摄影、实心剪影与空间光源的英文节选。仅暗部效果获认可。

补充来源（2026-12-30）：圣诞舞厅双人暗场舞蹈项目的暗场提示词与成片验收（如 SEG01-J02）。§5 收录项目验收的“真实逆光无衣人体轮廓”写法：真实逆光遮光形成无服装体积的人体轮廓，只保留头饰、鞋型与鞋跟，以及释放服装权责、首帧重绘和双人区分做法。验收范围限该项目的暗场镜头效果，不扩称为跨题材或全部动作质量验证。

**Local file:**
- `references/film-directing-knowledge/LIGHTING-REVEAL.md` — L2（`L2.lighting_reveal`）：按 §0 区分写实逆光无衣人体轮廓、保留服装暗影与实心剪影，给出切换时机、首帧衔接与硬切做法；实心剪影按硬切＋重绘首帧＋分任务＋时间轴卡点实现，另含术语边界、暗场原句、项目验收的无衣人体轮廓写法、保留服装暗影候选与未验证边界。
- `references/film-directing-knowledge/SLOW-SONG-ACCENTS.md` — L2（`L2.slow_rhythm_accents`）：慢歌不匀速摆拍；动作/停顿/运镜/剪辑四类卡点、慢起快收、动静反差、局部/延迟/反拍、BPM 网格与真实重音边界、音乐层映射、卡点 LoRA 动作阶段词。
- `references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` — L2（`L2.damped_kinetic_choreography`）：动态摄影、运动动力学与时间编舞（重构为 01 专业认知 / 02 技法知识 / 03 创作方法 / 04 H3 实证知识与完整提示词库 / 05 创作诊断五部分，阻尼与停驻降为可选技法）；实证部分逐字恢复自 `BENCH_MOTION_15S_6SHOT` 实际运行脚本 `motion_benchmark_shots.py` 与 `prompt.txt` 拼接出的 A–F 六组完整提交提示词（含共同 STYLE 前缀、完整 TIME/ACTION/CAMERA 与实验尾句，含 D 未达预期案例与 F 未充分实现的 CAMERA 段），记录统一模型/LoRA/采样配置、实测可见效果、未实现部分与真人/跨题材迁移方法；另含 2026-12-31 对 8.02s 参考视频的抽帧观察原则（未做光流测量）。组合效果不等于单关键词因果，亚秒级控制尚未测试。
- `references/film-directing-knowledge/CHOREOCINEMATOGRAPHY.md` — L2（`L2.choreocinematography`）：主体近距与选择性人体构图、动态构图、摄影机围绕舞者的运动短语与密度控制、舞蹈设计不止姿态串、音乐同步不止时间戳、失败模式诊断与启发式导演自检；用于舞蹈 MV 每镜全身+重复推拉环绕+拍点硬切、镜头远离舞蹈或画面像动作记录的问题。来自专业 MV/舞蹈影像通用导演方法与用户导演笔记整理，属判断层知识，未做 H3 出片 A/B 验证，不设景别/运镜/切点配额。

**Role:** 判断层，只写进现有 `art-direction` / `dance-composition` / `storyboard` 与 H3 提示词，不新增 Schema、Gate、JSON 或固定灯光模板；同一人物在亮暗场保持身份、比例、姿态与空间关系连续。保留服装暗影时服装连续；明确选择“真实逆光无衣人体轮廓”时，暗场释放服装体积、只保留头饰、鞋型与鞋跟，属于导演显式选择的轮廓目标，不是亮场换装或衣料透明，也不默认套用到所有暗场。

## Film directing judgment layer — action / VFX supplement

**Source:** 用户提供的武打/特效/特摄参考提示词与实战复盘（水墨武侠 8 段、重型机甲特摄 8 段、魔导战斗 12 条避坑）。

**Local files:**
- `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` — L2（`L2.combat_melee`）：六阶段攻防链、Hit & Run 连续攻防循环、八类动作（适用/前置/执行/结束/摄影/失败）、兵器实体登记、机甲拓扑与战损继承
- `references/film-directing-knowledge/VFX-DIRECTING.md` — L2（`L2.vfx_directing`，专业分支 `L2.mobile_casting` / `L2.multi_stage_energy` / `L2.visual_scale_escalation`）：六层特效、动作阶段因果、世界规则优先、遮挡可读性、冲击帧/顿帧/变速请求边界、声音派生
- `references/style-packs/ink-wash-wuxia.md`、`references/style-packs/heavy-mecha-tokusatsu.md`、`references/style-packs/magitek-fantasy.md`、`references/style-packs/cosmic-horror.md` — **L3 风格包，默认隔离**（须项目 `knowledge_policy.select` 显式选择，索引见 `references/style-packs/INDEX.md`）；`cosmic-horror.md` 收录克苏鲁与超现实八种演出机制（空间/时间/尺度/因果/认知异常、现实侵蚀、假性恢复、理性抵抗），恐怖来自世界而非人物被怪物化

- `references/source-library/action-vfx-reference-patterns.md` — **L3 案例，默认隔离**（来源案例与需按现行规则改写的写法对照，索引见 `references/source-library/INDEX.md`）

**Hit & Run 归属（2026-12-20）**：通用技法分别归入 L2 条目（`L2.high_speed_camera`、`L2.explosive_momentum`、`L2.moving_hero`、`L2.emotional_montage`、`L2.visual_scale_progression` / `L2.visual_scale_escalation`、`L2.front_mid_back_negative_space`、`L2.cinematic_composition`、`L2.combat_melee`、`L2.mobile_casting`、`L2.multi_stage_energy`）；原始案例专属元素（月轮/新月/金色法阵、墓园/魔女/巨兽、非欧几何/认知侵蚀）归入 L3 条目：原始案例 `L3.hit_and_run_case` **未随包**（只在用户提供该案例并明确要求借鉴时使用）；克苏鲁/超现实演出机制收录于 `L3.cosmic_horror`（`cosmic-horror.md`，默认隔离，须项目显式选择）。不得从通用技法反推，也不可让通用技法任务被迫读取整个案例或风格包。

**Evidence:** `user_provided_reference_prompt_unverified`。案例中的导演层数字（焦段、角度、速度倍率、帧级顿帧/冲击帧）与夸张形容词不照抄进 H3 正文；不是现行语法规范或真实出片证据。**Role:** 判断层，写进现有 `drama-plan-v2` 的 `combat_events` / `vfx_events` / `blocking.prop_states`，不新增母稿、门禁或机甲资产库。

## Prompt corpus — 巨神高达 target-level index

**Source:** 用户提供的《巨神高达_提取》飞书导出包（镜头索引表、提示词数据 JSON、4 组专项 TXT、59 条成片镜头、26 张图片）；原始文件与全文留在用户空间，不提交进本仓库。

**Local files:**
- `references/source-library/jushen-gaoda-case-index.md` — 63 条 Ref2VA 提示词的机制索引：全局 Look Block、参考清障、尺度/数量锁、逐镜标签块、镜内时间码、受击/环境账本、六章与四专项机制及反例
- `skills/h3-multimodal-prompt/references/blockbuster-density.md` — 可迁移的高密度电影级提示词写法（骨架、规则、自检与反模式）

**Evidence:** `user_provided_epic_prompt_corpus_unverified`。未做受控渲染对照；语料中的焦段/占比/帧级数值是特定构图与导演速记，不是通用约束，不全局禁止 BGM，不承诺精确帧级。**Role:** 写着水平指引与独立评审检查项，不新增母稿、门禁或脚本规则。

## 12. Chinese novel workflow (chapter state and delivery)

**Source:** `PenglongHuang/chinese-novelist-skill` — https://github.com/PenglongHuang/chinese-novelist-skill

**Pinned commit:** `15b6100ceb38b0cda3c0b8fc8934fa68da520cc7` (v2.4.0, 2026-12-04)

**License:** MIT, Copyright (c) 2026 PenglongHuang.

**Read:** `SKILL.md`, `references/flows/chapter-state.md`, `references/flows/chapter-checklist.md`, `references/flows/phase2-planning.md`, `references/flows/phase3-writing.md`, `references/flows/phase4-validation.md`, `references/guides/dialogue-writing.md`, `references/guides/chapter-template.md`, `references/guides/summary-template.md`, and the outline/character guides.

**Role:** operational writing discipline, not a second story system. Absorbed into `references/narrative/novel-project-state.md` and `references/narrative/screenplay-delivery.md`: project state ledger, chapter summary as event-and-consequence (not “relationship got more complex”), pre-write reading order that ends on prose voice, number/fact consistency, known/misbelief information boundaries, chapter completion gates, retcon impact review, honest delivery level, and the rule that an outline must not masquerade as a finished manuscript.

**Boundary:** no Node scripts, JSON writing plan, visual workbench, fixed per-chapter word count, fixed hook law, or parallel-writing state machine were imported. H3 keeps its own Markdown workspace and existing Canon; the source's 3000-word default and “every chapter needs a hook” rule are explicitly not adopted. Literary quality remains an AI-editor and independent-review judgment, never a keyword or word-count gate.

**Consumed by:** `skills/story-developer/SKILL.md`, `references/narrative/novel-writing.md`, `references/narrative/novel-project-state.md`, `references/narrative/screenplay-writing.md`, `references/narrative/screenplay-delivery.md`, `references/narrative/story-regression-cases.md`.
