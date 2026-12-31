# 共享影视摄影与剪辑 — trajectory-and-review

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。

## 3. One trajectory on one timeline

A shot may carry several behaviors in sequence — opening frame → triggered move → mid-shot motion → settle. Each behavior has its own trigger from the dancer or a beat. A locked camera writes `MOVEMENT: none` / `TRIGGER: none`; locking is one valid trajectory, not the default and not a lower grade.

Design order inside a shot:

1. establish the starting placement and first framing;
2. let the choreography read in frame;
3. move when she changes level, travels, turns, reveals a relation or reaches an expressive event;
4. settle and hold once the framing lands.

The H3 vocabulary, used as words rather than labels:

- Zoom = focal length changes, body stays;
- Push-in / pull-out = body translates forward / back;
- Pan = lens rotates horizontally from a fixed body;
- Truck = body translates sideways;
- Tilt = lens pivots vertically;
- Pedestal = body moves vertically;
- Arc = body travels along a real arc;
- Tracking = body follows a moving subject along a described path.

## 4. Writing discipline

- Every behavior starts from a dancer action or a beat, and ends on an end framing.
- One trajectory per shot; when a second behavior is needed, it begins on a new trigger.
- Height and distance are written as relations to her body and to the frame.
- The camera settles before the segment hands off, so the next shot starts from a readable frame.
- A locked camera is a designed choice: state it, and let the internal framing, foreground and focus carry the shot.

## 5. Intent → trajectory patterns

This table is a design palette, not a checklist. Choose the pattern that serves the readable event; combine patterns only when a new trigger earns it.

| Readable event | Trajectory pattern |
|---|---|
| A turn or spin | hold the opening frame, then arc around her outside as the turn begins, settle as she stops |
| A level change (kneel → stand, stand → floor) | rise or sink with her body, keeping the same side |
| Travel across the space | lateral truck or follow at her pace, letting the background shift |
| A face or eye reveal | settle to close and hold; the camera stops before the reveal completes |
| An extension line (backbend, leg line) | low side placement, hold through the extension, no drift |
| The scale of the space | retreat to wide or let her leave the frame |
| A peak that must be remembered | lock the frame (Hero lock) through the peak and the breath after it, or hold a Moving Hero composition while the camera travels with the peak if motion itself is the memory point |
| A relation between two points in space | shoulder pass or occlusion-reveal, timed to her crossing |

## 5A. Character track × camera track — project the screen movement

Write two independent tracks in world space first: where the performer travels (direction, speed, path, support) and where the camera travels (fixed, same direction/speed, slower, faster, opposite, arc). Then derive what the audience sees. Do not treat "camera follows" as a complete design; it can erase the very travel it meant to show.

| Character in space | Camera in space | Screen result | Directing consequence |
|---|---|---|---|
| moves right | fixed | subject crosses the frame right; background fixed | travel, exit/entry and spatial scale read directly; give the path room |
| moves right | follows at the same speed | subject stays near the same screen position; background streams opposite | motion reads only through foreground pass, background parallax, body oscillation or changing framing; use when the point is sustained proximity/face/contact, not when the point is travel |
| moves right | follows slower | subject drifts right gradually; background shifts slower | balances travel with readable presence; state the relative speed relation, not a metre/second number |
| moves right | moves opposite / arcs past | subject displacement is amplified or shown as a changing side/front view | strong travel/energy; still keep one readable anchor (face, silhouette, contact, handoff) |
| stays in place | pans/arcs/pushes/rises | camera movement is the event; background and perspective shift around the body | legitimate when the performance itself is still or local; do not fake travel by moving the lens over an in-place hop |

**Diagnosis:** If a travelling phrase looks like "hopping in place" on screen, check in this order — (1) is the camera matching the body's speed so the subject never changes screen position? (2) if yes, is there foreground pass, background parallax, framing scale change or a clear end framing proving camera travel, or did the camera just drift with the body? (3) is the body's own support transfer/travel path written separately from the camera track? (4) if the intent really is fixed-position dance, say so and let internal weight shifts, arm/torso layers or a deliberate lock carry the shot instead of adding fake travel. A same-speed follow is valid only with a stated viewing purpose and a visible motion reference; otherwise change one track (camera fixed, slower, opposite, arc, or let the subject exit/enter).

## 6. Camera block — five parts, written once

1. **Placement** — support and position relative to her, expanded into the viewpoint map in `references/physical-camera-and-movement.md` when unusual or imagined.
2. **Geometry** — height, framing, side and target as relations.
3. **Trajectory** — ordered behaviors: path, amplitude, and speed when meaningful.
4. **Triggers** — the dancer action or beat that starts each behavior.
5. **End framing** — where the camera settles and what the last frame reads.

A locked camera states parts 3–5 as `MOVEMENT: none` / `TRIGGER: none` / end framing unchanged.

## 7. Compiling to the H3 prompt

Write the block in design order, one continuous sentence chain: placement → first behavior with its trigger → later behaviors with their triggers → settle. Keep the same words the storyboard uses; the prompt restates the design, it does not re-invent it. Numbers stay out; time codes and beat positions stay in.

## 8. Hero lock

When a technique, landing, face reveal or line must read clearly, the camera locks into a stable composition through the peak and the breath after it, then either settles or hands off. During the lock, the framing holds; motion inside the frame carries the shot.

Hero lock is one choice, not the default for every peak. **Moving Hero** lets the camera keep moving with a spin, strike, runway pass or glance-back so that speed and travel are part of the memory point: the camera is triggered by the action/impact, travels alongside/around/back with a readable subject, contact point or silhouette, and lands on a clear visual anchor. Motion is the point, not an excuse for aimless drift.

## 8A. Damped arrival and living stillness (optional, when designed)

When a camera move or Hero arrival must feel “silky” rather than abrupt, design the velocity change as physical behavior, not as an adjective: a quick launch with large displacement early, a nonlinear deceleration as the target framing approaches, and a precise settle on the intended composition. Then let the frame live: the camera holds its composition while the body, hair, cloth or accessories finish their own settle at staggered times. Camera lock and body stillness do not require freezing the whole image.

Write it in the existing trajectory parts — placement, geometry, trajectory, trigger, end framing — and compile only observable phases at real beat/action triggers. Do not write exact speed-ramp curves or frame counts into H3 prose; leave frame-accurate speed ramping or freeze frames to post or an authorized reference, and do not stack both. Do not use constant-speed push/turn followed by an instant stop when the director asked for damped arrival. See `references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md` (`L2.damped_kinetic_choreography`); this is a palette, not a rule for every shot.

## 9. Geometric feasibility

Before changing an angle, rehearse the subject path against the viewing axis. A placement behind a shoulder can reveal the eyes only when the head and body turn far enough. Try a shorter arc, a different facing or a motivated cut. Preserve the earlier camera path through a continuous generation boundary. Give any important hand contact enough screen space to stay legible through the movement.

For writing and review use the [shared prompt check](../../../core/quality/prompt-self-audit.md).

A "no" is a design revision, not a score deduction.

跨路线矛盾审计：机位承诺（视角、光向、遮挡、空间尺度）与 `references/contradiction-audit.md` 的审计项对齐；同一镜头内相互冲突的机位或光向，交付前按该文档逐条消解。



## 跨业务适用边界（现行）

本文舞蹈例子保留作为技法案例；短剧/动作迁移同样使用物理机位、视线、景别、构图、运动触发与剪辑知识。短剧输出到 drama-plan 的 Scene/Shot/camera/composition，不要求 storyboard 或编舞文件。动作迁移保持源动作与当前授权。世界空间与画面左右分开，固定摄影仍需位置、构图、叙事理由；不能以镜头变化重置身体支撑和道具。无固定运镜/景别配额。

## 9A. MV 摄影路径与剪辑关系（与 `mv-directing.md` 配合）

- **运动路径**：写清摄影机起点、路径、中间经过的前景/遮挡/人物关系与落幅；人物移动不等于摄影机必须移动。
- **触发时刻**：每个摄影行为由具体动作相位、视线、接触、空间揭示或音乐事件触发；同一镜头内叠加多个行为时，后一个行为必须有新触发并写下结束构图。
- **剪辑关系**：镜头长度与切点是导演决定；剪辑应增加信息或改变观看关系，不用切镜掩盖动作未完成或空间不可读。
- **连续性**：合法换景、换装、时间跳跃与风格化不被一致性机制误杀；仍保留对象状态事实与显式授权。
- 完整规则见 [mv-directing.md](../../../core/quality/mv-directing.md) §4–§6；本节不重复其正文。

## 10. 动作与冲击摄影（可选，配合 `COMBAT-CHOREOGRAPHY.md` 与 `VFX-DIRECTING.md`）

- **先关系轴，后机位**：写清双方在世界空间的位置、朝向与主要攻击路线（`combat_events`），再决定摄影机在轴线的哪一侧；同一动作段内不无故越轴。
- **接触点可读**：每个重要交锋至少有一个机位能同时看清"谁的身体/兵器、接触在哪里、结果怎样"；近景/微距交代材质与冲击时，仍需前一镜或同镜交代空间关系。
- **冲击摄影是导演层选择**：可用接触瞬间的镜头震动、短促推近、轻微滞后再回稳、被冲击物撞向前景、接触可读的短暂凝滞与随后回速等表现。写进设计记录时以物理关系为主（摄影机在哪、何时动、为什么动）；焦距/角度/速度数字只能作辅助锚点，须与物理关系一致，不替代物理关系。
- **镜头是特效的一层**：前景尘雾/雨幕/火星（L1）可短暂遮挡形成纵深，但关键接触点与人物面部不能被长期盖住；`vfx_events[].occludes_action` 为真时写明遮挡时长与让开时机。
- **精确帧级留到剪辑或参考继承**：无参考视频的 T2VA/I2VA，2–3 帧顿帧、单帧剪影反相冲击帧、精确变速曲线只能请求近似观感，不能保证帧级；有 `<Video N>` 源视频的 Ref2VA 翻拍/动作迁移可按源时间明确写继承源视频的闪切、负片、半色调、故障等后期语言，但仍是参考引导而非逐帧保证；需要精确控制的成片后期效果走现有编辑路线，不默认与模型生成叠加同一效果（术语见 `references/film-directing-knowledge/POST-PRODUCTION-VFX.md`）。
- **评审关注**：接触点是否可读、轴线是否稳定、摄影机运动是否由动作触发、冲击镜头是否服务交锋而不是炫技；这些是导演/AI 评审判断，脚本不按关键词判分。

## 11. 高速动作摄影与目标重新捕捉（Hit & Run / 舞蹈 / MV 共享）

高速段落的摄影不是"更快地摇镜头"，而是随动作方向、接触和主体落点持续重建观看关系。以下技法是共享调色盘，按导演需要选择，不作为每镜必填：

| 技法 | 短剧/武打 | 舞蹈 / MV | 写清的关键 |
|---|---|---|---|
| **Tracking Burst** | 突进/追击时并行加速 | 快速入场、滑步/走秀 | 摄影机与主体并行方向、前景视差、衣料/头发惯性、脚步落点；不是只加运动模糊 |
| **Whip Pan** | 高速目标切换 | 旋身换位 | 甩摇跨过前景/遮挡后落到新目标；落点方向与轴线可读，不连续乱甩 |
| **Impact Cut** | 接触瞬间切入眼神/兵器/接触点/受击局部 | 重拍动作特写 | 切入前可读攻防关系，切入后在冲击后重新建立空间 |
| **Camera Lag** | 冲击后摄影机短暂滞后再追上 | 身体爆发后的跟随 | 滞后方向与受力/位移一致，再回稳；不是随机震动 |
| **Reacquisition** | 目标出画/被遮挡后重新捕捉落点 | 转身后快速回脸 | 明确新的位置、景别、朝向与下一次攻击/动作方向，不瞬移回旧中心 |
| **Occlusion Reveal** | 前景身体/柱体/烟尘让开后揭示新攻击 | 裙摆、手臂遮挡转场 | 遮挡物、遮挡时长、让开时机与揭示内容 |
| **Match on Action** | 跨镜动作相位衔接 | 跨段编舞衔接 | 切在共享动作相位/方向上，下一镜继承动量与支撑，不重新起势 |
| **Speed Contrast** | 高速攻击接短暂凝滞/受击反应 | 快速编舞接慢速 Hero/回脸 | 快慢由镜头与剪辑对比，精确变速曲线留给后期 |
| **Moving Hero** | 运动中完成高潮构图 | 旋裙、回眸、走秀高潮 | 摄影机不必停；运动路径有触发与构图落点，脸/接触点/剪影保持可读 |

使用纪律：

- **每次摄影行为都要有新触发**：突进触发跟踪，接触触发切入/滞后，脱离触发重新捕捉；一次镜头内叠加多种行为时，后一个行为必须由新动作/拍点启动，并写清结束构图。
- **几何可行性仍优先**：并排跟踪不能同时让主体"回头找到镜头"；要正脸/眼神就换到前侧机位或切开，不能一边背跟一边要求正脸。
- **交叉剪辑重建空间**：高速动作峰值后切情绪特写（呼吸、眼神、手部、他人反应），切回时先给可读的距离/朝向/下一次动作方向；舞蹈/MV 的双人接力、快速段接慢速 Hero 同理，不能把剪辑边界当重置。
- **速度表达靠参照物与惯性**：主体位移用前景掠过、背景视差、衣料/发丝/尘土拖曳、落点变化表现；速度线/运动模糊只是辅助，不替代物理关系。
- **评审关注**：重新捕捉是否落在主体/落点、Moving Hero 是否仍有可读焦点、切回后空间是否重建、快慢反差是否服务高潮；由导演/AI 评审判断，脚本不按关键词判分。
- **武打镜头的默认陷阱**：以上表格是调色盘，不是“选个名字就算设计”。武打镜即使做景别轮换，若每镜仍只是平视双人、居中构图、匀速慢推或左右平摇，镜头就没有参与攻防。每镜至少写清一个物理触发（起手/蹬地/接触/错身/追击）、一个速度关系（预摆—急跟或甩移—命中短顿/震动/滞后—回稳或再捕捉）和一个画面落幅（看谁、前景是什么、停在哪）；全身与局部受力、前景遮挡/擦镜按主任务选择，不把多种运镜堆进同一 H3 窗口。完整规则见 `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` §2.2.7。
