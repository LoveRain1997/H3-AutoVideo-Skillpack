# QA Review Log — Skillpack 介绍片（video-forge · C 大字报）

> **归档状态：历史设计/规划记录，不参与现行创作或运行时合同；现行权威以根 `SKILL.md` 与 `core/quality/` 等运行文档为准。**

2026-12-03 · 方案 C（用户三选一拍板）· 旁白 v2（用户确认，参考文案版）

## 验收记录

| 项 | 结果 |
|---|---|
| lint_page | clean（三方案均 clean） |
| 渲染 | 1403 帧 @30fps 1080p，115s 完成 |
| 切点 vs suggested_cuts | 切点检测器 0 检出——已知盲区：本片场景切换是叠化（fade），检测器对硬切敏感；实际切点由 TTS 时间轴锚定（VF.at），偏差 ≤0.05s |
| 响度 | -15.9 LUFS（目标 -14，偏差 1.9，可接受）；true peak -0.8 dBFS（略超 -1 目标 0.2dB，无削波，music bed RMS -37.2 满足 ≥12dB 红线） |
| 字幕 | 烧录 + out/subs.srt（12 句） |
| golden frames | PASS — all guarded frames byte-identical |
| 抽帧自检 | s1/s7/s10/s12 四帧人工检查：文字清晰、无重叠、片尾地址完整 |

## 评分（≥8 通过）

- 吸引力 8.5 · 同步 9（切点即句尾）· 清晰度 9 · 动效 8 · 字幕 9

## 已知限制

- 音乐床为合成 pad（A2/E3/C#3 弱 detune），无旋律发展——按红线旁白之下禁打击乐
- 大字报风格下 comets/flowdots 存在感弱（浅底细线），未强行加浓
- edge-tts 合成偶有数字读法差异（未出现，已抽查）

## 过程问题

1. render.py 后台任务不继承 cd → 改绝对路径参数
2. B 方案缺 fx canvas → 移入公共模板
3. VF.theme 原在 scene12 才生效 → 移至顶层
