# 光影揭示与剪影反差（Lighting Reveal & Silhouette Contrast）

> L2 判断层，不是固定模板，不新增 Schema / Gate / JSON。
> 核心问题不是“把灯关掉”，而是：**什么时候展示细节、什么时候隐藏细节、为什么在这个瞬间这样做，以及这个效果应该由哪个制作环节实现**。
> 必须先做“实现方式选择”，再写各段提示词。慢歌的节奏与卡点写法见同目录 `SLOW-SONG-ACCENTS.md`。
> 证据更新（2026-12-30）见 §5。0.2MP 实心剪影暗场的局部效果曾获用户认可；真实逆光无衣人体轮廓写法在一个圣诞舞厅双人暗场舞蹈项目的成片（如 SEG01-J02）中获用户验收，后续该项目的暗场提示词统一沿用。该验收覆盖该项目的暗场镜头效果，不扩称为跨引擎、跨题材或全部动作质量验证。

## 0. 先做实现方式选择（本模块最重要的一节）

> 适用问题：从亮灯到关灯只剩剪影，观众要看到光线消退的过程，还是只看到前后反差？先分清灯灭、曝光变化与切到暗场。

先分清人物为什么暗，再决定何时切。摄影、轮廓设计和切点是三个独立选择。

| 目标 | 做法 |
|---|---|
| 真人实拍、关灯后仍写实、人物挡住窗光自然变暗，保持完整服装落在暗影 | 选 **Backlit Silhouette**。亮背景测光，镜头侧无补光，允许暗部层次、发丝透光和地面反射。见 §5 的「写实逆光剪影｜保留服装暗影」。 |
| 真人实拍、逆光中呈现无服装外轮廓的真实人体轮廓，只保留头饰、鞋型与鞋跟 | 仍选 **Backlit Silhouette**，但在暗场 Job 的参考权责中释放服装，只保留身份、发型、头饰、身体比例与鞋型，并用 §5 的「真实逆光无衣人体轮廓｜项目验收写法」。首帧条件生成时同步重绘无衣逆光首帧。 |
| 明确要实心纯黑、平面图形或严格剔除内部明暗 | 选 **Solid Black Silhouette**。以目标首帧控制形状。见 §5 的实心暗场原句。 |
| 要从完整服装轮廓改为无衣人体轮廓 | 不能只靠逆光让裙摆或衣料消失；暗场 Job 必须释放服装权责，正文只写真实人体外轮廓，首帧条件生成时重绘对应的无衣逆光首帧。逆光只能压暗已有实体，不能让服装遮住的背景重新出现。 |
| 要在指定帧切换 | 两种风格都可按 §3 分任务硬切。每段内光位与曝光保持稳定。 |
| 要看到真实光线逐渐变化 | 可选单镜头 Lighting Transition，允许过渡过程。 |

用户说“黑”又要求自然欠曝时，以光源和曝光描述为准。别把“关灯”自动译为平面剪纸。

## 1. 核心视觉机制：视觉揭示 + 视觉隐藏

**Light Reveal / Visual Reveal（视觉揭示）** 与 **Visual Concealment（视觉隐藏）** 成对出现：

- **亮场（正常曝光）**：观众看清同一人物的完整服装、花纹、材质、颜色、配饰与鞋履。
- **暗场**保留人数、比例、姿态和透视。实拍看遮光与暗部变化，图形剪影看填色与边界。两者都要让观众看清支撑脚、手臂和人物之间的亮隙。
- 同一角色在亮暗场中保持身份、比例、姿态和空间关系连续。亮场展示完整服装；暗场按目标处理服装：保留服装暗影时服装连续，明确做无衣人体轮廓时，暗场不继承服装体积，只保留头饰、鞋型、鞋跟等识别锚点。

先回答三个问题：

1. 现在要隐藏什么视觉信息？（服装纹理、颜色、身份细节、繁复感）
2. 什么时候展示/隐藏什么细节？（哪一拍、哪一乐句、哪句歌词）
3. 为什么必须在这个瞬间这样做？（视觉冲击、关系/身体线条、感知反转、段落转折）

答不出来就不要用；普通日常舞蹈、用户要全程看清服装、音乐没有结构重音时直接排除。

## 2. 术语地图与边界

### 2.1 摄影/布光/曝光

| 术语 | 指向与边界 |
|---|---|
| Normal Exposure | 正常曝光；亮场完整呈现人物、服装、材质与颜色；不是过曝 |
| Exposure Control | 有意识地控制明暗层次；不等于本手法的全部 |
| Backlighting | 逆光；光源在主体后方或侧后方，可以保留细节也可以形成剪影 |
| Backlit Silhouette | 逆光剪影；主体正面欠曝、背景明亮，细节随光比自然减弱 |
| Silhouette | 剪影；以可识别外轮廓和姿态为主，不等于全黑 |
| Rim Light（轮廓光） | 只照亮人物边缘，主体内部仍可保留细节；**逆光剪影≠轮廓光** |
| Light-Dark Contrast | 明暗反差；利用亮区/暗部建立层次和冲击 |
| Low-Key / High-Key Lighting | 低调/高调照明；是整体明暗策略，不等于剪影/显影手法 |
| Background Overexposure | 背景过曝；可用于托出剪影，但需控制光晕吞掉发丝/手脚轮廓 |

### 2.2 剪辑与转场（关键区分）

| 术语 | 指向与边界 |
|---|---|
| Hard Cut（硬切） | 在两个独立镜头/独立生成任务之间做 0 帧瞬时切换；无溶解、无渐暗渐亮、无插黑帧 |
| Graphic Match Cut（图形匹配剪辑） | 两个镜头通过相似构图、位置、形态或图形关系建立对应；剪影反差硬切常用 |
| Match on Action（动作匹配剪辑） | 切点前后动作连续，观众感到同一动作瞬间发生视觉形态变化 |
| Pose Matching（姿态匹配） | 前后关键帧的人物姿势对齐，用于软对齐与减少硬切跳形；依靠提示词或普通参考时只是引导，仍须实际抽帧核对，不能宣称保证 |
| Composition Matching（构图匹配） | 摄影机透视、人物位置、人物比例、背景结构保持一致 |
| Tonal Contrast Editing（明暗反差剪辑） | 利用亮场/暗场的明暗落差制造冲击 |
| Cutting on the Beat（节拍剪辑） | 在音乐底鼓、军鼓、重音或乐句起点执行硬切；用真实音频分析，不只靠 BPM 网格 |
| Lighting Transition（照明状态变化） | **同一镜头内**照明状态变化；适合自然开关灯，不是换镜/匹配剪辑；不适合要求纯黑图形剪影+精确踩点的任务 |
| Exposure Shift | 曝光偏移；可画内也可后期，需明确层级 |
| Flash Transition / Flash to Black | 通过闪白/闪黑完成转场；是剪辑转场，不等于熄灯剪影 |
| Luminance Transition | 亮度渐变/亮度转场；本手法的精确硬切不使用渐暗/渐亮 |
| Rhythmic Editing | 按节拍组织剪辑与动作重音 |
| Jump Cut | 同机位跳切；会破坏姿态连续性，本手法避免 |

**三种做法不要混：**

- `Lighting Transition`：同一镜头内的照明改变。
- `Hard Cut / Graphic Match Cut`：两个独立镜头/任务的瞬时切换与图形对应。
- `Flash Transition`：用短暂强光做转场。

### 2.3 剪影/构图/姿态

| 术语 | 指向 |
|---|---|
| Silhouetting（剪影化） | 将主体处理为纯色剪影，去掉内部可见细节 |
| Solid Black Silhouette（黑色实心剪影） | 主体内部统一纯黑、无内部纹理、无面部细节 |
| Contour Redrawing（轮廓重绘） | 在关键帧阶段独立设计暗场外部剪影形状 |
| Body Silhouette | 身体外部形态、肩腰胯腿关系 |
| Pose Silhouette | 以剪影表达支撑脚、重心、手臂方向与动作意图 |
| Negative Space | 负空间；手臂/躯干之间、双人之间留出的亮隙 |
| Limb Separation | 肢体分离；避免手臂贴死躯干、双腿并成一块、双人粘连 |
| Silhouette Readability | 剪影可读性；不看服装细节也能辨认姿态、朝向、支撑与人物身份 |
| Dynamic Pose | 有方向感和运动感的姿态，不是静态摆拍 |
| Visual Center of Gravity | 亮区、暗区、人物与负空间共同形成视觉重心 |
| Shape Recognition | 靠外轮廓、发型和比例识别人物及动作 |

### 2.4 视觉叙事

| 术语 | 指向 |
|---|---|
| Visual Contrast | 让同一主体呈现不同观感 |
| Visual Reveal | 通过画面变化揭示新视觉信息 |
| Visual Concealment | 隐去部分视觉信息 |
| Visual Information Reduction | 从丰富细节收缩到简单轮廓 |
| Shape Contrast | 服装细节与人体外形形成反差 |
| Light and Shadow Storytelling | 用明暗变化表达情绪/关系/阶段 |
| Perceptual Reversal | 让观众重新理解同一人物或瞬间 |
| Visual Illusion | 利用光线制造与正常观感不同的视觉印象；需有动机 |

## 3. 明暗硬切与动作衔接

### 3.1 拆任务

把一个导演设计段拆成多个独立生成任务，每个任务只保持**一种**视觉状态。以 0–12.32s、切点 5.800s 为例：

| 属性 | JOB A（亮场） | JOB B（暗场） |
|---|---|---|
| 时间 | 0–5.800s | 5.800–12.320s |
| 时长 | 5.800s | 6.520s |
| 视觉状态 | 正常曝光、全彩盛装 | 按 §0 选择逆光或实心剪影 |
| 生成方式 | 正常 Ref2VA/I2V 生成 | 重绘首帧驱动的 I2V/FL2VA 生成 |
| 参考图 | 原始人物/服装参考 | 上一段实际画面重绘后的剪影首帧 |
| 摄影机 | 正常执行 | 继承上一段透视与构图 |
| 动作 | 前半段编舞 | 承接后半段编舞 |
| 转场 | — | Hard Cut（0 帧） |

如果后面再次亮灯，继续拆 `JOB C（亮场）→ JOB D（暗场）`；次数由音乐与导演设计决定，不为炫技反复切。

### 3.2 五步执行

1. **生成亮场任务**：只写正常状态下的人物、编舞、摄影、场景与音乐驱动；删除“后续变剪影/熄灯/曝光变化/黑色轮廓”等描述。
2. **提取切点实际画面**：在计划切点提取亮场实际视频帧，继承人物位置、姿态、手指与手臂方向、比例、摄影机透视、构图、背景空间与动作阶段。
3. **重绘暗场首帧（最关键）**：用图片编辑模型/绘画把实际帧改成独立的暗场设计：
   - 实拍保留立体空间、光源方向和光学质感，图形目标才统一内部黑值。若需重构外缘，先明确哪些发饰、鞋型等仍需保留。

4. **作为下一任务真实首帧**：用重绘图片做首帧条件生成（First-Frame Conditioning / Keyframe Handoff）；暗场生成阶段只负责动作延续、姿态变化、剪影稳定、摄影机运动、背景稳定，**不再描述从亮到暗的过程**。
5. **后期硬切拼接**：在时间轴指定位置直接拼接：0 帧转场、不交叉溶解、不渐暗/渐亮、不插黑帧、不插帧、不进行光流插帧，原始音乐时间轴连续。

### 3.3 视觉连续性与生成连续性分开

| 维度 | 要求 |
|---|---|
| 人物身份、比例、空间位置 | 连续 |
| 人物姿态、动作方向 | 连续（Pose Matching / Match on Action） |
| 摄影机透视、运动方向 | 连续（Composition Matching） |
| 音乐时间轴 | 连续 |
| 画面视觉状态、服装细节、明暗 | **瞬间改变**（Hard Cut） |
| 生成任务 | **独立**（分开推理/可分别返修） |
| 剪辑连接 | 硬切，不靠模型模拟 |

首帧能约束位置，不能保证速度。取前镜实际交付末帧，连看切点两侧相邻帧，核对支撑脚、升降相位和手势方向。方向一致而全身小幅错位时，可用鞋跟落地、折肘等局部开场。若前镜上升、后镜已下落，优先重选动作相位或返修。

## 4. 关键帧重绘清单

- 亮场切点帧必须来自实际生成视频，不用参考图硬凑；
- 保留姿态与手指方向、双人距离、人物占幅与机位；只改变需要反转的视觉信息；
- 先查首帧是否符合 §0 选择的光影目标，再查外缘。若实拍参考已经变成平面图标，回到真实切点帧处理。

- 背景保留并独立调亮/逆光，但不能亮到溢光吞掉轮廓；
- 发型轮廓与身高比例必须能区分两位人物（如短波波头 vs 双马尾）；
- 亮场切点附近与暗场首帧的姿态对应，硬切才像同一瞬间。

## 5. 提示词边界

### 亮场任务提示词

- 只写正常曝光、服装、动作、摄影、场景与音乐；
- 不写剪影、熄灯、暗场、纯黑、后续反转；
- 明确 `normal exposure`、完整服装与身份参考权责；
- 动作按 `SLOW-SONG-ACCENTS.md` 写清蓄势、加速、击点、制动、保持、回弹、释放与跟随；
- 每个任务内部可以不切，但整段视觉反差由任务间硬切完成，不写一句“全片 no cut”限制剪辑。

### 暗场有效原句｜H3 首帧驱动，0.2MP 实心剪影

> 知识性质：实测案例

用户提供的 SEG01-B 验证词，6.52 秒独立暗场，由亮场交付末帧重绘首帧。用户认可暗部表现，未认可舞蹈。以下为原文节选，整段在该条件下出片，未隔离验证单句贡献。

- 实拍基调与景别：`live-action photographic shot, a hard-cut continuation of the opening phrase in a close full-height two-shot at chest height, 50mm perspective`
- 旧版实心目标：`solid matte-black human-form silhouettes against a soft warm-gold Christmas ballroom backlight`
- 光源与空间：`A soft bright warm-gold-white backlight from the moon window and candle wall lifts the two black contours off the background, with tree lights screen-left, candles screen-right and warm reflections on the floor.`

只借暗部时，按现有镜头替换光源、景别与场景。动作另从舞句设计取，人物、发型和配饰由当前参考决定。首帧权责取决于真实输入槽，不靠复制历史图片标签建立。

### 真实逆光无衣人体轮廓｜项目验收写法（Ref2VA 暗场）

> 知识性质：实测案例

一个圣诞舞厅双人舞蹈项目的暗场成片（如 SEG01-J02）获用户验收，后续该项目暗场 Job 统一沿用以下写法。它写的是真人实拍逆光：人物挡住窗光，身体自然压暗成写实、无服装体积的人体轮廓，只保留头饰、鞋型与鞋跟。验收边界是该项目的暗场镜头效果；动作质量与跨题材泛化另评。

**主体与保留权责（先把服装从暗场权责里释放）**

- `subject_definitions` 只写身份、`the face shown in <Picture N>`、发型、头饰、身体比例和鞋型，不写礼服、裙装或服装颜色。例：`Use <Picture N> only for her identity, the face shown in <Picture N>, her [hairstyle], [head ornament], body proportions and shoes.`
- `retention_analysis` 写 `Preserve [identity, hairstyle, head ornament], body proportions and shoe shapes. Release the reference outfit, pose, backdrop and crop.`
- `summary` 的明暗句写 `Fixed exposure for the bright window; real backlit silhouettes throughout.`
- 动作句用 `In backlit silhouette` 起势，必要时复述 `realistic body outline stays continuous, only head ornaments and shoe shapes readable`。双人用发型和头饰区分人物，不用服装颜色给剪影命名。

**暗场 detailed_description 核心段（可直接复用，按当前人物与场景替换称呼）**

`Expose for the warm white glass. All practical lights stay behind the dancers. No frontal fill. The dancers occlude the window and their bodies fall into deep backlit silhouette, shaped by real light and occlusion into a realistic unclothed human body outline. The outline stays continuous along the real head, neck, shoulders, torso, waist, hips, arms, legs and feet; no garment volume breaks the body contour. The hair merges into the shadow, and only the head ornaments, shoe shapes and heels stay readable. The silhouette interior remains naturally dark, with no facial features, material texture, outline strokes or decorative highlights. Real light passes through the spaces between limbs. Keep contact shadows, shifting reflections and natural motion blur; no drawn edges or painted black fill.`

**首帧与字段族**

- Ref2VA 暗场 Job 按六字段写：主体只授权身份、发型、头饰、体型与鞋型，曝光和遮挡决定轮廓，不写亮到暗的转换。
- 若暗场 Job 是 FL2VA、I2VA 等硬首帧模式，必须先把首帧重绘成同一构图的真实逆光无衣人体轮廓，再作为该 Job 首帧；不要拿亮场全彩服装首帧作硬首帧，只靠文字抹掉服装。亮场与暗场仍拆成独立 Job 后硬切。
- 这是写实逆光人体轮廓；目标是实心纯黑图形剪影时，仍用上面的 Solid Black Silhouette 原句与首帧重绘流程。

### 写实逆光剪影｜保留服装暗影（旧候选）

> 知识性质：已淘汰

用户反馈旧画面偏卡通，要求人物因遮光自然变暗。可沿用上面的摄影和空间表达，去掉实心填色及剪纸指令。以下写法保留服装暗影，适合目标仍是“保留服装轮廓、只是自然落入暗部”的镜头；若目标是真实逆光无衣人体轮廓，会带出服装体积，应改用上一节。尚未单独做 A/B 验证。

`Live-action cinematography throughout. Expose for the luminous window panes behind the dancers and hold that exposure. With no camera-side fill, their faces and clothing fall naturally into deep shadow. A few loose hairs catch the window light as they turn. Reflections shift across the floor with each transfer of weight.`

复核转身时发丝和暗面是否随遮挡变化，地板反射是否跟脚。若人像仍过亮，先查首帧正面补光与曝光。若剪影已经像贴纸，先查图形化的首帧和措辞。

### 本案例失败观察（未完成 A/B 验证，不是通用禁用词）

> 知识性质：失败观察

以下是 2026-12-28 旧版 12.32s 单次生成提示词里观察到的问题记录，**不作为禁止写法**：同一个词在别的场景或工作流里可能完全正确；没有做“删掉/换掉该词”的对照生成，不能把失败归因于词本身。

| 当时写法 | 当时上下文里的问题 | 什么时候仍然可用 / 需要改什么 |
|---|---|---|
| 同一 12 秒任务写 `One unbroken take`、`No cut`、`Front key drops away` | 这组词把“亮→暗状态转换”塞进一次推理，实测只得到普通逆光/压暗，且开始变暗时间早于标记 | 如果本来就要一个连续镜头自然开关灯，这些词是正常的；要做瞬时纯黑剪影，应拆任务后分别写亮场与暗场提示词，而不是把它们列为禁用词 |
| `Warm-gold-rimmed black silhouettes` | 实测容易得到普通逆光轮廓光人像，内部仍有细节，不是实心纯黑 | 如果美术目标就是逆光轮廓人像，这个词可用；要实心剪影应改用对应描述并在关键帧上先验证轮廓 |
| `Layered tulle train falls dark and opaque` | 实测即使变黑，薄纱拖尾仍透光、外轮廓仍是礼服拖尾 | 自然暗场可用类似描述；要求形态反差的图形剪影时，不能只靠文字，应在关键帧重绘阶段处理 |
| 只写 `sharp` 等形容词 | 旧 0.4MP 两轮里动作卡点感弱；是否由缺形容词导致未做对照验证 | 形容词可用，但速度曲线（蓄势/加速/击点/制动/保持/释放）目前只是待验证写法，不是已验证因果 |
| 加载卡点 LoRA、权重 1.5、预检通过 | 这些只证明链路加载成功，不等于动作卡点生效 | 这是验收边界而非提示词禁令；是否有效仍看成片动作与拍点对齐 |

### 保留造型的轮廓光｜背光曝光、rim light / exposure lock

需要保留“灯熄灭”的瞬间且人物仍保留原有服装和造型时，先让脸部受主光，再撤光，逆光位置和曝光保持。借步伐把手臂移出躯干投影，轮廓才读得出动作。候选写法，未实测：`The dancer starts in soft frontal light. As her arm opens away from her torso, the key light snaps off. Exposure stays locked on the window behind her. A narrow rim of light traces the moving shoulder while the front falls into shadow.` 比较暗部是否仍有明暗层次、轮廓是否随动作变化。若要求亮暗硬切，仍按 §3 分段处理。这是保留现有造型的轮廓光写法；若目标是真实逆光无衣人体轮廓，改用上上节的验收写法。

## 6. 变化路径与扩展（按需选择）

- **显影式（暗→亮）**：先剪影、后重绘亮场首帧并生成亮场任务；用于出场、相遇、副歌释放。
- **隐形式（亮→暗）**：先亮场、后重绘剪影首帧并生成暗场任务；用于收回、内省、段落交接。
- **亮→暗→亮 / 暗→亮→暗**：多任务交替，必须有两次明确戏剧支点，切点数量经音乐结构确认。
- **彩色逆光剪影**：保留背景光色，主体暗部按所选目标处理。
- **频闪剪影**：用多个极短任务或后期节拍硬切实现；短、克制、有听觉动机，避免长时间密集频闪。
- **透光材质反差**：在关键帧设计里只让薄纱、丝绸外缘透光，主体仍保持不透明；这是保留服装的透光效果，不代替无衣人体轮廓（后者按 §5 的验收写法释放服装权责）。
- **体积光剪影**：用实景雾气/光柱建立空间层次；需真实光源与安全环境。

**不适用**：普通日常舞蹈、无照明叙事、用户明确要全程看清服装、没有明确重音/乐句结构、剪影无法区分人物、动作过小读不出姿态。

## 7. 调用方式与边界

沿用 `L2.lighting_reveal` 的路由与镜头选择，只写回导演母稿、参考绑定和实际提示词。慢歌动作与卡点另查 `L2.slow_rhythm_accents`。
