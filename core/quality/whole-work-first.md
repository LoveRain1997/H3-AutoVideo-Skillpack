# Full Context Injection + Whole-Unit Creation（完整上下文注入与整体创作）

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

适用四条路线（dance / drama / motion_transfer / galgame）。优先级高于各业务内部流程；任何分段写作都不得绕过。

## 一、核心要求

1. 创作前直接注入**本路线完整有效 Skills**（读原文，不读 README、目录或前几十行）。
2. 同时注入**本创作单元的全部必要物料**（文本、图、视频、音频、角色场景资产、知识库条目、历史上下文）。
3. 一开始就让 AI 掌握完整创作目标与最终执行环境（引擎、工作流、槽位、时长、帧数、资源）。
4. 先完成整个单元的理解、规划、设计与评审。
5. 完整产物形成后，再一次性生成全部执行任务。
6. 分割阶段只允许执行适配，不允许重新创作。
7. 整体设计与局部任务分别验收。
8. 各路线保留自己的专业知识、数据结构与执行方式——不把舞蹈流程套给短剧，也不把 15 秒套给整集。

权责边界不变：**脚本只检查结构与配置，艺术判断归 AI 与评审**。

## 二、四条路线的完整创作单位

| 路线 | 完整创作单位 | 必须一次性注入 | 完整设计后拆分 |
|---|---|---|---|
| 舞蹈 | 整支音乐作品 | 六大专业 Skill、动作库完整原文（全部章节，不以目录/摘要替代）、摄影库、全部图/视频/音频 | 全片母稿 → N 段 H3 提示词 |
| 短剧 | 完整一集 | 导演/剧本/角色/场景/摄影/连续性/提示词 Skill；全集剧本与全部资产 | 全集母稿 → N 个约 15 秒任务（按实际镜头长度定） |
| 动作迁移 | N 个源视频组成的完整动作序列 | 反推/动作机制/迁移/摄影 Skill；全部 N 个源视频与目标素材 | N 份反推 → 完整迁移方案 → N 个迁移任务 |
| Galgame | 合理长度的完整剧情单元（章/弧） | 导演/剧本/资产/分支/视觉一致性/引擎 Skill；完整故事上下文与资产 | 剧情与资源设计（`story-master.json`，分支图内嵌）→ Scene / CG / 对白 / 分支任务 |

机器可读版本：`core/quality/route-units.json`（每条路线的 unit、必备 Skill、必备物料、必备设计产物、母稿路径、交付目录）。

## 三、creative_context_manifest（统一结构，按路线配置）

写进 `task/creative_context.json`，由 `tools/gate.py` 按 `route-units.json` 对账。

```yaml
creative_context_manifest:
  route: dance | drama | motion_transfer | galgame
  unit: 本单元标识（整支曲 / 第几集 / 哪组源视频 / 哪一章）

  skills:      # 唯一形态：列表。每条都要 read: full，并给 skill_id + path + sha256 + total_lines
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

  gate:
    contract: {status: CONTRACT_PASS, file}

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
- 引擎能力必须在设计之前确定：CF 的 `MiniMaxH3ReferenceToVideo` 没有视频输入槽，只能外部反推 + 关键帧 + 文字重构，**不宣称无损 guide 迁移**；Tela 有 guide 槽，一条 guide/任务即可，N 个任务逐个换 guide，不等于整个项目只能反推一条源视频。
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
4. 合同检查：`CONTRACT_PASS` 才继续；`BLOCKED` / `NOT_RUN` 一律停。
5. 母稿：在已通过的设计上一次性写完，属于同一支作品、同一套构思，不另起炉灶。舞蹈路线的母稿与分段提示词由 AI 做**整合写作**（把动作、音乐、人物、环境、摄影融合成连贯表达），不是把 `dance-composition.json` 的条目原文机械拼接；短剧路线的母稿仍按 approved `drama-plan.json` 编译。
6. 拆分执行任务：以时间与格式适配为主，继承上一段出口、下一段入口；舞蹈分段允许为动作清晰、H3 可执行性和段间衔接做合理的表达与局部适配，整支舞的构思不变。
7. 双验收：结构（`final_format.py`）+ 独立评审（艺术、机制、连续性、参考保真）。
8. 执行；执行失败单独记录，不许拿 `BUILD OK` 反证内容质量。

## 六、批量完整性（防新旧混版）

母稿与每份执行产物都带同一个 `version:`；段数、段号、时长必须与切片/镜头表一致；任一缺失或漏写，整批 `INCOMPLETE`，不许验收。`tools/final_format.py` 负责这道门。

## 七、四道门（两条创作阶段门 + 合同门 + 批次门）

**门禁顺序不可颠倒**：输入门在设计之前跑，**不得要求设计产物存在**；设计门在整体设计之后跑。拆成两阶段是为了消除"先过输入门才能设计、输入门却要求设计已存在"的循环依赖。

| 门 | 命令 | 什么时候跑 | 卡什么 |
|---|---|---|---|
| `CONTEXT-READY` | `python tools/gate.py <项目根> --phase context` | **设计之前** | 本路线 Skill 是否全文读过（行数+哈希）、物料是否真看真听、用户约束与执行能力是否在案；**不检查设计产物与合同** |
| `DESIGN-CONTRACT-PASS` | `python tools/gate.py <项目根> --phase design` | 整体设计完成后 | 上述全部证据 + 设计产物 path/sha256 + `gate.contract=CONTRACT_PASS`；非 PASS 不出母稿 |
| `CONTRACT_BLOCKED` / `NOT_RUN` | `dance-quality-system/check_composition.py contract` / `tools/gate.py check` / `tools/final_format.py check` / `tools/final_format.py check --plan` | 设计门后、母稿前 | 编舞与分镜 / 短剧计划 / 故事母版 / 动作序列与迁移方案的结构契约；只判结构，不判艺术 |
| `PROMPT-BATCH FAIL` | `tools/final_format.py` | 全部执行产物写出后 | 段数、段号、时长、版本一致；不许混版 |

