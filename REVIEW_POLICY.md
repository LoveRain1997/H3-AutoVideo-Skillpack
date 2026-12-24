# 评审与校验的定位

机械合同由程序校验，创作与语义由主窗口及独立审稿人负责。授权、来源、实际绑定、审核覆盖和真实交付证据按合同阻断。审美建议由用户决定，不转成程序配额。

## 三类检查与阻断边界

| 检查 | 负责者 | 结果用途 |
|---|---|---|
| 合同检查 | Python 脚本（`h3av check` / Runner） | 只查结构、字段、哈希、引用、产物存在性、时间轴与产物合同事实；事实不成立按合同阻断 |
| 独立艺术总监评审 | 宿主原生独立子代理或独立会话 | 一次获得完整创作上下文，独立判断创意、叙事、人物、台词、表演、导演、分镜、动作/编舞、剪辑、声音与 H3 提示词是否优秀、是否对齐；以六栏艺术结论返回，只有 BLOCKER / MAJOR 阻断。不看图，不检查任何机器合同字段；范围与证据见 `core/quality/art-director-review.md`、`core/quality/prompt-self-audit.md` |
| 成片艺术评审（需单独授权看图） | 评审 AI | 只在用户明确授权查看视觉产物时评价实际画面、表演与声音完成度；不能由纯文字评审冒充已验证 |

## 独立艺术总监职责边界

1. **AI 只判艺术**：独立子代理是 AI 艺术总监 / 艺术评论家，不是第二个 CLI 校验器。它判断作品是否优秀，不检查 JSON、Markdown、文件路径、SHA256、Picture/图片编号、Schema、资产绑定、时间轴、依赖、Build、Preflight、CLI、审核签名或回执结构。
2. **审核完整创作链**：审核对象包括创意、剧本、人物、台词、表演、导演、分镜、动作/编舞、剪辑、声音和 H3 提示词；不能只审最后一段 H3 正文，也不能只检查“有没有写”而不判断写出来的内容是否成立。
3. **真正独立**：不接受主导演自述为正确答案，允许否定主导演方案，允许结论“整体已经很好，无需修改”；不强求固定镜头数、风格或动作模板。一次任务尽量完成完整判断，只对实质变化做增量复审。
4. **机器与艺术分开**：Python / CLI 只做解析、提取、编译、哈希、合同与执行事实校验，返回数据、状态、错误、路径和执行计划；不得在 Python 中维护艺术标准、编舞模板、构图规则或审核评语。评审标准只来自 `core/quality/art-director-review.md` 及其结构化数据。
5. **模型政策**：正常生产链只允许当前宿主原生独立子代理或独立会话；禁止自动调用 Claude / GLM 等外部 AI CLI、禁止探测其他模型、禁止 Python 自动选择外部模型。用户明确授权的外部实验单独执行，不进入正常生产链。
6. **诚实状态**：无法使用独立评审时记录 `NOT_RUN` 或 `UNVERIFIED`，不得伪造 PASS，也不得用 `SELF_REVIEW` 冒充独立评审。审核证据、哈希与签名验证保留。

**短剧与舞蹈/MV 的真实视觉分镜属于产物合同事实，不属于作品艺术评审。** 舞蹈/MV 的视觉分镜设计为正式必做阶段（不设固定镜数），`task/storyboard-preview.json` 缺失、未覆盖当前 `project.json` 全部计划镜头/声明的动作时刻、存在占位图/缺镜/过期/机器检查未通过时，按合同阻断 build/preflight/Runner；阻断依据是可验证的产物合同，不是“构图不够漂亮”。分镜静帧是否作为 H3 参考由独立的 `keyframe_shots` 决定，不改变覆盖要求。预演不合格应修改提示词或重新预演，艺术判断本身不单独阻断。分镜静帧的视觉层级、纵深尺度、光影、动作因果、状态连续性与“能否作为 H3 起点”的导演质量，用户可随时查看并在需要时提出局部返修，但查看和人工确认不是自动推进的等待条件；禁止独立提示词审稿人看图，不另设独立评审或新门禁。完整预演配方见 `IMAGE_GEN.md`，执行范围见 `AGENT_ROUTE_GUIDE.md`。`task/prompt-review-request.md`、`task/review-request.md` 等产物所有权见 `deliverables.md`。

## 三条边界

1. **创作阶段**：完整读 Skill 与知识、构思、推演、写作。脚本不参与，不等任何 `READY` / `PASS`；计划、编舞、分镜、台词是否成立，由导演与评审判断。
2. **产物形成后**：统一入口 `python scripts/h3av.py check` 调度格式层（`final_format.py`，查 JSON、字段族、编号、时间码、标签、命名与版本一致性）与合同层（`check_deliverables.py`，查产物存在/数量/schema/引用/新鲜度/禁用），按文件与字段位置报告；**格式层单独 PASS 不等于阶段 PASS**。`N_*` / `NOTE` 是语义或来源提醒，不阻断。
3. **实际执行时**：`runner/run_all.py --check` 检查工作流、输入槽、文件、模型与硬件；条件不足原样反馈，不回头修改导演创作。

## 两种能力边界（写进 Skill，不写成脚本拦截）

- **单次生成上限由已锁定引擎决定。** ComfyUI 当前打包工作流每 Job ≤15 秒；Tela `single_pass` ≤651 帧（约 27.125 秒/24fps）；Tela 更长的不中断镜头在同一 Job 内声明 `render_strategy=windowed_long_video`，单 Job 可任意长，当前工程防呆上限 600 秒。`final_format.py` 通过 `tools/engine_limits.py` 读取工程引擎，超过对应上限直接报 `E_DURATION_LIMIT`（阻断），不再用统一的 15 秒口径截断 Tela。
- **“一镜到底”不是默认写法，而是接缝手段之一。** 普通接缝用前段早期普通参考图 + 剪辑设计；只有超过引擎单窗上限且明确要求同一不中断镜头时，ComfyUI 才拆 Job 并真实接通 `MiniMaxH3AddGuide`，Tela 才在同一 Job 内走 `windowed_long_video`。脚本不替导演选择接缝方式，但必须核对声明的执行路径与真实能力一致。

## 格式检查

真实调用链分两条，别混：

- **构建期**：`templates/build.py`（末尾）→ `tools/final_format.py` → 若存在 `project.json` 与短剧计划 → `tools/h3_rules/drama.py`。**`build.py` 不直接调用 `drama.py`**；`drama.py` 退出码 0 时 `final_format.py` 记 `h3-drama OK`，非零才转成失败。舞蹈 / 运动迁移走 `segNN.md` 时不跑 drama 审计。
- **手动自查**：AI 一律走 `python scripts/h3av.py check`；`python tools/gate.py <项目根>`（无 `--stage`）仅供人类兼容。模块内的 check_stage、build_project、run_project 供 CLI 与阶段推进直接调用。无阶段命令只是 `final_format.py` 的包装（不签发通过、不写状态文件），短剧同样会走到 `drama.py`。

注意 `drama.py` 读的是 `project.json` 里的提示词，不是 `prompts/jobNN.md`：改了 Markdown 还没重新构建时，手动审计到的是上一次构建的正文。

### 门禁不 fail-open

- 适用范围成立、但校验器文件缺失 → `E_RULE_MODULE_MISSING` 构建失败，不再静默 `SKIP`。`h3-craft` / `h3-contracts` / `h3-drama` 都是这样。
- `build.py` 末尾必跑 `final_format.py`：缺这个脚本、或缺提示词目录，都直接失败，不生成可运行工程。
- “不适用”才允许跳过，比如舞蹈交付没有 job 提示词时跳过 `h3-drama`、没有 `reference-registry.json` 时跳过 image-engine 提醒。

### 连续性能力必须分层说证据

- `available=true` 至少要落到 `evidence_level=wired_in_graph`（节点真接到输出）或 `template_slot`（模板真有这个槽）。
- ComfyUI 出现 `*Continuation*` 类节点但没接线 → `node_present_unwired`，算不可用。
- Tela 只看模板输入表：Runner 认键但模板没预置槽 → `runner_accepts_only`，算不可用。
- 只有 CLI 参数支持、没有工作流级证据 → `interface_only`，不参与可用判定。

### AddGuide 与接线分开判

- `addguide_wiring_errors()` 管“工作流接通没有”；`addguide_policy_errors()` 管“合同允不允许”。
- 政策合同（ComfyUI AddGuide）：写了 `addguide` 必须写 `shot_id`、同 `shot_id` 各段 `seconds` 之和超过 ComfyUI 单窗 15 秒、`video_ref` 指向的上一段必须存在且同 `shot_id`。缺一条就构建失败。Tela 超过 `single_pass` 时不走 AddGuide，按 `windowed_long_video` 校验窗口数与提示词块数。

### 任务骨架 --fix 留底

- `tools/verify_task_scaffold.py --fix` 覆盖任务文件前先写 `.scaffold_backup/<文件名>.<时间戳>`；没有备份的 `--fix` 不再允许。
- 提示词命名跟 `task/build-config.json` 的 `scenes.prompt_file` 走：短剧 `jobNN.md` 不会再被写死的 `segNN.md` 误报。

只判断“不看内容也能判”的事：

- 文件编号齐全、顺序正确，与计划数量一致（dance / motion 是 `prompts/segNN.md`，drama 是 `prompts/jobNN.md`）
- 每条时长、版本号与计划一致
- 字段族正确（Ref2VA 六段顺序 / 其他模式 integrated 三字段）
- 时间码单一格式、不越界
- 标签有角色、不重复
- 正文无设计编号残留
- 图片带 engine 与 sha256（缺失只提示）
- 短剧：`project.json` 的段 id 必须覆盖计划里的 job id（缺段/重复段直接报 `E_SEGMENT_ID_*`，不按数组位置猜）

`entry/outgoing`、句数预算、台词逐字、交接锚点、风格词、镜头几何、圈数、音频来源等语义项，一律只报 `N_*` / `W_*`，交 AI 与独立评审。

## note 的权限

- `N_*` 是**审计线索**，不是返修命令。AI 可以逐条解释为什么不采纳；不必为了清零而改稿。
- 为了清零而机械复制交接锚点，会制造重复句和多余动作约束，比留着 note 更伤提示词。
- 名字也要说清楚：`N_HANDOFF_IN/OUT` 只表示“计划里的锚点原文没在正文找到”，不表示“状态没接住”；台词逐字、保留标签等 note 同理，都只是确定性比对结果。语义是否成立由独立评审与出片对比判断。
- 只有 `E_*` 进门禁；note 数量从来不作为退回重做的理由。

**两种结果**：`FORMAT_OK` = 无格式错误；`FORMAT_ISSUES` = 有 JSON/字段/编号/时间码等格式错误，按位置修。**无阶段命令不写任何状态文件，不产生 PASS/BLOCKED/INCOMPLETE，不检查批准与能力状态。**

**明确不判**：镜头好不好看、光线是否符合美术基调、台词是否在交代环境、动作是否够密、评审分数高低。

## 产物合同层

格式层之外另有一层**产物合同检查**，两者分开、不混装。**两层都由统一入口 `scripts/h3av.py` 调度**——这是 AI / Skill 唯一认识的公开 CLI：

| 层 | 调度 | 管什么 | 状态文件 |
|---|---|---|---|
| 格式层 | `python scripts/h3av.py check --stage prompts/build/preflight/final` → 内部 `final_format.py` | JSON/字段族/编号/时间码/标签/命名/版本 | 不写 |
| 合同层 | `python scripts/h3av.py check --stage design/prompts/build/preflight/final` → 内部 `check_deliverables.py` | 本路线该产出的文件在不在、数量对不对、schema 合不合规、引用断没断、派生物过没过期、有没有禁用文件；`final` 还要求 `task/reviews/receipt.json` 或用户明确 `skip.json` | `task/gate-status.json`（gate-status/v2，唯一持久化机器记录） |

统一入口的四条纪律：

1. **`h3av.py` 是唯一公开入口**：AI 只用 `inspect`（读状态，自动识别路线与阶段）/ `check`（当前阶段全部门禁）/ `build`（prompts 门禁通过后才编译）/ `run`（preflight 门禁通过后才执行）。`gate.py`、`final_format.py`、`verify_task_scaffold.py`、`check_deliverables.py` 降为内部模块，AI 不直接调用。
2. **检查输出就是修复任务**：BLOCKED 时每条 ERROR 自带 Path / Reason / Action，末尾 `NEXT_ACTION: REPAIR_AND_RERUN`；AI 读错误 → 修文件 → 重跑同一命令 → PASS 才算阶段完成。不另生成报告文件通知 AI；持久化只留 `task/gate-status.json` 一份最终机器记录（`contract-check.json` / `gate-report.md` 已废止）。
3. **执行层兜底**：`h3av run` 与 `h3av build` 先重跑前置门禁再放行——即使 AI 跳过了设计阶段检查，也不能带病进入编译或生成。
4. **强制边界诚实**：Skill 规定调用 + 工具反馈 + 阶段门禁能做到的是"显著防跳过 + 执行层兜底"；除非外部调度器在阶段边界自动触发 `check`，否则不能声称百分之百强制。有调度器时由调度器保证门禁被调用，AI 无权自行跳过阶段。

合同层只验证**可确定的事实**（文件存在、数量、schema、引用、哈希新鲜度、禁用清单），不判断艺术质量；导演判断、语义一致性仍归 AI 审计与独立评审。`NOT_APPLICABLE ≠ PASS ≠ ERROR`：设计-only 任务不因缺 `project.json` 失败；无音频舞蹈不因缺 `music-analysis.json` 失败。`gate.py` 不带 `--stage` 时行为与历史完全一致（只跑格式，兼容包装），已有工程不受影响。退出码沿用 contract-protocol：PASS=0 / BLOCKED=1 / NOT_RUN=3 / 用法错误=2。

### 引擎退役门禁

产物合同回答「这次交付合不合法」，**引擎退役回答「关掉一个执行入口后还能不能干成活」**，两者不可互相替代。退役结论走独立合同 `engine-retirement-result/v1`，权威文档在 `core/quality/engine-retirement.md`。

- 入口：`python scripts/h3av.py engines retire check|status|evidence|stage`；`check --stage retire` 等价分流到同一门禁。
- 三态：`parallel`（双引擎可新建）→ `converge`（只有默认引擎接新活）→ `retired`（指定引擎不再执行）。只能逐级推进，越级拒绝；回退需 `--reason`。
- 三项证据缺一不可：`business_regression`（业务覆盖点全过）、`legacy_import`（旧工程可派生并校验）、`backup_restore`（备份还原逐文件校验和一致）。**缺证据 = `RETIRE_NOT_RUN`，永远不是 PASS。**
- 硬约束：不得退役 `default_engine`，否则工程失去执行能力。
- 策略必须拦住执行层：`h3av build|run` 在 `converge` 下拒绝非默认引擎（`E_ENGINE_NOT_PRIMARY`，可用 `--allow-legacy-engine` 显式放行既有旧工程），在 `retired` 下拒绝退役引擎（`E_ENGINE_RETIRED`，无后门）。没有 `engine-policy.json` 的历史工程按 `parallel` 放行。
- 门禁本身不启动模型：业务证据只读外部矩阵结果，旧工程在副本上派生，备份还原只做 zip 与磁盘校验。

## 成片审查

提示词/JSON 检查不能代替看成片。出片后必须跑 `python tools/film_review.py <video> --out review --project . --route <route>`
（或 `python scripts/h3av.py film-review ...`），拿到真实切点、联系表、字幕带、字幕结构告警与已对照当前母稿核验的导演意图指纹；
导演 AI 必须看 `review/contact-sheet.jpg` 与 `review/subtitle-band.jpg` 后才能写成片结论。
身份漂移、肢体断裂、动作断点、越轴、字幕遮挡/出画、口型不齐，必须写具体帧/时间段与修改方向；
机检 0 error 只代表文件可读，不代表成片通过。细则见 `references/film-review-policy.md`。



- 只跑**一轮**：读一遍产物 → 列出改进点（按 blocking / 建议分级）→ 结束。
- 不进入“改一版再评一版”的循环。修订由人决定，不由评审驱动。
- 评审不做准入闸门：`APPROVE` 不是通行证，`REVISE` 也不阻断流水线，只是建议。
- 分数只作记录，不作门槛（实测同一稿四轮从 79 飘到 94，用分数线判断等于没有判断）。

## 用户：决定是否采纳

- 计划、提示词、成片是否继续推进，由用户决定；用户不采纳评审建议也可以继续。
- 用户确认可记录在 `task/approval.json`（建议字段：`{artifact, sha256, confirmed_by, at, note}`），是偏好与授权记录，**不是写作或生成的闸门**。
- 付费生成、下载模型、启用 LoRA、替换权威锚点等仍须用户明确同意——这是授权，不是创作质量门。
- 能力状态（`verified` / `unverified`）是执行事实，由 Runner 在提交前报告；格式检查不读它。

## 为什么这样做

1. **拦截点越多，假绿灯越多**：本轮实测 `need_asset` 在注册表换形状后整体跳过，`LOC-A-YARD` 一路绿灯——脚本自认为在管，其实没管。
2. **多轮评审会漂移**：同一稿分数从 79 到 94，说明分数不可复现；只有“格式对不对”是可复现的。
3. **用户要的是可控**：一轮建议 + 用户自己拍板，比“脚本说不合格、评审说再改一版”更容易交付。
