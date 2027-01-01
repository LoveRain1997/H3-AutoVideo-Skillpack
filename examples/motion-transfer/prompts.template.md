# 动作迁移分段 H3 提示词模板（每段独立完整）

> 阶段检查用 `python scripts/h3av.py check`。审核范围与放行条件见 [审核政策](../../REVIEW_POLICY.md)。

> 规则：中文分析 + 英文 H3；每段自包含（重复参考层级/角色定义/外观环境锁/相机规则）；
> 段内时钟从 00:00 重新计时；段长按已锁定引擎；K/D 编号不进 H3 正文；动作写 mechanics 不写标签。
>
> **字段族（本示例案例）**：当某段动作迁移显式采用 **Ref2VA**（绑定人物参考图与源动作参考视频）时，正文使用 Ref2VA 六段结构（`subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music`）。这是创作案例而非全工程固定模式——实际每个 Job 的 `h3_mode` 与字段族由导演按参考绑定与锁定引擎能力决定（若选 I2VA/FL2VA 等则写对应字段族），不把 Ref2VA 强行套到所有模式。

## SEG01｜源 00:00–00:0X｜中文小标题

**动作核心**：（一句中文，说明本段编舞功能，如"右侧先导舞，左侧观察后加入"）

```text
subject_definitions:

<Subject 1>:
[左侧 performer 对应的 <Picture 1> 角色：精确身份、脸、发型、全套服装、比例]

<Subject 2>:
[右侧 performer 对应的 <Picture 1> 角色；单人任务删除本段]

summary:
[本段编舞功能一句话：谁先动、谁跟随、动作如何交接]

retention_analysis:
<Picture 1> — fully_preserved: identity, face, hair, full costume and body proportions; not the video's first frame.
<Video 1> — transferred: choreography, timing, body mechanics, trajectory, interaction, camera behavior only; mannequin look, grey studio and source costumes are not inherited.
<Audio 1> — partially_preserved: [audio content and timing authority / 无音频则删掉本行]

detailed_description:
[Shot 1]

REFERENCE AUTHORITY:
<Picture 1> controls character identity, appearance, clothing and [the environment source designated in the reference manifest].
<Video 1> controls choreography, timing, body mechanics, movement trajectory, interaction, shot composition and camera behavior ONLY.
<Audio 1> controls audio content and timing authority [when supplied].

CHARACTER MAPPING:
Original left performer -> <Subject 1>; original right performer -> <Subject 2>. Identity never swaps when performers turn, cross or change screen position.

APPEARANCE AND ENVIRONMENT LOCK:
[从图锁什么、不从视频继承什么，正向写法]

CHOREOGRAPHY — SOURCE TIMING 00:00–00:0X:
[带时间戳、分 performer 的动作链，每条写 preparation→initiation→expansion→accent→recovery→transition；
 支撑脚/重心/手臂路径/头视线/延迟与异步/互动关系；逐项映射源视频中可见的动作及其时间关系]

CAMERA:
[只写源视频支持的机位与运动；物理关系优先：物理高度/距离/朝向/路径可独立执行，焦距/角度/距离数字仅作辅助锚点且须与物理关系一致]

SEGMENT ENDING / TRANSITION:
[具体结束身体状态；下一段 handoff 用局部动作锚点（抬手/转肩/踏脚/袖摆），不是"继续上一段"]

overall_soundscape:
[环境声/脚步/衣料摩擦/呼吸等同期声，标明是否取自 <Audio 1>]

non_diegetic_music:
[配乐或 explicit silence；无 BGM 必须写 explicit silence]
```

## SEG02｜源 00:0X–00:1X｜中文小标题

（复制上面完整结构，段内时钟重新从 00:00 起；开场动作写出上一段出口姿态与本段入口动作之间的具体身体锚点：哪个支撑脚、哪只手在什么位置、重心从哪移到哪，再接本段源片该时刻的实际动作）

