# G6 刀片裙单手侧悬 720° · 完整教程

> 来源：用户 2026-12-13 提供的教程与 Segment 02 原始提示词（军帐、80 BPM、20 拍、45s 续接版）。
> 定位：G 章 Hero Action 库的完整案例；索引条目见 `../dance-motion-chain-h3-Rev1.14.md` 的 `G6`。
> 状态：未实拍验证；H3 实现度 C，先按本条生成，再按出片检查决定保留或降级。

## 0. 动作心智模型

一句话：**腰是圆心，裙子是一圈固定在腰上、竖立朝镜头的环形布；上半身和撑地手从圆心向下伸到地面，腿从圆心向上伸。**

四阶段，缺一个就会崩：

| 阶段 | 身体状态 | 作用 |
|---|---|---|
| ① 垂直站立 | 双腿垂直地面，正常站 | 起始，必须有 |
| ② 冠状面张开侧倒 | 屈膝蹬地，双腿沿冠状面从垂直向外打开，身体侧倒 | 角动量在这一步积蓄，最容易漏 |
| ③ 单手撑地 720° | 单掌前侧方落地为唯一支点，非对称斜水平悬空，绕轴转两圈 | 旋转主体 |
| ④ 四步防穿模起身 | 收腿 → 裙在腰周垂落 → 脚落到裙外 → 躯干最后起 | 防止人从裙子里穿出 |

之前所有失败，本质都是跳过了②，或把③理解成了“后弯桥式”。

## 1. 主体与参考图权责

- `<Picture 1>` 锁定身份、身材、服装廓形、配饰，是最高权威。
- 保留一行运动学短锚点：`layered huge sheer gown`、`full-circle multi-layer skirt`、`long sheer sleeves`、`lower-back trailing ribbon`。这些决定裙子能不能炸开。
- 颜色全部归 `<Picture 1>`，正文写 `All color is carried by <Picture 1> only — no color is named`。
- 刀片旋转必须写 `full-circle multi-layer skirt`（整圆多层裙），否则模型不知道“有什么可炸成圆盘”。
- 零文字会在大动作时丢服装、动作变形；写太多颜色纹样会图文打架。正确是“短锚点、不命名颜色”。

## 2. 环境与灯光

- 图1锁环境时，整段省略环境定义，并用正向锁定写环境保持 `<Picture 1>` 不变（`background stays exactly as <Picture 1>`）。若所用后端有负向字段，可另记 `no background redraw`；H3 Ref2VA/T2VA 主链路没有 `negative_prompt`，不要把负向词塞进 H3 BODY。
- 例外：图1只锁人物、环境自定义时才写环境，且不命名颜色，只用材质/光影/明暗词（`heavy drapes`、`polished dark wooden reflective floor`、`lantern bokeh`、`firelight`），并预留足够地面半径给旋转。
- 刀片裙摆要“透、利、分层”，靠逆光/轮廓光打穿薄纱：
  - 主光给方向（`warm-toned key, upper-left 45°`），去掉色相词只留色温倾向；
  - 旋转时 `backlight catches every sheer layer`，裙摆边缘才会“刀片化”；
  - 灯光全程恒定，静止/慢落靠身体，不靠灯光变化。

## 3. 音频与时间

- 多段视频每段写 `CONTINUES from previous segment — does NOT restart`。
- 标清 BPM、1 拍时长、强拍位置，让“侧倒 / 撑地 / 旋转”卡在强拍。
- supplied 音频标 `fully_copy`，舞蹈去适应音频，不反过来。
- 原始 45s 续接段：80 BPM，20 拍；beat 21 strong 进旋，21–24 完成 720°+四步回收；25–28 双袖开花；29–32 快速圆场；33–36 点翻身；37–40 签名极慢下落（音乐全奏高潮后鼓点抽空，只留一声长埙）。
- 换曲时只保留“4 拍核心”，其余按新曲重排。

## 4. 核心 4 拍（H3 可粘贴）

`[Beat 1 strong] STANDING PREPARATION AND SIDE-DROP INITIATION.` Begin upright with BOTH LEGS VERTICAL to the ground, feet under hips. Softly bend knees, sink weight onto the supporting leg; the support arm swings down-forward, the other arm opens for counterbalance. The driving foot pushes off and BOTH legs begin to OPEN along the CORONAL PLANE away from vertical — this opening out of vertical is what builds rotational momentum, not a separate upper-body twist.

`[Beat 2 weak] OPEN FROM VERTICAL INTO THE OBLIQUE HORIZONTAL.` As the body tips sideways the palm plants ANTEROLATERALLY (beside and slightly ahead, NEVER behind) as sole contact, arm extended, shoulder stacked over wrist. The driving leg sweeps up the same coronal path and extends toward the top; the other leg opens bent. Travel continuously: vertical standing → tilted intermediate → oblique side-suspended near-horizontal, ONE unbroken motion. ASYMMETRIC (one leg up, one bent open), NOT a backbend bridge, NOT prone; head drops toward the floor, gaze down. The waist-fixed skirt begins radiating.

`[Beat 3 medium] ONE-HAND 720 SPIN.` The instant the asymmetric line is established, momentum from push-off + coronal opening + shoulder-against-hip twist drives a full 720° around the near-vertical axis planted wrist → shoulder → hip. Hold the asymmetric leg line. The skirt blooms into an UPRIGHT, CAMERA-FACING petal disc, body through its hollow center, limbs never cutting fabric. As the second 360 completes, the raised leg begins to retract.

`[Beat 4 weak] CLIPPING-FREE RECOVERY.` retract raised leg → skirt falls around waist → feet land clear of hem → palm press → torso rises last → skirt settles around legs.

为什么必须有 beat1→beat2 的“张开”过程：breaking 单手转的角动量是蹬地+摆腿“甩”出来的。让模型从站立直接跳到悬空转，它没有动量来源，只能“飘”上去 → 零重力感、转不动、姿态怪。

## 5. 镜头、剪辑、表演

- 旋转用 `WIDE + LOW`（相机贴近地面）+ `eye-level-to-slightly-upward` + 正面，把完整的人和竖立圆盘都装下。
- 侧倒时相机随身体轻微下降，起身时随身体轻升。
- 禁 `top-down/high-angle`：俯拍会把竖立圆盘压平、还把人拍没。
- 慢落签名段相机完全静止，用静对暴烈音乐。
- 旋转全程一个连续镜头，不硬切；bullet-time（英雄时刻）也嵌在长镜头里，不切进切出。
- 旋转时头垂向地面，表情平静、专注、带一丝超然；不笑、不龇牙、不做夸张表情。音乐越暴烈、舞者越静。

## 6. 身体力学

`ENTRY PATH MANDATORY, one continuous motion:` upright (legs vertical) → soft knee bend & weight sink → coronal push-off, legs open away from vertical → side drop as palm plants anterolaterally → legs open into asymmetric oblique-horizontal (driving leg sweeps up & extends, other bends open) → ONLY THEN spin. Never snap from standing straight into the spin.

- 动力 = 脚蹬地 + 冠状面开腿 + 肩胯反拧；不是手臂硬拽，不是头先走。
- 支点 = 单掌前侧方（旁侧略前，绝不身后）；肩叠在腕上。
- 姿态 = 非对称斜侧悬空（一腿向上伸直、一腿弯曲侧开）；不是后弯桥式，不是俯卧；头沿脊柱垂向地面。
- 轴 = 近垂直，腕 → 肩 → 胯。
- 回收顺序强制：收腿 → 裙在腰周垂落 → 脚落裙外 → 掌压地 → 躯干最后起；全程由撑地臂支撑，没有零重力漂浮。

## 7. 裙摆物理与防穿模

三句话必须同时写：

1. **拓扑**：裙子是固定在腰的一圈布，只占外圈（outer ring），身体只走圆心中空区（hollow center），四肢永不切断面料。
2. **级联**：pelvis → waistband → inner → middle → outer hem，逐层延迟。
3. **防穿模起身**：raised leg retracts → skirt falls AROUND THE WAIST（never over head/upper body）→ feet land clear of/outside the hem → torso rises last → skirt settles vertically around legs；并写死 no-interpenetration：裙不蒙头裹身、肢体不穿裙边、脚不踩布。

穿模根因：写“leg pierces through disc（腿刺穿圆盘）”+“skirt collapses inward 同时起身”，模型就让人从塌下来的布里顶出来。改成“环形只占外圈 + 先收腿、裙在腰周垂、脚落裙外、身体最后起”即可。

## 8. 避错约束（按后端转写）

> 下列条目是旧动作参考 / SD 类可负向提示后端保留的负面约束写法。H3 主链路没有 `negative_prompt` 字段；用于 H3 时逐条改写成正向可观察状态或动作/构图锁定，不要把本节的「禁止/绝不」原句直接塞进 H3 BODY。


- 正文不命名颜色（颜色由 `<Picture 1>` 携带）。
- 全片只一次地面旋，不额外随机加转。
- 禁止从站立直接进旋；垂直→冠状面张开→斜侧悬空必须可见。
- 非对称斜侧悬空，不是对称后弯桥式，不是俯卧。
- 单掌前侧方，绝不身后。
- 双腿非对称（一腿向上伸直、一腿弯曲），绝不两条平行腿。
- 头垂向地面，绝不后仰看天。
- 防穿模：身体/肢体不穿裙；裙是腰固定环，身体只在圆心中空区；裙不蒙头/脸/上身；裙不向内塌；先收腿再起身，脚先落裙外再站；脚不踩布、不缠布。
- 禁俯拍/高角度；禁零重力漂浮。
- 签名慢落段禁快动、禁移动相机；面部不对暴烈音乐做反应；静止必须靠减速赢得，不是突然 freeze。

## 9. 九坑速查

| # | 错误写法/理解 | 正确写法 |
|---|---|---|
| 1 | 后弯桥式 backbend bridge、胸朝天 | 非对称斜侧水平悬空 oblique side-suspended |
| 2 | 手在身后撑地 | 手在前侧方 anterolateral |
| 3 | 双腿平行 45–60° | 一腿向上伸直、一腿弯曲侧开（非对称） |
| 4 | 头后仰看天 | 头沿脊柱垂向地面、看撑地手 |
| 5 | 水平圆盘 + 高空俯拍 | 竖立朝镜头圆盘 + 贴地平视微仰 |
| 6 | 站立直接进旋转 | 垂直站立→冠状面张开→侧倒→才转 |
| 7 | 裙摆内塌同时起身→穿模 | 收腿→裙在腰周垂→脚落裙外→躯干最后起 |
| 8 | 零文字锁图→丢服装变形 | 图1主锁 + 一行运动学短锚点 |
| 9 | 写颜色纹样 | 颜色全部归图1，正文不命名颜色 |

## 10. 一句话总纲

让模型先看到“人怎么从垂直站立、靠蹬地摆腿把自己甩成侧水平”，再看到“腰上的环形纱裙被离心力立起来炸成朝镜头的花瓣盘”，最后看到“收腿、垂裙、脚落外、身体最后钻出腰口”——起势有动量、旋转有支点、起身不穿布，这个动作就成了。

## 11. 出片检查与降级

出片后先看三处：

1. 是否真的从垂直 → 冠状面张开 → 侧倒，而不是直接飘起。
2. 是否单掌前侧方支撑、非对称斜线，而不是对称后弯桥式。
3. 起身是否收腿 → 裙垂腰周 → 脚落裙外 → 躯干最后起，而不是从裙里顶出。

任一处失败，降级为“单掌侧悬 360° + 裙盘半开”或“站立平转 2 圈 + 裙摆展开”，不要用更多形容词硬修。
