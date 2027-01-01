# 审核政策与阻断原则

## 状态分离（互不替代）

| 状态 | 能证明什么 | 不能替代什么 |
|---|---|---|
| Prompts PASS | 提示词文件通过当前结构、引用与合同校验 | 导演设计成立、画面/声音已达成或已审核 |
| Build PASS | 工程配置与工作流编译构建成功，产物可派生 | 运行环境就绪、模型实际执行成功或成片可交付 |
| Capability satisfied | 所选能力在当前 Provider/工作流/输入绑定合同下成立 | 实际生成成功或画面效果符合预期 |
| Render success | 引擎实际完成推理并产出媒体文件 | 画面、动作、接缝与声音已实现创作目标 |
| Review completed | 评审者已实际查看所记录的证据并形成审核结论（覆盖范围以真实 `evidence_reviewed` 与 `unverified_scope` 为准） | 用户验收；未覆盖范围仍未验证 |
| 用户验收 | 用户认可实际作品达成其创作目标 | 不由以上任何技术或审核状态自动推导 |

- **日常自检 vs 按需独立审核**：日常提示词质量由主窗口导演的**创作闭环自检**负责（对齐 [创作闭环自检](core/quality/prompt-self-audit.md) §0：必须读实际提示词正文，不写自审报告或评分回执）。独立提示词审核与独立艺术审核均为**按需执行**：仅用户明确要求或明确开启时进行。普通 build / preflight / `task advance` 不把 `task/reviews/prompt-review-calls/` 签名回执作为门禁；该目录只在真实执行过独立审核时产生。禁止自签独立意见，也禁止伪造 `evidence_reviewed`。
- **看片试听真实性**：生成后验收必须实际查看视频、关键动作、镜头接缝并试听涉及的声音部分；`evidence_reviewed` 只能勾选本次真实查看/播放过的证据类型，未实际检查的范围写入 `unverified_scope`。禁止为了返回 DELIVER 或显得已验收而填 `evidence_reviewed` 冒充已看片。Build PASS 或 Render success 不能声称成片已交付或已验收。

| 时点 | 责任与边界 |
|---|---|
| 写作时 | 导演用[落笔提示](core/quality/prompt-self-audit.md)解决实际冲突。无需 G1 签字、单独自审、逐镜报告或阅读登记。 |
| 编译和运行 | CLI 检查交付范围、结构、时间、引用、能力、视觉资产绑定及编译一致性。知识选择与已声明事件必须匹配。来源页按需取用，登记只能说明版本。 |
| 独立文字意见 / 独立艺术审核 | 按需执行：默认不调用，仅用户明确要求或明确开启时按[执行协议](core/quality/review-protocol.md)使用宿主独立会话。G2 看目标，G3 看交接，同轮返回。不作为普通 build/preflight 门禁。 |
| 最终交付 | 验收以真实成片和有效证据为准，区分「成片已生成并交付」与「成片质量已完整验收」。完整验收要求 `verdict=PASS`、`visual_verification=verified`、`blocking_count=0`；宿主无法覆盖的播放/试听等范围写入既有回执 `unverified_scope` 如实交付。用户明确跳过按合同记为 `USER_SKIPPED`。 |

## 独立审核的执行边界

用户明确要求先审后生成时，主导演在启动前落实该约束。审核命令中的 BLOCKER / 重大 MAJOR 需要修复，MINOR 和建议交导演取舍。复审只看变化目标及受影响的交接。未审、未验证、证据过期均不得宣称通过。普通构建与运行不扫描文字审核记录、不要求 `task/reviews/prompt-review-calls/` 回执作为放行条件（仅用户明确要求先审后生成时按其约束执行），不接受自签代替独立意见。不得忽略已知的授权、事实或技术错误。

## 试片与反馈

已有授权和可用片段时先复用。若尚无片段且用户授权范围允许，可选最不确定的一段，用引擎实际支持的低成本设置试片。优先保持动作时序、帧率、画幅、参考和声源一致，降低分辨率可能改变细节。无需每个项目额外生成样片或等待人工确认。

看运动要连续播放，听对白要带声回放。对照设计标出偏差发生的时间和最小修复范围。例如接触前就减速先查动作时间分配，手已碰剑却被推镜遮住先查机位，切后重复挥剑先查承接与入态。只改影响结果的变量，再看同一区间。

## 最终交付与成片审查

- 最终交付的视觉与艺术验收不能由技术检查或文本回执代替。`verdict=PASS`、`visual_verification=verified`、`blocking_count=0` 构成 `state=ACCEPTED`；回执另有 `unverified_scope` 时，`final_acceptance.complete=false`，交付结果附带 `acceptance_complete=false` 与未验证范围清单。
- 出片后先运行 `python scripts/h3av.py film-review <video> --out review --project . --route <route>`，生成切点、联系表、字幕带与导演意图核对结果；评审者（主窗口或获授权验收者）按根 `SKILL.md`「图片权限」的成片视觉验收职责，实际查看 `review/contact-sheet.jpg` 与 `review/subtitle-band.jpg`，并按动作密度、手/脸特写、剪影切换与接缝补看密帧或关键帧后给出成片结论。宿主支持视频/音频播放时，连续播放并试听对白、音乐与音效；不具备播放、试听或画面查看能力时，复用既有回执字段 `review write` 登记实际核验结果：用 `--evidence-reviewed` 记录实际看过的证据类型（`contact_sheet` / `dense_frames` / `subtitle_band` / `playback` / `audio_listening` / `media_probe`），用 `--unverified-scope` 记录未覆盖范围（`continuous_playback`、`audio_listening`、`motion_fluidity`、`visual_frames`）；`visual_verification` 只在实际看过相应画面证据时写 `verified`，完全未看画面写 `not_run`。`unverified_scope` 非空时不写成对应能力已验证。只要没有未关闭 blocking、没有 `FIX/BLOCK` 缺陷且成片哈希匹配，仅因缺观察执行（`E_FINAL_VISUAL_NOT_VERIFIED` / `E_FINAL_ACCEPTANCE_NOT_RUN`）未过完整验收时，`task advance` 返回 `DELIVER` 并附 `acceptance_complete=false` 与 `acceptance_note`（未验证范围），实现「成片已生成并交付、质量未完整验收」而不无限等待。存在真实缺陷、阻断或未核对成片的哈希差异时仍须先修复复核。

### 验收证据的能力边界

| 证据 | 可以证明 | 不能充分证明 |
| --- | --- | --- |
| 联系表 | 构图、人物外观、场景、明显视觉错误 | 动作自然、完整运镜 |
| 连续抽帧（密帧） | 局部动作与状态变化 | 完整音画关系、实时运动流畅度 |
| 字幕区域（字幕带） | 字幕位置、遮挡、显示问题 | 对白是否完整、口型同步 |
| 视频播放 | 动作、镜头运动、剪辑节奏 | 单独音轨细节 |
| 音频试听 | 台词、音效、音乐表现 | 人物视觉一致性 |
| 媒体探测（ffprobe/时长/音轨事实） | 时长、编码、帧率、音轨存在性 | 艺术质量、表演与情绪表达 |

仅查看联系表时，结论只覆盖构图与静态外观，不声称已验证动作自然或音画同步。
- 验收回答「实际作品是否实现了创作目标」，分六层区分成功：合同合法、可构建、模型执行成功、媒体技术事实正常、画面落实导演设计、作品达成用户创作目标；低层通过不推导高层通过。发现偏差先按根因层定位（编舞/动作发展、摄影设计与提示词、动作逻辑与重心、参考与身份权责、道具与状态设计、时间分配与台词窗、曝光与关键帧、空间调度与动作分解宫格、交接与运行时参考、整片构思与后期剪辑），再按最小范围局部修复：后期剪辑/混音/字幕能修的不重生成视频，已通过且未受影响的段落保持不变，独立评审按需使用。
- 身份漂移、肢体断裂、动作断点、越轴、字幕遮挡/出画、口型不齐等问题必须写明具体时间段、客观现象与最小修改方向；机检 0 error 只说明文件可读，不代表成片通过。细则见 [references/film-review-policy.md](references/film-review-policy.md)。

## 审核产物

- 取消默认持久化的 `task/prompt-audit.md`、`task/art-review.md`、`task/review-request.md`、`task/prompt-review-request.md`，也不再以上述文件是否存在作为放行条件。
- 审核请求动态组装；仅在按需独立审核实际执行时，其结论才进入既有结构化状态与 `task/reviews/prompt-review-calls/` 证据记录；主导演创作闭环自检保留在会话与修订后的提示词中，不要求签名回执。需要给用户看的汇总按需从结构化数据生成，不作为默认工程产物。
- 最终成片回执 `task/reviews/receipt.json`（及用户跳过 `task/reviews/skip.json`）具有独立证明职责，继续保留并由 CLI 校验摘要与验收字段。
