# Brief — H3-AutoVideo-Skillpack 介绍片（video-forge 版）

> **归档状态：历史设计/规划记录，不参与现行创作或运行时合同；现行权威以根 `SKILL.md` 与 `core/quality/` 等运行文档为准。**

- 画幅：1920×1080 · fps 30 · 总长 46.77s（= 最后一句旁白结束 45.87s + 0.9s 收尾）
- 方案：**C 大字报**（明亮纸面、黑白大字 + 红蓝点缀；用户三选一拍板）
- 片尾地址（用户指定）：https://github.com/LoveRain1997/H3-AutoVideo-Skillpack

<narration>
narration_approved: yes · by user · 2026-12-03 · v2（参考文案版，用户确认「继续」并指定片尾地址）
voice: zh-CN-YunxiNeural · rate +12% · 字幕烧录开启
行级时间轴见 audio/vo_timeline.json（实测，12 行，切点=句尾）：
vo_01 0.18–4.24  分享一套自用的 AI 一键创作工作流。
vo_02 4.46–7.22  还在手动折腾 ComfyUI 吗？
vo_03 7.44–11.45 准备素材，描述需求，剩下的交给 AI。
vo_04 11.67–15.58 AI 负责理解和设计，ComfyUI 负责执行。
vo_05 15.8–20.12 视频模式：舞蹈、短剧、动作迁移。
vo_06 20.34–24.13 素材加工作流，自动调度出分段成片。
vo_07 24.35–27.49 Galgame 模式：小说变成可玩游戏。
vo_08 27.71–31.5 缺图先占位，后台按进度预生成。
vo_09 31.72–35.46 工作流还是你自己的，AI 只做设计。
vo_10 35.68–39.5 睡前启动，一觉醒来直接看成片。
vo_11 39.72–43.03 从素材到视频，从小说到游戏。
vo_12 43.25–45.87 一键工作流，GitHub 见。
场景映射：s1..s12 一行一景，切点=句尾（画面进场提前 0.18s 叠化）。
</narration>

<effects>
- s1 标题：冲击环 ring · s2 问句：spring 入场 · s3 三步卡：sticker 连弹
- s4/s6：flowdots 流动光点（流程线）· s7 Galgame：comets 彗星氛围
- s8 占位→生成：burst 粒子爆点 · s10 睡前醒片：ring · s12：radialBurst + sweep 收尾
- 相机：VF.camera 按 suggested_cuts 打点（glitch 过渡由 fx-lib 自动）
- 浅色底特效色：fn #e4573d / alt #2b6cb0（theme 顶层统一）
</effects>

<captions>
烧录：底部 4.5%、54px 粗体白字重描边（VF.captions 默认）；
另交付 out/subs.srt（平台上传用）。ASS 不需要。
</captions>

素材来源备注：用户社交分享帖（参考文案）+ 仓库 README 事实；夸克链接不进片；
h3-prompt-journal 链接不进片（仅正文备注）。
