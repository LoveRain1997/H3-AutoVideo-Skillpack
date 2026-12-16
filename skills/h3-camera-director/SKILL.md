---
name: h3-camera-director
description: Design the physical camera and Shot Timeline together with choreography. Use for dance, not as a substitute for the short-drama camera language.
---

# 舞蹈摄影与剪辑

## 阶段执行卡

本 Skill 面向舞蹈摄影，短剧使用 drama-director 的场面调度和摄影规则。导演决定观众应该看到什么、为什么此刻看到；摄影不是列 PUSH/TRACK/ARC 动词。

1. 从全片 art-direction、编舞、音乐、参考权责出发共同设计镜头，身体动作与镜头互相推演。以 storyboard.json 的 Shot Timeline 为摄影权威，Segment 是生成窗口。
2. 每个镜头写清观看目的、可见人物/动作、景别、物理观察位置、空间构图、焦点和前景、起止时间、剪辑理由及 handoff。以关系描述机位和距离，不虚构精确角度或距离数字；实际时间码和拍点仍精确。
3. 摄影机位置写明承载、人物相对位置、离地高度、距离、朝向、运动触发、路径、结束构图；这些是物理思考要素，不是硬性八栏模板。锁定机位也要交代观察位置和构图；人物移动不等于机位移动。
4. 动作和摄影共享同一时间轴。局部特写必须呈现具体动作或表演、承接支撑方向及身体状态，再按导演意图回到主体；Hero 峰值留出可读窗口。不开固定景别配额、运动次数或强制环绕。镜面、POV、多人物与遮挡按实际空间推演。
5. 机位起始与开场可见状态一致；剪辑应增加视觉信息，镜头内景别变化可以由有动机的运镜实现。普通接缝与真实连续生成链分开。
6. 输出与编舞一致的 storyboard，逐镜核对机位、光线、人物可见部位、空间和路径是否自洽；H3 仅转写导演决定，不重新创造构图。阶段合同查真实时间、结构和引用，审美由独立 AI/导演判断。

视角原文以动作库 I 章物理定义为准，E 章用于纪律与映射；实际选用时回读适用条目及本 Skill 对应章节。

**知识查询**：用 `knowledge search --library camera` 按所需观看关系、构图、光线或运动查原文章节；`--library continuity` 查接缝和资产状态。真实动作库 I 章视角仍以原文为权威，不用搜索排序代替机位判断。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/viewpoint-and-coverage.md](references/viewpoint-and-coverage.md) | 观看目的、镜头语言、构图、局部特写、物理视角（§0–2） |
| [references/trajectory-and-review.md](references/trajectory-and-review.md) | 摄影路径、触发、落幅、Hero 锁定及设计自检（§3–9） |

先读核心执行卡，再读取当前任务适用的详细原文；执行卡不是完整专业知识。已有视频工程用 `reading plan --project P --stage design` 定位，`reading page` 按原文行号续读。参考图映射在 prompts 阶段也可回查。尚未建工程时直接按上表打开适用章节。v2 的适用原文由阶段回执绑定来源身份，不自动全文注入；v1 保留全部旧正文覆盖。与根 SKILL.md 的现行版本口径冲突时以根入口和现有实际合同为准；不要恢复已退役的额外门禁。

## DICI 能力接口

`creative.camera_design` · 输入 `scene_plan` / `choreography` · 输出 `camera_plan` · 不拥有表演、资产生成、模型运行时选择。导演按能力请求调用；摄影机设计只写物理观察位置、运动和剪辑关系，不写节点、模板或 `first_frame` 槽位。

