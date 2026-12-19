---
name: music-analysis
description: Measure actual audio, align lyrics, analyze phrase and rhythm structure, and derive legal segment audio without inventing tempo or cutting lyrics.
---

# 音乐证据与歌词切分

## 阶段执行卡

1. 有真实音乐才做分析；无音频直接标 unavailable，文本节奏由导演设计，不虚构 BPM/首拍/歌词/Audio 标签。参考视频只取证，默认不切源。
2. 先完整聆听整曲、读取用户歌词/SRT，再用实际音频测量 BPM、首拍、onset、乐句、能量、高潮、留白、鼓点和歌词事件。区分实测、估计、未测得；歌词时间不可靠时明确标记，不用假对齐替代。
3. 有歌词需要切片时优先用户校对时间轴；按原文与本地工具对齐，ASR 草稿未经校对不实切。切点首先不切断唱句，再贴近气口、节拍与实际引擎窗口；不机械等长。
4. 音乐理解、歌词事件与实测节拍交给整舞导演；task/music-analysis.json 记录整体音乐结构，cuts_manifest.json 是脚本产生的时间事实与预切音频映射，不是音乐创作替代品。
5. 使用现有 audio-lyric-splitter 工具，保证源/段局部时间、beats/lyric_events、audio_file 和实际时长一致。每段预切音乐作为完整音轨，H3 正文不重复原曲偏移。切段规格以已确定的实际业务 profile 为准。
6. 不新增独立 BPM 猜测器或强制对口型规则。导演按全曲意图选择实际音乐动作事件，脚本只核对时间、引用及音频事实。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/audio-evidence.md](references/audio-evidence.md) | 音乐任务、歌词对齐、节拍和重音取证 |
| [references/segmentation.md](references/segmentation.md) | 时间纪律、切分、鼓点、编舞映射与工具 |

先读核心执行卡，再读实际任务适用原文。已有视频工程用 `reading plan --project P --stage design` 和 `reading page --project P --stage design --path PATH --outline` 查原文。 未建工程时可直接打开上表文件。核心卡不是完整专业知识；当前视频路线按阶段登记来源、按需读取适用原文；不再支持旧全文回执。与现行根入口和真实合同冲突的旧示例不具新权威。

## DICI 能力接口

`creative.music_analysis` · 输入 `audio` · 输出 `music_analysis` · 不拥有镜头设计、模型路线选择。导演通过能力请求调用，不按脚本名点名；BPM/节拍/歌词事件是供编舞、镜头和提示词消费的创作事实，不是执行配置。

需先作曲时读 `skills/music-director/SKILL.md`（音乐导演）及其适配卡 `references/ace-music.md`；已有音乐只要分析时只调用本 Skill，不触发音乐导演重新生成。`audio music-source --target dance` 复用同一分析器并输出绑定源 SHA 的实测分析，作为继续核对全曲的输入；自动 BPM 是带半倍速/倍速候选的估算值，不当作绝对事实。
