# 视频反推与动作迁移 — source-evidence

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。仅设计/反推不探测引擎；实际执行按锁定引擎与真实能力选择模式，旧统一 Ref2VA 示例不替代当前 Job 模式。



> **阶段推进（唯一入口 `scripts/h3av.py`；权威口径见仓库根 `REVIEW_POLICY.md` 统一入口章）**
> 日常用 `python scripts/h3av.py task advance <项目根> --json`：自动检查反推取证、transfer-plan 与 prompts 合同并返回 `stop_reason` 与 `task`；只有诊断或补读时才直接 `check --project <项目根> --stage <阶段>`。
> 检查含合同层（产物存在/数量/schema/引用/新鲜度/禁用文件）与格式层（JSON/字段族/编号/时间窗/标签）。BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，`NOT_RUN` 是依赖缺失；PASS 才能宣布阶段完成，格式层单独 PASS 不算。
# video-reverse —— 视频动作迁移反推（强制协议）

## 阶段执行卡

先读「源序列先行」「七条铁律」「五通道取证」与「工作流」。依据原片时间码记录全序列和不确定处，产出 master/transfer-plan.json，按保真规则回对原片后执行 design 检查。


> 阶段推进由 `python scripts/h3av.py task advance` 自动检查；独立诊断才用 `check`。审核范围与放行条件见 [审核政策](../../../REVIEW_POLICY.md)。

> 来源：吸收 `video-to-h3-prompt`（七铁律/五通道/能力门控/片型分流/事实三态/条件触发的歧义确认）、
> `video-prompt-analyzer-agent`（6 维画面分析）、用户提供的
> `H3视频动作迁移SkillSKILL.md`（保真规则/双人映射/按引擎上限分段）与
> `天下第一好动作迁移.md`（双人异步→同步的实操范本）。
> 另从用户提供的 `H3动作迁移2.0！进阶版，史诗强化！.json` 的 Text 节点提示词中
> 提炼「三主体定义 + 环境来源二选一 + 时间窗口声明 + 画面噪声擦除」范式（见 §4B / §6B）。
> **该工作流仅作提示词学习素材，不是要运行/转换/修复的对象**——其中含 GetNode/SetNode 虚拟节点，
> 不可直接用于执行；用它只学提示词写法。

## 源序列先行（Whole-Work-First，最高优先级）

规范原文：`core/quality/whole-work-first.md`；阶段推进：`python scripts/h3av.py task advance <项目根> --json`（自动执行合同层与格式层检查并返回 `task`）。

按目标区分原图身份、动作起点与参考视频可继承的运动信息。独立文字评议按需调用，见[审核政策](../../../REVIEW_POLICY.md)。

分析单位是**完整源动作序列与整份迁移方案**，不是先切 15 秒再看。**成片字幕默认关闭**：动作反推不默认烧字幕；源视频里烧死的字幕、UI、水印属于画面噪声，必须在提示词里声明擦除，不能转成成片字幕。用户明确要字幕时才显式开启 `features.subtitles=true` 并提供 `scene.lines`。先通读整条源视频（动作分段、时间码、机位行为、剪辑点），一次性写清 `master/motion-sequence.json` 与 `master/transfer-plan.json`：源动作全表（每个动作的起点、峰值、落点、左右不对称）、目标人物与环境映射、被授权可迁移的镜头行为、不可迁移项与损失声明；人类可读汇总只在用户明确需要时由这些结构化权威按需导出，默认不生成、不得反向覆盖权威。**方案写完即可按自然镜头/动作边界与导演设计切成 `prompts/segNN.md`；设计层不设固定秒数上限，执行层自动派生窗口/拼接**。独立评审建议不阻断切分；切分只做时间窗截取与状态补全，不许补拍源视频里没有的动作或镜头。

设计层有两份机器可校验的合同（`core/quality/route-units.json` 的 `plan_contracts`）：

- `master/motion-sequence.json`（motion-sequence/v1）：全部源视频反推后的联合时间线、交接、身份映射、不可迁移项、引擎能力。**完整性检查**：每个源的 status 必须 COMPLETE，时间窗按源排序不重叠，且并集盖住整条源（容差 0.25s）；连续模式下相邻条目必须有 handoff 且 `exit_state` 与下一段 `entry_state` 逐字相同；CF 只有在派生工作流启用 `VHS_LoadVideo → ref_videos` 并通过接线验证后才可声明 `video_slot=true`，默认工作流该加载节点 bypass 时只能声明 `false`。不满足时报告位置，由 AI 修正。
- `master/transfer-plan.json`（transfer-plan/v1）：执行切分。**导演设计层不设固定秒数上下限**：段长按源动作/镜头自然边界与创作需要写，1 秒到 30 秒、60 秒或更长都可成立；构建/执行层按锁定引擎自动选单窗、Tela `windowed_long_video`（工程防呆上限 600 秒）或 ComfyUI 多 Job/AddGuide 拼接，不要求导演预先按 15 秒截短。`end-start` 为正、与时长一致、引用的 `sequence_ids` 存在且同源、提示词文件存在、段间状态承接、执行窗并集覆盖每一条动作条目；参考视频槽单条 ≤12 秒是输入能力，超长由执行层切片并保持源时间映射；引擎实际没有可用视频槽时禁止 `claim=lossless_guide`。
- `task/shot-spec.json`（shot-spec/v1，源片驱动项目必须先用它收敛源时间轴）：声明 `mode`（faithful_remake / motion_transfer / creative_adaptation）与 `authority_policy`，按源记录完整连续镜头表（`continuous_take` / `normal` / `micro_cut`），不得有空洞、重叠或超出源时长。执行分段只有两种合法变形：① 把同一 `continuous_take` 拆成多个连续窗口时，相邻执行段 `motion_bridge` 必须是 `chain`，不得声明 `cut`/`dissolve` 伪造硬切；且前一段必须声明 `generation_strategy.continuation.mechanism`（CF 可用 `addguide_chain` / `tail_frame_chain` / `prompt_state_chain`，Tela 可用 `windowed_long_video` / `tail_frame_chain` / `prompt_state_chain`），`addguide_chain` 必须写 `handoff_frames: 22`；机制缺失或与锁定引擎不兼容会被拒绝；派生 segment-plan 时会把同一连续长镜窗口的 `shot_id` 写入各段，并把前一段的 `continuation` 映射为下一段 `continuity_contract`（`addguide_chain` / `windowed_long_video` 自动带出 `generation_preference`，`addguide_chain` 带出 `handoff_frames: 22`），供构建期 apply_window_plans 真正接通 AddGuide/窗口策略；② 相邻的 `micro_cut` 可按源边界整体合并为一个快切组，不得把普通镜头或完整动作压进同一段，也不得拆分普通源镜头。任何缩短/遗漏必须 `allow_shorten=true` 且把明确授权写入 `authority_policy.authorized_changes`（带 `Vxx:` 前缀），否则构建前校验直接拒绝。`python tools/source_timeline.py check --project <工程>` 可单独诊断。源镜头可选字段 `motion_phrases` 把动作层拆成 `body_motion`（人物运动）/ `spatial_displacement`（空间位移）/ `camera_motion`（摄影机运动）三类独立短语，时间用源片绝对秒且必须落在所属镜头内；compile 时自动投影为每个执行 Job 的段内局部时间窗。源镜头表与 transfer-plan 通过校验后运行 `python tools/source_timeline.py compile --project <工程> --write`（`h3av config generate --write` 与 `h3av compile`/`artifact_compiler` 也会自动执行，后者与 segment-plan 同一原子提交流程），生成派生编排 `task/execution-plan.json`（shot→Job→EDL 时间轴放置，仅工程派生、不新增导演创作）与稳定版本锁 `task/source-plan-lock.json`；锁记录 shot-spec、transfer-plan、reference-map、逐段 prompt、每段派生素材文件与 execution-plan 哈希，任一变化后旧锁与旧执行计划标为 stale，构建前拦截并要求重新 compile，旧分段视频不得当作当前编排产物复用。每个 Job 的 `materials` 由 `reference-map.json` 按 `scopes` 自动派生并写入 execution-plan，无需另抄一份素材表；`edl` 同时记录源帧界、成片时间轴帧界与累计取整后的 `frame_count`，相邻快切组保留 `internal_cuts`（源时间、段内局部时间与局部帧号），compile 前用 `edl_issues` 硬校验帧级无空洞、无重叠、总帧数一致与内部切点越界；每个 Job 必须绑定存在且非空的 `prompt_file`（缺失报 `E_JOB_PROMPT_MISSING`、空文件报 `E_JOB_PROMPT_EMPTY`），`prompt_sha256` 同时写入 execution-plan 与锁。验收状态用 `python tools/source_timeline.py status --project <工程>` 查看：`source_timeline`（源片/编排/锁）、`technical_build`（gate-status 合同状态）、`visual_verification`、`artistic_acceptance` 四层分别记录，技术合同 PASS 不会折叠成视觉或艺术 PASS，只有四层全部满足才汇总为 ACCEPTED。Runner 启动预检同样校验 `shot-spec` 与 `source-plan-lock.json`：锁缺失或任何输入过期时直接拒绝开始生成，禁止旧段视频在旧源计划下被续跑复用。全范围合并成片后，Runner 再用 `delivery_merge_issues` 核对成片帧率、总帧数、时长与段顺序是否与 `execution-plan.edl` 一致；帧数或时长偏差、旧段混入、段序不符会直接判为合并失败，不能进入交付。每段完成状态同时记录 `source_plan_lock_sha256`；在 shot-spec 工程中，已完成记录若缺少当前源计划锁哈希或哈希不匹配（如迁移 shot-spec 之前生成的旧段），不得跳过复用，Runner 会归档旧产物并按当前源计划重新生成。

阶段推进：`python scripts/h3av.py task advance <项目根> --json` 自动完成提示词合同与格式检查，BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成。源动作忠实度归独立评审。

**N 个源视频时：全部反推完成前，不许开始任何一个迁移。** 顺序固定为「N 份反推 → 联合分析（跨片连续动作、重复与变化、段间出口入口、统一动作链与摄影关系）→ 统一迁移方案 → N 个迁移提示词 → 批量执行与序列验收」。反推、迁移方案、执行提示词是三层产物，不得互相充当权威源。源视频之间没有连续关系时按各自独立边界处理，不强行拼成一支舞。

执行引擎与能力在**写迁移提示词前**确认：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2`，上游 `VHS_LoadVideo` 把视频解码为 IMAGE 帧序列；默认工作流的加载节点是 `mode=4` bypass，必须在派生工作流里启用、接线并验证通过后才算可用，不能把默认状态当成已接通，也不能在可用时误降级为关键帧+文字重构；Tela 用 `ref_video_N` 原生视频槽，一条/任务。两者输入机制不同（帧序列 vs 视频文件），不宣称完全等价；只有证据确认当前路径不可用时才降级，不得宣称无损 guide 迁移。素材分析与反推阶段不要求先定引擎。

### 翻拍与动作迁移：先做二选一

两者都在 `motion_transfer` 路线内，不新增引擎、路线或固定模板；但提示词职责不同，先判用户目标：

| 维度 | 动作迁移 | 翻拍 |
|---|---|---|
| 何时选它 | 原动作、镜头、剪辑不改，只替换人物、背景、风格（如把原舞者换成目标角色） | 要改动作、表情、分镜、摄影或剪辑，重做一版成片 |
| 导演中心 | 源动作链、时序与身体力学 | 目标成片的表演、镜头语言、剪辑与完成度 |
| 提示词职责 | 权责、人物映射、背景来源、风格、清洁画面；不承担逐镜编舞 | 逐镜时间轴：时间码、动作、表情、机位、切点、修改意图 |
| 动作时间轴 | 不强制写完整动作时间轴，也不要求复述源视频全部动作；仅复杂多人映射、特殊动作纠偏、段间承接或生成失败时在 §6B `CHOREOGRAPHY` 展开 | 必须详细写，精确到每个分镜；提示词可以主动改写动作与分镜 |
| 模板与语义 | §6B 已调试模板保留；`<Video 1>` 为动作权威，`100% reproduce all source motion and camera, no additions/deletions/advances/delays` 有效 | 用 `h3-multimodal-prompt` 逐镜创作规范；不套 §6B 的“禁止增删动作”措辞 |
| 源视频 | 默认直接视频引导 | 证据或个别镜头可选参考；只有实际绑定时才出现 `<Video N>`，不默认强绑 |

判定口径：

- **原视频动作、分镜、剪辑不改 → 动作迁移**：保留 §6B 模板，主要改人物映射、背景来源（ENVIRONMENT SOURCE A/B）、风格、参考权责与时间窗；不要求重新设计动作，也不把反推证据的细度照搬成逐镜动作正文。
- **要改动作、表情、分镜、摄影或剪辑 → 翻拍**：按 `h3-multimodal-prompt` 逐镜写目标作品的动作、表情、机位、切镜与修改；不能一边保留 `100% reproduce... no additions/deletions` 一边要求改动作。源视频只用于离线取证或个别镜头参考。
- **部分镜头固定、部分修改**：项目按翻拍立规范；固定镜头可局部参考源视频，但不在全片套 §6B。只有纯动作迁移中的局部纠偏、复杂多人或段间承接，才在对应镜头按需展开时间轴。
- **反推证据与最终提示词详细程度分开**：两条路径都先完成源视频反推并写入 `reverse-engineering/<source_id>.json`；动作迁移的最终提示词可以简洁，不必复述证据里的每个动作；翻拍则把证据转译成逐镜创作提示词。

选择结果与逐镜源视频角色写入 `master/transfer-plan.json` / `reference-map.json` 的现有导演决策或段说明，不新增平行方案文件或固定门禁。

## 评审分工（先读 `reviews/README.md`）

内部模块 `final_format.py` **只查输出格式**：JSON 合法性、字段族、文件与引用路径、时间码、编号；合同层（存在/数量/命名/引用）由 `scripts/h3av.py check` 统一执行；AI 不直接调用内部模块。不查资产批准、不查能力状态、不签发通过。原动作是否忠实、身体机制是否成立、换人后是否自然、镜头是否服务动作，归独立评审，维度见 `reviews/`（`source-fidelity` / `motion-mechanics` / `transfer-quality`）。评审只跑一轮、只给建议，不打分、不设交付线、不阻断生成。

## 1. 反推不是创作：七条铁律（每次先过）

1. **先判「连续运镜」还是「离散快切」**：转折段 4–8fps 密帧，别让稀疏采样跨过整个 burst；找「运动—完全静止」台阶。
2. **音频做时间轴对账**：切换/定格/冲击是否挂在 onset 上？是→编辑式卡点；否→才考虑自由运镜。
3. **参考图给视觉事实，文字引导模型使用该事实**：单一身份参考且没有竞争时简洁引用参考图；源视频里存在不同人物、或特写/鱼眼/剪影/黑底等高风险镜头产生身份竞争时，可按目标参考图已可见的**非五官特征**（发型发色、发饰耳饰、服装结构与配色、配饰、体型轮廓、道具/特效）写简短、正向的身份锚点；脸部一律零文字描写、只引用目标参考图；不编造参考图无法确认的外观，不把源外观负面词当主要控制手段，也不强制每段详述。已发生严重身份竞争时先调整参考或镜头策略，而不是无限堆叠文字。
4. **静态与爆发写成互斥状态**：静态段在时间轴、相机段和整体描述里写清正向的静止/锁定（身体、视线、机位保持不动，画面保持该状态到指定时间），爆发段写清启动与结束；不依赖 `negative_prompt` 兜底，也不假设所有引擎都有负向字段。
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
| 1 建档与门控 | ffprobe 取时长/画幅/帧率/音轨；定 `BLOCKED/PARTIAL/COMPLETE` + `scope` | 写入 `reverse-engineering/<source_id>.json` 的 `archive`（`source-evidence/v1`），不写 Markdown 报告 |
| 2 稀疏采样 | 全片网格抽帧 + contact sheet；只建假设不下结论；五遍读（全局/边界/连续覆盖/局部加密/末三分之一倒查） | 帧序列 + 歧义点清单 |
| 3 音频取证 | wav→频谱→RMS→onset；判固定节拍/自由散板；每个 onset 对账画面 | onset 表 |
| 4 密帧判别 | 每个歧义点/能量峰 4–8fps 逐格读：发起物/受力/道具轨迹/入画手/身体关系 | 裁决记录 |
| 5 因果链 | 逐事件 `触发→发起→扩张→重音→回收`；主体/镜头/环境三轨分记 | 写入 `reverse-engineering/<source_id>.json` 的 `events[].causal_chain`（`source-evidence/v1`） |
| 5B 歧义确认（条件触发） | 反推完成 + 联合分析后，仅当存在实质歧义时中文复述 + 1–2 个关键提问；无歧义直接进入编译 | 用户答复记录（如有） |
| 6 片型分流 | A 一镜到底 / B 编辑式快照（HARD LOCK↔INSTANT BURST）/ C 多镜头快剪（命名机位） | 状态机选择 |
| 7 剪辑特效层 | 定格四要素（入点/时长/叠加/回实拍）、白闪/漫画/RGB/变速，对齐 onset | 特效层清单 |
| 8 主体与映射 | 逐角色登记外貌/服装/道具；画外行动者；多 performers 独立记录；左右身份映射全片锁定 | `task/reference-map.json` |
| 9 分段 | 按锁定引擎单窗上限分段（CF 15s；Tela single_pass 651 帧/27.1s，更长走 `windowed_long_video`）；动作迁移默认源视频直接引导；翻拍逐镜决定源视频是证据还是个别镜头参考；每段时钟从 00:00、音乐 CONTINUES、段末 hand-off | `master/transfer-plan.json` 的 `segments` |
| 10 自检交付 | 事实三态核对、缺口表、五层自检（时间轴/动作/机位/转场/H3 语法） | 每段英文 H3（`prompts/segNN.md`）；缺口表记入 `reverse-engineering/<source_id>.json` 的 `gaps` 或结构化设计，不另出默认汇总报告 |

**产物边界**：一个参考来源只留一份 `reverse-engineering/<source_id>.json`（`source-evidence/v1`：archive、证据帧、事件、机位、剪辑特效、facts、gaps、speculation 都在里面；模板见 `examples/motion-transfer/source-evidence.template.json`），不写 `reverse-engineering/*.md`，不拆成 `task/video_forensics.json`、`task/choreography_breakdown.json`、`task/segment_plan.json` 三份平行文件；自检结论进现有结构化回执/评审记录，不默认生成 `task/transfer-master.md`，不写反推中文报告。完整清单见 `core/quality/deliverables.md`。

> **继承边界**：反推前先按 `references/reference-inheritance-contract.md` 写合同。
> 默认 `full_recreation` 只在用户明确要求「复刻/换人」时启用；否则只继承声明的维度，
> 原案例的身份、服装、环境、道具、音乐一律禁止继承。本节保真规则是 `full_recreation` 下的专用细则。

