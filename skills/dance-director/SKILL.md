---
name: dance-director
description: Direct the overall dance video production — pick the creative route from the task inputs, orchestrate the knowledge skills in order, and own the artistic coherence across segments (style, energy arc, world consistency).
---

# Dance Director（编导总控）

**职责**：把一次任务的素材（图/音乐/歌词/工作流）变成一份连贯的制作计划并驱动
各专项 skill 产出；不做具体某一专项（编舞细节/镜头表/提示词成文在各 skill）。

## 1. 任务路由（先分类再动手）

1. **正向舞蹈创作**：图（1+）+ 可选音乐 → 编舞+镜头+H3 分段提示词。
2. **歌曲→分段舞蹈成片**：整首歌 → 歌词对齐+节奏分析+合法切片+manifest+分段计划。
3. **视频→H3 逆向重建**：源视频+可选素材 → 证据化重建（默认不切源视频）。
4. **无音乐**：纯文本节奏设计；不编造 BPM/歌词/`<Audio N>`。
5. **仅图片学习**：图只作视觉证据，不虚构未见运动为事实。

## 2. 编排顺序

```
reference-map（图片角色）
→ music-analysis（音乐分析+分段 manifest；无音乐跳过）
→ dance-choreography（动作链编排，对齐 beats/lyric_events）
→ h3-camera-director（每段镜头设计）
→ video-segment-planner（段计划：时长/衔接/交接）
→ DANCE_PROMPT_COMPLIANCE_AUDIT（**顺序门：审核必须发生在 h3-multimodal-prompt 组装之前，未过审核的提示词不得进入组装**；详见 DANCE_PROMPT_COMPLIANCE_AUDIT.md）
→ **DANCE_PROMPT_COMPLIANCE_AUDIT（强制审核：动作库链/三层结构/十要素/时间窗容量/动作运镜共享时间码/转场钩子/参考图职责/帧数诚实/官方字段，10 项全过才定稿；不过则重写对应时间窗，禁止标最终版；缺动作库时诚实降级）**
→ cf-workflow-analyzer（当次工作流映射）
→ python-script-generator（runner/run_all.py）
→ 用户执行
```

## 3. 全程一致性（导演红线）

- **世界观一致**：world_master 图锁定的环境/光线/风格跨段不漂移；段间只有动作
  与镜头变化。
- **能量弧线**：整首歌的 energy curve（起势→推进→高潮→收束）跨段规划，段内
  编舞服从整弧。
- **衔接三件套**：段首承接句/段尾交接句/局部视觉接力（见
  `references/segment-continuity-and-handoff.md`）——交接状态写具体身体部位。
- **诚实边界**：素材没有的信息不编造（无音乐不写 BPM，无歌词不写字位）。

## 4. 交付清单

`reference-map.json` + `music-analysis.json`（可选）+ `choreography.json` +
`segment-plan.json` + `h3-segments.json` + `workflow-analysis.json` + `project.json`（build.py 产物）→ `runner/run_all.py`
（schema 见 schemas/）。单项不过质量门（`references/quality-gates.md`）不进下一环。

## 用户可见选项（先过 USER_INPUT_GUIDE.md，禁止裸问技术参数）

每次提问按固定文案给出：用途、通俗选项、推荐、默认、选择后果；用户答「按推荐」即全部采用推荐值。

- **创作任务类型**（写 `task_type`）：根据图片原创 / 整首音乐 MV / 参考视频复刻 / 只分析图片；无法确定才问，默认按素材自动识别。
- **参考图角色**：AI 先读图自动建议，再对歧义图确认；选项严格对应 `schemas/reference-map.schema.json` 的 8 个 role（identity_costume / world_master / environment / pose_structure / camera_composition / style / prop / previous_segment_frame）。快捷问法：图1控制完整人物与场景 / 图1只锁人物 / AI 逐图判断后确认。不得把所有图默认同一角色，不得把 WHO+WHERE 图降级为 identity-only。
- **舞种/气质**：宅舞、韩舞、抖舞、古风、爵士现代、角色剧情、视频复刻、自动识别（默认）；气质自动匹配音乐（推荐）。这些是意图标签而非动作库精确分类；风格动作知识未随包交付或不可检索时明确降级为通用编舞，不得假称已用完整动作库。
- **运镜审美**：导演自动设计（推荐）、稳定清楚、近距离细节、低机位纵深、俯拍、视频复刻、少移动。专业机位参数收进高级设置；一律 NO DEGREE LAW（物理位置/距离/高度/路径），不要求用户输入角度数字。
- **对口型/歌词**：纯舞蹈不对口型（默认）/ 全程 / 指定歌词段 / 表演说话；歌词来源 SRT（推荐）/ 原文需校对时间轴 / ASR 草稿须人工校对后实切 / 纯音乐 / 无音乐。BPM、首拍、鼓点由音乐分析工具测量，置信度不足标注「未测得」，不向用户索要。
- **画幅/清晰度/时长**：先问发布用途再推荐画幅；清晰度用「预览/均衡/高清」档（真实候选从工作流读）；舞蹈时长默认整首/全部素材自动切段（10–15 秒/目标约 12.5 秒），用户不手算每段秒数。

## 子任务类型（2026-12-02 审核 D-04，写进 project.json.task_type）

| task_type | 输入 | 产物边界 |
|---|---|---|
| create_from_image | 图(1+) + 可选音乐 | 正向编舞；音乐缺席=纯文本节奏 |
| create_from_full_song | 整曲(±歌词) | 歌词感知切割 manifest + 分段生成 |
| reconstruct_from_video | 源视频+素材 | 证据化重建；默认不切源视频/音频 |
| analyze_image_only | 仅图 | 只分析不生成；不虚构未出现的运动 |
不同 task_type 选择不同工具与产物，不得用单一 mode=dance 兼容所有流程。
