# 最终交付与验收：分维度记录，不以技术 PASS 冒充视觉通过

> 最终阶段不新增 G4/G5/G6，而是把已有检查按六个维度汇总，并在成片回执中显式记录视觉与导演验收结论。

## 六个验收维度

| 维度 | 谁做 | 证据 | 结论口径 |
|---|---|---|---|
| **Engineering** | CLI `check` / Runner | 合同、文件、哈希、引用、请求证据 | `PASS` / `BLOCKED`；技术合同通过不等于作品通过 |
| **Storyboard** | 默认不要求图片；验收不以图片数量、线稿数量或覆盖率为依据。多格专业导演分镜只用于确有必要的复杂镜头调度（多人站位/交错、镜头切换、运镜路线、复杂调度）；仅在显式 `lineart_keyframes`（锚点 `shot_id`、`purpose`/`why_text_insufficient`、同一 Job 至少 2 个有序 `panels[]`）/ `keyframe_shots` / `action_previsualization.required` / 显式 Opening Hero 时运行或登记，并与其他机制保持独立；`storyboard preview --source lineart|still --execute` 或 `pack` 自动登记（用户可随时看，不等待确认） | 无显式需求时无 `task/storyboard-preview.json`、整部作品没有任何分镜也合格；有需求时回执只覆盖显式选中的多格分镜或真实静帧，含 `keyframe_id/shot_id/asset_id/sha256/time_position`、`panels/panel_count/panels_sha256/why_text_insufficient` 与 `lineart_assets/lineart_keyframes` 机器检查；未绑定分镜不进入 H3，未启用 Opening Hero 不因此生成真实开场图 | `VALID` / `BLOCKED` / `NOT_REQUIRED`；普通项目可以完全不生成任何分镜，不以图片数量判优；分镜是否进入 H3 是独立显式 `reference-map.json` 绑定；分镜不是首帧或动作预演；人工审核记录与机器检查分开 |
| **Structure** | CLI `film-review` | `review/film-review.json` 的切点、抽帧与哈希事实 | 只作结构核对证据；自动切点数量与设计不一致时不自动判艺术不合格，可能来自闪白/遮挡/快速运镜误检 |
| **Visual** | 用户或获授权 AI（按根 `SKILL.md`「图片权限」成片视觉验收职责读图） | `task/reviews/receipt.json.acceptance.visual_verification`、`evidence_reviewed` | `verified` / `not_run`；技术抽帧本身只生成证据文件，不等于已看片，必须由实际观看者确认。写 `verified` 前至少看过全片联系表/概览，并对动作密集、手/腕/脸特写、光影剧变与接缝补看密帧（详见 [REVIEW_POLICY.md](../../REVIEW_POLICY.md) 的证据边界表）。画面层核验与听觉/连续播放核验分开陈述：宿主无音视频播放能力时，用联系表、字幕带、密帧核验画面并在 `unverified_scope` 记录 `continuous_playback`、`audio_listening`，不虚报已播放或已听 |
| **Artistic** | 独立导演/评审 | `task/reviews/receipt.json` 的 `acceptance.verdict` / `blocking_count`（提示词阶段证据见 `task/reviews/prompt-review-calls/`） | `PASS` 且 `blocking_count=0` 才能完整通过；`FIX`/`BLOCK` 或未关闭 blocking 阻断交付，须先修复真实缺陷 |
| **Final** | CLI `check --stage final` 与 `task advance` 交付投影 | `contract-result.json.final_acceptance`（含 `complete` / `unverified_scope`） | `ACCEPTED` / `NOT_RUN` / `BLOCKED` / `USER_SKIPPED`；`complete=true` 表示无未验证范围，否则交付时说明「成片已生成并交付、质量部分未验证」 |

## 最终阶段规则

- 按[审核政策](../../REVIEW_POLICY.md)验收实际成片。独立文字意见、提示词通过或技术抽帧都不能代替验收。
- 最终回执必须包含 `acceptance` 三字段：`verdict`、`visual_verification`、`blocking_count`，并可附 `unverified_scope`、`evidence_reviewed`。缺 `acceptance` → `E_FINAL_ACCEPTANCE_NOT_RUN`；`visual_verification=not_run` → `E_FINAL_VISUAL_NOT_VERIFIED`；`blocking_count>0` → `E_FINAL_BLOCKING_OPEN`；`verdict!=PASS` → `E_FINAL_ARTISTIC_NOT_PASS`。
- 这些错误表示“尚未验收”或“仍有阻断”，不是把工程合同判成艺术失败。`final_acceptance.state=NOT_RUN` 明确区别于 `ACCEPTED`，不允许出现“技术 PASS、视觉未验、blocking 未清却记 `state=ACCEPTED`”。
- 完整验收通过（`check --stage final` 报 `CONTRACT_PASS` 且 `final_acceptance.state=ACCEPTED`）要求 Engineering、Storyboard、Structure（如存在）无阻断，且 `verdict=PASS`、`visual_verification=verified`、`blocking_count=0`。
- 部分核验后的交付复用同一回执与同一状态，不新增平行状态机：当宿主不具备连续播放、试听或看图能力，或用户明确 `review skip`（`USER_SKIPPED`）时，只要回执已用 `unverified_scope`（或跳过记录）明确未验证范围，且无 `FIX/BLOCK`、无未关闭 blocking、成片哈希匹配、无未核对分集差异，最终 gate 仍如实报告 `ACCEPTED`（含未验证范围，`complete=false`）或 `NOT_RUN` / `USER_SKIPPED`，而 `task advance` 交付投影返回 `action=DELIVER`、`delivery.acceptance_complete=false` 与未验证范围说明。`verified_add` 在部分核验交付时不追加 `final`。
- 旧回执仍可按原格式读取，但缺少 `acceptance` 时按未执行验收处理（不声明完整验收通过）；补审后用新字段重写回执即可。

## 通过口径

- 质量是否完整验收看 `check --stage final` 的分维度结果与 `final_acceptance.complete`；作品是否已生成交付看 `task advance` 的 `action` 与 `delivery.acceptance_note`。两者同时如实陈述，互不冒充。
- 评审只跑一轮建议；最终使用 `final_acceptance` 记录是否验收，不另造第二套审核状态机。

## 成片证据的边界

`film-review.json` 只记录实际视频的技术事实与 `video_sha256`，默认 `visual_verification=not_run`。视频字节改变时旧回执不再适用于当前成片；旧回执缺哈希不能当作当前成片已验证。接缝观察回执另绑定实际源/目标、导演计划和参考清单哈希。技术检查通过、截图绑定成功、用户/导演接受是不同结论；最终交付必须显式记录验收结论，不能用技术抽帧代替实际观看。

## 不要混淆

- 预演/机器检查 ≠ 成片通过：多格分镜、静帧预演、动作宫格和提示词结构 PASS 只证明设计或输入链成立，不证明 H3 按预演逐格执行，也不构成视觉验收。
- 格式不合法 ≠ 作品不好：前者修文件，后者由用户/导演判断。
- 执行条件不足 ≠ 导演创作错误：前者补环境或换条件，不改分镜与台词。
- 视觉未验收 ≠ 画面已失败：前者是 `NOT_RUN`，需要实际看片后再给结论。
- 技术抽帧 ≠ 视觉验收：`film-review` 的帧和切点只是结构证据，必须由实际观看者确认。

## 能力回归矩阵

按变更涉及的行选择最小覆盖集。脚本检查时间、引用、哈希和作用域。构图、表演及效果由独立审查者结合原始画面判断。下表是验收题，不代表已有实测结果。

| 能力 | 正例 | 负例 | 边界例 |
|---|---|---|---|
| A 视觉权威 | 获准回忆镜采用局部画风 | 预演覆盖人物母图 | 选中风格但本镜未引用 |
| B 构图尺度光学 | 前景参照维持主体尺度 | 抽远后尺度失读 | 主观微距省略环境 |
| C 动作与接触 | 支撑制动、衣料延迟 | 攻击落空却受击 | 有意失重 |
| D 摄影与焦点 | 遮挡后重新捕捉目标 | 焦点跟错主体 | 固定摄影机 |
| E 特效与反馈 | 移动发源、局部反光、残留 | 脱离发源点或全屏漂色 | 未授权特效不加载 |
| F 表演对白 | 反应符合知情顺序 | 内心独白误对口型 | 静默反应 |
| G 跨镜交接 | 写清标准影视转场（局部特写/视线引导/动作匹配/遮挡/甩镜/声音桥等）并各自建立第一帧 | 把独立段写成精确继承衣摆/发丝/重心/支撑脚；身份或画风串入下镜 | 真实一镜到底有绑定的无缝机制 |
| H 实际请求 | 槽序、控制、正文与审核一致 | 错序、漏段或失联节点 | 未用满槽且无残留 |
| I 时间与合成 | 窗口新增动作与母带连续 | 重复唱句或重叠未裁 | 短段单窗 |
| J 效率与审核 | 只复核变更与依赖并终审 | 用旧摘要签新正文 | 全局变更扩大范围 |

普通对白 ABFG，无特效舞蹈 ABCDI，武打 CDEG，机甲 BCEG，混合 MV A–I，Galgame AFGH，动作迁移 ACGHI。执行或审核逻辑变化补 J。双引擎对照固定可比的素材、提示词、种子、时长、画幅与音频，单列模型、采样、Pins、窗口等不可比条件。保存真实请求、成片、观察、失败假设和复试结果，未测只记候选。
