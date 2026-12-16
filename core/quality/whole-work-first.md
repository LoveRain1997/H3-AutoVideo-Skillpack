# Full Context Injection + Whole-Unit Creation（完整上下文注入与整体创作）

> 三条边界（2026-12-11 修订）：创作阶段只读知识、自由推演，脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS；实际执行时 `runner/run_all.py` 才查工作流、文件、模型与硬件。独立评审只给一轮建议，不阻断生成（见仓库根 `REVIEW_POLICY.md`）。

适用四条执行路线（dance / drama / motion_transfer / galgame）。优先级高于各业务内部流程；任何分段写作都不得绕过。

**故事开发是这四条路线的上游，不是第五条执行路线。** 它同样遵守整体创作：先把一个故事、一季人物弧或一条完整路线写成立，再按小说/短剧剧本/Galgame 节点拆分；故事开发不写 `project.json`，不列 Scene/Shot/Job，不写 H3 提示词，也不另建 Canon 或 route_graph。规范见 `skills/story-developer/SKILL.md`。

**“完整”指完整创作单位与当前任务必需来源，不要求把所有业务资料或所有知识库同时塞进上下文。** 读取范围、截断续读与可核对证据统一按 `references/agent-knowledge-use-protocol.md`；工具截断时先续读，覆盖完成前不得标为完成。v2 读本路线核心 Skill 与适用原文不等于通读整个仓库，其他业务 Skill、案例与知识库按任务条件加载。

### 一之一、阶段必要性与交互授权正交

**“全自动 / 无人值守 / 不要打断 / 直接做完”只改变交互，不改变阶段。** 它取消的是逐步等待用户回答，不是故事开发、导演设计、评审或其他上游阶段。全自动的正确含义是 AI 把完整流程跑完，不是 AI 自行决定哪些流程可以省略。

- 故事种子、一句话创意、人物素材或不完整剧情，仍必须先完成 `story-developer`；没有完整故事包，不得直接进入 `drama-director`。交互模式由用户确认，无人值守模式由 AI 自决并记录。
- 无人值守时，关键问题由 AI 自答并记录假设、取舍、风险；`user_confirmation` 保持 `not_obtained`，不得伪装成用户确认。
- 角色图、设定图、场景图是视觉素材，不是故事方案；数量再多也不替代故事方向、人物关系、冲突设计与剧情结构。
- 导演收到只有一句话和角色素材时，先检查 `story/00-package.md` 或完整剧本；缺失就退回故事开发，不自行补写。

**流程执行记录（规则 D）**：故事阶段在 `story/00-package.md` 记录阶段是否触发、原因、输入素材、上游产物、实际 Skill、输出文件、决策依据与跳过依据；执行工程在 `task/common/decisions.jsonl` 追加重大取舍。最终文件存在，不等于对应阶段真的执行过；验收时先看路由记录，再看产物。

## 一、核心要求

1. 先确定完整创作单位。阶段模式用 reading plan 确定当下必需资料，用 reading page 续读原文。先完成全片音乐、剧情或多源动作分析与统一设计，再逐 Job 编译。旧工程的 v1 阅读合同保留到显式迁移。

2. 按阶段使用并保留**本创作单元的全部必要物料**的定位（文本、图、视频、音频、角色场景资产、知识库条目、历史上下文）。
3. 一开始掌握完整创作目标；仅在确需构建/执行时掌握实际引擎、工作流、槽位、时长、帧数、资源。已有工程可读取实际约束，纯设计/提示词不强制探测。
4. 先完成整个单元的理解、规划、设计与评审。
5. 完整产物形成后，再一次性生成全部执行任务。
6. 分割阶段只允许执行适配，不允许重新创作。
7. 整体设计与局部任务分别验收。
8. 各路线保留自己的专业知识、数据结构与执行方式——不把舞蹈流程套给短剧，也不把 15 秒套给整集。

权责边界不变：**脚本只检查结构与配置，艺术判断归 AI 与评审**。

## 一之二、执行能力事实与导演决策（Compiled Execution Context）

本节是 dance / drama / motion_transfer / galgame 四条路线共用的能力理解规则。技术字段结构只看 `references/compiled-execution-context.md`；本节只规定导演 AI 如何使用事实。

### 1. 快照何时读取

| 任务情况 | AI 的处理 |
|---|---|
| 已有工程，已固定引擎和实际工作流 | 只读采集当前工程快照，并在消费前 `revalidate()` |
| 新建工程，尚未产生实际工作流 | 先理解创作意图、抽取所需能力，再做任务能力匹配 |
| 只有图片/视频/歌词等设计素材，没有目标工程 | 不虚构执行能力，不探测引擎服务；先完成创作与能力需求 |
| 工程工作流尚未完成派生 | 只把候选方案标为待验证，不宣称已经可用 |

`compiled-execution-context/v1` 描述**当前工程事实**，不是包内默认模板的能力清单，也不是新建工程前的承诺。不能拿尚未创建的工作流冒充实际工程状态。

### 2. 四状态的导演行为

| 状态 | AI 必须做什么 |
|---|---|
| `available` | 可以考虑使用，但继续检查 `allowed` 与 `verification_level` |
| `available_after_derivation` | 先在工程副本完成派生，重新采集确认变为 `available` 后才可使用 |
| `unavailable` | 不再假设存在；重新设计实现方案，并说明画面损失 |
| `unknown` | 既不能当可用，也不能当不可用；先自行补事实、检查工程或重新采集 |

`unknown` 不是用户要处理的技术问题。AI 不得问用户“你有没有接好节点/槽位”，应先检查当前工程和可用派生方案。

### 3. `allowed` 独立判断

- `true`：政策许可已确认。
- `false`：政策明确禁止，技术上可用也不得采用。
- `null`：尚未得到明确许可，不能推断为 `true`。

`available + allowed=false` 与 `available + allowed=null` 都不能改写成 `unavailable`：前者是“能做但禁止”，后者是“能做但许可未确认”。禁止绕过政策，也禁止把政策问题伪装成技术缺失。

### 4. `verification_level` 不得夸大

| 等级 | 能证明什么 |
|---|---|
| `static_evidence` | 文件、节点、槽位、静态结构存在 |
| `runner_path_confirmed` | Runner 的输入映射与消费路径已核实 |
| `dry_run_confirmed` | 无模型执行或模拟提交通过 |
| `end_to_end_verified` | 有真实端到端执行证据 |

静态结构支持视频参考，不等于已经证明生成结果能复刻动作。对用户的承诺强度不得超过验证等级。

### 5. 工作流 scope 选择

> 每个 Segment、Scene、Job 必须使用自己实际对应的工作流事实。禁止把项目内不同工作流的能力取并集，禁止用其他工作流的可用性代替当前工作流的证据。

- Dance：每个 Segment 按实际工作流选择。
- Drama：每个 Job 按 Scene、Shot 与实际生成模式选择。
- Motion：每个迁移任务按源视频与目标执行工作流选择。

只有明确标为默认工作流、且该业务确实继承默认值时，才可使用默认 scope；无法唯一确定时返回 `unknown`。

### 6. 用户目标优先于技术实现

用户只表达想要的画面、动作、人物表现与镜头效果。AI 自行完成：动作/镜头/剪辑连续性分析、能力需求抽取、实现方式选择、必要的工作流派生、输入映射补全、能力复检、导演设计与执行配置对齐。

做不到时，必须说明实际画面损失；不得为了让工程通过检查而降低用户的创作要求。技术名、节点号、映射、槽位、Runner 路径和内部命令不进入用户选项。

### 7. 这不是新的创作门禁

快照只是事实输入，不是创作审批系统：

- 不要求 `snapshot PASS` 才能开始导演构思；
- 不允许脚本替代导演决定镜头和动作；
- 不允许能力不明就停止全部创作；
- 不允许静态检查不通过就强行改写导演设计。

脚本负责事实采集、验证、配置与执行；导演判断仍由 AI 完成。

## 二、四条执行路线与故事上游的完整创作单位

| 路线 | 完整创作单位 | 必要素材与适用知识（v2 分阶段读取；v1 旧合同） | 完整设计后拆分 |
|---|---|---|---|
| 故事开发（上游，非执行路线） | 一个完整故事 / 一季人物弧 / 一条完整互动路线 | 创意协议、叙事写作指南、用户全部输入、原文事实与改编授权 | 故事方案 → 小说章节 / 短剧剧本 / Galgame 节点文本计划 |
| 舞蹈 | 整支音乐作品 | 六大专业 Skill、动作库原文（阶段模式按需取原文并回查，v1 按原合同覆盖）、摄影库、全部图/视频/音频 | 全片母稿 → N 段 H3 提示词 |
| 短剧 | 完整一集 | 导演/剧本/角色/场景/摄影/连续性/提示词 Skill；全集剧本与全部资产 | 全集母稿 → N 个单窗任务（CF 约 15 秒；Tela 按 27.125 秒单窗或 windowed 窗口计划定） |
| 动作迁移 | N 个源视频组成的完整动作序列 | 反推/动作机制/迁移/摄影 Skill；全部 N 个源视频与目标素材 | N 份反推 → 完整迁移方案 → N 个迁移任务 |
| Galgame | 合理长度的完整剧情单元（章/弧） | 导演/剧本/资产/分支/视觉一致性/引擎 Skill；完整故事上下文与资产 | 剧情与资源设计（`story-master.json`，分支图内嵌）→ Scene / CG / 对白 / 分支任务 |

机器可读版本：`core/quality/route-units.json`（每条路线的 unit、必备 Skill、必备物料、必备设计产物、母稿路径、交付目录）。

## 三、creative_context_manifest（统一结构，按路线配置）

写进 `task/creative_context.json`；它是 AI 自己的上下文记录，不是开工许可证，也没有任何脚本按它签发创作许可。产物合同检查器（`tools/check_deliverables.py`）会读取它做对账：AI 自报的部分（看过、听过、读过）按哈希与登记核对，可确定的信息（素材路径、哈希）允许由脚本回写，AI 不重复维护。

```yaml
creative_context_manifest:
  route: dance | drama | motion_transfer | galgame
  unit: 本单元标识（整支曲 / 第几集 / 哪组源视频 / 哪一章）

  skills:      # 旧版全文记录示例。阶段来源和分页片段不能记作 read: full
    - skill_id: dance-director
      path: skills/dance-director/SKILL.md
      sha256: ...
      total_lines: ...
      read: full

  materials:   # 按路线配置；图要 inspected + what_i_saw，音频要 listened + what_i_heard
    images: [{path, sha256, inspected: true, what_i_saw: ...}]
    audio: {path, sha256, listened: true, what_i_heard: ...}
    script: {path, sha256}
    characters: []
    locations: []
    source_videos: [{path, sha256, inspected: true}]
    cuts_manifest: {path, sha256}
    lyrics: {path, sha256}
    lyric_analysis: {path, sha256}
    user_constraints: [{text, source: user_message}]

  execution:   # 唯一位置：顶层。engine / workflow(path+sha256) / capabilities 必须可核验
    engine: VERIFIED
    workflow: {path, sha256}
    capabilities: []

  design:      # 按 route-units.json 要求的产物
    art_direction: {path, sha256}
    dance_composition: {path, sha256}
    storyboard: {path, sha256}

  delivery:
    prompts: prompts/
    expected_count: 19
    version: ...
```

状态必须来自真实读取与检查记录：`LOADED_FULL` 要能和磁盘哈希、行数对上；`VISUALLY_INSPECTED` 要写清看见什么；`VERIFIED` 要指向实际工作流图。AI 不许自己勾选。

这些记录用于流程对账，**不是画面禁令**：用户要求放开创作（换景、加道具、加天体、改调色、加特效）就按用户意图执行，不拿记录或参考图去卡创作。

## 四、动作迁移：先全量反推，再整体迁移

动作迁移不是"先创作一套新内容"，而是**先把 N 个源视频完整反推，再把反推出的动作序列整体迁移到目标人物**。

- 禁止 `反推 Video1 → 迁移 Video1 → 反推 Video2`；必须先完成 N 份反推，再联合分析。
- 三层分工：**源视频反推**（原片做了什么）→ **全局迁移设计**（整套动作怎么落到目标人物）→ **执行提示词**（引擎逐段怎么跑）。三者不得互相充当权威源。
- 联合分析要建立完整动作时间线、跨视频连续动作、重复与变化、上一段出口与下一段入口、统一动作链与摄影关系；源视频本身没有连续关系时，按各自独立边界处理，不强行拼成一支舞。
- 引擎能力必须在设计之前确定：CF 的 `MiniMaxH3ReferenceToVideo` 有 `ref_videos.ref_video_0..2`，上游 `VHS_LoadVideo` 把视频解码成帧序列；默认工作流加载节点 `mode=4` bypass，必须在派生工作流启用、接线并验证后才算可用，不能在可用时误降级；Tela 有 `ref_video_N` 原生槽，一条 guide/任务即可，N 个任务逐个换 guide，不等于整个项目只能反推一条源视频。两者输入机制不同，不宣称完全等价。
- 产物分工：`references/`（源视频清单、目标人物映射、执行能力）· `reverse-engineering/`（逐视频反推报告）· `master/`（动作序列、迁移方案、连续性）· `prompts/`（迁移提示词）· `review/`（源动作忠实度、序列连续性）。

## 五、正式链（每条路线同构，内容按业务替换）

1. 注入（第二节 + 第三节）。
2. 本单元证据分析：舞蹈=音乐与歌词；短剧=剧情与人物弧；迁移=N 份反推；Galgame=故事与分支。
3. 本单元设计产物（每份都有 schema 与合同脚本，见 `route-units.json` 的 `plan_contracts`）：
   - 舞蹈 `task/art-direction.json`（导演构思：整支 MV 的视觉命题、镜头语法与剪辑语法）+ `task/dance-composition.json`（身体动作）+ `task/storyboard.json`（Shot Timeline）；
   - **舞蹈的动作与镜头是共同设计的**：编排与分镜在同一次推演里互相修改，不是「先编完舞再配摄像机」。**Shot Timeline 独立于 H3 Segment Timeline**：镜头是导演单位，一个生成段可以含一个或多个镜头，一个镜头可以跨过生成边界（`continued_from` / `continues_as`）；按生成段编译提示词时只做映射，不重新设计镜头。
   - 短剧 `task/drama/drama-plan.json`（drama-director-plan/v2）；
   - 迁移 `master/motion-sequence.json` + `master/transfer-plan.json`；
   - Galgame `task/galgame/story-master.json`（galgame-story-master/v1，分支图内嵌在 `route_graph`，不另立第二份分支表）。
4. 设计自检（建议）：跑 `dance-quality-system/check_composition.py` 或对应 schema 校验，把报告当事实清单；AI 判断后继续，**不需要 PASS 才写母稿**。
5. 母稿：在设计基础上一次性写完，属于同一支作品、同一套构思，不另起炉灶。舞蹈路线的母稿与分段提示词由 AI 做**整合写作**（把动作、音乐、人物、环境、摄影融合成连贯表达），不是把 `dance-composition.json` 的条目原文机械拼接；短剧路线的母稿直接读取 `drama-plan.json` 编译，不等待 approved。
6. 拆分执行任务：以时间与格式适配为主，继承上一段出口、下一段入口；舞蹈分段允许为动作清晰、H3 可执行性和段间衔接做合理的表达与局部适配，整支舞的构思不变。
7. 双检（互不阻断）：结构/格式（`final_format.py` 报告段数、段号、时长、版本是否一致）+ 独立评审（艺术、机制、连续性、参考保真，只给建议）。
8. 执行；执行失败单独记录，不许拿 `BUILD OK` 反证内容质量。

## 六、批量完整性（防新旧混版）

母稿与每份执行产物都带同一个 `version:`；段数、段号、时长必须与切片/镜头表一致；任一缺失或漏写，`tools/final_format.py` 报出位置，由 AI 修正后继续，**不判定整批作品失败**。

## 七、三个阶段，不再有创作前置门

1. **创作**：完整注入 → 证据分析 → 设计 → 母稿 → 拆分。全程不跑脚本、不等 PASS；设计好坏由导演判断。
2. **阶段门禁**：设计产物写完跑 `python scripts/h3av.py check --stage design`，全部产物写完跑 `--stage prompts`；合同层查存在/数量/命名，格式层查 JSON、字段族、段号、时间码、标签、命名与版本一致性；BLOCKED 按每条 ERROR 的 Path/Reason/Action 修，PASS 才算阶段完成，不评价内容。
3. **执行**：真正提交生成前由 `runner/run_all.py --check` 检查工作流、输入槽、文件、模型与硬件；缺条件就反馈，不回头修改导演创作。

`CONTRACT_PASS`、`DESIGN-CONTRACT-PASS`、`CONTEXT-READY`、`REVIEW_APPROVED` 不再是流水线门槛；如果某份旧工程仍生成这些状态，只当历史记录，不影响继续创作。

