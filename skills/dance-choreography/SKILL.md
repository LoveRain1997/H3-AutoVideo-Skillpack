---
name: dance-choreography
description: Compose a whole dance with music, performers, reference authority and source movement knowledge. Preserve body mechanics, transitions, musical timing and the authoritative composition.
---

# 综合编舞

供舞蹈导演按舞句问题查阅，直接落实到整舞母稿。动作迁移只使用获准调整的维度。

**表演命题与发展**：动作主题、发展、身体动力、空间、情绪、个体差异与风格适配的整片写法见 [core/quality/mv-directing.md](../../core/quality/mv-directing.md) §3；全部写入现有 `dance-composition.json` 的 `motions / sections / segments` 与 `storyboard` 的 `start_state / end_state / handoff_point`，不新建 Performance Timeline。

## 阶段执行卡

1. 完整理解用户要求、全部人物/服装/场景素材及整首音乐（无音频则用文本节奏，不虚构 BPM/歌词）。先读取 `director_intent.dance_intent` 与 `rhythmic_direction`（`density_development / body_language_priorities / contrast_strategy`，如有），把导演真正声明的节奏判断转成段落与舞句决策：动作密度如何发展、哪些身体部位承担重音/律动/爆发、何处突然停顿或反弹、何时切换方向与速度。根据乐句、真实拍点、表演目的、空间、身体条件与参考权责，设计贯穿整舞的身体语言、动作母题；能量弧线、叙事弧与峰值按导演选择采用，不把节奏方向扩写成固定动作数量配额或宅舞专用模板。
2. 按整舞需要即时检索真实动作库：knowledge search --motion 动作描述或 ID --neighbors 2。读取命中条目的完整原文及需要的相邻机制；目录只用于定位，不当作原文。同时核对条目标题的拍数与 `来源:` 行的源时长：库动链只占自身拍数/源时长容量，不能拉长成十几秒保持姿势、跨镜循环填满，或把同一流程做一遍半；超出时段另建 `chain: null` 的原创新动作。库文方向描述自相矛盾时（如“向外 90°”又写“背对镜头”），按实际胸背脚与镜头的空间关系统一成唯一可执行说法。v1 兼容工程才要求全库覆盖；v2 保留完整作品观察、按需专业知识。不要先设动作编号配额或固定预选清单。性感、甜美、古典、酷飒等是表演目标，不是库分类过滤器。结合每个乐句所需的真实步伐、支撑/重心、躯干、手臂、移动方向、层次和动力跨 A/B/C/D/K/N 族检索；不要只搜风格词或反复取搜索首条。检查全舞已有动作机制，区别有意母题回归与无意复制。需要探索新方案时可用 `--exclude-motion ID` 暂避已用编号；不能以换编号掩盖同一动作机制。
3. 从音乐事件与角色魅力倒推身体机制：构造完整舞句或有意片段，而非串接编号；可考虑同一母题的重音、动力、支撑、方向、高低、空间或表演变奏及动作回收，也可选择静止、重复、慢板或反高潮；重复可以有意，陌生技法仅在能贡献观看效果时采用。用代表舞句反查真实身体过程与镜头空间，不要求固定密度或套路。**节奏策略由导演声明**：如选择高能量/强拍或反差，可用拍点动作链、速度变化、突然停顿后的反弹、反拍切入、方向切换与身体部位分工制造可读的节奏事件，允许上一动作的制动或回弹直接成为下一动作的蓄势；如选择连续、匀速、重复、慢板、静止或留白，不用默认呼吸、眼神和发丝填满空缺，也不强制制造反差。与摄影导演同一次判断中设计动作、构图、动作落点（如设计峰值/强调）、观看角度、局部特写及衔接。动作要有其设计需要的身体发力、重心/支撑、朝向、高度、接触、路径、回收或持续状态及表演的实际过程；身体机制清单是思考辅助，不是必填项。节奏、动作数量和旋转不设脚本审美指标。**双人/多人舞**按每个 performer 的独立时间线写：明确主跳/跟随/镜像/观察分工、换位路径、接触点与各自收尾（见 `references/movement-and-continuity.md` 双人/多人编舞）；不写全体同一句动作，也不默认全程同步镜像。先给每人安排可读移动通道与前后景层，近距离交叉优先先后通过或绕后，同一时刻只留一组贴身交错；初始屏幕左右归属随舞句保持，确需换边时设计可见穿越路径。
   从命中的动作链提取可见因果，再按本曲重排。例如右脚压地、左膝内扣带髋拧转，胸廓反向制动，肘先开、腕晚半拍甩出，借回弹换重。双人可一人拉长旋律弧线，另一人用短促反拍截断，句末同拍收住。再现时交换发起者或改变高低与制动，保留可辨的核心。复杂换重让脚下可见，慢展时再环绕，顺手势落向面部写真，远景面部失真时可转侧背。按意图选用，勿照抄示例。
   **舞句反证**：把核心动作、连接舞步、空间位移、情绪表演与摄影转场区分开；若删除动作名称，剩下只是一串走到某处、停住、伸手、看镜头，可回看是否有意如此——慢舞、定势、刻意步行、静止与插镜如有明确总导演意图即可成立，不要求固定动作事件或镜头配额。保持动作或持续状态的完整相位，不用固定秒数/镜头配额。详见 movement-and-continuity。
4. 编舞唯一权威为 task/dance-composition.json，按现有 schema 记录 segments[].motions[] 和入态/出态；沿用/改编库动作记录真实 chain/source、行号、引句和改编依据；库动链 `range` 不超过该条目自身拍数/源时长容量，超出时段另建原创动作并同步 storyboard 的 `motion_refs` / `motion_detail`、镜头边界与提示词时间轴，不用 `duration_mapping` 或重复循环强行撑满；原创/综合衔接不需要假造库编号。来源 ID 不进入最终 H3 正文。需要把段落可观察的节奏事件显式给摄影/剪辑/提示词时，在 storyboard 的段或镜上使用可选 `music_interval` 与 `performance_events`（关联 `motion_refs`），并保持与 `dance-composition.json` 的 motions/range/tempo_contract 同源；它们只是导演视图，不新建第二套时间线或动作权威。
5. Hero 动作按真实支撑、轴向、时间与可读轮廓设计；待验证难度保留成片检查及 fallback。跨段入口/出口保持实际支撑与方向，避免无理由回到初始姿态；普通静帧参考和真正连续生成分开。微表情与舞姿共用时间轴，按需查表演知识库。
6. 交回整舞设计，与 storyboard、segment-plan 的派生关系一致。创作时不跑脚本审批；完成后在阶段边界走 h3av check，脚本只查时间、引用、结构、派生事实，导演/独立评审核对音乐、身体可读性和实际画面。

**知识查询**：`knowledge search --motion` 定位真实动作条目，`--library dance` 查身体机制、空间与摄影配合，`--library performance` 查情绪与微表情。每条采用的真实动作仍回读原文、记录现有来源；不按命中数量编舞。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/composition-workflow.md](references/composition-workflow.md) | 整体编舞、四阶段、协同摄影及职责 |
| [references/movement-and-continuity.md](references/movement-and-continuity.md) | 动作来源、身体机制、变奏、Hero、状态衔接与自检 |

按[阶段阅读](../../SKILL.md#阶段恢复与执行)查阅适用原文。

## DICI 能力接口

`creative.dance_choreography` · 输入 `music_analysis` / `director_intent` · 输出 `choreography` · 不拥有镜头设计、资产生成、模型运行时选择。动作链与节拍是创作产物；导演通过能力请求调用，不把动作链写成执行节点或模板参数。

