# 生成连续性政策（Generation Continuity Policy）

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


> 舞蹈、短剧、动作迁移与翻拍共用这一份规则。
>
> 一句话：**导演决定如何拍摄，剪辑决定如何观看，模型负责提供所需的影像素材。** 先决定镜头与剪辑语言，再决定物理生成组织与接缝承接技术；普通参考图、软关键帧、原生硬关键帧、真正连续长镜头、独立素材与物理剪辑是不同能力，不能互相冒充。剪辑主权、镜头优先生产、运动单元生成与接缝承接的通用总则统一维护在 §0，字段与命令映射见 §7。

---

## 0. 总则：剪辑主权、三种连续性与镜头优先生产（先有作品，再有生成任务）

本节是全部路线共用的一致性总则。首帧、关键帧、运行时截图、长镜头都只是执行手段，不反过来定义作品需要怎样保持一致。

三条原则：

1. **需求不会因为实现方法改变而消失，但独立生成段不能靠文字或软参考假装精确继承。** 物理分段之间只有两条合法路线：① **真正的一镜到底无缝**：必须有真实引擎机制（同 Job `windowed_long_video`、Tela `extend_from`、ComfyUI `AddGuide` 等）承载，不能只写“承接上一段”；② **标准影视转场**：把它当作一次真正的剪辑，每个独立 Job 自足建立自己的第一帧，写明硬切景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、前景遮挡揭示、甩镜、插入/反应镜头、声音桥等具体转场语法。不要要求独立 H3 Job 精确继承上一段的支撑脚、重心、手位、衣摆、裙摆、发丝余势或镜头位置；这些是生成结果，不是可继承字段。`transition.type=hard_cut` 是剪辑方式，不等于必须继承身体状态；把 `entry_preparation.method` 改来改去也不能把伪继承变成真连续。`camera_relation=continue` 同样在声明摄影机连续，只有真实无缝机制成立时才能使用；独立段改用 `new_angle` / `new_distance` / `reset` / `n/a` 并写标准影视转场，且不能一边写 `continuity_reference: ["none"]` 一边声称 `camera_relation: continue`。
2. **能力不足先做合法适配，不默认降低连续性要求。** 参考图超过工作流槽位时先扩槽：ComfyUI 用 `tools/expand_workflow_image_slots.py` 派生并登记，Tela 用 set_inputs 加槽或换槽数更多的模板；仍不够才在导演设计层合并静态参考。但扩槽只解决静态参考，不把文字或单张截图变成精确动作继承；确实要无缝的镜头按真实机制走，否则设计成标准影视转场。
3. **上游产物或输入资产变了，依赖它的下游必须跟着变。** 运行记录 `.run_state.json` 的 `deps` 记下每段生成时所用上游段产物哈希（`<段ID>`）以及实际输入文件哈希（`file:<工程内路径>`：人物/场景/状态图、首尾帧、声音与外部导引视频）。上游重跑、角色重新定妆、状态图或音色换版后，运行器点名仍用旧输入生成的下游段，交付门禁以 `E_DEPENDENCY_STALE` 拦截，直到它们重新生成。截图文件更新不等于已生成的下游视频更新了；运行记录损坏以 `E_DEPENDENCY_STATE_CORRUPT` 阻断，不当作“没有依赖”。

段界需求按设计本身解析，三种级别：

| 设计怎么说 | 需要什么 | 最少载体 |
|---|---|---|
| 导演显式声明 `continuity_reference: ["none"]`（或短剧明确的叙事/空间跳跃） | 这个段界不承接前段画面 | 无段界载体；身份、服装、场景与持续剧情状态仍由参考权责、状态资产和状态时间轴承担 |
| continued_from、`transition.type=addguide`、build 配置里的 addguide / extend_from、`continuity_mode=same_shot_continuation` | 同一镜头真正延续 | 真实连续机制：AddGuide（video_ref 指到源段）、extend_from 指到源段、或同一 Job 的窗口化。一张软参考或几句文字不算 |
| 其余独立生成段：硬切、局部特写开场、视线引导、动作匹配、前景遮挡、甩镜、声音桥、反应/插入镜头、换机位或换景别 | 标准影视转场，下一段自足建立第一帧 | 无跨段身体继承要求；可选来自前序单元的 `runtime_refs` 软参考仅作外观/构图辅助锚点，不保证精确复现姿态、支撑、衣摆或发丝余势 |

**硬切是剪辑方式，不是精确继承身体状态的合同。** 同一动作在正面与侧面之间切镜时，可以用动作匹配剪辑让观众感到节奏连贯，但不能要求独立 H3 Job 精确复制上一段尾帧的支撑、手位、重心或衣摆余势；下一段写自己的剪辑转场和起始画面。只有导演确实需要一镜到底无缝时才使用真实连续机制。`runtime_refs` 截帧是软参考视觉锚，取哪一帧按需要辅助的外观/构图选择，并用 `authority` 说明用途；脚本只核对来源、时间和绑定关系，不看图。来源可以是较早持有该状态的单元（例如第四场回到第一场的伤势，不应机械引用第三场空镜），也可以是非相邻关键帧或登记了 `state_key` 的正式状态资产；不强制紧邻前段，也不强制某个固定技术。`same_shot` 与普通软参考分开检查：软参考、首帧、首尾帧、pins、AddGuide、extend 不压缩成一个布尔值。段内分窗（windowed_long_video 的 overlap）只延续这一段自己的窗口，不是段界载体。

### 0.1 剪辑主权与三种连续性

剪辑是一种独立的影视艺术语言，不是视频生成结束后的机械拼接，也不是必须默认交给视频生成模型内部完成的能力。导演拥有镜头组织、切点、景别变化、时间压缩、节奏重组和运动片段选择的创作权。

| 连续性层次 | 含义 | 是否需要连续生成 | 由什么承担 |
|---|---|---|---|
| 作品连续性 | 人物身份、剧情、音乐、美术、世界状态、情绪与视觉风格在全片保持统一 | 不需要 | 参考权责（reference-map 静态参考与状态资产）、状态时间轴、音乐母带与整片艺术母稿 |
| 剪辑连续性 | 视线、运动方向、动作匹配、节奏、空间关系与信息揭示在切镜之后成立 | 不一定 | 标准影视转场设计（动作匹配、视线匹配、方向匹配、局部特写、遮挡、甩镜、冲击切镜、声音桥等）+ 精确切点与母带对齐；可选软参考只作外观辅助 |
| 物理连续性 | 同一镜头内人物动作相位、摄影机轨迹、空间状态与运动动量不间断延续 | 通常需要 | 真实连续机制：同 Job `windowed_long_video`、Tela `extend_from`、ComfyUI `AddGuide`（`video.continuity.long_shot`） |

一部优秀作品可以拥有极强的作品连续性和剪辑连续性，同时包含大量物理上完全独立的镜头。**流畅不等于连续生成，切镜也不等于连续性被破坏。** 反过来，即使两段在引擎里靠 latent 或媒体续接保持了生成连续性（对应工程里的“生成连续性”机制），也不自动代表剪辑关系成立；`single_pass` 只说明该段单窗，不说明段间承接，`per_segment.inherit_from` 只是静态参考清单的配置继承，也不承接段界状态。

### 0.2 导演镜头、生成单元、任务与剪辑时间轴的职责解耦

以下概念不要求一一对应，不得把计算窗口当成镜头、把生成段当成剪辑：

| 概念 | 职责 | 时长含义 |
|---|---|---|
| Scene | 组织剧情、场景或音乐段落的艺术结构 | 段落艺术结构时钟，不必等于一个生成 Job |
| Shot（导演镜头） | 导演设计的摄影与表演单位：连续摄影轨迹+表演是一个 Shot，真实硬切/跳切是两个 Shot | 最终成片中导演希望呈现的时长由艺术决定 |
| Generation Unit（生成单元 / 运动单元） | 模型实际提供的一批影像素材生产单位（Shot 内部相位映射见 `tools/generation_units.py`） | 生成素材长度由运动发展与素材需求决定，可以大于最终选用时长 |
| Job | 引擎实际执行的任务（一次提交） | 受 Provider 合法帧数网格、单窗/窗口化与输入参考上限约束 |
| Window | 连续镜头内部的技术计算窗口（如 `17j+5` 重叠窗口） | 纯技术帧区间，边界不是剪辑点、不新增 Shot |
| Editorial Clip（剪辑素材区间） | 最终剪辑实际选用的素材区间（源素材 `in_frame`/`out_frame` 与可选速度处理） | 可以从较长素材截取极短有效区间，也可由同一素材多次取材 |
| Final Timeline（成片时间轴） | 导演与剪辑师决定的最终镜头顺序、切点、速度与声音位置 | 最终交付时钟，不直接等于 H3 生成时间轴之和 |

四句定位原则：**Shot 是艺术单位，Generation Unit 是素材生产单位，Window 是模型计算单位，Final Timeline 是剪辑交付单位。**

常见技术数值只保留真实技术含义，不承担艺术分段含义：约 5 秒 / 124 帧是推荐短窗口与质量资源参考；15 秒是普通单次生成生产策略上限；651 帧 / 27.125 秒是 Tela 单次采样技术边界；10 秒是实际传入 Video 参考的单次输入硬限制；Window 是连续镜头内的计算窗口。5 秒、15 秒、124 帧、651 帧都不应成为“每隔几秒切一个导演镜头或合并几个镜头”的依据。

### 0.3 Shot-First Production（镜头优先生产）

默认生产顺序为：

```text
整片艺术、摄影、表演、音乐与剪辑语言设计
  → 确定导演镜头（Shot）与真实切点
  → 判断哪些镜头需要物理连续
  → 独立镜头素材生成 / 真实连续镜头生成（模型原生多镜头在有明确优势时主动选）
  → 素材选用区间与速度处理（Editorial Clip）
  → 精确剪辑、声音合成与 Final Timeline 交付
```

四条生产路线都是合法选项，导演按艺术价值与控制精度选择：

| 生产路线 | 定位与适用 | 不做什么 |
|---|---|---|
| Shot-based Generation（独立镜头生成，默认倾向） | 每个真实硬切/独立摄影镜头单独生成素材，再由剪辑拼成成片。适合高频景别反差 MV、角色 PV、动作正反打、冲击剪辑与需要精确音乐卡点的段落 | 不把“独立”理解成状态随意重置（身份/服装/空间事实仍由参考权责承担），也不强制每个素材都生成固定秒数 |
| Continuous Shot Generation（连续镜头生成） | 当摄影机轨迹本身必须连续（如从脚部连续平移至面部）、人物与摄影机需要同步环绕、完整身体表演或持续空间调度不可中断时使用 | 不为迎合单窗秒数把完整长镜头机械拆成 5 秒镜头；长镜头按 `windowed_long_video` / Extend / AddGuide 承接 |
| Native Multi-shot Generation（模型原生多镜头，如 Tela `--shots` / `multi_shot`） | 导演判断模型内部多镜头有明确整体组织优势时主动选择（如整体视觉流优先于帧级切点） | 不删除官方已接入的原生多镜头能力；也不因为模板支持多镜头就默认把所有独立切镜塞进一个 Job |
| Hybrid Production（混合制作） | 同一作品甚至同一乐句内混合独立镜头、连续长镜头、原生多镜头与后期变速/剪辑 | 不让单一固定比例贯穿全片；允许不同镜头采用不同实现路线 |

判断标准是**摄影镜头是否真正连续**，而不是秒数或动作数量：

| 摄影设计 | 默认生成方式 | 原因 |
|---|---|---|
| 从脚部连续向上移动至面部 | 同一镜头连续生成 | 摄影机空间轨迹必须连续 |
| 脚部特写直接切换到面部特写 | 两个独立镜头素材 | 景别跳变本身具有剪辑价值 |
| 人物旋转，摄影机同步环绕 | 连续生成 | 人物与摄影机相对运动关系连续 |
| 人物旋转中切入眼睛/手部极近特写 | 连续长镜头 + 独立特写素材混合，或两个独立镜头运动匹配 | 特写是独立构图与视觉重音 |
| 高速推进、阻尼减速、回弹 | 同一运动单元连续生成（可后截取精华） | 运动过程本身具有艺术价值 |
| 多个独立运动镜头组成角色 PV | 分别生成独立运动素材后精确剪辑 | 每个运动拥有独立表现空间与失败隔离重生成边界 |

### 0.4 剪辑本身的创作价值与主动剪辑机会

单 Job 内部多镜头依赖文本软引导，模型容易把硬切弱化成渐变推拉、压缩景别反差、漂移切点或遗漏短促插入镜头；独立素材后期剪辑把切点、节奏与选帧权交回导演和剪辑师。两者能力对比如下：

| 剪辑能力 | 单 Job 内部多镜头（软引导） | 独立素材后期剪辑 |
|---|---|---|
| 精确切点与音乐卡点 | 文本软引导，可能漂移 | 帧级精确对齐母带 |
| 景别反差与瞬间构图变化 | 模型可能弱化反差或变成渐进过渡 | 导演直接决定硬切与尺度跳变 |
| 运动峰值与最佳帧选择 | 模型自行决定 | 从素材选取最佳表现帧区间 |
| 闪镜、局部插入与镜头重组 | 容易遗漏或顺序漂移；改顺序需重生成 | 精确插入；不满意直接重排或单独重生成失败镜头 |
| 非线性速度控制 | 近似引导 | 可结合素材速度与后期时间重映射精确控制 |

以下剪辑技法是导演应**主动发现的创作机会**，不是生成失败后的补救措施：

| 创作机会 | 专业剪辑技法 | 创作作用 |
|---|---|---|
| 突然放大人物情绪 | Punch-in Cut（冲击式近景切换） | 景别瞬间拉近，强化情绪压迫或关注 |
| 强化眼神、手势、饰品 | Insert Shot（插入镜头） | 把关键细节推到观众眼前，补充信息或质感 |
| 展现动作不同侧面 | Cut on Action（动作中切镜） | 在动作未完成时切角度，借动量保持流畅 |
| 强化打击力度 | Impact Cut（冲击剪辑） | 在接触或峰值瞬间切镜，把冲击带进下一画面 |
| 制造喜剧或情绪反差 | Smash Cut（突变剪辑） | 强烈跳变打破预期 |
| 快速改变观看尺度 | Shot Scale Contrast（景别反差） | 全身/局部/极近特写交替建立视觉节奏 |
| 压缩叙事时间 | Elliptical Editing（省略剪辑） | 省略过程冗余，只保留因果与关键状态变化 |
| 音乐重音与视觉爆发 | Accent-driven Editing（重音剪辑） | 切点与声音/音乐重音精确对齐 |
| 人物反应与信息差 | Reaction Shot（反应镜头） | 展示角色对事件的回应，建立人物关系 |
| 保持跨镜运动感 | Motion Match Cut（运动匹配剪辑） | 用方向、速度或形状相似性连接两个独立素材 |
| 同时展现不同事件 | Parallel Editing（平行剪辑） | 交替两条空间/事件线制造张力 |
| 制造高密度视觉刺激 | Rhythmic Montage（节奏蒙太奇） | 短促镜头按节奏密度组织成整体段落 |
| 利用头发、衣物或前景遮挡 | Occlusion Cut（遮挡剪辑） | 借短暂遮挡掩盖空间跳跃完成转场 |

切镜不必等人物动作或摄影机运动结束：可以在启动、加速、峰值、接触、反转、减速或停驻的任何阶段切镜。运动尚未结束时的切镜本身就能制造强烈的节奏与动量感（与 `DAMPED-KINETIC-CHOREOGRAPHY.md` 的跨镜运动知识一致）。

### 0.5 运动单元生成（Motion Unit Generation）与生成/成片时间轴解耦

**生成素材的时长不等于最终镜头的时长。** 导演可以选择“模型内部运动控制、物理分段（运动单元独立生成）、后期时间重映射”或它们的组合方案：

- 一个生成单元可以产出多个最终镜头素材（同一段较长素材里包含多个可用动作区间，或同一区间以不同速度/角度裁切复用）；
- 一个最终只有 0.3–0.5 秒的短镜头，完全可以先生成约 2.5 秒（或 Provider 合法网格上合适的时长）的完整运动素材，再截取其中最精彩的 0.3–0.5 秒区间；
- 一个复杂运动段落可以由多个独立生成单元分别承担各自的运动语言（例如一个单元专攻阻尼推进，另一个专攻甩镜模糊转清晰，另一个专攻人物惯性余动），各自给足展开空间后精确拼接；
- 需要真实连续运动时，仍优先选择连续长镜头与真实连续生成机制；物理分段不能用来伪造本应无缝的同一镜头轨迹。

后期时间重映射与物理分段可以结合：H3 负责生成自然的动作、摄影机位移、头发与衣物惯性，后期负责在需要时精确控制速度变化、停顿时间、音乐重音与切点。**但后期变速不能凭空创造缺失的摄影机位移**——如果原素材是固定机位或几乎没有镜头运动，单纯加减速只会改变原有画面的快慢，无法获得真正的动态摄影与空间透视变化。因此选择物理分段生成时，仍要在素材提示词里写清镜头位移与相对运动（参考 `DAMPED-KINETIC-CHOREOGRAPHY.md` 的完整实测提示词写法）。

执行时间轴核对五个位置不要混淆：成片镜头时长（如 0.5s）、原始生成素材时长（如 2.5s）、素材选用区间（如源素材 0.8–1.3s）、最终成片位置（如成片 2.0–2.5s）以及音乐母带对应区间（如原曲 2.0–2.5s）。在舞蹈/MV 的母带剪辑模式下，最终音乐按成片时钟连续播放，与素材原切音频解耦；短剧对白/原声模式下，声音与选用素材区间同步或按声音桥设计。具体命令与字段见 §7.4。

### 0.6 翻拍与动作迁移中的剪辑结构理解

翻拍和动作迁移必须先理解原片的**真实剪辑结构**，而不是先按 5/8/15 秒切固定长度块再往每块里塞多个镜头：

- 先恢复/识别原片真实切点（`tools/source_timeline.py` 的切点取证与 `video-reverse` 反推作客观证据），区分原片中的**真实连续摄影**（连续推近、平移、环绕）、**直接硬切/景别跳变**、**动作匹配/遮挡转场**以及**可能的后期变速**（抽帧只能提供观察线索，不武断宣称原片使用了某种后期手段）；
- 原片里连续推镜的部分保留为连续镜头运动设计；原片里硬切跳转的部分优先用**独立镜头素材 + 实际剪辑**实现，不把多个硬切镜头合并成一个模型内部多镜头 Job 去赌软引导；
- 原片通过独立剪辑形成的视觉连续性，不应被错误重构为连续身体表演；原片的高密度剪辑也不应仅因为模型内部多镜头控制困难就被简化为少量连续镜头；
- 动作迁移保留真正需要连续的动作过程，但参考视频中的独立摄影切镜不必强行变成一段连续不断的人物表演。`tools/source_timeline.py plan` 给出的候选窗口（如相邻 `micro_cut` 合并候选、`motion_phrases` 切分）只是满足引擎秒数边界的保守机械候选，导演有权按原片真实切点或艺术重组直接写 `master/transfer-plan.json` 的独立镜头段。

**实证经验与混杂变量边界（2027-01-01）**：在同项目的运动对照中，15 秒动漫基准（`BENCH_MOTION_15S_6SHOT`：6 个独立 2.5s Job 分别生成再拼接）表现出了较明显的非线性速度、阻尼推进、模糊转清晰与关键姿态表现；而另一真人翻拍项目的 8 秒单 Job（SEG01，16 个真实切点塞进一条约 2.3 万字符提示词，H3 Ref2VA 多镜头软引导）出现了运动效果弱化、切点漂移、连续推镜被近景切换替代等现象。两次实验**同时改变了画风（2D 动漫 → 真人）与生成组织方式（6 个独立 Job → 单个 8s 多镜头 Job）两个变量**，目前不能据此断言阻尼感消失是真人画风还是多镜头生成方式导致。该经验支持把“独立镜头素材生成 + 精确剪辑（可选后期非线性变速）”列为高密度角色 PV 的高优先级候选路线，并通过单变量对照（真人 2.5s 独立 Job）进一步验证，而不是把任一生成方式写成所有作品的强制规则。

### 0.7 接缝承接总则（跨段规则）

一致性依赖不一定来自紧邻前段，也不一定来自上一段视频：第四场回到第一场受伤的人物，承接的是第一场的伤势，不是第三场的末帧；舞蹈第六段回到第一段的机位，可能同时需要第一段的空间参考和第五段的身体状态。持久事实由参考权责与状态时间轴跨全片承担；表演/世界状态可以由已生成的前序单元（不限于紧邻前段）或正式状态关键帧承担，段界载体只负责当前这一刀所需的状态接得上。

每个段界分三种记录，不得互相冒充：

- **计划**：导演声明——boundaries、entry_preparation、handoff 文字、target_state。
- **绑定**：本次请求实际携带的前序真实状态输入——reference-resolution.json 里 type=generated_video_frame 的条目，以及真实来源的首尾帧、pins、video_ref、extend、正式状态关键帧。字段存在不等于绑定；首帧/尾帧/pins 若不是来自声明来源，不计入。
- **观察**：成片里是否真的接上。由用户或获授权的评审看片判断；AI 不看图时保持“未验证”，不得用计划或绑定代替。

脚本只核对计划与绑定是否一致、绑定与请求是否一致、下游是否仍对得上它用过的上游，永远不输出“画面一致”的结论。

**跨镜光色**由[摄影基准](physical-camera-and-movement.md#光色连续性与曝光漂移)统一定义。段界只记录需要延续的关系或刻意变化的触发与恢复。

---

## 1. 先做镜头、剪辑与连续性决策，不要先选技术

先按 §0.3–§0.4 决定镜头组织与剪辑语言（独立素材剪辑还是连续长镜头），再按 §1.1–§1.5 选择连续或状态控制能力，最后按本节后半部分处理跨段界要承接什么、用什么承接载体。

### 1.1 按作用阶段划分四类能力（能力不互相淘汰）

滑动窗口解决**生成过程中的连续推理**，Extend 和 AddGuide 解决**已有媒体参与后续生成任务的条件生成**——它们作用阶段不同、输入条件不同，不是简单的技术替代关系，也不按技术新旧划分优先级。

| 作用阶段类别 | 包含能力与本包精确入口 | 主要解决什么 | 能力边界（不冒充什么） |
|---|---|---|---|
| **1. 生成过程中的连续性（Intra-generation Continuity）** | **Single Pass**（`render_strategy=single_pass`）；**Tela Sliding Window**（`render_strategy=windowed_long_video` + `window_plan`，CLI `--window-frames/--window-overlap/--window-blend`）；**ComfyUI Context Windows**（`render_strategy=windowed_long_video`，Runner 自动注入 `MiniMaxH3ContextWindows`，ComfyUI ≥0.44）。统一能力查询入口：`video.continuity.long_shot` | 完整镜头已预先规划好时，在同一任务内完成连续长镜头、持续摄影机运动、连续人物表演、长时间动作发展、音视频连续生成，以及长镜头内部的分区提示词控制（Tela 整份时间轴正文由构建编译逐窗局部提示词；CF 同 Job 整段一份正文） | 窗口是底层推理单位，不是导演镜头，不产生人为剪辑点。约 5s/124 帧、15s、651 帧等只是技术与资源参考，不构成镜头拆分理由 |
| **2. 已有媒体条件下的后续生成（Media-conditioned Continuation）** | **Tela Extend**：`extend_from` + `render_strategy=single_pass`，默认前段媒体尾部重编码桥接；可选潜空间直传变体 `latent_extend: true`（能力单元 ID **`video.latent_extend`**：源段 `--decode off` 产 `.latent.safetensors` 并 `tela decode` 成 mp4，后段 `--extend <latent>:overlap` 跳过重复 VAE encode，可配 `prefix_noise_aug` 0..0.5）。**ComfyUI AddGuide**（`addguide: true` + `video_ref` 指向前段视频，机制 ID `addguide_chain`，`MiniMaxH3AddGuide` 视频条件链） | 已生成视频的继续延长、创作过程中临时追加内容、基于已有素材继续发展动作、分阶段创作与迭代（先看前段实际出片再设计后段）、利用实际生成结果开展后续设计、原生窗口能力无法满足时的跨任务连续生成 | 不过时，也不与原生滑动窗口完全等价：它跨 Job 真实消费前次媒体。同时**视频条件引导不等于严格无缝续接，也不等于跨任务同步音视频 AV latent 整体延续**（`native_av_latent_continuation` 本包不支持；Latent Extend 消除的是视频 VAE 重编码损耗，音视频联合 latent 整体携带另是一回事） |
| **3. 镜头状态约束（Keyframe-conditioned Generation）** | 首帧（`video.condition.first_frame` / I2VA `video.h3.i2va`）、尾帧（`video.condition.last_frame` / L2VA `video.h3.l2va`）、首尾帧（`video.h3.fl2va` / FL2VA）、中间多关键帧与 Pins（`video.condition.timed_keyframe` / Tela `pins` + `keyframe_until`）及官方参考条件 | 精确构图、复杂动作的起止状态、打斗与舞蹈编排、人物空间调度、摄影机运动目标、光影与环境变化、高精度视觉设计 | 文字描述的时间码或姿态不是硬状态约束，只有真实绑定到输入槽的关键帧/Pins 才构成状态条件。关键帧与长镜头生成并非互斥，能否组合按 §1.5 官方合同与当前预检核实 |
| **4. 独立镜头与影视剪辑（Shot-based Generation & Editing）** | 按导演真实切点分独立 Job 生成（各镜头内部自选 Single Pass、窗口或首尾帧）+ 影视剪辑（`h3av edit` / `edit-plan.json`） | MV 卡点剪辑、多机位叙事、正反打、动作剪辑、景别切换、蒙太奇、视觉节奏与情绪变化 | 不要求独立镜头之间像素级连续，也不用伪 handoff 强制继承无法保证的精确姿态或运动惯性 |

**特别区分**：`video.condition.runtime_ref`（把前段尾帧截成静态图当下一段普通软参考）只是**一张图片软参考**，不属于第 2 类的媒体条件视频续接——它没有把前段的视频流或潜空间状态送进生成条件。反过来，**分开成两个任务生成也不一定需要 Extend/AddGuide**：判断依据是两个任务之间是否存在真实的导演切镜（见 §1.2），而不是“分成了两段”这个动作本身。

### 1.2 导演决策顺序与三个核心判断问题

AI 必须先完成作品与镜头设计，再选择生产能力：

1. 确定整片采用怎样的摄影与剪辑语言（一镜到底、连续调度、蒙太奇还是混合）；
2. 标出哪些位置存在真实的导演切镜（真实切镜默认对应独立镜头素材生成）；
3. 确认哪些镜头需要连续运动或一镜到底（保留完整摄影轨迹与动作发展）；
4. 确认哪些镜头需要精确首尾状态或中间关键帧约束（把状态控制加到对应镜头）；
5. 判断当前的创作来源：**从零按完整预规划生成**，还是**基于前一次实际生成的媒体继续创作（分阶段迭代）**；
6. 用 `python scripts/h3av.py capability list --id <能力ID>`（通用目录 ID 与 Tela 单元 ID 均可查）与工程工作流快照核实当前 Provider 支持哪些能力及**哪些组合**，结合版本、硬件、模型权重与通道条件确认可执行性；
7. 在可行候选中按画面质量、显存占用、生成成本和控制精度选择具体执行机制。

模型默认生成时长不反向决定导演镜头，固定秒数（5s、10s、15s）不用于机械拆镜；长镜头不一律交给滑动窗口，跨任务生成也不一律视为独立剪辑。判断“窗口 / Extend·AddGuide / 独立镜头”时，用下面**三个问题**做尺子：

1. **是否存在真实的导演切镜？**（有切点 → 独立镜头与影视剪辑；无切点 → 同一连续镜头目标）
2. **是否已经完成整个连续镜头的预先设计？**（动作、机位轨迹、表演与声音时间轴已完整设计 → Plan-first 窗口推理；需要先看前段成片效果再决定后段 → Generate-and-refine 媒体续接）
3. **后续创作是否需要依赖前一次实际生成的媒体结果？**（构图、运动细节或表演瞬间必须接着上一段真实出片 → Extend / AddGuide；不依赖前次具体出片细节且分镜已定 → 独立生成）

### 1.3 三种导演工作模式对比（价值平等，不强行定一种为默认）

| 维度 | 预规划式创作（Plan-first） | 生成反馈式创作（Generate-and-refine） | 标准影视分镜剪辑（Shot-based） |
|---|---|---|---|
| 创作模式 | 先生成完整镜头整体方案，一次把整段交给引擎规划 | 先生成一段看实际出片，再依据真实画面动态设计下一段 | 按分镜确定各个独立镜头，逐镜设计表演与构图 |
| 生成任务 | 单任务内部推理（一个 Job，内部分窗） | 跨任务生成（多个 Job，后续任务带前次媒体条件） | 独立任务（每个 Shot 各自的 Job） |
| 真实剪辑点 | 无 | 无（以连续为目标） | 有（导演真实切点） |
| 依赖前次实际出片 | 否 | 是（必须实际消费前段媒体/latent） | 非必要（身份/环境参考保持一致即可） |
| 后续设计 | 提前完成 | 可以动态调整 | 整体统筹（切点与衔接按剪辑设计固定） |
| 优先评估能力 | Tela Sliding Window、ComfyUI Context Windows（Single Pass 用于单窗内） | Tela Extend（含 `latent_extend: true` 潜空间直传）、ComfyUI AddGuide | 各镜头内部按需 Single Pass / 窗口 / 首尾帧 / Pins，外加影视转场 |

预规划式创作、生成反馈式创作和标准分镜剪辑是两种不同的 AI 导演工作模式（Plan-first 与 Generate-and-refine）加一套经典影视镜头语言。Skill 帮助导演理解三者各自的价值与代价，由作品需要决定采用哪一种或在段落间组合，具体执行始终满足 Provider 官方能力边界。

### 1.4 三个典型决策案例

**案例一：预先规划完整的 20 秒一镜到底（Plan-first）**
- **情境**：导演已完整设计好一个 20 秒连续镜头，包括人物动作发展、摄影机轨迹、表演变化和声音时间轴。
- **优先评估**：Tela Sliding Window 或 ComfyUI Context Windows（`render_strategy=windowed_long_video`，同属统一能力 `video.continuity.long_shot` 下的生成过程内连续机制）。
- **怎么做**：AI 编写完整的单镜头设计与时间轴提示词，由底层引擎完成窗口划分、重叠与融合（Tela 由 `tools/tela_window_plan.py` 计算 `window_plan` 并把完整时间轴编译成逐窗局部提示词；CF 由 `tools/cf_window_plan.py` 计算窗口并由 Runner 注入 `MiniMaxH3ContextWindows`）。
- **不这样做**：为了降低单次采样时长而人为拆成多个独立 Job 再通过 Extend/AddGuide 拼接——那既增加了跨任务接缝风险，也丢掉了单任务内窗口融合的连续上下文。窗口移动属于生成过程中的内部连续性，不属于影视剪辑。

**案例二：分阶段生成的 7 秒＋9 秒连续镜头（Generate-and-refine）**
- **情境**：导演决定先生成前 7 秒，观察实际生成的人物动作、摄影机位置、构图和表演结果，再根据真实画面设计后续 9 秒；两个生成任务之间**不存在导演切镜**，最终目标仍然是一个完整的 16 秒连续镜头。
- **优先评估**：Tela Extend（默认 `extend_from` 媒体桥接；若追求减少 VAE 重编码画质损失且当前为 Tela 0.6+ CLI 通道，用 `latent_extend: true` 即 `video.latent_extend` 潜空间直传）或 ComfyUI AddGuide（`addguide_chain`）等官方支持的媒体条件续接能力。
- **怎么做**：后段必须真实消费前一次生成的媒体条件（Tela 的 `--extend` 前缀输入、CF 的 `MiniMaxH3AddGuide` 前段视频条件链），而不是只写一段“承接上一段”的文字提示假装继承。`shot_id` 保持同一连续镜头身份，接缝按引擎机制（重叠裁切 / 22 帧引导段裁切）处理。
- **与案例一的本质区别**：这是基于实际生成结果的分阶段创作，后续 9 秒的设计内容依赖前 7 秒的真实出片反馈；案例一是完整时间轴提前确定后交给单任务窗口滚动推理。若把案例二的两个 Job 改成互不消费的独立 Job 或用文字伪承接，就不再是媒体条件续接。

**案例三：独立生成的 7 秒＋9 秒剪辑镜头（标准分镜剪辑）**
- **情境**：导演规划了两个不同镜头——前 7 秒是人物全景，展示完整动作与环境；后 9 秒切换至侧面中近景，突出人物表情和动作细节。**两个镜头之间存在明确的影视切点。**
- **怎么做**：分别生成两个独立镜头（各自按需要选 Single Pass、滑动窗口、首尾帧或其他参考条件），再在剪辑时间轴按设计切点拼接（需要卡点精确时用 `h3av edit`）。
- **不需要做什么**：不需要强制使用 Extend 或 AddGuide，也不需要继承前一个镜头的精确姿态、摄影机位置和运动惯性（两段之间本来就有切镜，模型硬做无缝连接反而抹掉剪辑反差）。
- **整体连贯靠什么**：通过人物一致性（身份与服装参考权责）、空间轴线与画面左右规则、动作逻辑、声音连续性（环境声/音乐/对白桥接）和剪辑节奏设计建立作品的整体连贯性。

### 1.5 镜头状态约束与连续生成的组合边界（已核实的当前合同）

关键帧约束与长镜头/窗口/续接不是笼统互斥或笼统兼容，按当前 Skillpack 代码合同核实：

| 组合对象 | 当前合同边界 | 核实位置 |
|---|---|---|
| Tela 首尾帧（`first_frame`/`last_frame`）+ 参考图 + Pins | **可组合**：Tela 0.6.1 允许首尾帧与 `--ref` 图片/视频及不冲突帧号的 `--pins` 组合；Pins 帧号数须等于参考图数，且不得与首帧（帧号 0）或末帧（`frames-1`）碰撞 | `runner/run_all.py` `tela_preflight` |
| Tela Extend（含 Latent Extend）+ 首尾帧 / Pins / 分窗 / 其他视频引导 | **当前合同互斥**：`extend_plan` 明确拒绝与 `first_frame`、`last_frame`、`pins`、`addguide`、`video_ref(s)` 或 `window_plan` 非 `single_pass` 混用。若镜头既需硬首尾帧又需长段延续，分段间改用关键帧交接或独立镜头转场，不硬叠加 | `tools/tela_window_plan.py` `extend_plan` |
| Tela `windowed_long_video` 与 Extend（同段/同 Job） | 同 Job 内用 `windowed_long_video`；跨 Job 用 `extend_from` + `single_pass`，二者不在同一段叠加 | `extend_plan` 与 `apply_window_plans` |
| ComfyUI `addguide` 与 `windowed_long_video` | **同 Job 互斥**：声明了 Context Windows 的 Job 不能再叠加跨 Job AddGuide | `templates/build.py` `apply_window_plans`（报“互斥”） |
| ComfyUI AddGuide 政策合同 | 必须写非空 `shot_id` 表示同一无切镜镜头，`video_ref` 指向工程内 `segments/<前段>.mp4` 且前段真实存在并共享同一 `shot_id`（跨切镜镜头拒绝）；**不再要求总时长 >15 秒**（支持分阶段生成反馈迭代）；`capability_decision` 另核对紧邻前段顺序 | `templates/build.py` `addguide_policy_errors`、`tools/capability_decision.py` |
| ComfyUI AddGuide 工作流接线 | `MiniMaxH3AddGuide` 未旁路，`CONDITIONING` 接到 `BasicGuider`，`image` 来自 `VHS_LoadVideo` 视频链并经过尾段取帧与 `ImageAddNoise`（加噪避免生硬硬贴）；尾段重复帧在合并剪辑阶段裁掉，生成端不裁 | `templates/build.py` `addguide_wiring_errors` |
| Tela 通道与帧网格 | Tela 的 `windowed_long_video` 与 Extend/Latent Extend 均只接 **CLI 24fps** 通道（`window_*` 请求级参数会被 server 静默忽略，Latent Extend 依赖 `--decode off` + `tela decode`）；`windowed_long_video` 工程上限 600s，普通单次采样窗口上限按 `profiles.json` 权威配置 | `tools/tela_window_plan.py`、`runner/run_all.py` 预检 |
| 镜头状态与独立镜头 | 完全兼容：每个独立镜头内部按需选 Single Pass 或首尾帧/关键帧，跨镜头不需要硬姿态继承 | Shot-First / `h3av edit` |

- **首帧准备从属于全片导演设计。** 每个独立生成段都有自己的第一张可见画面，都要做该起点状态推演：不只第一段，也不是每段重新开拍。首段可做特别开场；真正一镜到底的连续段只能用真实无缝机制并承接上一段实际出口；标准影视转场的下一段按该段设计的第一帧、景别、视线和构图重建，可用派生首图建立新起点。不把“软参考/文字 handoff”当作精确姿态继承；每个起点是否需要重新生图按该段目标状态与现有参考匹配度判断。详细合同见 [首帧准备](entry-preparation.md)。

按实际接口区分以下承接对象：

| 维度 | 要回答的问题 | 可用手段 |
|---|---|---|
| 人物身份 | 还是不是同一个人 | 身份参考图 / Subject |
| 服装状态 | 服装是否延续、是否变装、是否有破损/水渍 | 服装参考图 / 状态资产 |
| 环境空间 | 是否同一场景、同一空间布局 | 场景主图 / 空间锚点 |
| 身体状态 | 只有真实一镜到底才要求同一动作相位连续；独立段按所选影视转场自足开场 | 无缝机制（同 Job 窗口化 / Tela extend / ComfyUI AddGuide）；独立段不需要继承，软参考仅辅助外观 |
| 摄影机 | 同一机位，还是有意换机位/景别/观察侧 | 真实摄影设计；标准转场可有意换机位/景别，不继承旧镜头 |
| 光线与色彩 | 场景光色如何延续或有意变化 | 导演母稿的摄影基准与本镜实际绑定 |
| 剪辑关系 | 真实无缝一镜到底，还是标准影视转场（局部特写开场、视线引导、动作匹配、遮挡揭示、甩镜、硬切景别反差、声音桥等） | Shot Timeline / 自然语言导演母稿与镜头提示词 / `transition` 设计（不写 `edit_relation` JSON） |
| 声音 | 对白、环境声、音乐是否连续 | 音频交接 / 独立音频输入 / J-cut 或 L-cut 声音桥 |

**硬切到全新场景**：按标准影视转场写，不要求身体状态承接；同一角色的身份与服装事实仍由静态参考和状态资产承担。
**同一场景内换机位、换景别、反应镜头**：按标准影视转场设计新镜头的第一帧、景别、视线落点或遮挡；不要让下一段回到说明性站姿/跪姿重新起势，也不要求独立 H3 复现上一段衣摆或发丝余势。

---

## 2. 四种参考用途，可以同时使用

| 类型 | 作用 | 典型输入 | 不保证什么 |
|---|---|---|---|
| A. 静态视觉锚点 | 锁人物身份、服装、场景、道具 | 人物图、服装图、场景主图、道具图 | 不保证动作、姿态、机位 |
| B. 外观/动作相位软参考 | 给下一段提供近似的外观、构图或动作相位辅助锚点，不承诺精确继承身体状态 | 上一段视频截帧、用户姿态图，作为普通 `<Picture N>` | 普通参考是软约束，不保证精确复现支撑脚、手位、重心、衣摆或发丝运动；不替代标准影视转场或真实无缝机制 |
| C. 多关键帧时间序列 | 同一镜头内按时间顺序给出起始/中间/峰值/结束状态 | 同一 Subject 的多张有序关键帧 | 普通多图只是软时间排序；原生时间码控制必须另有引擎证据 |
| D. 真正连续镜头 | 观众不应感到中断，摄影机/人物/空间连续 | ComfyUI AddGuide、Tela 同 Job 窗口化 | 不是“多放几张参考图”的同义词 |

一个任务可以同时用 A+B：人物图锁脸和服装，场景图锁空间，上一段结束状态图锁身体，摄影机按新设计走。它们控制不同维度，不互斥。

---

## 3. 情况 A：标准影视转场（独立 Job 自足；软参考只作辅助）

独立生成段之间的默认路线是**标准影视转场**，不是“精确继承动作”。允许的转场语法包括：硬切景别/角度反差、局部特写开场、视线引导/视线匹配剪辑、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜/运动模糊、插入镜头/反应镜头/切出镜头、拍点硬切、J-cut/L-cut 声音桥等。把它们写进分段计划和相邻两段提示词，明确切点两侧各自的第一帧与景别；下一段自足建立自己的动作和镜头，不要求复现上一段支撑脚、重心、手位、衣摆、裙摆、发丝余势或镜头位置。

如果导演为了动作匹配剪辑或外观一致性，愿意附加一个软参考，按以下方式处理；它是辅助锚点，不是精确继承：

导演在生成前根据源 Job 的实际提示词时间轴选取有意义的时刻（如卧床可见、门开启、人物揭示、道具交接、动作收势），使用源 Job 本地秒数，严格升序，最多9个，不按均匀比例机械截图，不强制填满9格。先判断原始参考图与文字能否满足当前段的设计；只缺一个外观锚点时用单帧，多时刻确有互补信息才用一个 timeline_grid。不把宫格作为默认接力链，不为了凑满格数而加图：

```json
{
  "source_job": "S01",
  "source_type": "generated_video_frame",
  "capture": {"mode": "timeline_grid", "points": [0.8, 3.4, 7.6, 11.2]},
  "authority": ["body_pose", "prop_state", "scene_layout"],
  "inherit_camera": false,
  "required": true
}
```

时间点必须位于源计划时长内，并在运行时核对实际视频时长。Python/FFmpeg 截图、按时间从左到右/从上到下拼成一张图（单点保留原始分辨率；多点最多3×3，每格最长边512像素，保持比例），作为一个普通 Picture 槽直接传给生成模型。无需 AI 查看图片或识别人物；仅使用母稿、时间轴、原始素材声明、路径和技术事实。模型可能没有按提示词实现实际状态，故不声称截图内容已核实。宫格重复人物只是不同时间，不是多个角色；它不规定目标段动作时间、机位、可见性或硬首帧，不用于 pins。不得让截图覆盖导演计划。未做视觉审查不阻断生成，不写视觉 PASS。依据源提示词与计划中的可见性选取实际相关的时刻：源段计划未呈现的角色/道具不能由宫格补足；不同机位或互斥状态不为凑格而混合。普通生成截图不接管身份、五官、发型、服装设计、场景设计或光线权威；costume_state 仅兼容已设计的暂态衣物状态（如湿、脏、受损、布料动作），不是重新定妆，默认不选。scene_layout/light_state 也只作有需要的补充，不能覆盖原始图。已知源段存在漂移或缺人时，改用原始权威图和目标设计，必要时减少或取消该软参考，不沿链传播已知错误；此时用原始权威图 + 经授权的正式状态资产/目标状态关键帧承接所需状态，或由导演显式声明该段界不承接（continuity_reference=["none"]）——不能既取消软参考又保留隐含的前序状态要求。可选人工诊断与生成参考分离。现有 start/end/seconds 单帧兼容保留，明确的原生首帧/续接另行选择。

适用：

- 同一支舞的相邻段落，下一段换机位、换景别、换观察侧；
- 同一场戏的相邻 Job，中间有剪辑、反应镜头、视线切换；
- 时间跳跃、地点变化、硬切；
- 任何“观众应该感觉到一次剪切”的边界。

做法：

1. **先给段界选一个标准影视转场，并让下一段自足开场。** 在计划和两段提示词里写明转场类型：硬切+景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜/运动模糊、插入镜头/反应镜头、拍点硬切或声音桥。下一段按自己的第一帧、景别和构图写，不要求上一段的支撑脚、衣摆、发丝余势跨段自动延续。
2. **需要外观锚定时才取软参考。** 例如动作匹配剪辑需要接近的动作相位或道具外观时，从上一段选有意义的一帧或时间轴拼图（结束姿态、道具离手/入手点、动作峰值），而不是机械取 10%/30%。这只是帮助模型接近外观/姿态的软参考，不是精确继承；已知源段漂移或画面不清时改用原始权威图和目标设计，不把错误沿链传播。
3. 用 `runtime_refs` 显式声明软参考截帧：
   ```json
   {
     "source_job": "S01",
     "source_type": "generated_video_frame",
     "capture": {"mode": "end"},
     "authority": ["body_pose", "prop_state"],
     "inherit_camera": false,
     "required": true
   }
   ```
   `capture.mode` 支持 `start` / `end` / `seconds` / `timeline_grid`。`end` 表示显式截取上一段最后一帧作为普通参考。
4. 这张图与人物图、场景图一起，按普通 `<Picture N>` 送进 Ref2VA 或对应多参考模式，并在提示词里写清它只是外观/姿态的软视觉锚，不保证精确复现支撑脚、手位、重心或衣摆/发丝运动，也不定义本段机位、构图、光线。
5. 不需要外观锚定时，用标准转场直接切到下一段；如需空间参考，可从上一段前部取不超过 2 张，说明只负责空间、陈设、光线、颜色关系。
6. 段间记录写在自然语言导演母稿、各自原生提示词与 `transition`/`continuity_mode` 执行字段中；不写 `handoff_in`/`handoff_out`/`edit_relation` JSON，不把衣摆、发丝、裙摆余势或精确支撑写成必须继承的字段。
7. 若误用了 `continuity_reference: previous_early_frames`，把它改写为明确的软参考并落到 `runtime_refs`，或改成标准转场/真实无缝机制；设计上不承接时写 `continuity_reference: ["none"]`。只写决定而不声明，check 阻断。段界需求级别与三条原则见本文 §0。

**边界**：普通参考图是软约束。它只是补充信息，不锁定目标段，也不能保证 H3 精确复现支撑脚、手位、重心或衣摆/发丝/裙摆余势。只有真正的一镜到底才使用真实无缝机制（同 Job 窗口化、Tela extend_from、ComfyUI AddGuide）；如果引擎没有无缝能力，就按标准影视转场设计，不能把软参考或文字说成精确连续。

禁止：

- 把上一段画面带入本段时未经显式声明，或写成未声明的自动接入方式；
- 用“从上一段最后一帧开始”“继承上一段衣摆/发丝余势”这类文字代替真实参考图或标准转场设计；
- 因为“都是同一支舞”就自动认定必须视频续接；动作链连续不等于摄影机连续；
- 把独立生成段写成能精确继承上一段支撑、重心、手位、服装摆动或镜头位置；要么真实无缝，要么写清标准影视转场。

### 参考继承（配置继承，不是视频继承）

同一组人物/服装/场景参考图要在每一段都做全参考时，用**配置继承**而不是视频续接：

- 写在 `task/reference-map.json` 的 `per_segment`：`inherit_from`（段 id 或 `null` 解除继承）、`add`、`remove`。没有声明的段默认自动继承上一段的清单。
- 继承只发生在配置层：上游改图 → 下游继承结果跟着变；下游段不依赖上游视频产物，可以任意单独重跑、乱序重跑。
- 构建期展开成 `reference-resolution.json`（每段最终图片、`<Picture N>` 编号、真实输入槽、`inherited_from`），并把继承来的图写进该段 `ref_files`；Runner 只消费这份清单，不再二次推断。
- 继承的是图片与权责，不是上一段视频、末帧或 latent。
- `inherit_from` / `inherit_chain` 只表示静态参考清单的继承，与段界连续性无关，不会把上一段的任何画面带给下一段。需要外观/动作软辅助时在本段显式声明 `runtime_refs`；真正一镜到底则用真实无缝机制。`reference-resolution.json` 里 `inherited_from` 指向上一段，只说明这张静态图是从它的清单继承来的。

---

## 4. 情况 B：同一镜头内多关键帧（不要求长镜头）

适用：

- 同一镜头内动作有明显起点/峰值/终点，需要同一人物按顺序经过多个姿态；
- 舞蹈一个镜头内的连续动作、短剧一个镜头内的坐下→拿起→转身；
- 即使总时长没超过单窗上限，也可以使用。

做法：

1. 每张关键帧写 `shot_id`、`character_id`、`instance_id`、`subject_binding`、`keyframe_order`、`time_position`、`temporal_role`、`keyframe_control`。
2. 同一 Subject 的多张图必须在提示词里声明为**同一人物的时间序列**，不是三个人、不是同时出现的多个姿态。
3. `keyframe_control` 三选一：
   - `reference_images`：普通图片参考，软时间排序；提示词只能写“soft temporal ordering”。
   - `storyboard_panels`：分镜面板，按面板顺序读，不当作同时发生。
   - `native_keyframe`：**只有当前锁定引擎的真实工作流/Tela 模板存在并被证明接通原生时间码关键帧输入时才允许**。没有证据时构建必须失败，不能只在提示词里写 “native temporal keyframes / hard temporal control”。
4. 能力证据只认：
   - 工作流里真实存在原生时间码关键帧输入槽；
   - 该槽接到实际采样链；
   - 至少一次真实运行成功；
   - 视觉上确认关键帧按时间生效。
   文档、字段名、测试断言都不算。

**Tela 的真实路径**：Ref2VA 模板的 `pins` / `keyframe_until` 是原生时间码槽。构建期把每张 `native_keyframe` 的 `time_position` 编译成 `pins` 的帧号，Runner 原样传给 `tela render --pins`；不是只写提示词。段级 `keyframe_until` 可写 0–1，构建期只在段里声明时才映射，未声明保持模板默认 0。2026-12-12 已用两点钉帧实测通过，`--keyframe-until 0.5` 也已真实出片，证据见 `references/continuity-evidence.md`。FL2VA 没有 `ref_image_*`，不能用 pins，首尾帧走 `first_frame` / `last_frame`，两者不得混用。

---

### 主机与窗口规划

1. 确定镜头、锁定引擎、准备 Job 和工作流草案后，在目标主机运行 `python scripts/h3av.py capability render-plan --project P`。只设计不执行时无需建工程。指定 `--job ID` 可查看单段。已有模型、画质和时长保持不变。CF 使用 `capability platform --project P --out REPORT` 后将 `--platform-report REPORT` 传给 `capability context`，按实际设备、节点与输出路径复核。
2. Tela CLI 新工程在写提示词前加 `--write` 将候选写进原 `task/build-config.json` 的 scenes.overrides。已有明确策略、已审核、内存不足、设备不明、多镜 Job 都保留原设计。显存与像素档来自 tela_window_plan.py 的 RESOURCE_CANDIDATES，属于经验估计。单卡读 nvidia-smi，多卡无法确定目标时标为未知。窗口区间用左闭右开帧数，最后一窗贴齐末尾，动作以导演原时钟为准。每个窗口都覆盖重叠动作，按时段推进，不复写上一窗全文。
3. 启用窗口、Tela Extend 或 AddGuide 时，给对应 Job 添加同一项硬请求 `video.continuity.long_shot`（内部机制按实际接线选择），重新 discover、resolve、decisions-check 和 build。CF 仅在同一长镜头跨 Job 时取紧邻前段真实尾部，核对加载器、取帧、加噪、有效采样路径；Tela Extend 已在跨 Job 执行路径接入，默认由前段真实媒体尾部生成后段前缀并检查前段指纹（配 `latent_extend: true` 时改走源段 `.latent.safetensors` 潜空间直传，Runner 校验文件真实存在）；窗口化只处理同一 Job 内部（Tela 与 CF 均有同 Job `windowed_long_video`）。不得以单图或窗口替代跨 Job 音画状态，也不得把媒体桥接称为 `native_av_latent_continuation`。
4. Tela CLI 视频在实际渲染时约每两秒采样一次整卡显存，跳过缓存命中。整卡读数含其他进程，短峰可能漏采。无可识别设备时不推测峰值。H3AV_HOME/renders 按设备、模型、分辨率、时长等条件保留最近 20 次记录，规划只读取 30 天内样本。performance 给出成功率、成功平均耗时、OOM 次数及采样峰值。当前可用显存不足以覆盖上次同窗宽成功样本的整卡增量时，先复核，禁止自动写入。记录不包含提示词和素材。运行时沿用已审核参数。舞蹈母带路径只在无对白、全段有音频且清单有效时生效，帧数相符的兼容流优先复制。

### 分镜到窗口

- 先看 director.boundary、source_job 与 shot_seconds。同场景相邻的同一镜头才能合并。换机位和反应镜头保留人物状态和新视角，跳时、换场及明确切镜处断开旧机位。多镜 Job 保留剪辑设计。
- Tela 同镜头已拆段时比较保留锚点分段与合并为一次渲染。合并前复核音频区间、参考条件、台词、授权及重试成本。合并后用新时长重跑 render-plan。CF 同一不中断长镜头可先比较“同一 Job 内 `windowed_long_video`（工程上限 600 秒）”与“按动作/资源拆成多个单窗 Job + AddGuide/状态锚点”；超过普通单窗且确需不中断时优先同 Job `MiniMaxH3ContextWindows` 窗口化（工程上限 600 秒），跨 Job AddGuide 仍需真实接线，候选不证明可用。
- 按最新 capability context 的 required_comparisons.continuity 原样取候选 ID，在该 Job 的 continuity.comparisons 对每项写理由，包括不采用的选项。理由说明动作、机位或资源取舍。不得用 not_applicable 跳过，变更策略后重新发现并审核。
- AI 只写一份完整单 Shot 的带时间码正文；构建期由 `tela_window_plan.compile_window_prompts()` 按真实窗口机械编译为一窗一块、以 ` || ` 连接的局部提示词（§12）。repeat_frames 是需要复现的前窗尾部，按同一 Job 时钟保持人物位置、受力、表情和机位路径。advance_frames 是新增帧，仅在 advance_start_s 至 action_end_s 安排新动作。末窗贴尾会扩大重叠，网格补帧不追加剧情或歌词。审核时对照两窗重叠区，防止动作重启、重唱和镜头复位；编译检查空块、缺少新增正文与相邻全文重复，语义由导演与独立评审核对。

## 5. 情况 C：真正连续镜头与三种执行机制

适用：

- 导演明确设计了一个**不中断**的镜头；
- 必须让观众感觉摄影机、人物、空间没有断。
- 单窗时长上限只是**执行可行性边界**，不是导演拆分镜头的艺术规则。导演先决定这个镜头是否应当不中断，再按已锁定引擎与真实接线选择 Windowed / Extend / AddGuide；也可以在艺术判断需要切镜时把长动作拆成真正的多个 Shot，但那是剪辑决定，不是为了凑窗口。

三种机制的技术性质必须分开：

| 机制 | 能力标识 | 作用域 | 携带什么 | 不是什么 |
|---|---|---|---|---|
| 同 Job 窗口化 | `video.continuity.long_shot` | 同一 Job 内（Tela CLI / ComfyUI ≥0.44） | 重叠窗口的 latent/状态携带（依赖 `window_latent_carry`；Tela 由 `tela_window_plan.py`、ComfyUI 由 `cf_window_plan.py` 规划，CF Runner 自动注入 `MiniMaxH3ContextWindows`） | 不是跨 Job 续接；窗口边界不是剪辑点，不新增 Shot |
| Tela 跨 Job 媒体条件续接 | `video.continuity.long_shot`（潜空间直传变体另见 `video.latent_extend`） | Tela CLI 相邻同 `shot_id`（无切镜）Job 之间 | 默认前段交付媒体尾部重新编码为后段前缀并按规则处理重叠与音频；配 `latent_extend: true` 时直接传源段 `.latent.safetensors` 跳过 VAE 重编码 | 面向分阶段反馈迭代，不以切镜镜头互相续接；不等于跨 Job 同步音视频 AV latent 整体延续，也不是 AddGuide/普通尾帧软参考 |
| ComfyUI AddGuide 引导 | `video.continuity.long_shot` | ComfyUI 相邻 Job 之间 | 前段真实视频尾部 22 帧（过加噪）进入 `MiniMaxH3AddGuide` 条件链 | 不是同步 AV latent 延续，不是单张尾帧软参考 |

三者都是通过真实引擎参数、媒体或工作流节点实现的**媒体/条件桥接或任务内窗口携带**；本包仍不支持 `native_av_latent_continuation`（跨 Job 同时携带同步视频与音频 latent）。音频延续始终单独声明并核对。

**约 5 秒（如 124 帧 @24fps）只是生成质量/资源实验的参考值**，不是硬编码拆分规则，也不代替 `tela_window_plan.py` 按实际帧数、窗口网格和引擎能力计算。（当前实验记录与窗口档位见 `tools/tela_window_plan.py` 与 `references/continuity-evidence.md`。）

**Tela 做法（同一任务内窗口化）**：

1. 段级写 `render_strategy=windowed_long_video`，由 `tools/tela_window_plan.py` 按 `17j+5` 网格算窗口、overlap、`expected_windows`。
2. 提示词用 ` || ` 一窗一块，块数必须等于窗口数；R3 起 AI 只写一份完整单 Shot 的带时间码正文，构建期按实际窗口自动编译出每窗局部提示词（§12），不再要求手写 ` || `。`rope=global` 保留同一连续时间轴，`blend` 用 `warmup:4:5` 或 `pin`。先完成导演的 Shot 时间轴，再按计算窗口适配正文；窗口边界不是剪辑点，不新增 Shot、不重复入场/动作起势，不重置机位或重新设计参考图。窗口重叠区承接原动作状态。分隔符是引擎协议，不是镜头语法；不把 planning 标签当成模型指令。
   `seconds` 是导演目标时长，`window_plan.total_frames` / `duration_seconds` 是网格对齐的生成长度。二者可能不同。关键收势必须落在目标交付时间内，不安排在额外生成余量中。现有 `make_concat` 只做直接拼接、不按目标时长自动裁去 Tela 的网格余量；需要精确裁掉网格尾余量或按 Final Timeline 选取区间时，使用 §7.4 的 `h3av edit` 按 `in_frame`/`out_frame` 精确选区，并核对实际成片帧数与母带同步，不能凭窗口规划 PASS 宣称最终时长已对齐。
3. 窗口参数由 Runner 逐 Job 追加到 `tela render`；第一阶段只允许 `tela_transport=cli`，server 只支持 single_pass。
4. 窗口日志 `windows=N` 必须等于 `expected_windows`，否则中止并把产物改名 `*.badwindows.mp4`。这不是跨 Job 的 AV latent 延续；跨 Job 续接由 Tela Extend 或 ComfyUI AddGuide 处理，不靠窗口化冒充。

**ComfyUI 做法（同 Job 窗口化，ComfyUI ≥0.44，0.50.0 已验证）**：

1. 导演显式在段（或 override）写 `render_strategy=windowed_long_video`。ComfyUI 普通单窗 15 秒；超过 15 秒的单 Job 由 `tools/cf_window_plan.py` 按 `17j+5` 帧网格规划窗口（默认 `context_length=124`、`context_overlap=39`、`sequential_steps=0`、`carry_frames=5`、`fuse_method=pyramid`、`freenoise=true`），windowed 工程上限 600 秒，至少 2 个窗口；`templates/build.py::apply_window_plans()` 写入并校验 `window_plan`，`addguide` 与 `windowed_long_video` 同一段互斥。
2. 窗口边界不是剪辑点，不新增 Shot：AI 只为整段写一份完整单 Shot 的带时间码提示词（`prompt_blocks=1`），不写 Tela 的 ` || ` 逐窗块；`window_plan.windows` 给出每窗帧区间，窗口重叠区承接同一动作状态。
3. Runner 提交前在渲染副本的 `BasicGuider.model` 输入前自动注入 `MiniMaxH3ContextWindows`（必要时再注入 `BlockSparseAttention`），不要求用户手改原工作流；提交前读取 live `object_info` 核对 schema：旧版缺少 `sequential_steps` / `carry_frames` 时自动去掉并告警，节点整体缺失或版本低于 0.44 时明确报错而不是静默退化成单窗。
4. `sparse_attention` 可选优化（工程级或段级）由 `tools/cf_optimizations.py` 解析：默认 `spark-attn`、`keep_percent=20`、`sink_conditioning=exact_kv_and_rows`；也支持 `sol-attn`、`tau`、`sla` / `vsa`（需权重已训练）；实际可选值以 live `object_info` 为准，字段不支持时自动降级，节点缺失时明确提示。
5. 旧版兼容（最低 0.44，0.47.3 基线兼容）：HTTP 优先 `/api<path>`，遇 404/405 自动回退裸路径并记住 legacy；旧版节点 schema 缺少新字段时按 live `object_info` 过滤；0.50.0 为当前验证版本，新能力默认全部通过，只有需要超过 16 GB 显存的路径才降档/窗口化。

**ComfyUI 做法（跨 Job AddGuide）**：

1. 导演决定同一不中断镜头跨 Job 时，才把长镜头拆成多个符合当前工作流能力的 Job，共享同一个 `shot_id`（或同一 Shot 的生成单元映射）。单窗上限不是自动拆分指令。
2. 前一个 Job 正常生成；后一个 Job 通过 `MiniMaxH3AddGuide` 接收前一段视频/引导帧。
3. 工作流必须同时满足：
   - 存在 `MiniMaxH3AddGuide` 节点；
   - 该节点不是 bypass（UI `mode=0`，API 中存在）；
   - 它的 `CONDITIONING` 输出确实接到 `BasicGuider.conditioning`；
   - `BasicGuider` 的 `GUIDER` 输出接到实际采样器；
   - 前一段视频确实进入 AddGuide 的引导链。
4. 引导链必须是**尾 22 帧 + 加噪**，不是单张尾帧：
   `VHS_LoadVideo`（`skip_first_frames=0`、`frame_load_cap=0`、`format=None`）→ `GetImageRangeFromBatch`（`start_index=-1`、`num_frames=22`）→ `ImageAddNoise`（`seed=567`、`strength=0.5`，0.2–0.5 可调）→ `MiniMaxH3AddGuide.image`，`frame_idx=0`。
   - 22 是 `17k+5` 网格上的有效档位；只喂 5 帧会在接缝处顶出换姿，喂 1 张尾帧则只是软贴图。
   - 加噪是为了压住“帧复制”带来的偏亮偏油（过度干净的高光过渡）；强度过高会吃掉细节。
5. 这 22 帧是上一段的复刻，属于**重复内容**：生成端不裁（会破坏音频与帧数对齐），在剪辑/合并阶段按段头裁掉 22 帧再拼，成片里不应出现这段重复。
6. 以上不是建议而是**构建/提交两次硬校验**（`addguide_wiring_errors()`）：引导帧不足 22 帧、没有取帧节点、没过加噪节点、VHS 的 `frame_load_cap` 被截到 22 帧以下，都会直接失败并点名节点。修复入口就是生成本身：`tools/enable_continue_chain.py` 转 API 时会顺手把这两个节点补进图里（取尾 22 帧 + 加噪），再走同一次接线校验；补不进去（image 不是视频链）就报错，不静默写出。
7. 只有以上全部成立，才允许在提示词里写 `CONTINUOUS HANDOFF` 或“同一不中断镜头”。

构建期强制项（`templates/build.py`，与接线检查同一处）：

- 写了 `addguide: true` 的段必须写 `shot_id`；同一不中断镜头拆出的各 Job 共用一个值。
- 共享 `shot_id` 用于证明两个 Job 之间**没有导演切镜**、属于同一连续镜头的跨任务媒体条件续接（分阶段生成反馈迭代或基于前次媒体延长）；镜头总秒数不作为使用 AddGuide 的门槛。
- `video_ref` 指向的上一段必须存在，且 `shot_id` 与本段一致；跨 `shot_id` 用 AddGuide 直接失败。
- 接线（节点未 bypass、CONDITIONING→BasicGuider→采样器、image 来自视频）另由 `addguide_wiring_errors()` 校验；两者都过才算这条长镜头成立。

禁止：

- 只在文档里写 AddGuide，实际工作流节点仍 bypass；
- 只因为节点存在就宣称支持；
- 用单张图片输入冒充“视频引导”；
- 在 AddGuide 段再挂同一张尾帧图片；
- 只喂 1 张或 5 帧尾帧就当“尾 22 帧连续”；
- 把 22 帧重复段留在成片里，或以“生成端裁帧”替代剪辑裁头；
- 不写 `shot_id`、或让不同镜头共用 AddGuide 硬凑“连续”；
- 连续超过 3 段还在续接（除非用户明确要求并接受风险）。

---

## 6. 连续性字段只写当前合同

新舞蹈 / 短剧项目只使用本文已定义的连续性机制：普通参考图（含显式 `runtime_refs`）、FL2VA 首尾帧、原生时间码关键帧、`addguide`、`windowed_long_video`、`tela_extend`。

- **不自动带入**：未显式声明的上一段视频或帧，不会被自动当作本段参考。
- **报告迁移**：构建或预检发现未声明的连续性字段，给出 `LEGACY_CONTINUITY_FIELD` 提示，要求改成普通参考图、显式 `runtime_refs` 或显式 `addguide`。
- **保留引擎能力**：FL2VA / L2VA / Tela 首尾帧槽的技术说明留在引擎参考里，供明确使用这些模式的独立工作流查询；它们不能作为舞蹈/短剧导演的默认连续性方案。
- **旧项目迁移**：先按当前字段改写，再进入构建；改写不等于自动续接，改写后仍按本政策重新判断。

---

## 7. 字段映射

### 7.1 标准影视转场：可选动作/外观软参考（换机位也可用）

先写清本段界采用的标准影视转场（例如动作匹配剪辑、局部特写开场或视线引导），再决定是否附加软参考：

```json
{
  "id": "S02",
  "runtime_refs": [
    {
      "source_job": "S01",
      "source_type": "generated_video_frame",
      "capture": {"mode": "end"},
      "authority": ["body_pose", "prop_state"],
      "inherit_camera": false,
      "required": true
    }
  ]
}
```

提示词里正常写：

```text
<Picture 3> is a soft visual reference only, showing the approximate body pose,
prop appearance and placement from S01. It is not an exact physical-state
transfer and does not guarantee the same support foot, hand position, weight,
hair, skirt or sleeve momentum. It does not define this segment's camera,
framing, lens, light direction or composition, which are designed independently
for a [standard transition name] cut.
```

### 7.2 首尾帧硬锚定（FL2VA）

```json
{
  "id": "S03",
  "first_frame": "reference/s02_end_state.png",
  "last_frame": "reference/s03_target_end.png"
}
```

要求：

- 只有锁定引擎真实支持 FL2VA / I2VA / L2VA 帧槽时才可用；
- 首帧会同时锁构图与机位，**如果这一镜要换机位，不要用首帧硬锚定身体**，改用 7.1 的软参考；
- 尾帧只约束结束视觉状态，不替代中间动作、表演、摄影机与声音设计；两端已经确定时仍要写清发展机制、身体机制、节拍和目标收束，不缩成“自然过渡”。成对设计、变化维度与避免运动矛盾见 `references/film-directing-knowledge/KEYFRAME-DIRECTING.md`；
- 尾帧是目标结束边界，不自动成为下一独立段的参考或首帧；下一段是否继承按本政策 §0 的段界判断执行；
- 严格首尾帧优先标准 FL2VA，不要把 pi-H3 DWD 当成官方质量保证；Tela 0.6.1 支持首尾帧与参考图/视频/不冲突 pins 组合，按真实模板槽位与预检执行（显存不足时降档），不因缺少运行记录禁用组合。

### 7.3 ComfyUI 真正连续长镜头（跨 Job，显式 AddGuide）

```json
{
  "id": "S02",
  "addguide": true,
  "video_ref": "segments/S01.mp4",
  "video_map": {
    "video_input": {"node": "193", "field": "video", "source": "source_video"}
  }
}
```

要求：

- `addguide: true` 只写在需要连续长镜头的后段；
- `video_ref` 指向前一段的真实产物；
- `video_map.video_input` 指向 `VHS_LoadVideo` 的视频输入；
- 引导帧必须是那一整段视频的**尾 22 帧**（`GetImageRangeFromBatch` 取 `[-1, 22]`）再过 `ImageAddNoise`（0.2–0.5）；单张尾帧或 5 帧都不算；
- 这 22 帧是重复段，合并时按段头裁掉；生成端不裁；
- 构建/预检会核对 AddGuide 是否真实接通（含上述取帧与加噪节点）。

### 7.4 物理分段素材选取与 Final Timeline 剪辑（`h3av edit`）

独立素材生成之后，最终精确剪辑复用仓库已有的 EDL 工具 `tools/edit_plan.py`（CLI 入口 `python scripts/h3av.py edit check|render|verify --project <工程>`），不另建剪辑系统。它直接消费生成后的 `project.json` 与 `task/edit/edit-plan.json`，把**源素材选用区间**映射到**成片时间轴位置**，并保证原始素材不被改动。

- **适用路线**：`drama`（短剧）、`dance`（舞蹈/MV）、`motion_transfer`（动作迁移/翻拍）均可使用（仅当该工程确实写了 `task/edit/edit-plan.json` 时触发对账，不写则不影响原交付流程）。
- **核心字段（`task/edit/edit-plan.json`）**：
  - `cuts[]`：`{"cut_id", "source_job", "in_frame", "out_frame", "speed"?}`。`source_job` 是 `project.json` 中该素材任务的 `id`；`in_frame`/`out_frame` 是源生成视频里的半开帧区间（从哪一帧取到哪一帧前），与素材自身总时长无关；同一 `source_job` 可以在 `cuts` 里出现多次（一个生成素材提供多个成片镜头，或跨插入镜头接续使用）。`cut_id` 唯一且按最终播放顺序排列。
  - `speed`（可选，默认 `1.0`，范围 `0.25–4.0`）：等速拉伸或压缩倍数，该剪切成片输出帧数为 `round((out_frame - in_frame) * speed)`（0.5 表示慢放一倍时长，2.0 表示快放缩短一半时长）。**为保护口型与对白同步，`speed ≠ 1` 只允许搭配 `master` 或 `silent` 音轨**；原生对白/场景混音模式禁止变速。
  - `audio`：短剧支持 `native`（各剪切段原生音轨同步拼接）、`scene`（对白/音效事件按新切点重映射混音）、`silent`；舞蹈支持 `master`（默认，原曲母带按成片 0 秒起连续播放并对齐成片总长）或 `silent`；动作迁移/翻拍支持 `native`（默认）、`master`、`silent`。
  - `takes`（可选）：为某个 `source_job` 指定替代候选视频 `{file, sha256, reason}`（重生成后挑选更好的一版并写明选片理由，工具核对哈希）。
  - `unused`（若存在未被任何 cut 使用的素材 Job，必填）：为每个未采用素材 Job 写明原因，防止漏剪或新旧版本混用。
- **命令与核验**：
  1. `h3av edit check --project P`：编译并核对区间越界、帧率/画幅一致（要求整数帧率 24/25/30，VFR 需先转码）、母带时长充足、声音模式与变速约束；输出编译后的精确 `cuts`（含每段 `at` 成片起始帧、`out_frames` 输出帧数）与 `frames` 成片总帧数。
  2. `h3av edit render --project P`：用 FFmpeg `trim` + `setpts` + `concat` 精确选区拼接输出 `output/edited.mp4`（CRF 16，不重编码原素材文件），并记录 `task/edit/edit-render.json`；渲染期间复核素材哈希未变。
  3. `h3av edit verify --project P`：用 `ffprobe` 核对成片帧数等于计划 `frames`、音画时长差在容差内、流数量符合声音模式，测响度并输出切点亮度/能量事实 `cut_facts`，写回 `task/edit/edit-verify.json`（`status: VERIFIED`）。交付审核须复核 `output/edited.mp4` 本身，不能把生成前的合并文件当剪辑后成片交付。
- **与各路线生成计划如何衔接**：
  - **舞蹈/MV**：`storyboard.json` 的 `jobs[]` 是 Segment 内按镜头时间轴不重叠分区的合同（Job `seconds` 等于覆盖区间长度），不要为“素材生成更长”去篡改该分区。采用物理分段时，把每个独立运动素材做成一个独立 Segment（单 Shot 覆盖该 Segment 生成时长，如 2.5s），各自独立 Job 生成完整运动素材，再在 `edit-plan.json` 里按母带音乐时钟各取有效区间剪成最终成片。
  - **短剧**：一个 Shot 一个独立 Job 天然成立，也可让一个较长 Job 承担连续动作再由 `edit` 选区；`scene` 音轨模式下工具会把被选用片段覆盖的对白/音效重排，并检查台词不被切断（如需保留完整台词用 `cue_frames` 显式指定或调整切点）。
  - **动作迁移/翻拍**：`transfer-plan.json` 决定独立生成段，`source_timeline.compile_execution_plan` 生成执行映射；最终重剪由 `edit-plan.json` 决定哪些素材的哪段区间进入 Final Timeline（此二者分离后，生成时间轴与成片时间轴真正解耦）。

---

## 8. 导演判断清单

写分镜前逐条问：

- [ ] 这里是真的需要连续摄影轨迹/完整表演，还是一次更有表现力的切镜？是否把本可独立生成的镜头只因为“都在 5/8/15 秒内”就塞进了同一个多镜头 Job？
- [ ] 若选择独立素材生成，成片需要的短镜头时长与素材生成时长是否已分开考虑（例如 0.3s 闪镜先从约 2.5s 素材生成再选区），选用区间与最终位置是否已能在 `edit-plan.json` 落地？
- [ ] 这个接缝是真正的一镜到底无缝，还是一次标准影视转场？不要同时要求“这是剪辑”和“精确继承上一段姿态/衣摆/发丝”。
- [ ] 若选标准影视转场：写清用的是哪一种语法——硬切景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜、插入/反应镜头、拍点硬切或声音桥？两侧第一帧分别是什么？
- [ ] 若选真正一镜到底：是否有实际可用的引擎机制（Tela 同 Job 窗口化、Tela `extend_from`、ComfyUI AddGuide）且确实接通？单窗时长上限只用于确认执行可行性，不自动决定拆分。
- [ ] 是否误把软参考/文字 handoff 当成能精确继承支撑脚、重心、手位、衣摆或发丝余势？需要外观辅助才加软参考，否则直接按标准转场写。
- [ ] 这一镜换不换机位？换机位时不要用首帧硬锚定去锁旧构图；按新景别、视线或动作匹配转场设计。
- [ ] 如果用 Tela 窗口化，是否由导演明确选择并在同一 Job 内写 `render_strategy=windowed_long_video`，AI 只写一份完整 Shot 正文，构建期由 `tela_window_plan.compile_window_prompts()` 按实际窗口编译为 ` || ` 块并核对块数（§12）？窗口数由实际帧数与窗口网格计算，不按“约 5 秒”硬切。
- [ ] 如果用 ComfyUI 同一不中断长镜头，是否先比较同 Job `windowed_long_video`（`MiniMaxH3ContextWindows`，≤600 秒工程上限，一份完整时间码提示词）与拆段策略？同 Job 窗口化与 `addguide` 互斥；旧版 ComfyUI 的可选窗口字段由 Runner 按 live `object_info` 降级，节点缺失应报错而不是静默单窗。
- [ ] 如果用 Tela Extend，是否按相邻 Job 的 `extend_from` / `render_strategy=single_pass` 接入真实前段媒体，并核对重叠区、前段指纹、音频前缀与裁切？Extend 是媒体续接，不是 AV latent 延续。
- [ ] 如果用 ComfyUI AddGuide，工作流是否真的接通，而不是节点旁路？引导帧是不是上一段尾 22 帧且过了加噪（0.2–0.5）？
- [ ] 这 22 帧重复段在合并时是否已按段头裁掉？（生成端不裁）
- [ ] 如果用普通参考，是否明确写了它只是软外观锚、不保证精确复现、不定义本段机位？
- [ ] 如果写 `native_keyframe`，当前引擎是否真的有原生时间码输入与真实运行证据？

---

## 9. 验收标准

| 场景 | 预期 |
|---|---|
| 8 秒高密度角色 PV（十几个独立硬切镜头） | 默认拆成独立运动素材 Job 分别生成，再由 `edit-plan.json` 选区拼成精确 8 秒成片；原生多镜头仅在导演有明确整体优势理由时主动选 |
| 最终 0.3 秒的眼睛闪镜 | 可从约 2.5 秒生成素材中取 7–8 帧有效区间放在成片指定帧位，生成时长不等于成片时长 |
| 从脚部连续平移到面部 / 12 秒连续环绕 | 保留同一个 Shot 身份与连续摄影轨迹，不因约 5 秒参考或 15 秒普通上限被机械拆成多个镜头 |
| 独立镜头变速 + 母带音乐 | `edit` 中 `speed≠1` 配 `master`/`silent` 精确调整成片帧数；对白/原生音轨拒绝变速保护口型 |
| 舞蹈两个 Job，同一舞台、不同机位 | 用标准影视转场（拍点硬切、动作匹配剪辑、局部特写开场或甩镜/前景遮挡）；下一段自足建立第一帧，不要求精确继承上一段支撑、手位、衣摆或镜头 |
| 舞蹈两个 Job，动作链连续但镜头剪切 | 写清动作匹配剪辑或拍点转场；软姿态参考可选，只作外观辅助，不承诺精确复现 |
| 短剧同一房间切换机位 | 标准影视转场（视线引导、反应镜头、局部特写开场或硬切景别反差）；需要空间辅助时前段视频前部最多两张空间参考图，软姿态参考不当作精确继承 |
| 短剧同一人物的反应镜头 | 标准反应镜头/视线剪辑；人物/服装参考固定，软姿态参考只作辅助 |
| 同一镜头内三个姿态 | 多关键帧按同一 Subject 时间序列绑定；`reference_images` 只能写软排序 |
| 声明 `native_keyframe` 但引擎无原生时间码槽 | 构建失败，不得只改提示词冒充硬控制 |
| 20 秒同一个不中断镜头（ComfyUI） | 导演确需不中断才拆 Job 并显式启用 AddGuide；若艺术上允许切镜，则写成真实多 Shot 与标准转场 |
| 20 秒同一个不中断镜头（Tela） | 由连续生成能力承接：构建层按 Provider 内部机制走同一 Job `windowed_long_video`，跨 Job 用 `tela_extend`；不把单次直出整条长镜头当作长镜头路线 |
| 47 秒同一个不中断舞蹈镜头（Tela） | 同一 Job、同一段；`windowed_long_video`，窗口数按实际帧数、窗口长度和重叠计算；不按计算窗口拆影视段落。约 5 秒仅是质量参考，不是拆分规则 |
| AddGuide 节点不存在或未连接 | 明确报告当前工作流不支持，不能伪称连续引导 |
| 普通任务带有未声明的连续性字段 | 不自动转成参考图，报告该字段需要迁移 |
| 独立生成段写了“继承衣摆/发丝/重心” | 不成立；改为标准影视转场，或改走真实无缝机制并绑定前段媒体 |

---

## 10. 一句话总结

**段界只有两类合法设计：真正的一镜到底无缝（同 Job 窗口化、Tela Extend 或 ComfyUI AddGuide 真实接通），或标准影视转场（硬切景别反差、局部特写开场、视线引导/匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡、甩镜、插入/反应镜头、声音桥等，下一段自足开第一帧）。软参考只作外观辅助，不能声称精确继承支撑脚、重心、衣摆、裙摆或发丝余势；同一镜头多关键帧不是长镜头专属；真正连续长镜头按导演意图和引擎真实能力选择。软参考、硬首尾帧、原生时间码关键帧、三种执行机制不能互相冒充，也都不等于跨 Job 同步 AV latent 延续。**

## 短剧持续状态与执行对账（现行补充）

多镜或多 Job Scene 的 `blocking.state_timeline` 只保存稳定视觉状态资产的生效快照：每行 `state_id`、`at`、`characters[{character_id, appearance_state_asset_ids}]`、`props[{asset_id, visual_state_asset_id}]`。没有视觉状态资产需要绑定时可以不写。位置、姿态、朝向、支撑、眼神、道具持有、剧情与表演状态由自然语言导演母稿和 H3 原生提示词承载；JSON 不保存 `event_refs`、`state_after/state_before`、`handoff` 文字或事件理由。独立 Job 之间不因快照或文字相同宣称连续性成立；显式 `time_jump/location_change` 由 Job 的 `continuity_mode` 声明，下一段按导演设计的标准影视转场或真实续接机制建立第一帧。

同一 Scene 的相邻 Job 需要真实视觉承接时必须声明 `continuity_anchor: {method}`（不写艺术理由 `reason`）。在锁定引擎内比较减少 Job、软状态参考、目标机位正式参考帧及原生条件；选择以下真实路线：

- runtime_ref：reference-map.per_segment 中显式 required=true、相关参考用途、source_job 为上一 Job。按目标段所缺的状态选择单帧或确有互补信息的 timeline_grid（1–9点）；inherit_camera=false，不锁定下一段。DICI 要求 video.condition.runtime_ref。
- native_start：仅同一镜头、实际 Tela Ref2VA 原生 pins。runtime_refs 额外写 pin_start=true、capture=end、inherit_camera=true、required=true、authority 含 body_pose。DICI 要求 runtime_ref + timed_keyframe；构建器按实际图片槽编译 frame 0，Runner 将 pins 写进实际请求。不能把不同机位旧图钉到新镜头。硬钉帧不是 latent 连续；实际画质仍待验证。
- target_keyframe：reference_id 为 reference-map 解析资产键（例如实际登记的 Picture label，重复 label 时带解析后后缀）；对应目标 Shot 的 time_position=0、reference_images 或 native_keyframe，不是普通定妆图。实际绑定到相应 ref_files 或 first_frame；DICI 选择对应 soft_reference / timed_keyframe / first_frame。
- addguide：CF 真正同镜头且实际接线/时长符合原规则，DICI 必需 `video.continuity.long_shot`（由真实 AddGuide 接线实现）。
- 标准影视转场：不需要真实承接的独立 Job 直接把下一段设计成标准转场（硬切景别反差、局部特写开场、视线/动作匹配等），由本段参考与原生提示词自足建立第一帧；不写 `text_only`。需要真实观察角度或状态承接时，使用 runtime_ref、target_keyframe 或真实连续机制，不由文字冒充视觉承接。

依赖真实上一段的 runtime_ref / native_start / addguide 不触发 AI 视觉验收放行；`source_review_required=false`。源产物、时长、实际绑定和技术合同仍须检查。Python 截图拼图直接给生成模型，不把图读回 AI；已知错误不得刻意传播，未观察的视觉效果如实未验证。DICI discovery 预览引用，构建核对实际槽；reference-resolution.json 被执行回执绑定。静态绑定不是成片通过。仅用户明确要求时，目标 Job 可声明 continuity_anchor.require_user_source_confirmation=true，使用现有 film-review seam 回执的显式用户确认（见 film-review-policy.md）；默认关闭。

示例（S02 换新机位；不自动使用固定 Picture 编号）：

```json
{"S02":{"runtime_refs":[{"source_job":"S01","capture":{"mode":"timeline_grid","points":[0.8,3.4,7.6]},"authority":["body_pose","prop_state"],"inherit_camera":false,"required":true}]}}
```

这是 per_segment 的片段，完整 reference-map 仍登记身份/服装/场景及真实权责。实际 Picture 顺序以解析清单为准。DICI 的未来源视频是计划依赖，不伪造静态 asset_id 或尚未生成的文件；源 Job 顺序和真实运行输入由构建/Runner 校验。

## 跨 Job 执行

导演先确认一个镜头是否真的要跨段延续。给紧邻的单镜头 Job 同一个 shot_id，短剧在后段声明 same_shot_continuation。换机位、反应镜头、跳时或硬切不继承旧机位。先用 capability render-plan 比较同 Job 窗口、状态锚点与实际候选，保留重试边界、音频责任与能力边界。选定后更新 task/build-config.json 的 scenes.overrides，再跑发现、决策、构建与静态预检。技术参数由脚本推导。

- Tela CLI 0.5.22 起，本路径限 24 fps 单窗。后段 B 接 A 时填 `{"extend_from":"A","render_strategy":"single_pass"}`，请求 `video.continuity.long_shot`。短剧的 continuity_anchor.method 选 tela_extend。两段一起纳入执行范围以验证前段指纹。先复现重叠区的姿态和动量，后段正文只推进新动作。不得再绑定硬首尾帧、时间码 pins 或额外引导视频。若含前缀后超过单窗能力，重新评估合并分窗或调整段界。
- 依据 Tela v0.5.22 的 long-video.md 和 native/src/models/h3/pack.cpp，默认硬桥读取媒体并重新编码。生成音频取源段交付边界前 39 帧和对应音轨。已有分段音频时只用 22 帧画面，附 :no-audio 并延迟分段音频。检查 extend count 日志、网格帧数和音轨，去除重叠与尾部网格余量。裁剪会重编码，兼容流拼接可复制视频，配乐按原母带时间轴合并。时间规格通过仍需审看动作、对白和接缝。
- ComfyUI 的同镜头续接可用 `python tools/enable_continue_chain.py 原图.json --out 派生.api.json`。路径不唯一时按实际图指定 --group 或 --output。将输出的 video_map patch 合入该段映射，保留提示词、参考和其他必需槽位，选择派生 video_workflow，填 `{"addguide":true,"video_ref":"segments/A.mp4"}`，请求 `video.continuity.long_shot`。引导从前段画面进入条件链，音频单独绑定。核对真实平台节点、采样器、保存路径和工作流自带裁剪，不能套用 Tela 的重叠裁剪。

---

## 11. 统一生成意图编译（R2 现行）

R2 统一编译只做**确定性的执行候选与参数编译**：不改写导演镜头、不执行模型、不替导演判断艺术好坏，也不是新的 Continuity Engine。它复用 `tools/tela_window_plan.py` 的窗口/Extend 计划、`tools/continuity_capability.py` 的能力与执行机制事实、R1 `Shot → Generation Unit → Job` 映射，并把结果附着到现有能力决策流程。

- 命令：`python scripts/h3av.py capability compile-plan --project P [--job ID] [--out FILE]`；输出 schema `generation-compilation/v1`。
- 输入：`task/build-config.json`、导演源（`shot_id`、`continuity_mode`、可选 `continuity_contract`、R1 `generation_units`/`unit_refs`）以及实际工作流图；没有工作流图时不会假装 AddGuide 已接通。
- 三种执行机制分别计算，不互相顶替：
  - `single_pass`：仅普通短片段单次生成；它不是长镜头连续生成路线，Tela 只有 ≤124 帧（普通短片段）可用 `single_pass`（651 帧仅是引擎单次采样边界，不是单窗长视频路线），CF 按 ≤15 s 判断普通生成能力。
  - `windowed_long_video`：Tela CLI 同一 Job 内自动计算 `frames` / `overlap` / `blend` / `rope` / `expected_windows` 与逐窗区间；不支持时返回原因（如 server、单窗、多镜头 Job）。
  - `tela_extend`：Tela CLI 相邻同 Shot（无切镜）Job 的媒体条件续接，自动计算 `source_start` / `overlap` / `keep` / `render_frames`；没有紧邻同 Shot 上一 Job 或冲突硬锚定/分窗时返回原因；段级另加 `latent_extend: true` 切换 `video.latent_extend` 潜空间直传。
  - `addguide_chain`：CF 相邻同 Shot（无切镜）Job 的视频条件链，必须真实接通 `MiniMaxH3AddGuide`（不按总时长设门槛）；自动计算 `source_job` / `video_ref` / `shot_id` / 单 Job 上限；未接通、节点旁路或链首/单 Job 时明确不支持。
- 选择规则：已声明 `extend_from` / `addguide` / `render_strategy` / `continuity_contract.generation_preference` 时按声明检查，不可用就标为 `declared_unsupported` 并写明原因，不静默替换；未声明时给出推荐 `recommended` 与 `selection`，无法形成真实跨 Job 续接时返回 `unsupported`，不得把独立 `single_pass` 伪装成连续续接。
- `continuity_contract` 只表达导演高层意图（如 `shot_type=continuous_take`、`visual_continuity=uninterrupted`、`generation_preference`）；`templates/build.py::apply_window_plans` 可据此确定 Tela 高层策略并自动计算 `window_plan`。**AI 不需要也不应手填 Tela 的 `frames` / `overlap` / `blend` / `rope` / `expected_windows` 等底层帧参数**；CF AddGuide / Tela Extend 仍由编译结果给出需要声明的高层绑定字段。
- R3 已实现逐窗提示词正文编译：AI 只需写完整 Shot 的带时间码正文，构建期由 `tela_window_plan.compile_window_prompts()` 按真实窗口切出每窗局部提示词；跨 Job 区间可用 `compile_prompt_blocks()`。真实 Runner 执行与媒体合并仍归 R4。

## 12. 提示词区间编译（R3 现行）

R3 只做**机械切分**：完整 Shot 的导演意图、动作阶段、摄影、人物与音画约束仍由 AI 写进同一份 H3 正文；Python 按 R2 实际生成区间取用带时间码的正文段，不改写动作、不替 AI 选艺术表达。

- Tela `windowed_long_video`：AI 在 `prompts/segNN.md` / `prompts/jobNN.md` 写一次完整单 Shot 正文（不得含 `[Shot 2]`），时间码使用标准 `At MM:SS.mmm` / `From MM:SS.mmm to MM:SS.mmm`，覆盖到目标时长结束。正文必须在每个窗口新增时段内都有推进动作（通常按实际窗口尺度写清动作阶段，不能把整段只写成一个长时间段）。
- 构建期 `templates/build.py::apply_window_plans` 调 `tela_window_plan.compile_window_prompts()`：每个窗口共享 preamble（参考权责、人物/服装、机位设定、`overall_soundscape`、`non_diegetic_music` 等约束），再纳入与窗口重叠的时间码正文段——重叠区复用上一窗尾部动作，advance 区推进新动作；输出以 ` || ` 连接并写入编译后 `project.json` 的 `scenes[].prompt`，编译摘要写入顶层 `prompt_compilation`（schema `tela-window-prompt-compilation/v1`）。
- 禁止：AI 手填 Tela 帧数/`expected_windows`；整段复制相邻窗口；某个窗口没有新增时间码正文；用脚本语义猜测句子归属。没有时间码、时间码超出 Job 时长、窗口无新增正文或相邻块相同都会明确报错。
- 手工预编译的 ` || ` prompt 仍兼容（按 `precompiled_prompt_blocks` 记录），但新工程默认由完整 Shot 自动编译；编译后 `check_deliverables` 的 `E_COMPILED_PROMPT_DRIFT` 用确定性重编译核对源文件与 `project.json`，不要求二者字面相同。
- 跨 Job 续接（Tela Extend / ComfyUI AddGuide）：每个 Job 的提示词仍是本地区间，AI 从完整 Shot 设计出发写清起态承接、推进动作、终态 handoff、摄影轨迹、人物状态与音画约束；有共享完整 Shot 正文时可用 `compile_prompt_blocks()` 按实际 Job 区间机械切分。Extend / AddGuide 的媒体桥接与接缝裁切归 R4，不由提示词编译器替代。

---

## 13. 时长、生成策略与成片时钟的分层合同

- 镜头时长由创作目的决定：整片策略与剪辑语言 → 镜头时长（Shot）→ 素材生成时长与生成策略（Generation Unit / Job）→ 素材选用区间与 Final Timeline（`edit-plan.json`）→ Python 帧数/窗口编译。约 5 秒（124 帧）是质量与资源参考，15 秒是常规单次生成生产策略上限，10 秒是实际传入 Video 参考的单次执行硬限制；四者都不决定导演切镜位置。
- Tela `ordinary_single_pass_max_seconds = 15`，按目标秒数判断后上取 17j+5 网格（24 fps 15 秒 = 362 帧）；`recommended_short_window_frames = 124`；`single_pass_frames = 651` 只是引擎单次采样技术边界。ComfyUI 普通单 Job 上限 15 秒，windowed_long_video / tela_extend 不支持 COMfyUI 原生机制；缺能力时明确标记不可用，不伪装成文字承接。
- 所有实际绑定 `video_ref` / `video_refs` / `source_video` 的生成，单次目标时长不得超过 10 秒；多窗机制不得绕过；源视频仅作离线分析、图片参考或首尾帧时恢复普通生成策略。判断依据是实际生成输入，不是任务名称。
- 超过 15 秒的 Tela 镜头必须由导演显式选择 `windowed_long_video`（或按导演镜头拆分）；`gen_build_config.py` / `templates/build.py` 不再按秒数自动写入或静默覆盖策略。存在 single_pass 与 windowed 两个可行候选时，输出候选与选择要求给导演，不默认代选。
- 动作迁移与翻拍仍需各自做导演决策：动作迁移以动作完整性与源动作忠实为主，翻拍允许重设动作、分镜、摄影机与剪辑；例如 30 秒翻拍可以是 3 秒图片参考 + 7 秒 Video 参考 + 12 秒首尾帧原创连续 + 2 秒特写 + 6 秒 Video 参考的混合方案，而不是全片统一 5/10/15 秒。
