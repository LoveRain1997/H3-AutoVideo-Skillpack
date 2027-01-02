# Physical Camera and Movement Discipline

## Physical camera description

A complete viewpoint defines:
1. camera's physical placement in the shared environment;
2. height above floor and relative to performer anatomy;
3. distance to the performer;
4. front/side/rear/three-quarter relationship;
5. optical axis and target;
6. visible perspective and foreground results;
7. movement trigger and path;
8. end camera position / final framing.

**Physical relations are primary; numbers are auxiliary anchors.** Items 2–3 are described with spatially meaningful natural language — close to the floor / knee height / waist height / eye-line / directly above; extreme close / close / medium / full-body wide. Focal length, angle or distance numbers may appear only as auxiliary style anchors and must remain consistent with an independently executable physical relation; never use a number alone or as a substitute for position, height, distance, path or optical axis. Only time codes (audio, Segment, `[Shot N]` cuts) remain primary precise numbers.

Two viewpoint methods, both valid:
- **Real-camera placement**: a gimbal / slider / handheld camera physically located in the shared space.
- **Imagined camera placement (虚构机位法)**: define the view by imagining a device placed somewhere — a phone lying flat on the floor looking up, an action-cam at the dancer's feet, a camera behind the shoulder, one hugging the skirt edge, one directly above, one passing under a raised arm. Phrase as a viewpoint, not a prop; the device is NEVER visible. Keep the face recognisable even at extreme low viewpoints; avoid perspective distortion.

The camera and rig are never visible unless the user explicitly requests a behind-the-scenes shot. The perceived angle must result from real physical placement, not digital rotation, crop or warp.

## Physical view families

The source 25-view library includes: natural eye-level; slightly low; waist-level; knee-level; floor-level extreme low; worm's-eye; elevated high; extreme high; true top-down; diagonal overhead; true side profile; front three-quarter; direct rear; rear three-quarter; physically close extreme close-up; ground-level side; close rear tracking; human handheld; Dutch roll; tilt-up; tilt-down; and further physical-viewpoint response/shot-structure rules.

Use the canonical physical-position source for full prompt blocks; this summary is only a map.

## Movement discipline laws

- POSITION: know where the camera physically is.
- RELATION FIRST: express real geometry; if angle/focal/distance numbers are used, pair them with an independently executable physical relation and keep them consistent, never as a standalone measurement.
- OPTICAL AXIS: name what the lens is actually aimed at.
- DISTANCE: subject and camera travel can change their separation. A zoom changes field of view without moving either one.
- HEIGHT: height changes only if the camera rises/lowers.
- SIDE CHANGE: moving from front to side or rear requires a physical path.
- TRIGGER: movement responds to a dancer action, music event, spatial reveal, or a deliberate camera-only motivation; timing may lead, sync, trail, or deliberately hold.
- DANCE: camera supports readable choreography; intentional static observation and filler-free movement are both valid.
- POSITION CHANGE: dancer relocation should be purposeful; camera or subject may carry the reframing as the director chooses.
- HERO LOCK: a director may choose a stable camera for important movement/line/face payoff, but Hero is optional and not a quota.

## Five-part camera block

`CAMERA POSITION → CAMERA GEOMETRY → CAMERA MOVEMENT → MOVEMENT TRIGGER → END CAMERA POSITION`

For a fixed camera, explicitly state movement none and trigger none.

## Primary camera vocabulary

PUSH-IN / PULL-BACK, TRACK, PASS, WRAP, RISE, DROP, FLOOR SLIDE, OCCLUSION, REVEAL, WHIP PAN, RECOIL, HERO LOCK.

Each vocabulary item must be expanded into a physical path with start and end. Avoid camera “catalogue” prompts that stack many motion names without a motivated path.

## Camera-motion combinations

The advanced source contains ten tested path combinations (e.g. front-follow→side-travel→shoulder-pass→front-reacquire; side-follow→overtake→physical turn→reverse-follow; upper-body-follow→camera drop→footwork→rise→face). They are reusable planning recipes, not required moves. Choose only when choreography and spatial layout justify them.

## Distinguish apparent reframing from physical movement

A fixed viewpoint with constant focal length differs from optical zoom (focal length changes without translating the camera), a dolly (distance and parallax change), a rise/drop (height and viewing relationship change), tilt (optical axis changes without translation), and a subject moving toward the camera. A handheld camera is not necessarily moving. Check foreground/background geometry and subject support across the event before naming the mechanism; use uncertainty if frames are insufficient. A hard cut changes shot, not necessarily generation Job. A continuous change of viewpoint is not a cut. Cases V1–V3/B02/B03 and the later comparison in `source-library/video-reverse-t2va-13.md` illustrate both useful patterns and historical misclassification; never resolve conflicting source accounts by keyword. Lighting is anchored in the world, not to a camera: changed view may alter apparent highlights, reflections and shadows while the actual source and exposure policy stay consistent.

## 物理机位与人物朝向

> 适用问题：想让运镜更丰富，哪些信息要靠摄影机移动才看得见？先比较人物接近、机位绕行和换观看角度分别会改变的前后景关系。

物理摄影机视角从观众必须看见的动作出发。写清起幅的摄影机高度、距离、光轴和人物朝向，分别走一遍身体路径与摄影机路径，用背景视差、画缘遮挡和落幅检验。镜头绕行、人物转身和画面横滚（roll）是三件事。若只看到脸变大，先找固定的窗格或墙角，不能凭比例断定推镜。相对位移试演见[双轨推演](../skills/h3-camera-director/references/trajectory-and-review.md)。

角色朝向从正面、侧前（三分之二侧身）、正侧、侧背到背面。用脚尖、骨盆和肩线交代身体角度，转身回眸另记头眼相对胸口的转向。正上方说的是机位，腰部局部说的是裁切。入镜手、持机手和遮镜手分别归人。把选定关系写入该路线原有镜头设计，提示词用可见动作表达，不搬运编号。动作库 camera-catalog 只定位原文；[舞摄同步](dance-camera-synchronization.md)负责音乐与身体时位。下文按画面问题查竖屏运镜案例和光色连续性。

### 运镜的丰富度与节奏反差

> 适用问题：摄影机总在动，画面为什么仍然单调？试排同一动作的两种观看关系。

先看相邻镜头让观众看到了什么。连续三次从全身推到脸，即使换了轨迹，观众也一直在等同一种结果。试一次让镜头提前越过人物，空出她将要进入的位置；再试一次落后半拍，留下她刚离开的空间。前者制造期待，后者让离开有分量。只有动作本身需要看完整时，保持距离，让一个完整舞句穿过画框。

比如交接手势时，侧移让前景的手先掠过舞伴，再露出回应；留在正面则同时读到两人的时间差。选择能讲清关系的一种，给下一镜留下接力点。自由机位可在远近、高低、弧线与静观之间形成对照。锁定一镜到底时把变化做在镜内；若还锁了机位，就靠人物进退、转面、遮挡与纵深改变观看距离，背景尺度保持稳定。任何案例都服从用户锁定项，避免每到 Job 开头重回正轴。

## 竖屏运镜案例｜安全裤系列反推

> 知识性质：候选

来源为蓝发女仆系列 V01 / V02 / V03 的 9 / 3 / 8 条镜头记录。下列秒点是源片定位，机理是试拍选项，未经 H3 对照验证。借摄影关系时不继承人物、服装、场景或剪辑特效。

### 手持贴脸自拍长镜与轻横滚
V02 0.00、3.75、8.00 秒。贴脸广角自拍时，镜头略低于眼睛、约一臂远，侧前看脸。持机侧前臂留在下角，另一手抬起时机身小幅上仰；用背景竖线分辨横滚与歪头。近距广角会放大靠近镜头的手。

### 固定机位人物前倾与手掌遮镜收尾

> 适用问题：手机手势舞限定原地一镜到底，怎样让演员两次走近的景别不同，又让背景尺度稳定、手势和脸各有空间？
V03 0.71、1.83、4.79、6.04、12.75 秒。平视中距离，先看手势，再由人前倾扩大近景，背景尺度保持。近距微晃可以来自持机腕。掌心从下角靠近直至盖满画面，留出起手路径，避免凭空切黑。

### 正面略低开场与微推
V01 0.00、1.96、12.08、13.33 秒；V03 0.00、7.92 秒。胸腰高轻微仰拍，给手与脸留空隙。先稳住开场手势，若背景视差支持实推，再让摄影机靠近至肩胸景。反推记录中的“固定微推”需辨明是分阶段运动还是人物靠近。

### 下俯上甩与侧脸转正
V01 0.42 秒。胸前机位不平移，随落手下俯，到手腕制动处快速反向上摇。人物由侧面转正，镜头落稳才读表情。要看清指尖接触，甩动提前结束。

### 极低机位上摇环绕与过肩回眸
V01 3.96 秒。贴地机位从落脚起，先上摇交代身体，再沿外侧弧线移至侧后，人物回头接目光。绕到背后时仍要看正脸，就让身体主动开肩，或缩短摄影弧线。

### 腰部半环绕与正上方鱼眼
V01 7.00、9.50、12.96 秒。若采用腰部180°环绕，保持半径绕行，靠背景横移读出空间。半圈只到对侧，回正须另有回程或人物反转。换成正上方时，鱼眼强调边缘弯曲，绕光轴转动画框与绕人移动分别设计，避免把两者叠成无因眩晕。

### 腰裙特写上摇与轻侧倾
V03 10.96 秒。腰高近距离聚焦手与织物的接触，随手离开慢慢上摇，保持手腕在画面内；轻侧倾只改变画面水平线。若目标是材质和动作，停在手离开的位置即可。

## 光色连续性与曝光漂移

> 适用问题：相邻镜头为何突然一暗，远景里像换了张脸？先比较脸部主光方向、背景亮度和遮挡，再决定调光还是换机位。

整片基准写在所属导演母稿，局部镜头只写变化及其触发、持续和恢复。把“暖”拆开，暖色窗光可以照在中性白衣上，木地板反光也不意味着整幅画面泛黄。

| 项目 | 控制什么 | 导演要定什么 |
|---|---|---|
| 光源色彩 | 灯本身的颜色 | 主光、环境光、反射光各是什么色 |
| 主光方向 | 人物受光关系 | 光从哪来、人物挡住光时哪里变暗 |
| 环境反射 | 环境对人物的影响 | 地板、墙面、灯饰把什么颜色反到人物或服装上 |
| 曝光 | 最终画面亮度 | 以哪一段为基准，哪些区域必须保留层次 |
| 白平衡 | 最终画面色彩还原 | 基准段的中性/暖白/冷白关系，何时允许偏移 |
| 后期色调 | 最终视觉风格 | 调色取向及刻意对比，不把固定滤镜当连续性 |

复看片段交界处及段中稳定帧，选同一受光面的肤色、白衣或墙面作参照。亮度均值突变可能来自暗背景占比、遮挡或刻意熄灯。先排除构图变化，再看脸上明暗、黑位层次和中性色是否一起偏移。需要时回查参考资产、实际曝光描述与后期调色。统计不能代替观看或定义统一阈值。

## 空间顺位与运动物理（赛车 / 特技原文提炼，可迁移到打斗、追逐、舞蹈队形、群像）

- **三维顺位锁定（谁在前 / 后 / 左 / 右）**：动笔前先确定每个主体的相对位置与朝向，并明确"超车或换位不可逆"——一旦越过，下一镜不能退回原位。不需要新建 JSON 台账，写进导演母稿或镜头文字里即可。
- **用实体参照写距离**：不写抽象米数，用参照物写相对距离（"前车尾灯充满后视镜"、"左肩几乎贴住对方腰侧"），防止隔空或穿模。
- **轴线与转向闭环**：追逐变迎头对撞、拐弯后方向乱跳，往往是没交代 180° 轴线与转向方向；转向前后各留一个可读的方向锚（地面标线、光向、路牌）。
- **惯性、重心转移与接触反馈**：急刹、甩尾、被撞击时重量先转移，悬挂或身体先压缩再回弹；接触瞬间要有双向受力反馈，不要"打空气"。
- **高速跨镜状态连续**：前后镜要接的是"位移了多远、朝向变了多少、速度与余势如何"，不只是"姿势像"。
- **镜面与反射几何**：后视镜、玻璃、水面里的左右与朝向要按光学事实写（车内后视镜看到后方来车，左右门外后视镜是镜像关系），防方向穿帮。
