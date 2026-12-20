# 成片审查：先看真实帧，再谈导演质量

成片审核同时关注艺术与合理性：将实际可观察结果与用户要求、原始视觉权威、授权状态变化、导演目标、动作/剧情/剪辑连续性对照。明确区分设计错误、提示词冲突、资产或选型问题、实际模型漂移；未观察的画面/声音不作视觉通过结论，不强制增加识图或逐帧审核。

**它不是什么**：不是提示词正则、不是 JSON 结构检查、不是 G1/G2/G3 的替代品。
**它是什么**：把成片里可复核的事实抽出来，提供技术事实与可选人工诊断证据，不要求 AI 识图。

## 何时跑

1. `runner/run_all.py` 合并出 `output/merged.mp4`（或任意单段产物）之后；
2. 交付用户之前；
3. 用户说「看看成片」「检查字幕」「为什么脸崩了/动作断了」时，先跑它，不凭提示词猜。

## 命令

```powershell
# 成片证据绑定当前导演意图与母稿指纹（最终验收必须带 --project --route）
python tools/film_review.py output/merged.mp4 --out review --project . --route drama
# 有硬字幕要求时
python tools/film_review.py output/merged.mp4 --out review --project . --route drama --expect-subtitles
# 或统一入口
python scripts/h3av.py film-review output/merged.mp4 --out review --project . --route drama
```

`--director-intent <文件>` 可传 `director-intent-resolution/v1` 或 `director-intent/v1`；脚本会重算指纹并拒绝伪造或字段被改的解析结果。带 `--project` 时还会与当前母稿解析出的意图指纹比对，过期结果直接拒绝；最终阶段（`check --stage final`）要求 `review/film-review.json` 的 `director_intent_binding.state` 为 `VERIFIED_AGAINST_MASTER` 且指纹与当前母稿一致。

## 产物

| 文件 | 用途 |
|---|---|
| `review/film-review.json` | 时长、分辨率、fps、音频、切点、字幕流、告警、硬错误 |
| `review/contact-sheet.jpg` | 可选人工联系表，最多9格 |
| `review/subtitle-band.jpg` | 底部 30% 字幕带；烧录字幕只能靠它看字号、换行、遮挡、出画 |
| `review/subtitles.srt` | 容器内字幕（若有）；可继续查行宽、CPS、重叠、时长 |
| `review/film-review.md` | 给导演 AI 的审查清单与机检结果 |

## 成片分章镜头索引板（可选交付物，复盘用）

`storyboard_preview.py pack` 的预演宫格是**纯图无文字**的生成参考；成片之后若要给用户/团队一张「每格是真实成片截图 + 镜头号 + 镜头名 + 时间码 + 源 take + 章标题 + 页码」的分章索引板（每章 1–N 页，每页默认 12 格、4 列），用独立工具 `tools/shot_index_board.py`：

```bash
python tools/shot_index_board.py --project P --index P/task/shot-index.json --out-dir P/review/shot-index
```

索引 JSON 的 schema 是 `shot-index/v1`：`title` + `chapters[{title, shots[]}]`，每个镜头必须给 `no`（镜头号）与 `name`（镜头名），画面来源二选一：`frame_file`（真实成片截图路径）或 `file`（成片/片段视频）+ `time`（秒）或 `timecode`（`MM:SS` / `HH:MM:SS`，由 ffmpeg 抽帧）；`source_take` 写源 take 名，作为该格元数据一并印在板上并写进 `board.json`（`shot-index-board/v1`，含每页文件哈希与逐格 `frame_sha256`）。本工具只产出复盘索引：不写 `reference-map` / `project.json` / 首帧，不进入模型输入，也不替代预演 `pack` / `approve`。索引里的镜头号、镜头名、时间码、源 take 必须是真实成片事实，不编造。

## 判定纪律

- **没有实际人工视觉验收，不得写「视觉通过」；技术交付不依赖 AI 看图。** 机检 0 error 只代表文件可读、字幕结构没硬错。
- 身份漂移、手部畸形、肢体断裂、服装跳变、道具消失、越轴、动作断点、口型不齐，必须写具体帧/时间段与改成什么，不写「整体不错」。
- 可选人工字幕核对：是否压脸、出画、被裁、字号过小、一行太长、断词、错别字、与口型/人声错位。
- 实际音频未听验时标未验证；可选人工核对：人声是否可懂、音乐是否盖人声、口型是否对。
- 技术告警不是艺术结论；艺术结论也不能推翻技术硬错误（无音频、时长为 0、文件不可解码）。

## 边界

- 本工具不做 OCR。烧录字幕用 `subtitle-band.jpg` 可选人工目视；需要逐字校对时另走 OCR 流程。
- 本工具不判断「演得好不好」；它只保证审查有真实证据。
- 旧 G1/G2/G3 继续管设计、提示词完整性、段间文本矛盾；成片审查必须另跑本工具。

## 运行时参考与实际接缝

普通任务不要求 AI 打开任何生成图、接触表或视频逐帧识别。默认 film-review 只提取技术事实；用户需要人工查看时可加 --export-visual-evidence（最多9格），或显式 film-review seam。视觉与听觉没有实际人工证据时如实 NOT_RUN/UNVERIFIED，不宣称成片视觉通过。不要为了完成任务找其他视觉 AI。

运行时参考由导演预选源 Job 本地时间点，Python/FFmpeg 自动合成最多9格的普通软参考并直接传入模型。源视频完成、哈希、真实时间范围、截图解码及输入绑定仍是硬事实检查。删除 Runner 的 accepted 视觉前置条件；原 review_source/source_review_required 仅旧记录兼容，不阻断执行。即使原生帧控制也不要求 AI 识图，其实际效果仍未验证。显式用户要求人工确认的项目须尊重该要求，不能自动宣称已确认。

可选人工接缝诊断：h3av film-review seam --project P --job S02，或 --job all。只有用户提供真实观察依据，才可记录 --record-source 或 --record-seam；AI 不自动查看图片、不替用户填 accepted。审核截图不自动进入生成输入。

## 用户明确要求的源视频确认（默认关闭）

仅当用户明确要求“先看上一段再继续”时，导演在目标 Job 的 `continuity_anchor.require_user_source_confirmation` 写 true。普通软参考、原生关键帧及 AddGuide 均不自动启用。Build 将其编译到现有连续性清单，Runner 在目标段提交前核对真实源视频、计划与参考清单的哈希和用户确认记录；没有或已过期则明确停止，保留已生成源段，可续跑。先运行 `python scripts/h3av.py film-review seam --project P --job S02`，用户实际查看源视频后，按真实确认记录执行 `python scripts/h3av.py film-review seam --project P --job S02 --confirm-source <source_sha256> --reason "<用户确认依据>"`。该本地记录不是身份认证或视觉识别结果；AI 不得自行编造确认。源视频或计划/绑定变化后须重新确认。旧 review_source、普通 accepted 或技术 PASS 均不能替代。

技术报告新鲜度：`python scripts/h3av.py film-review verify <实际视频> --receipt review/film-review.json`，返回 CURRENT（0）、STALE（1）、NOT_RUN（3）；CURRENT 仅代表对应视频字节，不是视觉验收。

## 短剧返修分流
看原片后在现有评审理由中写 Job、时间码、事实、影响、归因和处置。先对比垫图、导演计划、提示词、实际参数和出片，定位最早错误。正常素材 KEEP，头尾局部缺陷 TRIM，可调色或修声 REPAIR，有代价但不伤剧情 RETAKE_OPTIONAL，关键身份或因果不可修复 RETAKE_REQUIRED，可借反应镜与声桥规避 EDIT_AROUND。仅建议重拍可说明取舍后豁免。技术告警不足以判艺术失败，重复套路须有具体证据且仅作建议。记录保留、待修、待重拍或待复核，修后复看切点。剪辑决策见 USAGE.md。
