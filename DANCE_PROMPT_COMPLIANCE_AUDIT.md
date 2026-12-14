# DANCE_PROMPT_COMPLIANCE_AUDIT —— 舞蹈提示词定稿前审核（v2）

> 定位：格式与结构自检清单，检查「storyboard → H3 提示词」这一步有没有把设计带进正文。**脚本只核对可枚举的格式事实；是否好看、是否忠实由独立评审判断。**
> 结构门禁：dance 模式（含 drama+music_sync）必须先有 `task/storyboard.json` 才能写提示词；`prompts/segNN.md` 的 `[Shot N]` 数量必须等于该段 storyboard 的 `shots` 数量，`[Shot 1]` 不带时间码，后续镜头 `At MM:SS.mmm` 严格递增。缺 storyboard、镜头数不符或写「本段无内部切镜」而 storyboard 有多个镜头，`h3av check --stage prompts` 直接 BLOCKED。**这不评价创作好坏，只防止 Segment 被误当成 Shot。**
> **本清单不是 G1/G2/G3。** G1（写作前设计就绪）、G2（每批独立审计）与 G3（全片一致性）是强制交付项，回执写入 `task/prompt-audit.md`；本清单只做 structure/format 自检，不能替代独立 AI 审计，也不能因为“A/B 清单都打勾”就声称 G1/G2/G3 已完成。

## 知识前提

| 资料 | 用途 | 缺失时 |
|---|---|---|
| `references/source-library/dance-motion-chain-h3-Rev1.14.md` | 动作知识来源：完整原文作为整支舞的创作上下文在场（不得以目录、摘要、关键词结果或少数章节替代），AI 在全库知识上理解机制、组合、改编与原创 | 不要求每段都有库编号，编号覆盖率不是质量指标；只有声明采用的条目必须能检索到、编号行号引句真实，禁止假称引用。库缺失时按通用编舞或原创处理并如实标注 |
| 摄影机知识库（E 章运镜 / I 章机位物理化） | 机位高度、光轴、距离、释放拍起脚 | 同上，不编造“已按摄影机库设计” |
| `task/storyboard.json` | 提示词的上游参照：镜号、`motion_refs`、`visible_action_focus`、机位 | **缺 storyboard 不得写提示词**：`h3av check --stage prompts` 报 `E_SHOT_DESIGN_MISSING`。Segment 是生成窗口，不是镜头；没有 Shot Timeline 就没有镜头数量与切点可核对 |
| `task/dance-composition.json` | 动作身体机制与音乐对位 | 与 storyboard 冲突时先修上游，不在提示词里和稀泥 |

**知识优先级**：本地 Rev.1.14 原文是库知识的权威来源，外部 `h3-prompt-journal` 只用于版本核对。用户当前的创作要求优先于库条目。

**来源核对口径**：审核只核对 `task/dance-composition.json` 中**声明了 `chain` 的动作**是否真实溯源（编号、行号、引句与库一致），以及完整舞蹈是否真的把不同章节的机制、组合方法与身体原理融进了作品。**不要求每一段、每个动作或每句 H3 动作短语都能映射到库条目**；原创衔接、动作变奏与综合编排可以直接用文字写清身体机制。**编号覆盖率不是创作质量**——一支声明零条库链、但机制成立且好看的舞不因"没引用"被扣分。提示词是 AI 的整合写作，不是库条目原文的拼接。

## A. 结构与格式 5 项（自检，可定位、可反证）

| # | 检查项 | 通过标准 | 越过合同的表现 |
|---|---|---|---|
| 1 | **一镜对得上 storyboard** | 每条提示词声明它对应的 `shot.id`，`motion_refs` 全部可解析到 composition 里存在的 motion，时间码与 shot 的 `[start,end]` 一致 | 提示词写了一个 storyboard 里没有的镜头 |
| 2 | **机位不另起一套** | 景别、机位高度/距离、`movement`、焦点变化与 `storyboard.camera` 一致；固定机位就写全程不动 | storyboard 是 `movement: None`，提示词却写 `extremely slow push-in` |
| 3 | **参考图与工作流字段一致** | Ref2VA 六段字段族、参考图槽位数、`LoadImage`/`LoadAudio` 节点与 `reference-map.json` 和工作流实际字段一致 | 用参考图数量猜模式，槽位对不上 |
| 4 | **时间与音乐诚实** | 拍点按实测 BPM 网格（注明首拍相位）；时长、H3 原生帧数（17k+5）、实际视频时长三者差异如实标注；不裁音频凑帧 | 写 “exact 14.719-second” 却注入 362 帧@24fps（=15.083s） |
| 5 | **编号与切片干净** | `C1`、`seg07`、`SHOT-*` 等工程编号不进 H3 正文；`<Audio N>` 与 `audio/segments/cuts_manifest.json` 的段序一致 | 正文出现“参考 C10 的动作” |

## B. 评审 9 项（独立评审判断，必须带证据与定位）

| # | 评什么 | 要回答的问题 | 常见误判 |
|---|---|---|---|
| 1 | **焦点落在身体上** | 每镜 `visible_action_focus` 描述的那件事，在提示词里真的能被看见吗？局部特写是在展示真实的身体动作，还是只有镜头运动？ | “镜头缓缓推进，情绪渐起”被当成动作焦点；切到手部/面部却丢了手、眼、腰的实际动作 |
| 2 | **动作与运镜同拍** | 身体峰值与相机构图峰值是否落在同一时间戳，还是各写各的？摄影机是提前预置、同步响应、延迟跟随，还是合理锁定？ | 相机段落与动作段落互不相干却都写了“同步”；把所有运镜都写成动作结束后才推上去 |
| 3 | **提示词忠实导演意图** | 提示词是执行指令，还是形容词堆叠？动作密度、局部细节和镜头语言是否符合全片的视觉覆盖节奏？删掉形容词后动作还成立吗？流派定位是否已转成可执行动作，而不是风格标签？ | 用 “graceful / ethereal / cinematic” 代替身体描述；慢板被写成持续摆姿势；把 `modern / cute / K-pop / fusion / idol` 与 “the woman shown in `<Picture N>`” 压在同一句，让舞蹈风格被读成服装妆发身份 |
| 4 | **静止与重复有理由** | 每处静止、重复、空镜是否说得清为什么停、为什么重复？静止段是否仍保留手指、头部角度、视线、眨眼等微动，而不是把人物冻结成照片？ | 用“密度不够”要求加动作，或反过来用“丰富”扣分；用 `nothing moves` 把静止段写成完全冻结 |
| 5 | **段间钩子成立** | 上一段结尾的身体/视线/方向，是否真的能接上下一段起幅？切景别时支撑脚、重心、动作方向和惯性是否连续？ | 每段都从“正面站好直接跳”开场；局部特写让人物突然换位、换手或重新开始动作 |
| 6 | **B/C 级 Hero 出片后核对** | `feasibility=B/C` 的 Hero 是否写清 `post_render_check` 和 `fallback`？出片后是否真的核对支撑点、轴向、两腿对称性？失败片段是否被重跑或降级，而不是“已经生成了就留着”？ | 只标 `feasibility: B` 不写核对项；提示词要“一腿伸一腿弯”，出片是双腿并拢竖直倒立却仍当通过 |
| 7 | **参考图覆盖度与 art-direction 一致** | 服装参考图的实际领口、开衩、透明度、紧身度是否写进 `appearance_coverage`？要求“端庄/收敛”时，是换图或写 `APPEARANCE CHANGE`，还是把高开衩图当权威又指望提示词自己收？ | 把紧身胸衣+高开衩+半透明纱层写成“广袖长裙”；出片后把参考图本身的覆盖度误判成“模型性感化” |
| 8 | **槽位职责、首帧与背景一致** | 每个 `<Picture N>`/`<Audio N>` 是否对应真实注入槽位与 `reference-map` 职责（不同文件不写成“同一文件”，不写未提供的编号）？ENTRY 的景别、朝向、可见部位与 CAMERA 第一个时间区间是否同一个画面？局部开场（后脑/手腕/喉部）是否由身份参考承担，且没有承诺无首帧资产支撑的“两拍拉全身”？运镜是否只改变视角，而没有要求更换背景？ | 两段不同参考图被写成 “P2 与 P1 是同一文件、不提供新内容”；ENTRY 写正脸而 CAMERA 起始拍后脑颈背；同段一边保留原背景一边写 “against a changing background”；把身份来源图强行说成另一构图的硬首帧 |
| 9 | **衣料物理不反向重定义服装** | 物理句是否只描述参考图中已有服装的受力、垂坠与摆动，而没有虚构片数、长度、开衩、层数或“被大腿推开”等结构？为特定动作由用户明确授权增加的覆盖/保护层，是否作为 approved appearance delta 记录并在清理时保留？ | 用 “one continuous floor-length panel, not two … pushed aside by the thigh” 给参考图并不存在的裙装结构立法；清理服装重定义时误删用户授权的安全打底（如倒立保护短裤） |

**禁令**：不得用字数、动作条数、形容词数量、景别变化次数判断好坏；不得因为固定机位、慢节奏、长时间静止就判低分——这门只查合同，作品好坏归艺术审核。

## 审核产物

结构与格式五项由统一入口一次性报位置，结论直接作为工具输出返回（`python scripts/h3av.py check --project <项目根> --stage prompts`），不落盘成报告、不另写 `prompt_audit.json`：一份结果只许有一个家，两份必然分叉。唯一持久化机器记录是 `task/gate-status.json`。

提示词 PASS 只证明文本合同成立，不证明画面成立。出片后必须跑 `python scripts/h3av.py check --project <项目根> --stage final`：没有 `task/reviews/receipt.json`（或用户明确 `task/reviews/skip.json`）时，最终交付一律 `E_FINAL_REVIEW_MISSING`，不得用 prompt-audit 的 PASS 代替审片。

任一项不合 → 按报告修正该提示词即可，**不影响继续写下一段或提交本清单的自检结果**；结构没错不等于作品成立，作品是否成立看 `task/art-review.md` 的建议与用户决定。G1/G2/G3 仍按 `core/quality/prompt-self-audit.md` 执行，未 PASS 不得标 FINAL。

## 与 Skill 创作链的接入点

- `skills/dance-director/SKILL.md`：产出逐段提示词后可跑本清单自查；报告只提位置，不阻止写入 `scenes[].prompt`。
- `skills/h3-multimodal-prompt/SKILL.md`：按 storyboard 的机位与时间码组装正文，不必为通过检查而改创作。
- 根 `SKILL.md`：本文件是写完后可选的结构自检环节，不是创作前置门；G1/G2/G3 仍按 `core/quality/prompt-self-audit.md` 强制完成并写入 `task/prompt-audit.md`。

## 降级诚实规则

环境缺动作库/摄影机库/成品范例时，不得假装审核通过：向用户如实说明「未做动作库级编舞」并写明降级原因（`action_library_unavailable`），提示词只写通用但结构完整的舞句（身体机制仍须写清）。这比假称“从 Rev.1.14 挑选”诚实。
