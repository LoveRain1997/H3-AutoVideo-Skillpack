---
name: intent-router
description: Classify user intent into dance / drama / motion_transfer / image_only and write mode into project.json before any artifact is generated. Use as the first step of the unified H3 AutoVideo pipeline.
---

# intent-router —— 意图自动判断（统一包第一步）

AI 在生成任何产物前先读用户输入，判定 `mode`，写进 `project.json`。

## 判定表

| 信号 | mode | 后续 |
|---|---|---|
| 小说/故事文本 + 角色/场景/道具诉求；无音乐 | `drama` | novel-to-assets → 图工作流出资产 → 视频工作流逐段出片 → 合成 |
| 图片 + 音乐/歌词 + 舞蹈/卡点/编舞/运镜 | `dance` | music-analysis → dance-director/choreography/camera → 逐段 H3 → 视频工作流 → 合成 |
| **用户提供参考视频 + 要反推/迁移/复刻/换人/只换角色不改动作** | **`motion_transfer`** | **video-reverse（反推七铁律+五通道）→ ≤15s 分段 → 每段定制 H3 → Ref2VA 视频工作流（ref_videos 槽）→ 合成** |
| 小说改编 + 音乐/歌词 | `drama`，段计划叠加 beats/字位 | 资产照出；编舞卡点进段 prompt；不出分镜 |
| 只有图片，无音乐无小说 | `drama`（纯资产+短片） | 只做角色/场景/道具与段 |
| 只有图片，只要分析/学习 | `image_only` | 属分析任务——不转短剧、不虚构运动事实；写 `"task_type": "image_only"` 并跳过生成阶段 |
| 信号冲突或全无 | **停下问用户** | 禁止猜测 |

## 硬规则

- 无论哪种意图，**都不生成分镜/镜号/宫格/关键帧**。
- drama 的资产必须落三类：`character` / `scene` / `prop`；每类独立自包含 prompt。
- dance 的歌词可有可无：无歌词不编造，无音乐不编造 BPM。
- **motion_transfer 的反推必须先过复述确认门**：源视频动作/时间/不对称结尾理解错会全片错；未确认不得编译提示词。
- motion_transfer 每段 ≤15s、段内时钟从 00:00、参考视频注入工作流 `ref_videos.ref_video_0`（若工作流有该槽）。
- 判断结果必须显式落 `project.json.mode`（Runner 另有素材特征兜底推断，但不能代替 AI 判断）。
