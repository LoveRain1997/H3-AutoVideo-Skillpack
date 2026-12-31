# H3 prompt reference — blockbuster density（高密度电影级镜头写法）

> 适用：导演声明高密度电影级/特摄/机甲/灾难/史诗动作风格，或 Scene 有 `combat_events` / `vfx_events`、Shot 有 `action_previsualization`，需要把尺度、受力、接触、光学、环境、声音一次写到位时。**不是长度配额**：普通对白、克制文戏仍按实际需要写；信息效率可参考“每句是否改变画面或声音里的某个可见/可听事实”，但它是写作自检参考，不是字数或句子门槛，有意留白、重复、静态也可成立。
>
> 参照案例：`references/source-library/jushen-gaoda-case-index.md`（用户提供的 63 条 Ref2VA 提示词语料，机制索引，不含原文）。本文件只写可迁移方法；不复制任何角色、机体、场景或具体数值。

## 1. 目标：密而不糊、具体到物理事实

高密度不是堆形容词，而是把每个镜头写成一份可执行的摄影/动作记录：

- 谁/什么在画面里，材质、部位、当前状态（战损、装备、能量阶段）是什么；
- 摄影机在哪、用什么样式的运动、被什么触发、结束时停在哪；
- 动作/特效的来源、路径、接触点、受力方向、反馈与衰减；
- 环境继承了什么、本镜新增了什么变化；
- 时间点精确到本 Job 局部时间，最后一帧交接到什么状态；
- 声音只写物理发声体与结果，台词不在声景里重复。

一句话如果删掉后既不影响画面也不影响声音，通常可删；但导演有意设计的留白、氛围、重复或静态停顿也可保留。

## 2. Ref2VA 结构与职责

六字段顺序不变：`subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music`。高密度写法在各字段里的职责：

| 字段 | 写什么 | 不写什么 |
|---|---|---|
| 全局 Look Block（六段前一段，或 `detailed_description` 开头段） | 介质与光学（画幅/胶片/颗粒/滤镜/宽容度）、色彩与曝光基准、皮肤/材质规则、画幅卫生、`AUDIO LOCK`、配乐声明 | 不每镜重复同一段；不写与场景光源矛盾的调色；不写"像某片一样"当事实 |
| `subject_definitions` | 每个 `<Subject N>` 指认对应 `<Picture N>`，写清当前**状态与缺失维度**：体量、损伤部位、手持/挂载数量、能量/装备状态；关键识别锚点用 `strictly matching <Picture N>` | 不重写参考图已经给出的五官形状/脸型/肤色等静态身份特征，身份由参考图承担；眼神、眨眼、皱眉/微笑、下颌紧绷、嘴唇与口型等面部表演可写；不新增第二个 Subject 表示同一人物 |
| `summary` | Job 内按时间码分行的镜头计划：每镜一句核心动作+机位运动+关键结果 | 不写第二套与 `detailed_description` 冲突的切点时间 |
| `retention_analysis` | 参考权责关系（`fully_preserved` / `partially_preserved` 等）、必须继承的世界与状态、返修时点名要修哪一镜改成什么 | 不写抽象评分；不违反 `reference-map` 的真实绑定 |
| `detailed_description` | 全局锁定段（尺度/同高/轴线/数量/环境锚点）+ 时间起算说明 + 逐镜标签块或单段式镜头 | 不写术语名、硬件档位；不写无法兑现的精确帧级硬指令 |
| `overall_soundscape` | 1–2 句物理拟音：接触材质、远近、持续与衰减；可与台词并行的混音关系 | 不重述台词原文；不写观众配乐 |
| `non_diegetic_music` | 导演声明的配乐；未声明配乐时写 `N/A` | 不把 `ZERO background music` 当全路线默认 |

> 现行字段检查只要求六个段头按顺序出现；全局 Look Block 放在 `subject_definitions:` 之前（语料做法）或 `detailed_description:` 开头均可，但只写一次，且正文正文默认英文。

## 3. 全局 Look & Lock Block 骨架

写在提示词开头一段（或 `detailed_description` 首段），一次声明全部通用规则：

```text
<Medium & optics: e.g. live-action <genre> shot on <film stock / digital large format> with <lens family>,
<diffusion/filter>, fine film grain, <halation / bokeh / lens breathing>, zero black letterbox bars.>
<Grade & exposure: <color palette>, <contrast / exposure baseline>, <highlight roll-off>, <shadow treatment>.>
<Material & surface rules: wet / scratched / dusty / steam / rain response as declared by art direction.>
<Reference hygiene: Discard all grey studio backgrounds and split turnaround layouts of <Picture N>;
<Picture M> is used ONLY as the location/lighting anchor — never render an empty scene without the declared subjects.>
AUDIO LOCK: raw dry realistic physical foley only, <ZERO background music / OR: non-diegetic music per declaration>,
<ZERO unintended sources>. Non-diegetic music: N/A.
```

规则：

- 只在全局声明一次；镜头里不再重复整段光学/调色描述。
- 参考图含多视图、灰底、排版、插框时，必须写清"不继承"的部分；场景图只当环境/光线锚点时，必须写"不得渲染空镜"。
- 尺度/同高/轴线/数量等世界锁写在 `detailed_description` 的全局段（或 `summary` 后的锁定句），每镜不再重复整段，只在需要的那一镜提一次。

## 4. 逐镜标签块骨架（推荐用于动作/特效/机甲/特摄）

现行 prompts 语法要求：首镜写 `[Shot 1]`（不带时间码），后续镜头写 `[Shot N] At MM:SS.mmm, ...`（切点严格递增、在 Job 时长内）。参照语料的 `[Shot N: start - end | 标题]` 是把镜内起止写进标题；迁移时把镜内起止与标题放进该镜第一行，镜头头保持现行语法：

```text
[Shot 1]
<Lens/framing + action title>. Start state: At 00:00.000, <who/what is where, posture, support, visible state; what continues from previous frame>.
From 00:00.400 to 00:01.200, <phase behavior: preparation / drive>; at 00:01.300, <contact or decisive event>, <force direction, reaction on both sides>; at 00:01.700, <secondary reaction / environment response>.
Handoff: At 00:03.200, <exact body / prop / equipment / environment state the next shot inherits>.
Lens chain: <framing A> -> <optical event: focus hunt / defocus snap / push-in / whip tilt> -> <framing B>.
Camera: <real rig and placement relative to subject; trigger; path; end framing; how it reacts to impact>.
VFX & impact: Foreground <...>; midground <...>; background <...>; <layer source, motion, decay>.
Hit / damage: <what deforms, cracks, scorches, chips, or is displaced; what persists>.
Environment: Carries <inherited anchors>; New: <what this shot changes or leaves behind>.

[Shot 2] At 00:03.200, <cut description: what the cut reveals and where the camera now sits>.
Start state: At 00:03.200, <state inherited from the previous Handoff>; ...
...
```

简化写法：普通镜头可用一段 `[Shot N] At MM:SS.mmm, ...` 正文，但至少写清：起始状态 → 动作/接触 → 结果 → 结束交接；摄影机位置与运动；环境继承与新增；需要时补 `VFX & impact` / `Hit / damage`。标签名是写作组织方式，不是新增 H3 字段；在 `detailed_description` 内作为镜头正文的段落标签使用。

写法纪律：

1. **时间只有一个来源**：镜头头时间、镜内阶段时间、`Handoff` 时间都以本 Job 派生的局部时间为准，与 `drama-plan.json` 的 Scene 时钟换算一致；不出现 summary 与正文两套切点。
2. **起始状态接上一帧**：接续镜头第一句写清继承的姿态、持握、损伤、环境，不重置站姿或重新入戏。
3. **手递写到精确时间点**：每镜最后写 `Handoff`，下一镜 `Start state` 从这里长出来。
4. **动作链落到物理事实**：支点、重心、轨迹、接触点、受力方向、反作用，以及回收/持续状态（如有）；不写"快如闪电"。
5. **兵器/关键实体数量守恒**：`Strictly ONE <weapon/entity> strictly matching <Picture N>`；同一武器的收纳/握持/激活/发光轨迹都算一个实体；空手姿态（如剑诀）不算第二件兵器。参考图多出的挂载、多视图里的重复主体不进入画面。
6. **尺度用参照物写**：巨物/机甲写它与建筑、车辆、人群、门窗、树木的相对高度和遮挡；同框双方写同高/同眼线/左右站位；物理高度比与画面占比不能互相替代。
7. **镜头语法可以带焦段，但必须配物理关系**：焦段毫米数、画面占比、景别可以出现在全局 Look Block 或镜头标题里作风格锚点（同片口径统一）；同时必须写清摄影机在哪、离主体多远、看谁、主体占画面什么位置、怎么动。若已知目标模型对孤立数字不敏感，就让物理关系句独立可执行，数字只作辅助。
8. **接触与冲击写因果与反馈**：接触点、受力方向、受击者位移/形变、兵器/护甲/地面/雨水/烟的响应、镜头的反应；特效层（前景/中景/背景）各自写来源、形态、受影响对象、衰减；前景特效长时间遮挡必须写明何时让开。
9. **受击与损伤入账**：每镜 `Hit / damage` 写清形变/划痕/裂口/掉件；跨镜、跨 Job 用 `state_timeline` 与资产状态版本继承，不自动复原。
10. **环境写 `Carries ... New ...`**：继承的屋顶、街道、灯光、天气、烟雾与残骸每镜延续；本镜新增的破坏、火焰、积水写清楚。
11. **声音只写物理声场**：`overall_soundscape` 1–2 句，写发声体、材质、远近、尾音；台词只在时间轴写一次，不在声景重复；配乐按导演声明，不默认 `ZERO background music`。
12. **负向约束按需且有限**：针对已知风险写 `NEVER/STRICTLY/ZERO`（例如不继承多视图排版、不出现黑边、不出现无意的白闪/黑转场帧、不出现 2D 速度线与白风带、不新增人物或武器）；不堆砌否定句，不与正向描述冲突。
13. **精确帧级效果不写成硬保证（参考视频例外须明确）**：无参考视频的 T2VA/I2VA，`impact frame` / `hit-stop` / `step-frame` / `speed ramp` 可作为导演层节奏词，正文写可观察的物理观感（接触瞬间的短暂凝滞、镜头被冲击震动、随后回速），精确帧数留给成片审核后的编辑路线，不默认与模型生成叠加；有 `<Video N>` 的 Ref2VA 翻拍/动作迁移可按源时间明确写继承源视频的闪切/负片/半色调/故障等后期语言，但仍是参考引导而非逐帧保证（见 `POST-PRODUCTION-VFX.md`）。
14. **`retention_analysis` 保留/修复要具体**：保留哪些参考维度与镜头机制、点名哪一镜要改、改成什么可见变化；不写抽象评分或空泛要求。

非 Ref2VA（T2VA/I2VA/FL2VA/L2VA）：把 Look Block 写进 `integrated_multimodal_description:` 开头，镜头用 `[Shot 1]` 与 `[Shot 2] At MM:SS.mmm, ...`；不新增 `subject_definitions` / `retention_analysis`；参考职责用一句话说明。

## 4.1 高速动作镜头的六段思考顺序（不是 H3 字段）

写复杂高速镜头前，导演按下面六段想清楚；它们只是组织思路，最终仍编译进现有 `[Shot N]` 正文与 Ref2VA 结构，不新增模型字段，也不把六个标题原样丢给 H3：

| 思考段 | 要决定的事 |
|---|---|
| **Start State** | 初始身体支撑/重心、与对手的距离和朝向、已有特效/损伤/装备状态；同一生成/同一连续镜头内可写设计延续的动量，独立 Job 段界则按标准影视转场建立本段第一帧，不要求精确继承上一段动量 |
| **Action Chain** | 动作触发、发力路径、接触点、受力反馈、借力脱离、换位与下一击的预备如何重叠 |
| **Camera Chain** | 初始构图与机位、由什么动作触发运动、跟踪/甩摇/切入/滞后/重新捕捉、最后落在什么构图 |
| **Impact & VFX** | 接触反馈、光影响应、拖尾与粒子生命周期、前景/中景/环境反馈、残留如何进入下一镜 |
| **Performance** | 眼神、微表情、呼吸、身体张力、受击后的反应；人物不是只做动作的模型 |
| **Handoff** | 结束姿态、动量、位置、朝向、兵器/战损/特效残留；同一生成/同一连续镜头内写下一镜如何接，独立 Job 段界写所选标准影视转场与下一段自己的第一帧 |

密度纪律：

- **全局写一次，镜头只写变化**：光学/调色/世界规则/身份锚点/场景光照只在全局 Look Block 或锁定段写一次；每镜只展开当前动作、摄影、特效、受击和状态变化，不重复广播整段设定。
- **快慢反差不是每镜都塞满**：高速动作镜可以短促、只写关键接触与结果；情绪特写、假性停顿、慢速 Hero 可以短而准。需要两种节奏时用镜头切换/剪辑对比，不在一镜里同时要求急停、慢放、再加速的精确曲线。
- **阻尼式抵达与 living stillness（按需，见 [DAMPED-KINETIC-CHOREOGRAPHY.md](../../../references/film-directing-knowledge/DAMPED-KINETIC-CHOREOGRAPHY.md)）**：Hero/冲击/收束需要“快起—非线性减速—精准落幅—短暂停驻”时，写清摄影机与身体各自的减速、头发/衣摆/道具晚于躯干收势，以及停驻中的呼吸、眨眼或眼神；不要让所有运动层在同一瞬间硬停成冻结帧。精确 speed ramp/定格帧仍留给后期；不要因此把每个高速镜都改成减速停驻。
- **多级高潮（如导演选择）**：可按局部蓄能 → 结构成形 → 尺度扩大 → 释放 → 环境反馈展开；每镜承担当前一级或一次跃迁，不把全流程挤进一个镜头。这本质上是**观众感知尺度的改变**（人物内部 → 身体/道具 → 空间/建筑 → 环境/天空 → 回到人物），不是特效数量或亮度增加；跨镜头尺度控制与回收见 `references/film-directing-knowledge/VISUAL-NARRATIVE.md` §3，不规定固定镜头数。导演也可选择单峰、持续压迫、反高潮或直接切入结果。
- **交叉剪辑按导演设计**：动作峰值、情绪反应、重新锁定可以各有独立 `[Shot N]`，也可以同镜完成、用持续长镜头或有意省略反应；切回时写清新的距离/朝向（如设计需要）。
- **节奏密度按动作任务算，不按字数算**：一个镜头或 Job 只承担一个主要动作任务，连续多组攻防拆成独立镜头/Job，不把多组完整对招塞满同一窗口；镜内写清起势—爆发—接触停顿—卸力/借力的速度反差，不把每一段都写成等速全过程。命中停顿写可观察的短暂凝滞与受力结果，不写精确帧数（见 `references/film-directing-knowledge/COMBAT-CHOREOGRAPHY.md` §2.2）。
- **删慢过程副词与重复设定**：动作动词优先用明确方向和力度的实意词，不把 smoothly/calmly/steady/settles 一类词当默认连接词；服装、材质、光线、场景陈设在 subject/reference/全局 Look Block 写一次，动作正文只写本镜动作、空间锚、接触与结果。
- **动作密度**看观众能分辨的动作、接触、反应、光线与声音。英文里的同时动作要保留，删去只在句尾称赞画面、复述意义的评论。同一兵器和实体保持指代一致。见[画面写作指引](../../../references/writing-anti-ai-slop.md) §2、§4、§7。
- **丰富来自后果与纹理，不来自每镜填满同一张表**：每拍写清入态、发力、可见结果和出态；从镜头光学、身体力学、兵器/特效物理、环境互动、前中后景、表演反应、声音落点中按本镜主任务选三到五个写厚，跨镜轮换，不要求全上；连续三镜不要重复同一模块顺序或同一句式，一场里允许简写爆发镜、厚写压迫/受击镜和有意的呼吸留白（见 `COMBAT-CHOREOGRAPHY.md` §2.2.6）。
- **自然段落优先，标签块按复杂度使用**：普通武打和文戏动作写连续自然段落，句长随节奏变化；`Start state / Lens chain / Camera / VFX & impact / Hit / damage / Environment / Handoff` 仅在多系统高密度镜头中用于防漏项，不把普通镜头逐镜套成同一张固定表。若出片仍单薄，先补受力后果、镜头反应或环境变化中的具体一条，或拆镜减动作，不靠堆形容词和同时发生的特效层。
- **不复刻超长提示词规模**：不追求条目或字数指标，吸收的是导演信息密度——有效信息服务于导演声明的观看策略与必要事实，而不是每句必须变化。

## 5. 写后自检

- [ ] 全局 Look Block 只写了一次吗？介质/色彩/画幅卫生/声音锁是否与服务风格一致？
- [ ] 参考图清障写了吗（多视图/灰底/排版不继承；场景锚点不渲染空镜）？
- [ ] 每个 `<Subject N>` 是否绑定正确 `<Picture N>`，只补状态与缺失维度而不覆盖图像权威？
- [ ] 人物身份是否由目标参考图承担、没有重述五官形状/脸型/肤色等静态身份特征；眼神、眨眼、皱眉/微笑、下颌紧绷、嘴唇与口型等面部表演是否服务于本镜表演而非重画身份？
- [ ] 每镜是否有起始状态、镜内时间点、摄影机位置与运动、接触/受力/反馈、受击或损伤、环境继承与新增、结束交接？
- [ ] 兵器/实体数量、尺度参照、同框对齐关系写清了吗？
- [ ] 所有时间点是否与 Job 局部时间一致，是否存在两套切点？
- [ ] 声音是否只有物理拟音/声明配乐，台词是否只在时间轴出现一次？
- [ ] 精确帧级词是否没有写成模型必须兑现的硬指令？
- [ ] 是否避免了用形容词代替物理事实、用参考作品名代替具体描述？
- [ ] 全局设定是否只写一次，每镜是否只写当前变化而不是重复整段？
- [ ] 高速镜头是否写清动作触发、摄影运动/重新捕捉与落点构图？Moving Hero 是否保留可读焦点？
- [ ] 武打镜的运镜是否由起手、接触、错身或追击触发并有落幅，速度与招式同拍（起手预摆、爆发急跟/甩移、命中短顿/震动/滞后、收势回稳或再捕捉）？有没有退化成每镜平视双人、匀速慢推/平摇的普通文戏运镜？
- [ ] 如导演声明快慢节奏、多级高潮与交叉剪辑，是否按镜头/观看策略落地，而不是全部挤进一镜？如导演选择均匀持续密度、静止或反高潮，也成立。
- [ ] 如导演声明视觉高潮，是否改变观众对尺度的感知（而不是堆特效数量），是否有设计好的回收或有意不复原？
- [ ] 武打/高速动作镜是否一镜一个主任务、没有把多组完整攻防塞进同一窗口？开场是否已进入动作？命中瞬间是否有可观察的短暂凝滞与受力，而不是用平滑慢词带过？
- [ ] 打斗是否每拍写清入态／发力／可见结果／出态，纹理细节服务本镜任务？相邻镜头是否轮换模块与句式、有快慢简厚的节奏变化，而不是连续套用同一模板？
- [ ] 构图是否想清了画面为什么这样取景（视觉中心、前中后景、平衡/留白、几何与光影），而不是只写摄影机怎么动？

## 6. 反模式

- 把"电影感、史诗感、震撼、帅气"堆成段落，却没有镜头位置、接触点与结果。
- 把所有普通对白也套成七个标签的长篇大论，密度上升、可读性下降。
- 镜头焦段数字与物理机位/占幅关系二选一：只写数字不写关系，或只写"贴近"不写相对位置。
- 把语料中某个项目的 `50m`、四倍楼高、底部 18–24%、`ZERO background music` 照搬成通用规则。
- 每镜重新描述环境或人物自动复原；战损、湿身、残骸跨镜消失。
- 负向词堆几十条，与正向画面自相矛盾。
- 在 `summary` 写一套切点、正文写另一套；或把上一轮返修的评审语原样留在 `retention_analysis` 之外。
- 把全局 Look Block、身份锚点、世界规则或同一段光学描述在每镜重复一遍，用篇幅冒充密度。
- 如导演声明快慢反差、停顿或情绪呼吸位，检查是否落地；若导演选择均匀、持续高密度或长镜头压迫，也成立。不要单镜要求精确急停、慢动作、再加速和多次切镜，模型无法兑现时又靠后期重复叠加。
- 把多个完整攻防回合等速塞进同一固定机位长镜，每段都写“准备—接触—收稳”，用 smoothly、缓缓、慢慢、平稳等词抹平爆发峰值，或把服化道反复写进动作正文稀释动作信息。
- 把“丰富”做成每镜填满同一套槽位、同一模块顺序或同一句式，普通打斗逐镜套标签表；所有镜头一样厚、一样长，没有简写爆发、厚写重击和呼吸留白。
- 武打运镜只写“camera follows / slow push-in / pans left”一类通用跟拍，缺少与招式同拍的触发、急跟/甩移、命中短顿或滞后、前景遮挡和再捕捉；镜头运动与打斗节奏脱节。

## 7. 密度对照（原创示意，不是可复制模板）

低密度——只有结论，模型只能猜：

```text
Shot 1: A warrior blocks a heavy strike in the rain, cinematic, intense.
```

高密度——同一镜，全部换成可见/可听事实（中性原创场景，角色、场景与数值均不得照搬）：

```text
Live-action rain-night action cinema on anamorphic lenses with soft highlight halation, cold steel-blue shadows against muted amber streetlight, wet surfaces reflecting every light source; fine film grain, zero black letterbox bars. Discard any studio backdrop or turnaround layout from <Picture 1>; <Picture 2> is the weapon reference only — never duplicate it as a second sword. AUDIO LOCK: raw dry physical foley only, ZERO background music, ZERO synth drone. Non-diegetic music: N/A.

subject_definitions:
  <Subject 1>: The lone swordsman strictly matching <Picture 1>, holding strictly ONE weathered straight sword strictly matching <Picture 2> in his right hand; rain-soaked coat, hair plastered to his forehead.
  <Subject 2>: The larger attacker strictly matching <Picture 3>, gripping ONE heavy iron-tipped club in both hands.

summary:
00:00.000 - 00:05.000: Single Shot; the attacker swings down, the swordsman pivots and braces the blade overhead, sparks burst at contact, his rear foot slides back across wet pavement, both hold the bind until the end.

retention_analysis:
<Picture 1>, <Picture 2> and <Picture 3> are fully_preserved appearance authorities; the alley layout and lamp side come from the Scene art direction and stay fixed.

detailed_description:
Lock the alley: ankle-deep standing water, brick walls two meters apart, one sodium lamp on the left wall; every impact throws water off the blade; never change the layout or light direction.

[Shot 1]
Low medium shot beside the left wall looking slightly up along the alley. Start state: At 00:00.000, <Subject 1> stands screen-right with his back foot braced against a drain grate, blade raised in his right hand; <Subject 2> fills screen-left, club already descending.
From 00:00.500 to 00:01.000, <Subject 2>'s weight shifts onto his lead foot as the club drops in a straight arc toward <Subject 1>'s left shoulder; <Subject 1> drops his hips and snaps the blade up to meet it.
At 00:01.100, the club edge hits the flat of the sword above <Subject 1>'s forehead; a brief hard white spark bursts at the contact point, water sprays outward from the blade, and the camera jolts once. <Subject 1>'s rear foot slides one step back, heel throwing a fan of water; the blade holds with a visible tremor in his wrist. <Subject 2> leans in, club pressing down.
Handoff: At 00:05.000, blades locked at eye level, <Subject 1>'s rear foot at the alley's center line, rain streaming off both weapons.
Lens chain: Low medium from the left wall -> small push-in toward the contact point -> hold on the bind with slight handheld drift.
Camera: Handheld rig at chest height, one meter from the left wall, tilting up slightly; jolts at 00:01.100 then steadies.
VFX & impact: Foreground raindrops streaking across the lens and a thin splash sheet from the back foot; midground hard white spark at the blade edge and drifting steam; background wet brick wall with one sodium lamp halo.
Hit / damage: A fresh notch is cut into the sword edge; no break.
Environment: Carries alley walls, drain grate, left-wall sodium lamp and ankle-deep standing water; New: a fan-shaped splash trail behind <Subject 1>'s rear foot and falling droplets from the club.

overall_soundscape:
Rain patters on pavement and coats; iron slams flat steel with a single sharp clang and loud water splash; wet footsteps scrape, then the two blades grind under steady rainfall.

non_diegetic_music: N/A
```