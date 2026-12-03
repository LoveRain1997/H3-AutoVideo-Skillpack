# motion_transfer（动作迁移）样例说明

本目录演示「参考视频 → 反推 → ≤15s 分段定制 H3 → 启动生成」的交付形态。

## ⚠️ 运行前置（2026-12-03 实测）

用户提供的 `H3动作迁移2.0！进阶版，史诗强化！.json` 有 **99 节点、含 28 个 GetNode/SetNode 全局虚拟节点**。
`tools/workflow-tools/ui_to_api.py` 转换后这些虚拟节点残留（如 `231 GetNode` 被 H3 的
`ref_videos.ref_video_0` 引用），**该 API 产物不可直接提交**——ComfyUI 执行图里没有这些节点。

**必须让用户在 ComfyUI 里展开虚拟链路（或提供不含 GetNode/SetNode 的干净导出）后再生成脚本。**
转换器现在会输出 `[VIRTUAL NODE]` 警告；AI 生成脚本前必须检查警告，有则阻断，不静默交付。

## 交付形态（无虚拟节点的工作流才能进入）

| 文件 | 内容 |
|---|---|
| `video_forensics.template.json` | ffprobe 建档 + 能力门控（BLOCKED/PARTIAL/COMPLETE） |
| `choreography_breakdown.template.md` | 中文反推报告：因果事件链、 performers 独立记录、事实三态、缺口表 |
| `prompts.template.md` | 每段独立完整英文 H3（≤15s、段内时钟 00:00、reference authority 三件套） |
| `project.template.json` | motion_transfer 配置：源视频、参考图、ref_videos 槽映射、分段表 |

## 工作流关键槽位（干净导出后核对）

H3 节点（`MiniMaxH3ReferenceToVideo`）：
- `ref_videos.ref_video_0` ← 动作参考视频（`VHS_LoadVideo` 的输出 IMAGE）
- `ref_images.ref_image_0..5` ← 角色/场景参考图（按 reference-map 分配）
- `ref_audios.ref_audio_0..2` ← 音频（若工作流用注入音频）
- `prompt` ← 每段定制 H3 提示词
- 输出：`VHS_VideoCombine`（注意本工作流有两个输出分支，需确认用哪个）

Runner 复用 `runner/run_all.py` 的状态机 / 服务发现 / WS 真实进度 / 断线恢复 / 静默模式 /
文件续传 / ffmpeg 合成；动作迁移的 project.json 在 `video_map` 里增加 `video_input` 映射
（字段值=上传到 CF 的视频文件名），其余与 dance/drama 一致。
