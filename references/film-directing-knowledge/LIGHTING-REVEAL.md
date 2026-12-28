# 光影揭示与剪影反差（Lighting Reveal & Silhouette Contrast）

> L2 判断层，不是固定模板，不新增 Schema / Gate / JSON，也不替代业务导演。
> 它回答的是：**什么时候该展示细节，什么时候该隐藏细节，为什么要在那个瞬间这样做**，以及灯光状态变化如何被写进现有导演母稿与 H3 提示词。
> 只在“照明状态本身承担信息揭示或隐藏功能”时按需调用；没有这种戏剧功能时，不要求任何镜头使用。

## 1. 核心机制：视觉揭示 + 视觉隐藏

**Light Reveal / Visual Reveal（视觉揭示）** 与 **Visual Concealment（视觉隐藏）** 必须成对理解：

- **亮场（正常曝光）**：观众看清同一人物的完整服装、花纹、材质、颜色、配饰与鞋履——服装是信息，不是背景。
- **暗场（逆光剪影）**：保留同一人物、同一服装、同一比例与连续姿态，但服装的内部纹理、花色、褶皱、镶边与颜色收进阴影；观众只读到头发外形、肩线、腰线、四肢分离、身体重心和姿势轮廓。
- 变化的不是人、不是衣服，而是**照明条件带来的视觉信息量**。因此：
  - 不是换装，不是脱衣，不是服装变透明，不是身体涂黑；
  - 不是简单把整幅画面压暗，不是全黑，不是负片；
  - 暗场必须保留足够亮的背景或逆光，让外轮廓和姿态仍然可读；
  - 亮场恢复时，仍是同一套衣服、同一发型、同一姿态延续。

导演先回答三个问题，答不出来就不要用：

1. **现在要隐藏什么细节？**（例如花纹、材质、身份线索、华丽感）
2. **什么时候展示什么细节？**（在哪一拍、哪个乐句、哪句歌词恢复或撤离）
3. **为什么必须在这个瞬间这样做？**（为了让人注意身体线条、关系距离、孤独/陪伴、内心收回或重新出现；还是仅仅为了“好看”）
   若答案只是“这样很酷”，改回正常光照设计。

## 2. 术语地图与边界（不要把近义词混用）

### 2.1 曝光与照明

| 术语 | 指向 | 边界 |
|---|---|---|
| Normal Exposure | 正常曝光；亮场完整呈现人物、服装与材质 | 不是过曝，不是把颜色洗白 |
| Exposure Control | 有意识地控制曝光，让哪部分信息被看见 | 是整体曝光策略，不等于本手法 |
| Backlighting | 逆光；光源位于主体后方或侧后方 | 逆光可以保留面部/服装细节，也可以变成剪影 |
| Backlit Silhouette | 逆光剪影；主体正面欠曝、背景明亮，内部细节消失 | 与“轮廓光”不同，不能互相替代 |
| Silhouette | 剪影；以可识别外轮廓和姿态为主 | 不等于全黑画面；背景需要亮到托出轮廓 |
| Rim Light | 轮廓光；只照亮人物边缘，主体内部仍可保留细节 | **逆光剪影 ≠ 轮廓光**；剪影通常只有极细的边缘亮线，内部整体暗下去 |
| Light-Dark Contrast | 明暗对比；利用亮度差建立层次和观看顺序 | 不是无目的高反差 |
| Low-Key Lighting | 低调照明；大面积暗部、少量亮部 | 低调不等于剪影，脸部或服装仍可能受光 |
| High-Key Lighting | 高调照明；整体明亮、阴影少 | 与暗场剪影是相反策略，不可同时糊在一起 |
| Background Overexposure | 背景过曝；背景亮到形成干净轮廓底 | 需控制光晕，别让溢光吞掉发丝、手臂与鞋尖 |

### 2.2 时间变化与剪辑

| 术语 | 指向 | 边界 |
|---|---|---|
| Lighting Transition | **同一镜头内**照明状态发生变化（如开灯/熄灯、主光升起/落下） | **不是换镜头**；不要写成 Match Cut、Flash Transition 或切到新机位 |
| Exposure Shift | 曝光状态偏移（可由实景灯光变化或后期形成） | 若发生在同一镜头内，本质仍是照明/曝光变化；若跨镜才是剪辑问题 |
| Flash Transition | 通过白闪/亮闪切到下一镜 | 是剪辑转场；不是画内灯光变化 |
| Flash to Black | 通过闪黑切到下一镜或段落 | 同上；不等于“熄灯剪影” |
| Luminance Transition | 以亮度变化作为转场手段 | 可跨镜，也可与画内灯光变化配合；必须明确发生在哪一层 |
| Match Cut | 跨镜形体/构图匹配剪辑 | 不是灯光变化本身；若换镜后仍保持剪影，状态连续与切镜是两件事 |
| Match on Action | 动作匹配剪辑 | 不等于 Lighting Transition |
| Rhythmic Editing | 按节拍组织剪辑和动作重音 | 可服务于灯光切换，但 Lighting Transition 仍发生在同一镜头内 |
| Jump Cut | 同机位/相近机位的跳切 | 会破坏连续姿态，本手法通常避免 |

**关键区分**：同一镜头内由亮转暗/由暗转亮，是 Lighting Transition；切到另一镜再变亮，是跨镜剪辑。若导演要的是 lighting transition，就必须保持摄影机、人物比例与动作连续，不切镜。

### 2.3 构图、姿态与视觉叙事

| 术语 | 指向 |
|---|---|
| Body Silhouette | 身体外形剪影：肩、腰、胯、腿的整体外形关系 |
| Pose Silhouette | 姿态剪影：支撑脚、重心、手臂方向和动作意图是否可读 |
| Silhouette Readability | 剪影可读性：观众是否能一眼分清朝向、肢体、支撑与姿势 |
| Limb Separation | 肢体分离：手臂不贴死躯干、两腿不并成一团、双人不糊成一块 |
| Negative Space | 负空间：人物轮廓之间与周围的留白/亮部，帮助分离与构图 |
| Shape Recognition | 形状识别：靠外轮廓和比例认出人物、发型与姿态 |
| Dynamic Pose | 动态姿势：重心与动作线明确，不是静态摆拍 |
| Visual Center of Gravity | 视觉重心：亮区、暗区、人物和负空间共同把视线放在哪里 |
| Visual Contrast | 视觉对比：亮场细节与暗场剪影的差异服务叙事 |
| Visual Reveal | 视觉揭示：信息从隐藏变为可见 |
| Visual Concealment | 视觉隐藏：信息从可见退为不可见 |
| Visual Information Reduction | 视觉信息削减：主动减少纹理/颜色信息，让形状与关系凸显 |
| Shape Contrast | 形状对比：不同人物/舞伴的轮廓形状差异 |
| Light and Shadow Storytelling | 明暗叙事：用灯光变化讲关系、阶段或心理 |
| Perceptual Reversal | 感知反转：观众先看到轮廓、后看到/再想起细节，或反过来 |
| Visual Illusion | 视觉错觉：仅在物理上能成立且有叙事目的时使用；不要把它当万能形容词 |

## 3. 可用的变化路径（选择，不是套用）

| 路径 | 信息方向 | 适用意图 | 注意 |
|---|---|---|---|
| 暗→亮（显影式） | 先隐藏后揭示 | 出场、相遇、认出、副歌释放、从独处走向陪伴 | 暗场要留足时间读姿态；亮场恢复时同一服装要立刻清楚 |
| 亮→暗（隐形式） | 先展示后隐藏 | 收回、内省、离开、把话交给身体、给下一段留下余韵 | 亮场先建立服装与身份，暗场不能只剩黑块 |
| 亮→暗→亮 / 暗→亮→暗（呼吸式） | 往返一次 | 两段式转折、确认与回归、有限度的呼应 | 只在有两个明确戏剧支点时用；不要变成每拍闪 |
| 跨段承接（画内不切） | 上一段结束状态 = 下一段起始状态 | 同一剪影状态跨新机位延续，避免每段重新解释 | 硬切新机位可以，但状态、比例与服装身份要接住 |

**扩展变体**（仅在合适时选用，不是默认升级）：

- **彩色逆光剪影**：用有色逆光替代暖金逆光，仍保持暗场轮廓可读与同一服装。
- **频闪剪影**：亮/暗随明确的鼓点或频闪源短暂切换；短、克制、有听觉动机，避免长时间密集频闪与疲劳。
- **透光材质反差**：逆光透出薄纱、丝绸或头纱的透光层次；这是**材质受光**，不是让身体或整件服装变透明，更不暗示脱衣。
- **体积光剪影**：用雾气、烟尘或光柱托出体积光与轮廓；必须有实景光源与安全环境，不硬加魔法特效。

**不适合使用的情况**（直接排除）：

- 普通日常舞蹈、没有照明叙事功能，或用户明确要全程看清服装；
- 场景没有可成立的逆光/背景亮源，只能靠后期把画面压黑；
- 音乐没有结构性拍点或照明变化没有触发事件；
- 剪影会让角色身份（如双胞胎、发型、服装关键设定）无法区分，且无其他识别手段；
- 人物动作幅度小、肢体本来就贴得很紧，暗场读不出支撑与姿势；
- 没有明确叙事理由的全程频闪；用户明确不要闪、不要暗场、不要特效。

## 4. 设计步骤

1. **写清信息对**：亮场看见什么；暗场消失什么、保留什么；哪些必须绝不发生（换装、脱衣、透明衣料、肢体缺失、背景全黑）。
2. **找触发拍点**：从 `music-analysis` / `cuts_manifest` 取真实拍点、downbeat、phrase 或 lyric start。一次灯光事件落在乐句重音、鼓点切换或歌词开始处；与动作的重音对齐，不为闪而闪。
3. **定过渡方式**：同一镜头内前主光“熄灭 / 升起”用约 0.2 秒过渡或与拍点对齐；不加开关声（除非剧情需要）；摄影机不切镜，只做原设计的轻微移动。
4. **检查实景光源**：背景必须有实际亮源或逆光（圣诞树灯、烛台、窗、月亮、壁灯、门后亮部）；暗场背景不跟着全灭；人物轮廓边缘可保留细亮边，但内部不残留大面积花纹、亮片和颜色。
5. **检查连续性与可读性**：同人物、同比例、同服装、同发型、同配饰；暗场四肢分离、双人不粘连；手臂不遮死腰线，支撑脚可辨；构图不切掉手脚或头顶。
6. **落到现有字段**：
   - `task/art-direction.json`：写清光态规则、信息揭示/隐藏原则与禁止项；
   - `task/storyboard.json`：`visual_goal`、`focus`、`motion_detail`、`start_state`、`end_state`、`entry_preparation.target_state`；
   - `task/creative_decisions.json`：若涉及结构性灯光选择或禁止项，写理由；不新建灯光 JSON；
   - 逐段 H3 提示词：写观众能看到的光源、曝光、消失/保留的内容、精确时间与状态连续性，不写术语名。

## 5. 构图与剪影可读性清单

- **背景托轮廓**：主体暗，背景亮；最亮区域避开人物脸部（暗场时脸也只是一块轮廓）。
- **肢体留缝**：抬臂、侧身、迈步时让手臂和躯干之间有亮隙；双人之间留一条背景缝隙；膝/踝/鞋尖不要被裙摆完全吞掉。
- **轮廓辨身份**：美琴短波波头与黑子双马尾在剪影中仍要能区分；服装外形轮廓（礼服层次/兔耳蓬裙）尽量与角色一致。
- **暗场不残留服装读法**：暗场若还大量看见刺绣、珠片、格纹、色块，就不是隐藏；如果暗场仍能看见大部分服装纹理，应调整灯光或反光控制。
- **亮场不过曝**：亮场恢复时，服装颜色、花纹、材质与肤色要正常可读；不以高调过曝代替显影。
- **不把身体变成裸体读法**：暗场只保留外轮廓与少量暖金/冷色逆光边；不要写“裸色”“贴身无衣”“透明”等会诱发换装/裸露的措辞；必须明说“fully clothed in the same costume”。

## 6. H3 提示词落点（只写可见事实）

写提示词时把术语翻译成可观测描述：

- 亮场：`normal exposure under a warm front key; full warm colour; both costumes, hair, trims and shoes clearly visible`
- 暗场：`the warm front key drops away over 0.2 seconds while tree lights, candles, moon window and warm backlight stay bright; both women become warm-gold-rimmed black silhouettes; costume pattern, folds, trims and colour disappear into shadow; hair shape, proportions and pose remain readable`
- 恢复：`at 00:06.961 the warm front key blooms back on over 0.2 seconds; normal exposure and full colour return on the same costumes, hair and trims`
- 连续与禁止：`same fully clothed dancers, same costumes, same proportions; no cut, no costume change, no undressing, no see-through fabric`
- 声音：`no light-switch clicks; no added beat`

**不要**在提示词里只写术语（如“Lighting Transition”“Visual Concealment”“Match Cut”“Silhouette Readability”）而不写光源、时间、变化与保留信息；不要把同一镜头内照明变化写成切镜；不要用 `negative` 这类容易触发负片风格的词，改用 `dark silhouettes`、`underexposed`。

可组合的句式零件（不是固定模板，按镜头替换光源、时间、动作）：

- 亮→暗：`At [time] [front key] drops away over [duration] while [practical warm lights] stay bright; [what disappears] disappears into shadow; [what remains] remains readable.`
- 暗→亮：`At [time] [front key] blooms back on over [duration]; normal exposure and full colour return on the same [costume details] as [action/gaze].`
- 跨段继承：`The next segment starts on the same [lit/silhouette] state, same [costume/hair], on a new full-height angle.`

## 7. 反模式（容易教错/拍错）

| 错误 | 为什么错 | 改法 |
|---|---|---|
| 把暗场写成脱衣、换装或透明衣料 | 改变的是照明信息，不是服装与身体边界 | 明说 same fully clothed dancers, same costumes；暗场只隐藏纹理颜色 |
| 暗场全黑、背景一起熄灭 | 轮廓和姿态不可读 | 保留实景亮源与逆光，控制过曝光晕 |
| 把 Lighting Transition 写成 Match Cut / Flash Transition | 混用画内照明变化与跨镜剪辑 | 同一镜头写 lighting change；要换镜就另写硬切/匹配规则 |
| 把 Backlit Silhouette 与 Rim Light 混写 | 轮廓光保留内部细节，剪影消减内部信息 | 明确要剪影还是轮廓光，并写清人物内部曝光 |
| 简单整体降曝光 | 颜色、皮肤、背景一起死掉，没有信息反差 | 主光熄灭 + 背景实景逆光保持；亮场先正常曝光 |
| 每拍频闪/每段都套用 | 疲劳、无戏剧理由、变成固定模板 | 只在结构性节点变化；不适合就明确不用 |
| 暗场仍残留大量服装花纹/颜色 | 信息没有真正隐藏，视觉反差失败 | 暗场明确 pattern/colour/trims disappear；用逆光轮廓限定 |
| 为了剪影切镜或改变姿势 | 打断连续姿态，观众误以为换人或换装 | 同机位/同连续镜头内变光；动作节奏保持 |
| 亮场切回时仍黑或仍是剪影 | 显影失败、状态没有落点 | 写清返回时间、0.2 秒过渡与正常曝光恢复 |
| 把“透光材质”写成整件衣服透明 | 滑向裸露/透明衣料读法 | 只写薄纱/丝绸透出光边，保持 same opaque base costume |

## 8. 调用方式与边界

- 注册 ID：`L2.lighting_reveal`；路由：`dance`、`drama`、`motion_transfer`；状态 `available`。
- 触发：用户提到“光影揭示 / 剪影反差 / 开灯关灯显隐 / Light Reveal / Silhouette Contrast”，或镜头设计确实需要靠照明状态改变信息量时。
- 排除：用户明确不要暗场/不要闪/要全程看清服装，或没有照明叙事功能时，不选不读。
- 读取后只做判断，并把选择写入现有 `art-direction` / `dance-composition` / `storyboard` / 提示词；不新建平行 JSON、不加新 Gate。
- 该知识层只提供判断与写法，不保证任何引擎出片必然满足；成片仍需实拍/生成后审片验证。