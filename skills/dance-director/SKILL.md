---
name: dance-director
description: Direct the overall dance video production — pick the creative route from the task inputs, orchestrate the knowledge skills in order, and own the artistic coherence across segments (style, energy arc, world consistency).
---

# Dance Director（编导总控）

**职责**：把一次任务的素材（图/音乐/歌词/工作流）变成一份连贯的制作计划并驱动
各专项 skill 产出；不做具体某一专项（编舞细节/镜头表/提示词成文在各 skill）。

> **Creative OS 注册（可选，2026-12）**：项目化管理（`skills/creative-orchestrator/SKILL.md`）下，舞蹈任务在 `task/creative_project.json` 登记为 `primary_domain=dance`，最终编舞产物作为 artifact 记入 Core（哈希+版本）。G0–G8 流程本身不变——没有 Core 项目时本 Skill 照旧独立运行。

## 1. 任务路由（先分类再动手）

1. **正向舞蹈创作**：图（1+）+ 可选音乐 → 编舞+镜头+H3 分段提示词。
2. **歌曲→分段舞蹈成片**：整首歌 → 歌词对齐+节奏分析+合法切片+manifest+分段计划。
3. **视频→H3 逆向重建**：源视频+可选素材 → 证据化重建（默认不切源视频）。
4. **无音乐**：纯文本节奏设计；不编造 BPM/歌词/`<Audio N>`。
5. **仅图片学习**：图只作视觉证据，不虚构未见运动为事实。

## 2. 编排顺序（PIPELINE-G0–G8，质量门不可跳过）

```
G0 输入与授权确认   reference-map（图片角色/身份/服装/空间/改编权限）
       ↓
G1 音乐证据         music-analysis（有音频才执行；无音频标 music.status=unavailable，禁止编造 BPM）
       ↓
G2 知识检索         目录定位 → 读 Rev.1.14 原文完整条目 → 至少两个真实候选比较 → knowledge_trace
       ↓
G3 编舞方案         dance-choreography → task/dance-composition.json（十要素/入态出态/去重/能量弧线）
       ↓
G4 分镜计划         h3-camera-director → task/storyboard.json（动作与相机共用段内绝对时间线）
       ↓
G4.5 创意决策       references/creative-decisions.md → task/creative_decisions.json
                    五个决策族：段间连续性 / 参考帧 / 视觉效果 / LoRA / 工作流能力
                    规则：考虑是强制的，执行是按需的；不使用的也必须写理由
       ↓
G5 机器门禁         python dance-quality-system/check_composition.py check <composition> --storyboard <...>
                    python tools/check_creative_decisions.py --decisions task/creative_decisions.json --project project.json
                    ERROR = 阻断；WARN 必须逐项回应。不通过不得评分、不得进入提示词编译
       ↓
G6 独立评审         task/dance-score.json（8 维 100 分；≥80 且合规通过才放行；
                    无独立 reviewer 只能 status=review，禁止自评标 independent）
       ↓
G7 H3 Prompt 编译   h3-multimodal-prompt（把编排+分镜编译成英文可执行描述；编号不进正文）
       ↓
G8 提示词审核       DANCE_PROMPT_COMPLIANCE_AUDIT（唯一节点，10 项全过 → prompt_audit.json）
       ↓
video-segment-planner（段计划：时长/衔接/交接）→ cf-workflow-analyzer → python-script-generator → 用户执行
```

**质量系统（`dance-quality-system/`）是本流程的正式中间层，不是可选设计稿。** 权威产物：
`dance-composition.json`（编排唯一源）、`storyboard.json`（分镜唯一源）、`dance-score.json`（放行记录）、
`knowledge_trace.json`（来源证据）、`prompt_audit.json`（提示词合规）。

**创意决策（`task/creative_decisions.json`）与它们并列，不是附属说明。** 段间转场、尾帧/参考帧策略、
视觉特效、LoRA 与工作流能力匹配，逐项记录 `use / not_use / unsupported / needs_user_confirmation` 与理由；
`not_use` 与 `use` 同样必须写理由（合同见 `references/creative-decisions.md`）。
没有这份记录，G5 视为门禁未过——不是因为必须用某个能力，而是因为导演没有留下「想过」的证据。
其中 `lora` 段只写导演层判断；真正的强度与写入授权仍在 `task/lora_decision.json`（`LORA_DECISION.md`）。
下游 `choreography.json` / `segment-plan.json` 必须由权威产物适配生成，不得让 AI 手工维护第二套编舞真相。
动作链十要素以 `dance-quality-system/schemas/dance-composition.schema.json` 为唯一合同；
`Dxxx-Ayy` / Hero / Camera / Shot / Transition 编号一律不得混入 `motion.chain`。

> **矛盾诊断（编译前硬前置）**：写 H3 提示词前按 `references/contradiction-audit.md` 检查镜头语法 / 动作时间窗 / 运镜触发 / 参考图权限 / 段间承接 / 声音内容的冲突。
机器可判项交 checker，语义项交独立评审；任一 FAIL 未解决不得编译 final。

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
`segment-plan.json` + `h3-segments.json` + `workflow-analysis.json` + `creative_decisions.json` + `project.json`（build.py 产物）→ `runner/run_all.py`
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
