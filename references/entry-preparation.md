# 导演边界画面准备合同（首帧 / 尾帧，dance / drama）

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


**先建立第一张可见画面的可执行状态，再设计如何进入后续动作；首帧决策必做，额外生图按需。** 共享导演合同，不新建导演 Skill 或平行计划。全片先设计，再细化各生成起点。若导演还要精确控制结束状态（结束姿态、戏剧结果、变身目标、灯光/构图落点或循环接点），把目标落点按同一份设计原则与首帧成对推演，再按真实模型能力决定是否落实为 `last_frame`；这不是每个 Job 必须准备尾帧，也不新增独立合同。方法见 `references/film-directing-knowledge/KEYFRAME-DIRECTING.md`。

## 1. 决策位置与条件

舞蹈 task/storyboard.json 的 segments[].entry_preparation；短剧 task/drama/drama-plan.json 的 scenes[].jobs[].entry_preparation。使用已有 start_state、外观状态绑定与 Shot/Scene 时间轴；内部 Shot 需设计开场状态，但不逐 Shot 强制出图，不写 `handoff_in` JSON 字段。新项目 manifest.entry_preparation_required=true；旧工程无此标记兼容，显式登记的决策仍检查。image_analysis_only、系列容器不要求视频 Job 决策；各实际子项目按自己的合同。

四种 method：
- reuse_reference：原图适配、无需重构，或无图而可直接建立目标；明确依据和局限。已知 mismatch 不得直接复用。
- inherit_state：起点直接取上一段的真实状态。只用于有真实无缝连续性机制的同镜头（同 Job `windowed_long_video`、Tela `extend_from`、ComfyUI `AddGuide`）并确实绑定前段媒体；`runtime_refs` 截帧只是软视觉参考，不保证精确复现支撑脚、重心、手位或衣摆/发丝运动，不能单靠它宣称 inherit_state。标准影视转场段按本段设计新建第一帧（可用 reuse_reference/inline_recomposition/derived_keyframe），不要求继承上一段身体状态。注意：一个段界要不要无缝由导演设计决定（见仓库根 `references/generation-continuity-policy.md` §0），改方法名不能把伪继承变成真连续。
- inline_recomposition：普通 Ref2VA 软参考下，在时间轴开头声明第一张可见画面已经重建机位、距离、透视、姿态，不显示原图到新构图的形变过渡。原生首帧或钉帧不适用。
- derived_keyframe：多项摄影几何、身体支撑、多人遮挡/接触、道具/镜面、剧情状态耦合，目标角度信息不足或反复重构失败时，比较原图直接参考、时间轴重构及正式图生图。复杂度是导演判断，不设固定分数/关键词/动作数量阈值。派生既可用于起始画面，也可用于导演确需精确结束状态时的尾帧；尾帧是否启用、是否成对或只控一端，按 `KEYFRAME-DIRECTING.md` 判断。当前闭环先支持派生图+原图普通 Ref2VA；原生首尾帧仍走已有能力路径，能否与普通参考/多模态参考组合以当前模板、模型合同和预检为准，不自行假设。

**与 Opening Hero Keyframe / Cinematic Storyboard Lineart 的分工**：`entry_preparation` 只负责“这一生成窗口的起始真实状态怎样建立”。若导演需要真实特殊开场画面/第一帧，优先复用已有合适参考；确需专门真实画面时走 Opening Hero Keyframe / 真实关键帧（按能力走原生首帧或软参考），**不自动触发 `lineart_keyframes`**。`derived_keyframe` 生成的是真实起始画面派生图，不是白盒分镜；`lineart_keyframes` 是独立的多格专业导演分镜，只用于复杂镜头调度，不负责建立首帧，也不能替代 `entry_preparation` 或原生 first_frame。`entry_preparation` 的目标状态只服务真实起点，不负责 10～15 秒连续分镜；首帧准备不需要为了“看起来完整”再配一张白盒分镜。

每个决策写 method、source_fit (compatible/mismatch/unknown/not_applicable)、reason、target_state；可写 source_basis 与 alternatives。target_state 摘要或引用已有状态，明确人物姿态、重心、视线、摄影高度/相对位置/距离/朝向/透视/构图、前中后景、运动空间、剧情/道具/光线和后续动作起点。简单镜头精简，复杂镜头比较可行候选。用户说明、已有计划、生成意图、实际观察分开；不强制视觉模型，不凭生成提示词声称图片已达到目标。

## 1.1 段间权衡（首帧准备不等于重复开场）

首帧是每个生成窗口的可见起点，不是每个窗口都重新开拍。全片设计先于段落设计，剪辑意图先于首帧实现技术。每条独立生成段都要评估该段起点，不因段号跳过：首段可有特别开场；只有真正一镜到底并且真实绑定了同 Job 窗口化 / Tela extend_from / ComfyUI AddGuide 的连续段，才承接上段实际出口；标准影视转场的后续段按该段设计的景别、视线、局部特写、遮挡或动作切点建立自己的第一帧，可重构或派生首帧。是否重新出图取决于该段目标状态与现参考的匹配度，不设配额。

| 边界 | 优先考虑 | 何时允许新首帧设计 |
|---|---|---|
| 舞蹈第一段 / 短剧开场 | 建立观看目的、身体起势和真实摄影空间 | 原图不适配、需要特殊开场时可重构/图生图 |
| 真正一镜到底、同一镜头拆分（已真实绑定同 Job 窗口化 / Tela extend_from / ComfyUI AddGuide） | 连续设计并核对前段实际出口与真实媒体绑定 | 按真实引擎机制补齐/重构绑定；不能用文字或软参考冒充 |
| 标准影视转场：同场景换机位、动作匹配剪辑、局部特写、短剧反打 | 写清转场语法（局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、硬切景别反差、声音桥等），按本段设计建立第一帧；身份/服装/世界事实可延续，动作相位/重心/衣摆/发丝不要求精确继承 | 新角度、遮挡、构图或动作切点需要新起点时，可重构/派生首帧；可选 `runtime_refs` 仅作外观/动作相位软辅助 |
| 明确硬切、新场、时间跳跃、刻意的舞蹈段落切换 | 按标准影视转场写清新景别/机位/视线/遮挡/声音桥或明确跳时；保留同角色身份、服装与叙事事实，不把“硬切”当作精确继承身体状态的合同 | 新段自足建立第一帧；姿态、景别、机位与表演状态按本段设计改变，不以“承接”为由要求复现上一段尾帧 |

不设“仅第一段可处理”“每段必须重构”“最多生几张”等配额。一个段界是否跨段连续由导演设计决定：真正一镜到底必须绑定真实无缝机制和前段媒体；标准影视转场的段界面按本段设计建立第一帧，可选来自某个前序单元（不必紧邻前段）的 `runtime_refs` 软参考或目标状态关键帧，帮助接近外观/动作相位，但不保证精确复现、不替代转场设计。持久身份/服装事实仍由参考权责承担。起点用什么方法建立是另一回事：需要重构或派生时照常选用，并记录下方的 boundary_tradeoff。首帧重构可用于后续任意段，只要相对前段的收益、接续风险和必要性有明确取舍。

新项目非首个生成起点选择 reuse_reference、inline_recomposition 或 derived_keyframe 时，必须在现有 entry_preparation 中记录：

    "boundary_tradeoff": {
      "previous_job": "SEG01",
      "intent": "match_cut",
      "preserve": "前段收势时右脚承重、右手向上运动、同拍动作相位和原场景",
      "change": "切入右手局部近景；随后回到人物面部"
    }

previous_job 为母稿中实际紧邻的前一生成单位 ID（短剧跨 Scene 也依全片顺序），不另建时间轴。intent 常见建议值（允许原创扩展）：preserve_motion（同一运动/镜头接续）、match_cut（匹配剪辑）、new_angle（新观察角度但继承世界/表演）、intentional_discontinuity（导演明确的状态/时空跳变）。preserve/change 说明保留什么、允许改变什么，可写“无改变”；选择理由仍用已有 reason 记录，比较继承是否足够、新首帧为何值得及如何降低接缝风险。inherit_state 可选填该对象；复杂接缝仍建议明确。

脚本核对三类事实，都不判断画面。① 记录与紧邻 ID：当短剧 continuity_mode=same_shot_continuation 或舞蹈首 Shot 的 continued_from 已声明同镜头时，不允许与已声明同镜头直接冲突的 match_cut / intentional_discontinuity；短剧同场景换角度/反应镜头不允许声明 intentional_discontinuity。② 段界需求与绑定一致（新项目，manifest.entry_preparation_required=true）：舞蹈路线由本模块按同一套总则核对，短剧路线由 `drama_state` 的 `continuity_anchor` 按同一需求原则核对（`text_only` 不再豁免连续段界）。需求从设计本身解析，不把转场枚举当状态开关：`transition.type=hard_cut` 只是剪辑方式，仍可能需要承接同一动作/世界状态；continued_from、addguide、extend_from 是同一镜头延续，需要真实连续机制；其余边界决定（含硬切、换机位、换景别、机位重置、handoff）要求在作品世界中有真实状态输入——不必紧邻前段，可以是较早持有该状态的单元的 runtime_refs、非相邻关键帧、正式状态关键帧，或登记了 `state_key` 且实际进入本段输入的正式状态资产；只有导演显式 `continuity_reference: ["none"]` 才免除段界载体。设计阶段查声明与真实来源，构建后与 Runner 提交前查编译结果的实际绑定顺序；`first_frame`/`last_frame`/`pins` 字段本身不证明来源，首尾帧/pins 必须能追到声明来源，`runtime_refs` 必须有真实 source_job、required 与 authority，`video_ref` 必须指向源段。需求与 `entry_preparation.method`、`boundary_tradeoff` 无关：改方法、补理由都不会让它消失，只有改设计才会。声明 inherit_state 而设计是断开、或没有任何前序状态输入，同样报错。`continuity_reference` 写了 previous_early_frames，就必须有 source_job 为该源段的 runtime_refs，写了 workflow_guide_video 就必须接通指向该源段的 addguide；不一致时报 E_ENTRY_PREPARATION，并指出缺的是哪一项。级别、三原则与载体类型见仓库根 `references/generation-continuity-policy.md` §0。③ 原有连续性校验仍然有效。允许原创连续设计，语义由 AI 核对；导演可选重构或派生来还原同一运动，不禁止技术本身；真正是否保留姿态、动量、机位与剧情状态由 导演判断 对照母稿判断，不以字段存在或绑定成立证明画面无跳变。旧项目无强制标记继续兼容，不做第②类阻断；已启用首帧合同的项目如有后续非继承决策，需补充权衡。

## 1.2 与连续性政策的关系

本合同只管每个生成起点的第一张可见画面怎样建立。段界需求级别与最少载体、三条原则、四个概念、计划 / 绑定 / 观察三种记录，见仓库根 `references/generation-continuity-policy.md` §0；参考权责见 `core/quality/reference-authority.md`；引擎能力见现有能力注册体系；工程验证与视觉验证见 `core/quality/review-protocol.md`。

## 2. 时间轴内重构

图1锁人物身份、脸、发型、服装、比例、完整原环境与原光线；只允许按导演设计改变摄影几何、距离、姿态、表情。普通 Ref2VA 可以实验性写在真实 Job 首个 [Shot] 的 0.00–0.01s：

    FIRST-FRAME SPATIAL RECOMPOSITION.
    Recompose <Picture 1> into the required opening camera position,
    physical distance, perspective, framing and initial pose.
    The very first visible frame already contains this spatial arrangement.
    Preserve original identity, costume, environment and lighting.
    Do not display the original reference composition first.
    Do not animate a visible transformation from reference to opening frame.

仅在选中 inline_recomposition 或有意使用派生首图初始化时使用此写法；同一连续动作的后续段直接从交接姿态开始，不反复写新的开场姿态。若同镜头需要重构，目标必须是接缝的实际承接状态而不是原始图姿态。随后写具体连续动作；不得把 0.01 秒当作官方原生指令或独立图生图阶段。帧率下通常没有独立 0.01 秒帧；若无效，可比较短保持窗口或正式派生图。已绑定的硬首帧不会被文字覆盖。空间不只写景别：距离、可穿越空间、运动路径、相对位移、视差、焦点和最终构图是导演设计。

## 3. 正式派生首图（复用 IMAGE_GEN）

设计阶段在 derived 中登记 original_file、prompt_file、image_file（项目内三条独立路径），image_recipe（真实图像路线/配方选择及简短依据）。纯设计不需生图；提示词交付需原图和主窗口 AI 编写的完整高级静态图像提示词，但不要求生成。生图需用户既有授权、现有引擎/能力及环境检查，保持锁定引擎政策。用 IMAGE_GEN.md 的 Qwen2.1 图生图或实际支持的 H3-Image；不把未验证能力声称已验证。大幅改变构图比较参考 latent 与参考条件+空 latent；用实际工具支持的参数，例：

    python tools/gen_image.py --image ORIGINAL --prompt-file PROMPT --canvas-empty --out-dir OUTPUT_DIR --workflow-out WORKFLOW_JSON

按实际模型和授权选择参数；产物落盘至 image_file。用原图权威、目标机位距离、静态焦点、姿态、表情、支撑、构图、遮挡和场景状态编写静态提示词；不要 H3 时间轴、歌词或运动动词。本命令只负责执行通用图片生成，产物须按 `IMAGE_GEN.md` 的通用资产链路登记（`assets fulfill`）后才成为正式资产，并记录 engine/provenance；AI 对真实候选图做艺术判断，视觉验收按原有用户授权/评审，未观察标未验证。

图生图派生是**编辑式重建**，不是重新设计：以当前有效视觉参考图和源片入点姿态为输入，按编辑语法写清保留与改变——保留人物身份、脸、发型、服装结构、材质、配色、画风、环境与光线逻辑，只按导演目标改变姿态、支撑、机位、距离、透视、构图和必要遮挡。不要用无关风格词、不同材质词或另一套场景设计覆盖参考图，也不把源片表演者的身份、服装或背景带入目标。生成后由导演实际看图；若人物、服装或画风发生漂移，不登记为正式派生首图，先调整输入权责和编辑指令，或改用时间轴重构/说明能力限制。脚本的 `record` 只登记文件与哈希，不判断画面是否达目标或是否保风格；画面成立与否由导演核对，不能以字段齐全或命令成功代替。

记录真实文件指纹（只证明文件存在及新鲜度，不证明画面质量、生成过程或授权）：

    python tools/entry_preparation.py record --project P --route dance --job SEG01

短剧用 --route drama 和实际 job_id。此命令只更新权威母稿中的 materialization；随后重派生受影响的计划、审核及 DICI 回执。正式图、原图、静态提示词、目标状态或已登记的跨段权衡任一改变，须复核并重新记录；不得用刷新哈希冒充图像修复。

通过现有 reference-map 按实际段级顺序登记：普通首帧派生图和作为该次派生来源的当前有效视觉参考必须进入同一 Job 的普通参考槽且各仅一次；不固定 Picture 1，按导演意图和真实映射编写正文。普通派生首帧只控制开场姿态/构图/机位/透视；当前有效视觉状态图控制其授权的身份、服装、环境、光照。已授权的新视觉状态资产须先准备，再以其为当前参考；不要让旧服装和新服装同时争权。同一角色不重复定义。以真实 Picture 标签编写完整 H3 提示词，禁止图间变形过渡。若用户原图槽编号是硬要求，先解决冲突，不默默换权威。若实际工作流不兼容，按 DICI 重新选择，不能静默降级或换引擎。

## 4. 技术与语义边界

现有 h3av check design/prompts/build/preflight 检查决策覆盖、条件产物和实际哈希；build 解析后及 Runner 提交前核对真实引用顺序、硬首帧/钉帧冲突。缺正式图不能构建视频；不在纯设计/提示词阶段启动引擎。脚本不评分、不查创作关键词、不自动写创意。既有 DICI、参考解析、实际输出链、授权、导演判断、成片评审保持有效；本合同不声称实现自动图像生成、自动视觉确认或新原生引擎能力。

实证案例：[高位迎镜递手·逼近回撤](source-library/hero-actions/high-angle-pov-reach-overshoot-settle.md)。

## 场景图与机位
确认图从哪侧观察、固定家具遮挡谁、背景线索能否入画、反打后主光在世界空间中是否一致。缺少反面信息时调整调度或派生视角，先核对身份与空间。无权威图时简述必要伤妆和道具状态，不用文字覆盖实图。
