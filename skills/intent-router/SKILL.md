---
name: intent-router
description: Classify user intent into dance / drama / motion_transfer / galgame / image_only before any artifact is generated. Video intents write mode into project.json; galgame uses a standalone galgame.json with a zero-dependency launcher. For video that will actually render, also settle the execution engine (ComfyUI or Tela). Use as the first step of the unified H3 AutoVideo pipeline.
---

# intent-router —— 意图自动判断（统一包第一步）

AI 在生成任何产物前先读用户输入，判定 `mode`，写进 `project.json`。

## 判定表

| 信号 | mode | 后续 |
|---|---|---|
| 小说/故事文本 + 角色/场景/道具诉求；无音乐 | `drama` | novel-to-assets（资产 + 剧情节段）→ 图工作流出资产 → drama-director（SD1–SD6 → `task/director_plan.json`）→ 逐 Job H3 → 视频工作流逐段出片 → 合成 |
| 图片 + 音乐/歌词 + 舞蹈/卡点/编舞/运镜 | `dance` | music-analysis → dance-director/choreography/camera → 逐段 H3 → 视频工作流 → 合成 |
| **用户提供参考视频 + 要反推/迁移/复刻/换人/只换角色不改动作** | **`motion_transfer`** | **video-reverse（反推七铁律+五通道）→ ≤15s 分段 → 每段定制 H3 → Ref2VA 视频工作流（ref_videos 槽）→ 合成** |
| 小说改编 + 音乐/歌词 | `drama`，段计划叠加 beats/字位 | 资产照出；卡点进段 prompt；镜头设计同样先走 `drama-director`（不出图像分镜） |
| 只有图片，无音乐无小说 | `drama`（纯资产+短片） | 只做角色/场景/道具与段 |
| **小说/故事文本 + 想要可点击推进、有选择分支和存档的视觉小说/互动阅读** | **`galgame`** | **galgame-director + galgame-runtime：原文事实账本 → 角色/场景设定 → 路线图 → 节点对话/分支 → 资产计划 → `galgame.json` + `galgame_launcher.py`；零依赖本地 UI，可选 ComfyUI 后台预生成。不写 project.json、不调 run_all.py** |
| 只有图片，只要分析/学习 | `image_only` | 属分析任务——不转短剧、不虚构运动事实；写 `"task_type": "image_only"` 并跳过生成阶段 |
| 信号冲突或全无 | **停下问用户** | 禁止猜测 |

## 硬规则

- 无论哪种意图，**都不生成图像分镜**（宫格、关键帧图、视觉分镜图）。唯一的文字镜头设计在 drama：`mode=drama` 必须先经 `skills/drama-director/SKILL.md` 产出 `task/director_plan.json`（戏剧场景 / 镜头 / Job 三层，一镜一 Job）并通过评审，才写 H3 提示词；dance 仍只做段计划。
- drama 的资产必须落三类：`character` / `scene` / `prop`；每类独立自包含 prompt。
- dance 的歌词可有可无：无歌词不编造，无音乐不编造 BPM。
- **motion_transfer 的反推必须先过复述确认门**：源视频动作/时间/不对称结尾理解错会全片错；未确认不得编译提示词。
- motion_transfer 每段 ≤15s、段内时钟从 00:00、参考视频注入工作流 `ref_videos.ref_video_0`（若工作流有该槽）。
- 判断结果必须显式落 `project.json.mode`（Runner 另有素材特征兜底推断，但不能代替 AI 判断）；**galgame 例外：用独立 `galgame.json`，不伪造 project.json**。
- galgame 是「读故事 + 点选分支 + 存档」的体验，不是短剧换 UI：不出视频分镜、不执行 H3 视频工作流、不要求用户接触节点 ID；无小说原文不编造剧情，无 ComfyUI 工作流仍要能纯文本运行。
- galgame 若用户要「先看 UI 效果」，用 `--mock-images` 生成可辨识占位图（标准库 PNG，不开 ComfyUI），菜单会标注模拟模式。

## 执行引擎判定（第二步，仅视频意图且要实际出片时）

意图判定之后、任何素材分析之前，视频任务还要定**由谁执行**。结果写进 `project.json` 的 `"engine"`（`comfyui` 缺省 / `tela`），由构建配置的 `engine` 透传。

| 用户信号 | engine | 后续差别 |
|---|---|---|
| 用户明说「用 Tela / tela」 | `tela` | 不索取工作流；选包内模板 `templates/tela/`，规则见 `skills/python-script-generator/references/tela-engine.md` |
| 用户明说「用 ComfyUI」，或给了自己的 API 工作流 | `comfyui` | 走工作流分析与映射（本文件其余各节） |
| 没说，但本机只有 Tela（`python tools/tela_env.py check` 能跑、找不到 ComfyUI） | `tela` | 告知用户后照上面走 |
| 没说，但本机只有 ComfyUI | `comfyui` | 告知用户后照上面走 |
| 没说，两种都有或都没有 | **停下问用户** | 用 `USER_INPUT_GUIDE.md §0.6` 的固定文案列出两种的准备成本；**不许猜，也不许因为某种更方便就替用户选** |

- 只要提示词 / 设计 / 反推报告、`image_only`、Galgame 纯文本 → **不判引擎、不探测、不启动任何引擎**。
- `galgame` 永远不需要引擎判定（它不调 Runner）；Galgame 的后台生图与 `tools/gen_image.py` 只走 ComfyUI。
- 引擎没定之前不下载、不安装任何东西；定成 Tela 后的权重下载仍要过 `FIXED_PIPELINE.md` P1 的确认门。
- 两种引擎的模板不能混用：`engine=tela` 的任务里出现 ComfyUI 工作流（或反过来）会被构建与 Runner 直接拒绝。
