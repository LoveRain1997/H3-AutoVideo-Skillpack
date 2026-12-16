---
name: video-reverse
description: Reverse-engineer a reference video into faithful, timestamped H3 prompts for motion transfer (动作迁移/复刻/反推) — preserve the source choreography, timing, asymmetry and camera, while swapping character/environment from reference images. Use when the user supplies a video and asks 反推/迁移/复刻/换人/只换角色不改动作, or supplies a motion-transfer workflow with ref_videos slots. Never invent choreography or camera moves unsupported by the source.
---


> **阶段门禁四问（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 1. **何时检查**：反推取证 + transfer-master 写完 → `python scripts/h3av.py check --project <项目根> --stage design`；全部 `prompts/segNN.md` 写完 → `--stage prompts`；编译后 → `--stage preflight`（或直接 `h3av run`）。
> 2. **check 什么**：合同层（产物存在/数量/schema/引用/新鲜度/禁用文件）+ 格式层（JSON/字段族/编号/时间窗/标签）。
> 3. **失败怎么修**：BLOCKED 按每条 ERROR 的 Path/Reason/Action 修文件，重跑同一命令；`NOT_RUN` 是依赖缺失，不是 PASS。
> 4. **通过后**：PASS 才能宣布本阶段完成并进入下一阶段；格式层单独 PASS 不算。
# video-reverse —— 视频动作迁移反推（强制协议）

## 阶段执行卡

先读「源序列先行」「七条铁律」「五通道取证」与「工作流」。依据原片时间码记录全序列和不确定处，产出 master/transfer-plan.json，按保真规则回对原片后执行 design 检查。


> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 来源：吸收 `video-to-h3-prompt`（七铁律/五通道/能力门控/片型分流/事实三态/条件触发的歧义确认）、
> `video-prompt-analyzer-agent`（6 维画面分析）、用户提供的
> `H3视频动作迁移SkillSKILL.md`（保真规则/双人映射/按引擎上限分段）与
> `天下第一好动作迁移.md`（双人异步→同步的实操范本）。
> 另从用户提供的 `H3动作迁移2.0！进阶版，史诗强化！.json` 的 Text 节点提示词中
> 提炼「三主体定义 + 环境来源二选一 + 时间窗口声明 + 画面噪声擦除」范式（见 §4B / §6B）。
> **该工作流仅作提示词学习素材，不是要运行/转换/修复的对象**——其中含 GetNode/SetNode 虚拟节点，
> 不可直接用于执行；用它只学提示词写法。

## 源序列先行（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`；阶段门禁：`python scripts/h3av.py check`（合同层查产物存在/数量/命名，格式层报 JSON/字段/时间码/引用位置）。

**导演主权 + 提示词 Integrity Rev.1（生成前）**：主权制度 `core/quality/director-sovereignty.md`（提示词主窗口亲自写完、禁止 fan-out 子代理代写；导演设计唯一权威）、规范 `core/quality/h3-prompt-integrity.md`、审计指令 `core/quality/prompt-self-audit.md`。G1 设计与本轮范围不完整就不开写；每批反推提示词写完按九项内部结构自查，G2 对照母稿重点查原图姿态与身份权威、动作起始状态、参考视频职责边界（允许继承的运动信息 vs 禁止改变的维度）；全部完成后 G3 全片一致性。BLOCK/FIX 先最小修复再构建。不做生成后视频 AI 审查。本模块只给业务特有检查点，语义质量交独立审计 AI。

分析单位是**完整源动作序列与整份迁移方案**，不是先切 15 秒再看。**成片字幕默认关闭**：动作反推不默认烧字幕；源视频里烧死的字幕、UI、水印属于画面噪声，必须在提示词里声明擦除，不能转成成片字幕。用户明确要字幕时才显式开启 `features.subtitles=true` 并提供 `scene.lines`。先通读整条源视频（动作分段、时间码、机位行为、剪辑点），一次性写出 `task/transfer-master.md`：源动作全表（每个动作的起点、峰值、落点、左右不对称）、目标人物与环境映射、被授权可迁移的镜头行为、不可迁移项与损失声明；**方案写完即可按模型时长与帧数切成 `prompts/segNN.md`，独立评审建议不阻断切分**。切分只做时间窗截取与状态补全，不许补拍源视频里没有的动作或镜头。

设计层有两份机器可校验的合同（`core/quality/route-units.json` 的 `plan_contracts`）：

- `master/motion-sequence.json`（motion-sequence/v1）：全部源视频反推后的联合时间线、交接、身份映射、不可迁移项、引擎能力。**完整性检查**：每个源的 status 必须 COMPLETE，时间窗按源排序不重叠，且并集盖住整条源（容差 0.25s）；连续模式下相邻条目必须有 handoff 且 `exit_state` 与下一段 `entry_state` 逐字相同；CF 只有在派生工作流启用 `VHS_LoadVideo → ref_videos` 并通过接线验证后才可声明 `video_slot=true`，默认工作流该加载节点 bypass 时只能声明 `false`。不满足时报告位置，由 AI 修正。
- `master/transfer-plan.json`（transfer-plan/v1）：执行切分。段长按已锁定引擎写：CF 当前工作流每段 ≤15s；Tela single_pass ≤651 帧（约 27.1s），超过走 `windowed_long_video` 并在段级带 `window_plan`。`end-start` 与时长一致、引用的 `sequence_ids` 存在且同源、提示词文件存在、段间状态承接、执行窗并集覆盖每一条动作条目；引擎实际没有可用视频槽时禁止 `claim=lossless_guide`。

阶段门禁：`python scripts/h3av.py check --project <项目根> --stage prompts`（统一入口：合同层 + 格式层，BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成）。源动作忠实度归独立评审。

**N 个源视频时：全部反推完成前，不许开始任何一个迁移。** 顺序固定为「N 份反推 → 联合分析（跨片连续动作、重复与变化、段间出口入口、统一动作链与摄影关系）→ 统一迁移方案 → N 个迁移提示词 → 批量执行与序列验收」。反推、迁移方案、执行提示词是三层产物，不得互相充当权威源。源视频之间没有连续关系时按各自独立边界处理，不强行拼成一支舞。

执行引擎与能力在**写迁移提示词前**确认：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2`，上游 `VHS_LoadVideo` 把视频解码为 IMAGE 帧序列；默认工作流的加载节点是 `mode=4` bypass，必须在派生工作流里启用、接线并验证通过后才算可用，不能把默认状态当成已接通，也不能在可用时误降级为关键帧+文字重构；Tela 用 `ref_video_N` 原生视频槽，一条/任务。两者输入机制不同（帧序列 vs 视频文件），不宣称完全等价；只有证据确认当前路径不可用时才降级，不得宣称无损 guide 迁移。素材分析与反推阶段不要求先定引擎。

## 评审分工（先读 `reviews/README.md`）

内部模块 `final_format.py` **只查输出格式**：JSON 合法性、字段族、文件与引用路径、时间码、编号；合同层（存在/数量/命名/引用）由 `scripts/h3av.py check` 统一执行；AI 不直接调用内部模块。不查资产批准、不查能力状态、不签发通过。原动作是否忠实、身体机制是否成立、换人后是否自然、镜头是否服务动作，归独立评审，维度见 `reviews/`（`source-fidelity` / `motion-mechanics` / `transfer-quality`）。评审只跑一轮、只给建议，不打分、不设交付线、不阻断生成。

## 1. 反推不是创作：七条铁律（每次先过）

1. **先判「连续运镜」还是「离散快切」**：转折段 4–8fps 密帧，别让稀疏采样跨过整个 burst；找「运动—完全静止」台阶。
2. **音频做时间轴对账**：切换/定格/冲击是否挂在 onset 上？是→编辑式卡点；否→才考虑自由运镜。
3. **有参考图就别写外貌**：图锁外观，文字只写相机/时间/状态机/环境道具。
4. **静态与爆发写成互斥状态**：静态段在时间轴、相机段、negative 三处写死「不许慢动作/漂移/继续运动」。
5. **横置先怀疑相机 Roll**：看地平线与身体关系，别轻易判人物躺/转。
6. **冲击要可数不可糊**：逐个可读（位移/前推/旋转），明确「不是连续震动」，只动相机不变形人物。
7. **画面事实三态 + 先反推后判断歧义**：每条事实标 `observed / uncertain / user_requested`；先完成反推与联合分析，只有存在会实质改变迁移结果的歧义时才中文复述并提问，不在无歧义时走固定复述仪式。

## 2. 五通道取证（细颗粒度的来源）

1. **密度采样**：全片稀疏网格建骨架；转折/复杂动作 4–8fps 密帧；关键瞬间原分辨率单帧终核。
2. **音频取证**：频谱图判 BGM；0.5s RMS 找能量峰；onset 检测给精确时刻。每个峰必须在画面找到成因。
3. **因果链**：每状态变化答 `触发→发起→扩张→重音→回收`；罗列画面=摆拍，重建因果=可执行事件链。
4. **状态表**：逐帧记道具/身体状态（面罩、袖、头发、手是否在画内），翻转点即时间戳锚点。
5. **分层**：现场动作层 / 运镜层 / 后期剪辑特效层 / 声音层分离——定格、白闪、漫画线、RGB 故障绝不写成现场动作。

**交叉验证铁律**：断言至少两通道支持才写事实；单通道标「推测」；矛盾以物理证据为准并记录证伪。反推是一对多逆问题——稀疏采样后必须并列多个候选，用密帧裁决，不用最常见模板填满。

## 3. 工作流（按序，不可跳步）

| 步 | 动作 | 产物 |
|---|---|---|
| 1 建档与门控 | ffprobe 取时长/画幅/帧率/音轨；定 `BLOCKED/PARTIAL/COMPLETE` + `scope` | 记入 `reverse-engineering/<来源>.md` 的档案节 |
| 2 稀疏采样 | 全片网格抽帧 + contact sheet；只建假设不下结论；五遍读（全局/边界/连续覆盖/局部加密/末三分之一倒查） | 帧序列 + 歧义点清单 |
| 3 音频取证 | wav→频谱→RMS→onset；判固定节拍/自由散板；每个 onset 对账画面 | onset 表 |
| 4 密帧判别 | 每个歧义点/能量峰 4–8fps 逐格读：发起物/受力/道具轨迹/入画手/身体关系 | 裁决记录 |
| 5 因果链 | 逐事件 `触发→发起→扩张→重音→回收`；主体/镜头/环境三轨分记 | 记入 `reverse-engineering/<来源>.md` 的因果链节 |
| 5B 歧义确认（条件触发） | 反推完成 + 联合分析后，仅当存在实质歧义时中文复述 + 1–2 个关键提问；无歧义直接进入编译 | 用户答复记录（如有） |
| 6 片型分流 | A 一镜到底 / B 编辑式快照（HARD LOCK↔INSTANT BURST）/ C 多镜头快剪（命名机位） | 状态机选择 |
| 7 剪辑特效层 | 定格四要素（入点/时长/叠加/回实拍）、白闪/漫画/RGB/变速，对齐 onset | 特效层清单 |
| 8 主体与映射 | 逐角色登记外貌/服装/道具；画外行动者；多 performers 独立记录；左右身份映射全片锁定 | `task/reference-map.json` |
| 9 分段 | 统一 Ref2VA（源视频作为引导输入）；段长不超过锁定引擎单窗上限（CF 15s；Tela single_pass 651 帧/27.1s，更长走 `windowed_long_video`）；每段时钟从 00:00、音乐 CONTINUES、段末 hand-off | `master/transfer-plan.json` 的 `segments` |
| 10 自检交付 | 事实三态核对、缺口表、五层自检（时间轴/动作/机位/转场/H3 语法） | 每段英文 H3（`prompts/segNN.md`）；缺口表记入母稿，不另出报告 |

**产物边界**：一个参考来源只留一份 `reverse-engineering/<来源>.md`（档案、证据帧、裁决、推测标注都在里面），不拆成 `task/video_forensics.json`、`task/choreography_breakdown.json`、`task/segment_plan.json` 三份平行文件；自检结论进 `task/transfer-master.md`，不写反推中文报告。完整清单见 `core/quality/deliverables.md`。

> **继承边界**：反推前先按 `references/reference-inheritance-contract.md` 写合同。
> 默认 `full_recreation` 只在用户明确要求「复刻/换人」时启用；否则只继承声明的维度，
> 原案例的身份、服装、环境、道具、音乐一律禁止继承。本节保真规则是 `full_recreation` 下的专用细则。

## 4. 动作迁移保真规则（来自 H3视频动作迁移Skill）

- **源视频是权威**：动作顺序、时间、方向、身体朝向、footwork、手势路径、互动、队形、结尾全部保留；不简化成「挥挥手/转身/开心跳舞」。
- **不新增**：源里没有的跳跃、旋转、踢腿、道具、互动、表情、运镜一律不加。
- **异步不镜像**：源 performers 不同步就别强行镜像；保留延迟、反向、个体差异与不对称结尾。
- **参考权责分离**：`<Picture 1>` = 身份/服装（+场景，若用户指定）；`<Video 1>` = 动作/身体机制/轨迹/互动/时间/构图/运镜；`<Audio 1>` = 音频内容与时间权威。白模/灰背景只当动作参考，不继承外观。
- **身份映射锁定**：左白模→图1左角色、右白模→图1右角色；转身/交叉/换屏位也不换身份；「身份对应」≠「当前屏幕位置」。
- **NO DEGREE LAW + 不写物理数值**：不写角度数字（45°/120°），也不写具体尺寸（离地 1.5m / 距人 2.6m / 移动 3m）；用有空间含义的自然语言写物理机位与关系——贴地/膝位/腰位/视线高度、贴近/中景/全身远景、平行横移/肩后穿越/贴身短弧。**时间码例外**：音频、Segment、Shot 切点仍用精确时间码。两种机位法都可用：真实机位法 + 虚构机位模拟法（想象手机放地面朝上等；设备永不入画）。详见 `skills/h3-camera-director/SKILL.md` §1/§1B 与 `references/physical-camera-and-movement.md`。
- **Q版改编**：保留意图/顺序/方向/节奏/空间关系，按目标体态自然适配肢体伸展与平衡，不产生断肢/畸形关节。

## 4B. 动作迁移提示词范式（来自 H3动作迁移2.0 工作流 Text 节点，仅学写法）

该工作流的提示词是**中文主体定义 + 权责声明 + 噪声擦除约束**三段式，不是英文 H3 正文；
学的是它的思考结构，输出仍按 §6 的英文 H3 结构交付。四要点：

1. **三主体定义**：把输入拆成互相排斥的权责块——
   - `<主体 1>` = 目标角色身份（从参考图 1 锁外形/五官/服装/体态，**参考图只作身份锚点，不作视频首帧**）；
   - `<主体 2>` = 背景环境（**来源二选一，明确写死**：沿用源视频的场景/光照/色调/景深，*或* 换成参考图的世界；只继承其一，绝不两边混）；
   - `<主体 3>` = 画面风格（如「2次元 Unity 渲染」，单独声明，不混进身份块）。
2. **时间窗口声明**：`<视频 1>` 必须写明「**仅取前 N 秒**作为动作/姿态/步法/转向/节奏/停顿/镜头/切镜/变焦/构图的唯一主参考，禁止改动动作」。窗口 N 由用户素材或节奏分析确定，不擅自扩大到整段源片。
3. **摘要行**：一句话写明「[动作迁移 + 参考生成]：把源视频动作迁移到主体 1、画风统一为主体 3，**100% 复刻原动作/运镜，禁止新增、删减、提前、延迟任何肢体动作**」。
4. **画面噪声擦除（动作迁移专属坑）**：源视频常带播放器 UI、进度条、侧边按钮、平台 logo、水印、字幕、花字、伪文字。提示词必须声明「这些都是画面噪声，须擦除并重绘背景，**绝不复刻/保留/渲染**任何界面与水印图形」；正向写「输出为纯净动画渲染画面，无截图录屏感」；并给失败兜底「检测到文字/水印/UI 即重绘该区域、填匹配背景材质，不留残留」。

> 与 §4「源视频是权威」不冲突：动作/运镜 100% 忠于源，但源里的**外观、环境、界面噪声**不继承——
> 继承动作机制 ≠ 继承画面内容。

## 4C. 多人异步编排：谁先动、谁观察、谁加入（原创编舞默认，适用于 2+ 人）

来源：2026-12-04 实战定案（《天下第一好》双角色迁移）+ 用户补充。**适用范围：原创编舞 / 无源视频参考的新设计**——画面有 2 人及以上时默认用异步编排，双人、三人、群舞都适用，**包括用户要求"整齐舞蹈 / 齐舞 / 同步舞"的情况**——整齐是异步编排的结果，不是把所有人写成同步镜像的许可。

> ⚠️ **动作迁移例外（优先级高于本节）**：当用户提供源视频要求**反推/复刻/迁移**（motion_transfer）时，**源视频的动作结构是权威**（见 §4 七铁律：不新增/不删除/不提前/不延迟）：
> - 源视频本身异步 → 忠实保留其异步关系（谁先动、谁延迟、非对称结尾）；
> - 源视频本身同步 → 忠实保留其同步关系，**不得强行插入"先观察再加入"改变动作结构**；此时用逐人分写描述同一拍的各自动作，而非一句 `Both dance together`；
> - 只有用户明确要求"重新设计编舞"时，才按本节规则重建异步结构。
> 本节始终保留的底线：禁止一句 `Both characters dance together` 一刀切——即使是同步段也要逐人写明各自动作与对齐拍点。

**即使要整齐，也用异步写法实现**：先写谁先起拍、其他人以具体姿态观察或延迟几拍加入；到同步段再写清哪些人在哪些拍、由谁的动作触发对齐；结尾保留各人差异（收势高低、视线、局部手势、余动延迟）。禁止 `Both characters dance together` / `Everyone dances in sync` 一刀切——模型会渲染成机械镜像，丢掉可辨识度。

多人（3+）额外约束：不能只分"主舞/伴舞"两类——要给每个 `<Subject N>` 独立的入场时间、观察姿态与主动作窗口；同步段也要写清是哪些人在哪些拍同步；结尾保留每个人各自的差异姿态。

**核心失败模式**：把多人舞写成一句同步描述，模型会把所有人渲染成全程镜像，丢掉「一人主导、另一人延迟加入」和「非对称收尾」。即使源片某段确实同步，也必须先有异步建立过程（谁先起、谁加入），并保留非对称收势。

### 4C.1 逐人分写，不合并成一句

在 `CHOREOGRAPHY` 正文里给每个 performer 独立段落，用 `<Subject N>` / LEFT/RIGHT 明确指代：

- 主舞段：`The RIGHT character initiates the dance.` 单独一句宣告谁起手，然后只写他的动作轨迹（手臂路径、重心、肩肘腕、footwork）。
- 伴舞段：单独写其**可见的静止姿态**（见 4C.2）。
- 加入点：用绝对时间码写 `Around the third second, the LEFT character begins responding.`，再写她加入后的动作。禁止只写「then both dance」。

### 4C.2 静止必须写成"有状态的静止"

不要写 `the other stays still`（模型会自由发挥让它也跳）。要给出可渲染的身体状态：

- 具体姿态：双臂交叠胸前 / 一手托腮 / 重心落一条腿 / 头微偏向搭档。
- 赋义：observant / waiting / relaxed / preparing to join —— 说明这个静止是"观察/等待"，不是卡帧冻结。
- 微动许可：`a subtle weight shift` / `head slightly turned toward partner`，允许呼吸与重心微调，但明确禁止开始主动作。
- 段末防止误解成定格：`ends with both characters actively transitioning ... without freezing into a static pose.`

### 4C.3 时间码控制异步结构

按源片编排标出每个 switch：谁先起、谁在第几秒加入、何时从异步转同步、何时再拆回非对称。每个时间窗内只写该窗口真正发生的 performer 动作，不提前写后续同步动作。

### 4C.4 身份与空间双锁

- `subject_definitions` 先锁 LEFT/RIGHT 身份，正文一律用同一称呼，不中途混用他/她或换位置。
- 写 `remain in separate left and right lanes ... never cross paths or exchange positions`，防止模型借走位交换身份。
- 同步段也要保持各自独立身份：`They approach slightly but never change their left-right identity positions.`

### 4C.5 收尾非对称不能被同步化

若源片结尾是高低错落（一侧抬臂直立、另一侧下蹲），必须逐人写最终姿态并标 `FINAL DIFFERENTIATED ENDING`，明确禁止 `do not force a symmetrical final pose`。末段单独一句 `Both settle into the contrasting final poses shown in the final moments of <Video 1>.`

### 4C.6 分段保温

把上面的异步结构分散到独立段：领舞+延迟加入单独成段、同步段单独成段、非对称收尾单独成段。禁止把长片压成一个提示词导致模型简化掉异步信息。

## 5. 分段规则（按已锁定引擎的上限）

- 段长按 `project.json.engine` 写：CF 当前打包工作流每段 **≤15 秒**；Tela `single_pass` **≤651 帧（约 27.1 秒）**，更长自动走 `windowed_long_video` 并在段级带 `window_plan`。超长按乐句/动作变化/气口切，不为方便等分；不强制固定段数。
- 每段**自包含**：重复参考层级、角色定义、外观/环境锁、相机规则；写明开场身体状态与朝向、第一个动作如何起、本段完整动作序列、结尾状态/hand-off。禁止只写「continues from previous」。
- 段间 continuity：记录 N 段末状态与 N+1 段初状态，用局部动作锚点（抬手/转肩/踏脚/袖摆）桥接。动作迁移（有 `<Video 1>`）的桥接只使用源片已有的机位与切镜；原创编舞分段生成的入段模式与转场运镜见 `h3-multimodal-prompt` §6.1（单一权威，此处不重复）。
- 末段复现源片真实结尾，包括不对称差异，不替换成通用同步 pose。

## 5A. 长视频动作迁移：反推定切割点 → 分段切片 → 逐段提示词 → 批量迁移（固化流程，2026-12-06）

适用：源视频超过已锁定引擎的单窗上限，且用户要求整段迁移/复刻。流程按序，不可跳步：

1. **反推定切割点**（工具辅助 + 人工裁决）：
   - 场景变化检测：`ffmpeg -i <src> -vf "select='gt(scene,0.30)',metadata=print" -an -f null -`
     解析 `pts_time` 得候选切点；
   - 动作事件对齐优先于纯场景分数：切点落在**动作间隙/转场/气口**，禁止切断连续动作
     （对照 onset/取证通道的动作相位）；
   - 硬约束：每段不超过已锁定引擎的单窗上限。ComfyUI ≤15 秒；Tela `single_pass` ≤651 帧（约 27.125 秒），更长时按 `windowed_long_video` 的 `17j+5` 窗口网格切，不按 15 秒硬切；从段起点向后取**最后一个**落在安全区内的候选点；
   - 降级诚实标注：候选点不足时等分硬切，交付物必须记录 `method=fixed-cap(无场景点，降级硬切)`。
2. **分段切片**：按切点物理切片（`ffmpeg -ss <start> -to <end> -i`），每段切片成为该段的
   `<Video 1>`（动作参考）；登记每段的源时间窗口与 SHA-256。
3. **分段反推**：整片一次五通道取证 + 事实三态；**逐段细化**动作因果链与末态/初态；
   段内时钟从 00:00 重算，引用源时间窗口必须与切点对应。
4. **逐段定制提示词**：每段独立 Ref2VA 结构块；`<Video 1>` = 该段源切片；段间 hand-off
   按 §5 continuity 规则记录（局部动作锚点桥接，只用源片已有机位与切镜）。
5. **批量迁移映射**：build-config 场景从切割清单生成；每段 `video_input` 映射到工作流的
   ref_video 加载节点（如 `VHS_LoadVideo`），`video_ref` = 该段源切片路径；Runner 逐段
   提交构成视频流批量迁移。
6. **验收**：每段产物 ffprobe 校验 video(+audio) 可解码；段边界动作衔接人工复核；
   任何一段失败不得静默丢弃——记录后重跑该段。

## 6. H3 提示词结构（官方字段）

动作迁移（换角色/多人）走 **Ref2VA**，用六段字段族（h3-multimodal-prompt §2）：
```text
subject_definitions:
<Subject 1>: [从 <Picture 1> 来的精确身份与外观]
<Subject 2>: [从 <Picture 2> 来的精确身份与外观；单人任务删掉本行]
summary: [这段迁移要完成什么，一句话]
retention_analysis:
<Picture 1> — fully_preserved: [身份/服装/脸]
<Video 1> — transferred: [只取动作、时间与镜头行为，不继承原人外观与背景]
<Audio 1> — fully_copy / partially_copy: [音频关系]
detailed_description:
[Shot 1]
REFERENCE AUTHORITY: [每个 Picture/Video/Audio 控什么]
CHARACTER MAPPING: [左右/姓名映射，身份永不交换]
APPEARANCE AND ENVIRONMENT LOCK: [从图锁什么、不从视频继承什么]
CHOREOGRAPHY — SOURCE TIMING [START–END]: [带时间戳、分 performer 的动作链+mechanics+duet 关系]
CAMERA: [只写源支持的]
SEGMENT ENDING / TRANSITION: [具体结束状态与 handoff]
overall_soundscape: [...]
non_diegetic_music: [...]
```
- 中文分析 + 英文 H3；每段完整可独立粘贴；原生标签 `<Picture 1>` `<Video 1>` `<Audio 1>` `<Subject 1>`（带空格尖括号）。
- 时间码严格递增（Ref2VA 两位小数）；**多段生成时每段从 00:00 重新计时**。
- 三层声音：动作同期声内嵌动作句；环境/特效进 overall_soundscape；音乐只进 non_diegetic_music；无 BGM 写 explicit silence，禁止脑补。
- 不发明 `negative_prompt` 等非官方字段；K/D 编号只进中文拆解，不进 H3 正文。

## 6B. 动作迁移 H3 结构块（把 §4B 三要点落到官方字段）

在 §6 模板基础上，动作迁移任务把 REFERENCE AUTHORITY 与外观锁写成下面这样（环境来源二选一，删掉不用的那条）：

```text
subject_definitions:
<Subject 1>: [参考图 1 锁定的目标角色身份/五官/服装/体态；参考图仅身份锚点，不作视频首帧]
<Subject 2>: [第二角色；单人任务删除]

summary:
[动作迁移 + 参考生成] map <Video 1>'s first-N-seconds motion onto <Subject 1>, unify style per STYLE; 100% reproduce all source motion and camera, no additions/deletions/advances/delays.

retention_analysis:
<Picture 1> — fully_preserved: identity, face, hairstyle, costume, body proportions; identity anchor only, NOT the video's first frame.
<Video 1> — transferred: posture, footwork, body turns, rhythm, pauses, camera moves, cuts, zoom and composition only; source performers, costume and original set are not inherited.
<Audio 1> — partially_preserved: audio content and timing [when supplied；无音频删掉本行]

detailed_description:
[Shot 1]

REFERENCE AUTHORITY:
<Picture 1> controls character identity, appearance and clothing ONLY (identity anchor, NOT the video's first frame).
<Video 1> is the SOLE authority for motion in the first N seconds ONLY: posture, footwork, body turns, rhythm, pauses, camera moves, cuts, zoom and composition. No motion may be added, removed, advanced or delayed.
<Audio 1> controls audio content and timing [when supplied].

ENVIRONMENT SOURCE (choose ONE, delete the other):
  [A] Keep source environment: inherit <Video 1>'s interior space, warm ambient light, color tone and depth of field; inherit background and lighting ONLY, never the source characters.
  [B] Replace with reference world: build the environment from <Picture 1>; inherit NO environment from <Video 1>.

STYLE: [画面风格，如 2D Unity-style render，单独声明]

CHARACTER MAPPING: [源 performer → Subject 映射，转身/交叉/换屏位身份不交换]

CHOREOGRAPHY — SOURCE TIMING [START–END]: [带时间戳、分 performer 的动作链 + mechanics]

CAMERA / CUTS: [仅写源支持的机位、镜头运动、切镜、变焦、构图；NO DEGREE LAW]

CLEAN FRAME (画面噪声擦除):
No subtitles, titles, captions, logos, watermarks, UI, progress bars, side buttons, readable or pseudo text anywhere in frame. Any player UI / platform logo / watermark from <Video 1> is visual noise: erase it and repaint the background; never reproduce or preserve it. Output is a clean animation render with no screen-recording look. If any text/watermark/UI is detected, repaint that region with matching background material, leaving no trace.

SEGMENT ENDING / TRANSITION: [具体结束状态与 handoff]

overall_soundscape: [环境声/脚步/衣料/呼吸；标明哪些来自 <Audio 1>]

non_diegetic_music: [配乐或 explicit silence]
```

## 7. 交付三件套

1. 中文反推报告（片型/场景/人物/因果动作链/机位分镜表/剪辑特效/节奏/声音/事实三态+缺口表/推测）。
2. 每段独立完整英文 H3 prompt（代码块）。
3. 换角色任务附「替换对照表」；分段表（引擎 / 段长 / 窗口计划 / 源时间范围）。

默认直接打印英文块；只有明确要求落盘才存 `<video-stem>_h3_prompt.md`。

