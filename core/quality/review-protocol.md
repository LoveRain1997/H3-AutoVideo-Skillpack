# 评审协议（Review Protocol）

> 本文件是审查者独立性、评审执行与调用证据口径的唯一权威；不定义产物字段（见 `deliverables.md`）、G1/G2/G3 方法（见 `prompt-self-audit.md`）或审核结果阻断政策（见 `REVIEW_POLICY.md`）。

## 0. 三类检查各归其位

| 检查 | 执行者 | 输入 / 输出 | 负责什么 |
|---|---|---|---|
| 合同检查 | Python 脚本（`h3av check` / Runner） | 项目产物 → `task/gate-status.json` | 结构、字段、哈希、引用、产物存在性、时间轴合法性；不做语义与艺术判断 |
| 提示词语义审核 | G1 主窗口，舞蹈与短剧 G2/G3 独立 | `task/prompt-review-request.md` → `task/prompt-audit.md` + `task/reviews/prompt-review-calls/` | G2 对照设计切片一次判断设计质量、设计对齐与提示词质量并逐目标给 PASS/FIX/BLOCK；G3 以全片一致性标准简评本轮影响范围 |
| 作品艺术评审 | 评审 AI | 生成器产出的 `task/review-request.md` → `task/art-review.md`（以及既有 `task/reviews/receipt.json`） | 导演表达、叙事、编舞、摄影、音乐、完成度；按 `REVIEW_POLICY.md` 提供建议，不新增隐性生成门禁 |

文件名由 `dance-quality-system/review_io_contract.py` 与 `deliverables.md` 锁定：`task/review-request.md` 属艺术评审，`task/prompt-review-request.md` 属提示词语义审核，二者不得互相覆盖或代用。Galgame 仍按现有 `task/art-review.md` 的 `## G10 — Semantic Review` 执行；其依据、状态与批次哈希按 `prompt-self-audit.md` 与现有 G10 合同记录。

## 1. 独立性

当前 AI 必须执行实际语义审查与必要艺术复核。宿主已有原生独立子代理时必须优先调用，其次原生独立会话；正常流程只使用宿主原生能力，不启动外部 AI CLI，也不通过适配器命令调用外部模型。**舞蹈/短剧主窗口亲审 G1，G2/G3 必须由独立审查者复核；无法调用时 G2/G3 记 `NOT_RUN`，已审但独立性无法验证记 `UNVERIFIED`，不得降级 `SELF_REVIEW` 或写 `PASS`。** 仅动作迁移/Galgame在不可用或调用失败且无其他已授权独立路径时由当前 AI 自审并明示 `SELF_REVIEW`，在回执正文记录具体降级原因。

独立性的统一口径是**上下文/角色隔离，不是品牌或模型不同**：不承担该提示词写作的宿主原生子代理或独立会话均可；不要求外部模型、不同品牌或第三方 CLI。不要为此搜索、安装、登录外部 AI，或检查其缓存、配置、凭据；正常生产流程没有外部审稿适配器入口。自审建议不得冒充独立评审回执；用户明确要求独立审核而不可用时如实报告；用户跳过判断也不等于独立通过。

**舞蹈和短剧默认由宿主独立审核。** 主窗口执行 G1。宿主调用未参与写词的子代理或独立会话完成 G2/G3。使用 `review audit --project P --native CREATOR_SESSION`，宿主将输出的 request 原样交给独立审稿人，向同一进程的标准输入返回一行 JSON。保留实际 g2_status、g3_status、g2_coverage、g2_targets、g2、g3，宿主附上本轮 call_id、真实 reviewer_session 和 review_mode（HOST_SUBAGENT 或 HOST_SESSION）。`g2_targets` 必须逐一覆盖 `g2_coverage` 中的目标，只有 BLOCKER 或达到阻断标准的 MAJOR 才标 FIX/BLOCK；MINOR/SUGGESTION 留在正文。两会话必须不同。只传文字，禁止主窗口代写返回、编造会话标识或改历史记录。无调用记 NOT_RUN，无法核对来源记 UNVERIFIED，均停在草稿。

**47 分钟慢审的根因与修复**：旧版默认外部 CLI 审稿未关闭工具循环、未显式设定思考强度，把约 70k 字符的请求拖到 12–13 分钟；本机同一请求关闭工具后 `--effort medium` 约 116 秒、`--effort low` 约 11 秒。但根因不是提示词不够短，而是生产链路允许启动任意外部 CLI。现已从正常 `review audit` 删除外部命令入口，只保留宿主原生 `--native CREATOR_SESSION`，由宿主把请求交给独立子代理/会话并回传一行 JSON；不再使用外部 AI CLI，因此不存在外部 CLI 工具循环或 effort 参数。审核耗时异常应先查宿主子代理是否遵守“不调用工具、不看图”，而不是删减 `design_slices` 或 `prompts`。

调用层写入 `task/reviews/prompt-review-calls/<call_id>.json` 与 `task/prompt-audit.md`。默认 HOST_RECORDED 表示宿主转交的未签名记录，信任宿主提供的会话身份。SHA256 只校验内容绑定，不能独立证明身份或理解。门禁组合当前目标、规则和设计依据仍有效的批次。机械迁移记 BASIS_MIGRATED。

需强认证时由宿主对整个流程设置 `H3AV_REVIEW_POLICY=signed`，仅接受宿主返回的 Ed25519 host_signature，签名输入为 tools/review_receipt.py 的 review_message。历史签名记录始终验签，不能自动降级。仅此路径使用 cryptography 和机器公钥，配置见 USAGE.md。

**回执迁移分三类，禁止手改 SHA256 让旧结论重新通过。** 请求包序列化/格式变化（`request_format_sha256` 或经 `audit-basis --sync` 验证的请求指针字节变化）可由程序自动迁移，不改变审核状态；设计/素材/提示词内容变化按目标内容与逐目标设计依赖指纹判断失效范围：本地分镜/编舞/局部动作变化只使对应目标回到 `NOT_RUN`，全局意图、整体风格或角色/场景权威变化使全量目标回到 `NOT_RUN`；审核规则、审核问题或镜头透镜变化（`review_rules_sha256`）必须按规则影响范围重审。交付范围/执行口径变化（例如并行任务数、生成清晰度等不改变画面内容的参数）只更新执行依据，不触发艺术复审；**画幅比例、关键素材身份、景别/构图或提示词内容变化属于创作内容变化**，即使文件结构和审核状态码未变，也必须让受影响批次回到 `NOT_RUN` 并重审，不得沿用旧 PASS。旧回执没有分项哈希时按保守语义变化处理，只做失效、不迁移结论；机械迁移程序永不生成或转移 PASS 结论，独立审核身份与结论仍只能由实际审核产生。

审核状态只使用 `PASS / FIX / BLOCK / REVIEW / NOT_RUN / PARTIAL / UNVERIFIED / WAIVED`，不得使用“待审/等待复核/基本通过”等自然语言状态。生成前 G1/G2/G3 按 `prompt-self-audit.md`；真实成片验收及授权不因自审而省略。

## 2. 审艺术、合理性、一致性与可执行性；客观事实归门禁

结构、引用、时间、哈希、拍点数值、字段与参考授权合规由 checker / G1 验，不重复机械核验。AI 既审艺术表现，也质疑导演决策是否符合用户意图、剧情因果、状态连续性、物理及真实能力；G2/G3 只判断设计与提示词表达，不把事实/字段问题混进艺术判断。共通审核边界与本业务边界同时生效；审核先读 `director_intent`（来自现有母稿的顶层决策或兼容字段），按 L0 事实 / L1 任务类型 / L2 风格适配 / L3 项目专项动态加载检查重点（详见 `core/quality/director-intent.md`）。不能因为母稿写了、正文照抄了或脚本 PASS 就认定决策合理；具体矛盾转回现有语义审查/资产/能力决策，艺术偏好仍为建议。没有新评分、额外审核轮次或关键词门禁；不得把未声明的默认审美强加给作品，也不得仅因慢/快、静/动、固定/运动、无/有配乐、反高潮或重复判缺陷。

需要时对重要段落做一次反向试演。拿掉一刀、一次运镜或一层特效，观众会失去什么？若改成同框持续观察，身体动势、人物选择或反应会更有力吗？若改成切镜，能否显露此前看不见的变化？只说具体段落和可见后果。主动风格化、固定观察、长镜头、有意重复与静默都可以成立。

## 3. 按审核范围提供文字

导演台、原作、全片计划和舞蹈切段节拍供主窗口核对。独立提示词审稿按 [投喂范围](prompt-self-audit.md#1-纯文字投喂) 执行。独立作品评议如有单独委托，使用自己的 review-request，不代替提示词审核。

提示词独立审稿人只接收 `prompt_art_review/v2` 的正文、创作意图、逐目标设计切片与范围指纹：首审为 `review_mode: full`（全量提示词），后续为 `incremental`（本轮必审目标 `prompts`、仅作上下文的关联 `context_prompts` 与 `affected_handoffs`）。`design_slices` 是对现有母稿的确定性只读提取，不是新母稿或 AI 摘要；审稿人据此判断设计本身是否成立、提示词是否忠实且有效地转化，不能因设计已写入就默认正确。不要求审稿人看项目文件或补写差异说明。禁止工具调用、项目检索、看图和生图。G1 主窗口核对母稿、素材声明与技术事实。分镜图交用户看，明示授权 AI 读图时也只限主窗口指定范围，不能转交 G2/G3。成片评审另按用户授权执行。

## 4. 回执

只回 `task/art-review.md`：首行“第几轮 / 被审的是哪一版提示词”；主体覆盖共通合理性及本业务适用问题，点到具体段号/节点/资产；对照用户要求、母稿、实际提示词与可用能力证据，指出根因和修复层；结尾一张清单「第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向」，一行一条，一次列完；末句一句判断：能往下走，还是还不能往下走。

一般艺术建议正文不评分、不编号、不写字段、不写等级枚举、不写哈希、不改提示词；Galgame G10 强制语义章节及其依据、状态和批次哈希是明确例外，按文件首部现行合同及 G10 审核规范执行。用户跳过可选艺术建议不等于豁免正式 G1/G2/G3 或 G10。

### 4.1 正式门禁证据

写完 `art-review.md` 后，由同一评审会话落一份可复核的 receipt：

```bash
python scripts/h3av.py review write --project <项目目录> \
  --reviewer <独立评审会话标识> \
  --artifact output/merged.mp4 --artifact review/film-review.json \
  --verdict PASS --visual-verification verified --blocking-count 0
```

- receipt 记录 `task/review-request.md` 与每个被审产物的 SHA256；
  首轮之后任何一份被审产物改动，都会让状态回到 PENDING。
- 最终成片回执必须同时记录 `acceptance` 三字段：`verdict`（PASS/FIX/BLOCK/REVIEW）、`visual_verification`（verified/not_run）、`blocking_count`。只登记产物不带这三个字段时，回执状态仍为 REVIEWED，但 `check --stage final` 会报 `E_FINAL_ACCEPTANCE_NOT_RUN`，不会给最终 PASS。
- 只做技术抽帧、没有实际看片时填 `visual_verification=not_run`；不能把技术抽帧写成 verified。用户明确跳过的记录在 `skip.json`，状态为 `USER_SKIPPED`，不写成通过。
- 用户明确说“这轮先不审”时，写跳过回执而不是伪造 review：

```bash
python scripts/h3av.py review skip --project <项目目录> \
  --confirmation-id <用户确认标识> --reason "本轮跳过"
```

- gate 状态只有三种：`PENDING`（无有效证据）、`REVIEWED`（有效 receipt）、
  `USER_SKIPPED`（有效 skip）。`art-review.md` 是评审建议正文，不是 gate 证据。
- 无效 receipt/skip 不静默降级：checker 报
  `E_REVIEW_RECEIPT_INVALID` / `E_REVIEW_SKIP_INVALID` 并 BLOCKED。

## 5. 一次审完，一次列全，一次改完

首审全部提示词当一份文档读——它们共用一套艺术要求、一个时钟、一条接续链；待改点在一次审核里列完，由写提示词的一方一次改完，不拆轮次报问题。

## 6. 返修与重审

- 只重审失效范围：请求合同自动给出本轮 `prompts`（未覆盖或已变更目标）与 `context_prompts`（动作母题、角色、音乐结构、相邻及台词连续性等关联上下文）。审稿人仍按全片标准判断，但只对本轮目标给出结论，不重写未变段评语。
- G1 在全局设计不变、仅局部目标设计依赖变化时保留；G2 只复核失效目标，同批 PASS 目标不因另一目标 FIX 而失效；G3 每次按全片接缝与艺术一致性回应本轮影响范围。交付范围、预演策略/回执、请求格式等机制变化不触发艺术复审。
- 改完仍不成立的，按标准时间轴（段的切点、镜的边界）重新切分再评；切分是修复手段，不是重审单位，也不是逐段过关的理由。

## 7. 评审不得做的事

- 不得用数量、标签、格式完整度当结论。
- 不得替用户决定“要不要这个创作方向”；可以判断，不能代替。
- 不得修改作品；只写判断与清单，返修由写提示词的人执行。
- 不得重测音频、重新数拍：拍点与时长已经由脚本落盘，评审只判提示词写的节奏讲不讲得通。
- 不得把参考词表、编号、高度带当法律：手写机位合法，只有物理描述自相矛盾才算缺陷。

## 8. 时间码与视觉审核（成片审片）

- **不设全任务统一时间容差**（例如一律 ±1s）。时间差由脚本只做算术（如 `film_review.py --timeline` 的 `delta_s`），是否影响创作目标由独立评审结合任务类型判断；脚本不得因时间偏移自动判艺术不合格。
- 审核重点按任务类型选择：
  - 普通动作迁移：动作顺序、动作链、首尾状态；
  - 镜头语言迁移：构图、镜头顺序、切点；
  - 音乐舞蹈：节拍、重音、关键落点；
  - 对白短剧：台词、口型、说话人状态；
  - 精确动作复刻：源关键事件时间；
  - 创意改编：叙事与视觉。
- 审片材料按需分层抽取，不先让视觉 AI 浏览整段：1fps 全局概览、导演时间轴定点（切点/关键动作/表情）、局部 4fps 密帧（快速动作、手部特写、背景泄漏）、首帧与末帧；单张联系表最多 9 格。
- 交付审片必须针对**裁切后的最终成片**（`postprocess.trim_to_target` 之后），不是生成原片。跨段参考帧取实际保留的尾帧。
- 发布端不具备视觉识别能力或未实际查看抽取图时，必须明确标记 `visual_verification: not_run` / 视觉未执行，不得自动判通过；只能给技术事实和待人工/独立视觉评审项。
