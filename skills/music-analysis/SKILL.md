---
name: music-analysis
description: Measure actual audio, align lyrics, analyze phrase and rhythm structure, and derive legal segment audio without inventing tempo or cutting lyrics.
---

# 音乐证据与歌词切分

## 阶段执行卡

1. 一句话先做综合构思。用现有创作委托说明观众体验、首尾、动作动机、镜头限制、时长、人声与画面的关系。美术可并行设计人物、环境和构图。已有母带直接听，原创委托交音乐导演按动作重音、歌词意象和呼吸空间写歌并试听选版。用户已给细时间轴就用它约束音乐，普通一句话则让实曲带出舞句。无音频时只试排，区分用户指定时间和待实听假设；明确无音乐可按表演时钟完成。
2. 先完整聆听整曲、读取用户歌词/SRT，再用实际音频测量 BPM、首拍、onset、乐句、能量、高潮、留白、鼓点和歌词事件。区分实测、估计、未测得；歌词时间不可靠时明确标记，不用假对齐替代。
3. 有歌词需要切片时优先用户校对时间轴；按原文与本地工具对齐，ASR 草稿未经校对不实切。切点首先不切断唱句，再贴近气口、节拍与实际引擎窗口；不机械等长。
4. 用 `task advance` 的设计事务提交完整的 `artifacts.music_analysis`，当前切片清单的路径和指纹由编译器补齐。换母带或切点后先实听复核受影响的乐段与乐句，再提交新分析。普通推进不会刷新旧分析。
5. 音乐理解、歌词事件与实测节拍交给整舞导演；`task/music-analysis.json` 记录整体音乐结构，`cuts_manifest.json` 是脚本产生的时间事实与预切音频映射，不是音乐创作替代品。分析不只输出 BPM/鼓点表：段落、乐句、配器、动态、留白与重复都要作为导演可解释的音乐事实保留；如何把音乐事件转成表演/摄影/剪辑决定见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md) §2，不在分析层建立“拍点→切镜”映射。
6. 使用现有 audio-lyric-splitter 工具，保证源/段局部时间、beats/lyric_events、audio_file 和实际时长一致。每段预切音乐作为完整音轨，H3 正文不重复原曲偏移。切段规格以已确定的实际业务 profile 为准。
7. 舞蹈终审按原始母带指纹、切片区间及解码音轨核对交付。局部变速只说明声轨对应，回退仅作预览。经授权看片时，连看变速前后与相邻 Job，按重音核对落脚、甩臂峰值、旋转、停顿和接缝，若跳帧或动作变僵先回原片对照。没有画面依据则保留未验证。
8. 写词时对照 Job 的 music_window。grid_s 是推算拍网，onsets_s 是混音起音候选（秒、相对强度），两者都不能证明鼓种、强拍或情绪。phrases 读乐句，vocal_lines 读实唱范围，跨窗口的同一句只续接，口型仍按选定的 singing_cues。用长线承载旋律，选择哪些鼓点触发、延迟或留白；歌词影响目光、表演和动作意图，别逐字逐鼓配手势。实听不合时先调可变项，再定稿编舞、机位与 H3 提示词。

## 源音乐分析与目标母带分析

- **分开取证**：多源翻拍或融合时，源曲（要翻唱或引用的原曲）与目标母带（决定成片节奏的新作品）各自测量，不把源曲的 BPM、首拍、乐句、段落或能量套到目标作品上；两套结果分别归属“源时间轴”与“母带时间轴”（分工与策略见 `skills/music-director/SKILL.md`「多源翻拍：先定音乐策略与时间轴」）。源视频的音轨也只算源证据，不等于母带。
- **三类信息不混淆**：算法测量（BPM、onset、能量、歌词对齐，须带方法与可信度）、AI 听辨（配器、鼓种、情绪、段落功能，是判断不是测量）、导演推断（为什么用这个事件、对应什么动作或镜头）分别标注。BPM 自动估算含半倍速/倍速歧义，标 ESTIMATED；没有测得就不写。
- **只给事实，不给定映射**：分析层输出事件时间与可解释的音乐事实，不建立“事件 → 切镜/动作”的固定对应；对应关系归导演（见 `core/quality/mv-directing.md` §2）。取证方法与信号边界见根 `references/music-evidence-and-onset.md`。
- 生成后对 Job 做的 DTW/事件局部校准是对运行时偏差的修正，不是音乐分析，也不回写母带时间轴。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/audio-evidence.md](references/audio-evidence.md) | 音乐任务、歌词对齐、节拍和重音取证 |
| [references/segmentation.md](references/segmentation.md) | 时间纪律、切分、鼓点、编舞映射与工具 |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## DICI 能力接口

`creative.music_analysis` · 输入 `audio` · 输出 `music_analysis` · 不拥有镜头设计、模型路线选择。导演通过能力请求调用，不按脚本名点名；BPM/节拍/歌词事件是供编舞、镜头和提示词消费的创作事实，不是执行配置。

需先作曲时读 `skills/music-director/SKILL.md`（音乐导演）及其适配卡 `references/ace-music.md`；已有音乐只要分析时只调用本 Skill，不触发音乐导演重新生成。`audio music-source --target dance` 复用同一分析器并输出绑定源 SHA 的实测分析，作为继续核对全曲的输入；自动 BPM 是带半倍速/倍速候选的估算值，不当作绝对事实。
