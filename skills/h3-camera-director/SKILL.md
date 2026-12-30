---
name: h3-camera-director
description: Shared physical cinematography for dance, drama and motion transfer; design viewpoint, coverage, composition, motion and cuts with the owning director.
---

# 共享影视摄影与剪辑

**首帧准备必做**：先定义实际第一帧的身体/表演状态、摄影高度与距离、透视、空间关系、视线及连续状态，再进入后续动作。舞蹈 storyboard.segments[].entry_preparation、短剧 scenes[].jobs[].entry_preparation 为生成起点唯一决策；内部 Shot 仍设计自己的开场状态，不重复强制生图。先按全片剪辑和人物动势判断接缝：同一导演镜头保持机位/轨迹/姿态/动量；匹配剪辑可改变视点但保持动作相位、方向及世界状态；只有导演明确的叙事或舞蹈设计才允许有意跳变。后续重新构图、派生首帧或复用原图须记录 boundary_tradeoff，而非按生成窗口自动重启机位。用已有状态、用户描述或实际证据评估原图；未知合法，不强制 AI 识图。四种策略及复杂图生图执行条件见仓库根 `references/entry-preparation.md`。


**从画面反推摄影路径**　用起幅和落幅检验运镜。交代会改变观感的机位高度、距离、俯仰或滚转、裁切、支撑点与人物占位，选择一个能展示空间的参照物。随身体哪一处发力启动，何时追上、越过或停住，前景遮挡、远近视差和焦平面如何变化？复杂脚下动作要给脚和落点可见时间。正脸远景易失真时，可待背身再升远，回脸前降回近景。接镜对读前后动作相位、屏幕方向、速度与画面坐标。换机位有意改变的量与必须继承的量分开写。

## 阶段执行卡

本 Skill 是舞蹈、短剧、动作迁移共享摄影专业层；与业务导演在同一次创作判断中使用。不是另一份摄影计划或独立审批。短剧以 Scene/Shot/七轨为权威；舞蹈用 storyboard，动作迁移用源时间轴与迁移计划。导演决定观众应该看到什么、为什么此刻看到；摄影不是列 PUSH/TRACK/ARC 动词。

MV 摄影的独立艺术表达、摄影与音乐/剪辑关系及合法变化的边界见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md) §4–§6；机位自洽检查仍按本 Skill 执行，不复制规则正文。

1. 先决定摄影与人物的观看关系：观察、等待揭示、跟随、被人物主动接近、相向或反向运动等都是可选机制，不是动作菜单或必选类别。比较实际位移、透视/视差、可见身体及观众知情的变化；仅有摄影八要素不能证明有艺术意图。参见共享 DIRECTING §5A。从全片 art-direction、人物行动/编舞、声音、参考权责出发共同设计镜头。短剧由 drama-plan 的 Shot 和 camera/composition events 表达；固定机位也需真实观察位置、构图和观看理由。世界位置与画面左右分开，镜头改变不改变演员支撑/道具/世界状态。Job 是生成窗口，不是剪辑权威。
2. 每个镜头写清观看目的、可见人物/动作、景别、物理观察位置、空间构图、焦点和前景、起止时间、剪辑理由及 handoff。以关系描述机位和距离，不虚构精确角度或距离数字；实际时间码和拍点仍精确。**先看动作必须读到哪些身体部位，再定景别**：脚步、落地、跳跃或全身位移落到全身/全景并写出地面接触线与脚下余量；构图用正向可见内容描述，不用否定词兜底。相邻镜头若要读成切镜，必须设计可见的景别/角度/主体/空间变化；同机位同景别则合为连续镜头。
3. [物理机位与人物朝向](../../references/physical-camera-and-movement.md)是共用机位入口。用 `knowledge search --project P --library camera "人物前倾"` 按真实问题替换查询词。人物移动不等于机位移动，推演相对运动见[轨迹 §5A](references/trajectory-and-review.md)。
4. 动作和摄影共享同一时间轴。局部特写必须呈现具体动作或表演、承接支撑方向及身体状态，再按导演意图回到主体；Hero 峰值留出可读窗口。不开固定景别配额、运动次数或强制环绕。**音乐—表演—剪辑三时间轴**：音乐事实来自 `music-analysis`/`cuts_manifest`；身体动作与节奏事件来自 `dance-composition` 与 storyboard 的 `motion_refs`/`performance_events`；镜头与切点来自 storyboard 的 Shot Timeline。摄影机的启动、落幅与切镜优先绑定可读的身体事件/重音，而不是用运镜或切镜替代身体动作；`cut_reason_in`/`cut_reason_out` 写清这次切镜落在什么身体/音乐事件上、保留了哪段舞句。镜面、POV、多人物与遮挡按实际空间推演。**武打/特摄镜头**：先定双方关系轴与接触点在画面里的可读性，再选观察位置；高速动作可用 Tracking Burst / Whip Pan / Impact Cut / Camera Lag / Reacquisition / Occlusion Reveal / Match on Action / Speed Contrast / Moving Hero 等共享技法，摄影运动由动作/接触/重新锁定触发，Moving Hero 运动中也需保留脸/接触点/剪影锚点；冲击摄影（接触瞬间镜头受震、短促跟随、被冲击物撞入前景、接触可读的短暂凝滞、慢后回速）是导演层选择，H3 正文可写可观察的物理观感，但模型不保证精确帧级；精确 2–3 帧顿帧与剪影反相冲击帧只在成片审核后走编辑路线，不默认与模型生成叠加，也不把固定帧数/速度倍率写成全局规则。
5. 机位起始与开场可见状态一致；剪辑应增加视觉信息，镜头内景别变化可以由有动机的运镜实现。普通接缝与真实连续生成链分开。
6. 写入所属业务原有导演计划，逐镜核对机位、光线、人物可见部位、空间和路径是否自洽；H3 仅转写导演决定，不重新创造构图。阶段合同查真实时间、结构和引用，审美由独立 AI/导演判断。
7. **静帧构图（storyboard_preview）**：分镜静帧由摄影与视觉导演单独设计一次构图，不是从视频提示词截帧。写清主视觉焦点（第一眼读到什么）、第二阅读点与背景秩序；用前景遮挡/残骸/栏杆/雨幕/衣角形成纵深与尺度参照，中景给主体动作与接触，远景交代环境/巨物；主体轮廓必须可读。把机位、透视、主光/辅光/轮廓光与暗部预算写进静帧提示词，特效只照亮邻近材质；画面为后续 H3 动作提供可读起点和交接状态，不做无信息海报。**三层画面意图**：事实一致性 / 摄影构图（视觉中心、前中后景、遮挡、视线、负空间、几何、光影层次）/ 电影叙事（与前后镜关系、视觉母题、情绪变化、尺度递进、高潮位置）；导演可写进 Shot 的可选 `still_design`，由 `director_still_context` 传给静帧作者；构图与视觉叙事判断按需读 `references/film-directing-knowledge/COMPOSITION.md` 与 `VISUAL-NARRATIVE.md`（L2，先项目 `knowledge_policy.select`，不默认加载）。静帧也不是独立于既有权责的新权威，原始身份/服装/场景图照常优先。
8. **动作与视点、光源方向**：状态跨镜延续（世界位置、装备手握、战损、光向），机位改变不改变世界状态与整片光色/曝光基准；过轴时画面左右互换但世界坐标不变；不能为了构图把持续光源或战损方向翻转。光色基准见第 3 项，跨镜连续性见 `references/generation-continuity-policy.md` §0。静帧构图与动作 DAG 的上游继承维度一致（`pose/blocking/equipment/damage/environment/camera`），不把上游构图裁切当世界状态。

舞蹈视角原文可查动作库 I 章、E 章；短剧与动作迁移直接使用共享 physical-camera-and-movement、CAMERA-EDIT-SOUND、BLOCKING 等适用原文，不为摄影强制加载整份舞蹈动作库。实际选用时回读完整适用条目。

**知识查询**：用 `knowledge search --library camera` 按所需观看关系、光线或运动查原文章节；构图、视觉母题、跨镜尺度与色彩叙事按需读 `references/film-directing-knowledge/COMPOSITION.md`、`VISUAL-NARRATIVE.md`（L2，先项目 `knowledge_policy.select`）；`--library continuity` 查接缝和资产状态；`--library combat` 仅在实际存在武打/特效时按需查 L2 动作链、冲击摄影边界与特效层次（L3 风格包默认隔离，须项目 `knowledge_policy.select` 显式选择；普通镜头不加载）。真实动作库 I 章视角仍以原文为权威，不用搜索排序代替机位判断。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/viewpoint-and-coverage.md](references/viewpoint-and-coverage.md) | 观看目的、镜头语言、构图、局部特写、物理视角（§0–2） |
| [references/trajectory-and-review.md](references/trajectory-and-review.md) | 摄影路径、触发、落幅、Hero Lock / Moving Hero、高速动作摄影与重新捕捉及设计自检（§3–11） |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## DICI 能力接口

`creative.camera_design` · 输入 `scene_plan` / `choreography` · 输出 `camera_plan` · 不拥有表演、资产生成、模型运行时选择。导演在设计阶段直接读取并应用，不因没有技术能力请求而跳过；摄影机设计只写物理观察位置、运动和剪辑关系，不写节点、模板或 `first_frame` 槽位。
