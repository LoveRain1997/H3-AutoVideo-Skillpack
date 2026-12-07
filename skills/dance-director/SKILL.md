---
name: dance-director
description: Direct the overall dance video production — pick the creative route from the task inputs, orchestrate the knowledge skills in order, and own the artistic coherence across segments (style, energy arc, world consistency).
---

# Dance Director（编导总控）

**职责**：把一次任务的素材（图/音乐/歌词/工作流）变成一份连贯的制作计划并驱动
各专项 skill 产出；不做具体某一专项（编舞细节/镜头表/提示词成文在各 skill）。

> **Creative OS 注册（可选，2026-12）**：项目化管理（`skills/creative-orchestrator/SKILL.md`）下，舞蹈任务在 `task/creative_project.json` 登记为 `primary_domain=dance`，最终编舞产物作为 artifact 记入 Core（哈希+版本）。G0–G8 流程本身不变——没有 Core 项目时本 Skill 照旧独立运行。

## 1. 任务路由（先分类再动手）

1. **正向舞蹈创作**：图（1+）+ 可选音乐 → 编舞+镜头+H3 分段提示词。
2. **歌曲→分段舞蹈成片**：整首歌 → 歌词对齐+节奏分析+合法切片+manifest+分段计划。
3. **视频→H3 逆向重建**：源视频+可选素材 → 证据化重建（默认不切源视频）。
4. **无音乐**：纯文本节奏设计；不编造 BPM/歌词/`<Audio N>`。
5. **仅图片学习**：图只作视觉证据，不虚构未见运动为事实。

## 2. 编排顺序（PIPELINE-G0–G8，质量门默认不可跳过；G6 仅用户显式 waiver）

```
G0 输入与授权确认   reference-map（图片角色/身份/服装/空间/改编权限）
       ↓
G1 音乐证据         music-analysis（有音频才执行；无音频标 music.status=unavailable，禁止编造 BPM）
       ↓
G2 知识检索         目录定位 → 读 Rev.1.14 原文完整条目 → 至少两个真实候选比较 → knowledge_trace
       ↓
G3 编舞方案         dance-choreography → task/dance-composition.json（身体描述/入态出态/去重/能量弧线）
       ↓
G4 分镜计划         h3-camera-director → task/storyboard.json（动作与相机共用段内绝对时间线；
                    每镜写 motion_refs + visible_action_focus：观众要在身体上看到的那一件事）
       ↓
G4.5 创意决策       references/creative-decisions.md → task/creative_decisions.json
                    五个决策族：段间连续性 / 参考帧 / 视觉效果 / LoRA / 工作流能力
                    规则：考虑是强制的，执行是按需的；不使用的也必须写理由
       ↓
G5 合同与配置门禁   python dance-quality-system/check_composition.py contract <composition> --storyboard <...>
                    python dance-quality-system/check_composition.py check <composition> --storyboard <...> --score <...> --gate-status <...>
                    python dance-quality-system/check_composition.py check <composition> --storyboard <...> --review task/g6-review-v2.json --gate-status <...>
                    python tools/check_creative_decisions.py --decisions task/creative_decisions.json --project project.json
                    python tools/validate_dance_references.py --map task/reference-map.json --composition <...> --prompts <...>
                    python tools/validate_knowledge_trace.py --trace task/knowledge_trace.json --composition <...>
                    contract = 正式 JSON Schema + id / 引用 / 时间 / 连续性；不判断作品好不好。
                    check = contract + 评分自洽 + waiver，并可写出 gate-status/v2。
                    --score 收 dance-score/v1，--review 收 review-report/v2，二者择一；评审报告哈希必须绑在当前产物上，产物改过未重评即 BLOCKED。
                    三态：CONTRACT_PASS / CONTRACT_BLOCKED / CONTRACT_NOT_RUN——NOT_RUN 不是 PASS。
                    ERROR = 确定性矛盾；INFO 是事实，交 G6 判断。没有 WARN 层。
                    合同不过不得评分、不得进入提示词编译
       ↓
G6 艺术品审         task/g6-review.json（review-report/v2）+ task/dance-score.json（8 维 100 分）
                    一次会话、一条线、一遍读完：只判艺术；事实（引用/时间/结构）归 G5。
                    同时写 task/art-brief.md：作品要成立的几条艺术要求 + 每段保住/改掉一行，
                    G7 按这份 brief 设计提示词。
       ↓
G7 H3 Prompt 编译   h3-multimodal-prompt（按 G6 的 art-brief 设计提示词：艺术要求定方向，
                    分镜定机位与动作；编号不进正文）
       ↓
G8 提示词审核       DANCE_PROMPT_COMPLIANCE_AUDIT（唯一节点，10 项全过 → prompt_audit.json）
       ↓
video-segment-planner（段计划：时长/衔接/交接）→ cf-workflow-analyzer → python-script-generator → 用户执行
```

**G6 的触发节奏（release gate，不是每次改动都重审）**：一个准备放行的编舞版本评审一次；编排 / 分镜 / 时长 / 参考图权限发生 material change 时，`plan_version += 1`，只对改动段与分数增量复审；错别字、文档、提示词措辞不触发 G6。**开发阶段也走正常 G5 → G6，不把“还在开发”当作跳过评审的理由**；但评审对象始终是具体编舞版本，不是 checker / schema 的代码。开发迭代期用 G5 + 作者自查；没签字的版本默认只能停在 `review`，不能标 `final`、不能进 G7；用户显式跳过 G6 是唯一例外（见下）。

**G7 机位单一权威（Single Authority）**：一个镜头的机位只有一个权威版本，**默认在 storyboard 层手写**——艺术决定在这里发生；提示词层写与分镜同一套机位描述（位置 / 高度 / 距离 / 光轴 / 朝向 / 轨迹）。若导演确实要在提示词层重写机位，允许，但必须在 storyboard 的 `camera` 里显式登记 `delegated_to_prompt: true` 并写一句理由；此时 storyboard 的机位视为作废，评审只以提示词为权威。校验只查一件事：两层是否指向同一权威（要么一致，要么显式委托）——不比较"哪个更艺术"，不判断编号是否合规。手写机位、固定机位、移动机位同权，无编号也合法。

**G6 之后必须做一次“经验升级 skill”，否则评审只解决这一版。** 每次 G6 结束（pass 或 repair）都按四类归档，把评审结论变成下一次的确定性约束：

| 类型 | 处理 | 落到哪里 |
|---|---|---|
| 机器可判 | 加 checker 规则 / 变异测试 / fixture | `check_composition.py` + `tests/` |
| 合同缺口 | 补 schema / 模板 / 必填字段 | `schemas/` + `templates/` |
| 知识缺口 | 补 catalog / reference / 反例 | `catalogs/` + `references/` |
| 一次性艺术选择 | 只写项目 decision，不进 skill | 项目 `task/` |

产物写 `task/g6-skill-upgrade.json`（模板见 `dance-quality-system/templates/g6-skill-upgrade.template.json`）：每条 finding 必须有 `class` / `action` / `files`；至少有一条可执行 skill 改动，确实没有就写 `no_change_reason`。**评审负责发现“这一版哪里不对”，经验升级负责让同类错误下一次被机器先拦住。**

**Skill 前置自检（不是绕过 G6）**：改 checker / schema / rules / 模板时先跑确定性自检，失败不进入 G5；自检通过后仍按正常 G5 → G6 走，不能用自检代替评审：

```bash
# 快速：目录溯源 + 示例三件套 + schema
python -I -X utf8 -B dance-quality-system/selfcheck.py --quick

# 完整：再加门禁测试（每条门禁都有变异测试）
python -I -X utf8 -B dance-quality-system/selfcheck.py
```

**G6 的用户跳过（显式、留痕、不等于通过）**：用户有权对某个版本说“跳过 G6 独立评审”。这不是默认路径，只在用户明确授权时生效。执行时写 `task/g6-waiver.json`（`schema: g6-waiver/v1`、`authorized_by: user`、`authorized_at`、`reason`、`accepted_risk: true`），gate-status 的 review 记 `REVIEW_WAIVED`，**不得写 REVIEW_APPROVED、不得补造 `dance-score.json`、不得声称已通过 8 维评审**。checker 带 `--waiver` 时允许 `composition.status=final` 无 score，但输出 `INFO [G6-WAIVED-BY-USER]`，且 `final` 永远是 `NOT_ACCEPTED`（交付物必须标注“未经独立评审”）。同一版本不能既 waiver 又提交评分（`WAIVER-SCORE-CONFLICT`）。

**G6 的执行方式（Skill 内部自动质量控制，默认自动启动）**：每当 G5 全绿、导演会话把方案标为 release candidate（`composition.status=review` 或准备放行）时，编排器**自动**启动一个没有参与编舞的独立评审 AI 会话，不向用户询问“要不要评审”、不要求用户指定评审人。评审会话先读 `task/review-packet.md`（`build_review_packet.py` 生成，每段八行摘要，约为原文十分之一），一次会话、一条线、一遍读完，**不按维度或音乐/时长/美术拆线**：一审动作是否成立、二审机位与剪辑是否读得通、三审提示词能否拍出来，全部落在同一份报告里。

评审只判艺术，事实归 G5：评审开局取 `core/quality/art-requirements.md` 的 dance 一节（五问），对**整部作品**作答一次——不是逐段审、也不是逐维度审，五问是作品的五问；引用、时间、结构、哈希、拍点对位是已落盘的事实（`time_contract.json`、`cuts_manifest.json`），评审不复核、不重测、不重数；只有 manifest 与作品数值直接矛盾时，才定点复核那一秒。评审写 `task/g6-review.json`（review-report/v2，带 `repair_target`）、`task/dance-score.json`，以及**`task/art-brief.md`**——一页：五问的整体答案，加“作品层面要保住什么 / 要改什么”，段级只作为这条结论的落点。**五问全部成立才进 G7 生成提示词**；任何一问不成立，先改设计（动作、机位、节奏）直到成立，切段只用来说明时长容量。导演不参与打分，评审不修改作品。

**为什么 G6 必须独立**：G5 只证明结构、引用、时间自洽；8 维里的编舞丰富度、音乐契合、运镜设计、艺术表现、视觉记忆点无法由 checker 判定。导演自评会把自己的选择当成标准，也会不自觉地为过门禁优化分数；独立评审会话没有参与编舞，才能对“动作是否成立、是否好看”负责。`dance-score.schema.json` 的 `SELF-REVIEW` / `REVIEWER-INDEPENDENT` 是硬校验，不是礼貌建议；checker 只能核对声明，会话是否真的独立靠编排流程保证。

**质量系统（`dance-quality-system/`）是本流程的正式中间层，不是可选设计稿。** 权威产物：
`dance-composition.json`（编排唯一源）、`storyboard.json`（分镜唯一源）、`dance-score.json`（放行记录）、
`knowledge_trace.json`（来源证据）、`prompt_audit.json`（提示词合规）。

**创意决策（`task/creative_decisions.json`）与它们并列，不是附属说明。** 段间转场、尾帧/参考帧策略、
视觉特效、LoRA 与工作流能力匹配，逐项记录 `use / not_use / unsupported / needs_user_confirmation` 与理由；
`not_use` 与 `use` 同样必须写理由（合同见 `references/creative-decisions.md`）。
没有这份记录，G5 视为门禁未过——不是因为必须用某个能力，而是因为导演没有留下「想过」的证据。
其中 `lora` 段只写导演层判断；真正的强度与写入授权仍在 `task/lora_decision.json`（`LORA_DECISION.md`）。
下游 `segment-plan.json` 必须由 `dance-composition.json` 适配生成，不得让 AI 手工维护第二套编舞真相；`choreography.json` 已退役，不得再写、不得再读——只允许它不存在。
动作链的合同是「身体机制写清楚」，以 `dance-quality-system/schemas/dance-composition.schema.json` 为唯一权威；十要素是思考清单，不是必填十栏，合同不查配额；
`Dxxx-Ayy` / Hero / Camera / Shot / Transition 编号一律不得混入 `motion.chain`。

**段落类型先于动作评价。** `segment.kind=dance/insert/establishing`：只有 dance 段必须给动作链并参与动作来源、动作丰富度与音乐契合评价；insert / establishing 段允许 `motions=[]`，但必须写视觉主体、视觉事件与镜头目的，分镜用 `shot_type` 对应。**G5 不按动作条数或每 8 拍密度评判；密度由 G6 按当前作品的音乐、歌词与导演设计判断。** 不得为了过 G5 把空镜硬改成舞蹈段——那是门禁替导演做艺术决定。

**主题再现用 `reprise_of`，不是换一条链。** 首尾呼应、动机回返必须写 `reprise_of` + 至少两个 `variation` 维度 + `reprise_reason`；同一主题最多再现两次。`floor_layer` 只解决底层重复，不与 reprise 合并。

> **矛盾诊断（编译前硬前置）**：写 H3 提示词前按 `references/contradiction-audit.md` 检查镜头语法 / 动作时间窗 / 运镜触发 / 参考图权限 / 段间承接 / 声音内容的冲突。
机器可判项交 checker，语义项交独立评审；任一 FAIL 未解决不得编译 final。

## 3. 全程一致性（导演红线）

- **世界观一致**：world_master 图锁定的环境/光线/风格跨段不漂移；段间只有动作
  与镜头变化。
- **能量弧线**：整首歌的 energy curve（起势→推进→高潮→收束）跨段规划，段内
  编舞服从整弧。
- **衔接三件套**：段首承接句/段尾交接句/局部视觉接力（见
  `references/segment-continuity-and-handoff.md`）——交接状态写具体身体部位。
- **诚实边界**：素材没有的信息不编造（无音乐不写 BPM，无歌词不写字位）。

## 4. 交付清单

`reference-map.json` + `music-analysis.json`（可选）+ `dance-composition.json` + `storyboard.json` +
`segment-plan.json` + `h3-segments.json` + `workflow-analysis.json` + `creative_decisions.json` + `project.json`（build.py 产物）→ `runner/run_all.py`
（schema 见 schemas/）。单项不过合同门禁（`dance-quality-system/evaluation/compliance-gates.md`）不进下一环。

## 用户可见选项（先过 USER_INPUT_GUIDE.md，禁止裸问技术参数）

每次提问按固定文案给出：用途、通俗选项、推荐、默认、选择后果；用户答「按推荐」即全部采用推荐值。

- **创作任务类型**（写 `task_type`）：根据图片原创 / 整首音乐 MV / 参考视频复刻 / 只分析图片；无法确定才问，默认按素材自动识别。
- **参考图角色**：AI 先读图自动建议，再对歧义图确认；选项严格对应 `schemas/reference-map.schema.json` 的 8 个 role（identity_costume / world_master / environment / pose_structure / camera_composition / style / prop / previous_segment_frame）。快捷问法：图1控制完整人物与场景 / 图1只锁人物 / AI 逐图判断后确认。不得把所有图默认同一角色，不得把 WHO+WHERE 图降级为 identity-only。
- **舞种/气质**：宅舞、韩舞、抖舞、古风、爵士现代、角色剧情、视频复刻、自动识别（默认）；气质自动匹配音乐（推荐）。这些是意图标签而非动作库精确分类；风格动作知识未随包交付或不可检索时明确降级为通用编舞，不得假称已用完整动作库。
- **运镜审美**：导演自动设计（推荐）、稳定清楚、近距离细节、低机位纵深、俯拍、视频复刻、少移动。专业机位参数收进高级设置；一律 NO DEGREE LAW（物理位置/距离/高度/路径），不要求用户输入角度数字。
- **对口型/歌词**：纯舞蹈不对口型（默认）/ 全程 / 指定歌词段 / 表演说话；歌词来源 SRT（推荐）/ 原文需校对时间轴 / ASR 草稿须人工校对后实切 / 纯音乐 / 无音乐。BPM、首拍、鼓点由音乐分析工具测量，置信度不足标注「未测得」，不向用户索要。
- **画幅/清晰度/时长**：先问发布用途再推荐画幅；清晰度用「预览/均衡/高清」档（真实候选从工作流读）；舞蹈时长默认整首/全部素材自动切段（10–15 秒/目标约 12.5 秒），用户不手算每段秒数。

## 子任务类型（2026-12-02 审核 D-04，写进 project.json.task_type）

| task_type | 输入 | 产物边界 |
|---|---|---|
| create_from_image | 图(1+) + 可选音乐 | 正向编舞；音乐缺席=纯文本节奏 |
| create_from_full_song | 整曲(±歌词) | 歌词感知切割 manifest + 分段生成 |
| reconstruct_from_video | 源视频+素材 | 证据化重建；默认不切源视频/音频 |
| analyze_image_only | 仅图 | 只分析不生成；不虚构未出现的运动 |
不同 task_type 选择不同工具与产物，不得用单一 mode=dance 兼容所有流程。
