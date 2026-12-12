# 成片审查：先看真实帧，再谈导演质量

**它不是什么**：不是提示词正则、不是 JSON 结构检查、不是 G1/G2/G3 的替代品。
**它是什么**：把成片里可复核的事实抽出来，强制导演 AI 看真实帧、真实切点、真实字幕带，
再写艺术判断。

## 何时跑

1. `runner/run_all.py` 合并出 `output/merged.mp4`（或任意单段产物）之后；
2. 交付用户之前；
3. 用户说「看看成片」「检查字幕」「为什么脸崩了/动作断了」时，先跑它，不凭提示词猜。

## 命令

```powershell
python tools/film_review.py output/merged.mp4 --out review
# 有硬字幕要求时
python tools/film_review.py output/merged.mp4 --out review --expect-subtitles
# 或统一入口
python scripts/h3av.py film-review output/merged.mp4 --out review
```

## 产物

| 文件 | 用途 |
|---|---|
| `review/film-review.json` | 时长、分辨率、fps、音频、切点、字幕流、告警、硬错误 |
| `review/contact-sheet.jpg` | 均匀抽帧联系表，先看身份/肢体/服装/道具漂移 |
| `review/subtitle-band.jpg` | 底部 30% 字幕带；烧录字幕只能靠它看字号、换行、遮挡、出画 |
| `review/subtitles.srt` | 容器内字幕（若有）；可继续查行宽、CPS、重叠、时长 |
| `review/film-review.md` | 给导演 AI 的审查清单与机检结果 |

## 判定纪律

- **没有看 `contact-sheet.jpg` / `subtitle-band.jpg`，不得写「成片通过」。** 机检 0 error 只代表文件可读、字幕结构没硬错。
- 身份漂移、手部畸形、肢体断裂、服装跳变、道具消失、越轴、动作断点、口型不齐，必须写具体帧/时间段与改成什么，不写「整体不错」。
- 字幕必须看：是否压脸、出画、被裁、字号过小、一行太长、断词、错别字、与口型/人声错位。
- 音频必须听：人声是否可懂、音乐是否盖人声、口型是否对。
- 技术告警不是艺术结论；艺术结论也不能推翻技术硬错误（无音频、时长为 0、文件不可解码）。

## 边界

- 本工具不做 OCR。烧录字幕用 `subtitle-band.jpg` 人工/AI 目视；需要逐字校对时另走 OCR 流程。
- 本工具不判断「演得好不好」；它只保证审查有真实证据。
- 旧 G1/G2/G3 继续管设计、提示词完整性、段间文本矛盾；成片审查必须另跑本工具。
