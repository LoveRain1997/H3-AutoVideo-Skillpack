# H3 独立艺术总监评审 — 完整创作链、G1/G2/G3 兼容回执

> 本文件是 G1/G2/G3 兼容回执的覆盖合同与回执格式；艺术判断标准统一以 `core/quality/art-director-review.md` 与 `core/quality/art-review-data.json` 为唯一来源。独立审查者的调用与独立性口径见 `core/quality/review-protocol.md`；产物所有权见 `core/quality/deliverables.md`；短剧构建后的真实图片分镜预演另按 `IMAGE_GEN.md` 合同执行，不能用本审计替代或豁免。

## 0. 职责与范围

- G1 由主窗口对照用户需求、原始母稿、导演意图、参考权责、能力和时间轴。舞蹈与短剧写一行 `分类复核：{"L0":"事实","L1":"业务","L2":"风格","L3":"风险"}`，用本次实际证据替换示例。脚本负责参数、哈希、音轨、槽位及实际提交校验。
- G2 / G3 由独立 AI 艺术总监执行。审核对象是完整 AI 创作链：创意、剧本、人物、台词、表演、导演设计、分镜、动作/编舞、剪辑节奏、声音设计和 H3 提示词。对照每个目标的 `design_slices` 与提示词正文，一次判断导演设计是否优秀、设计与提示词是否对齐、提示词是否真正实现导演意图；不能只审 H3 正文，也不能只检查有没有写某些内容。
- 独立评审只做艺术判断，不检查 JSON、Markdown、文件、SHA256、Picture 编号、Schema、CLI、签名、依赖、Build 或 Preflight。允许否定主导演方案，允许结论“整体已经很好，无需修改”。
- 输出正文使用六栏：`ARTISTIC VERDICT / MAJOR PROBLEMS / WEAK MOMENTS / MISSED OPPORTUNITIES / CREATIVE ALTERNATIVES / FINAL DECISION`；问题严重度 `BLOCKER / MAJOR / MINOR / OPPORTUNITY`，只有 BLOCKER 或达到阻断标准的 MAJOR 才使对应目标记为 FIX/BLOCK；MINOR 与 OPPORTUNITY 只写入建议，不阻断、不触发返修。每个阻断项写具体创作位置、实际问题、艺术损害、观众体验、最小有效修改和根因层（design / alignment / prompt / reference）。
- 每个目标独立返回 `g2_targets[path] = PASS | FIX | BLOCK`；一个目标 FIX 不使同批其他 PASS 目标失效，下一轮只复审未解决或失效的目标。`g2_status` 是整批汇总，全部目标 PASS 才可写 PASS。
- G3 通看全片创作链与提示词，仅简评整体艺术发展、跨镜问题和关键接缝，不逐对复述；首审覆盖全片，增量审核按本轮变更影响范围复核接缝与一致性，不重复未变段的评语。可由同一独立艺术总监连续完成。独立性、调用与未执行状态按 `review-protocol.md`。舞蹈和短剧无法独立复核记 `NOT_RUN`，无法验证记 `UNVERIFIED`，均不能放行，也不得用自审冒充独立评审。

## 1. 纯文字投喂

运行 `python dance-quality-system/build_review_request.py --route dance --project P --prompt-audit --write --summary`，换成实际路线。给独立艺术总监传保存的请求正文，勿传工作区、图片、素材清单、执行参数、全量母稿、G1 意见或聊天历史。关闭审稿人工具权限，禁止读图、访问项目、联网和生图。默认由用户自行查看本地预演图。仅用户明确请求时主窗口可按范围看图，纯文字艺术评审仍保持纯文本。

长片可在宿主允许时并行分批。先保存完整请求，再以同一命令去掉 `--write --summary`，用 `--g2-batch 1/4` 至 `4/4` 分别取得各批输入。按实际完成范围登记各批及独立调用证据，所有批次须对应同一完整请求摘要。G3 只做一次全片复核。批数按需要决定。

**审核覆盖合同（现行 `prompt_art_review/v2`）**：不增加审核轮次、文件、评分或关键词门禁。`h3av audit-basis --project P` 自动区分首审（`review_mode: full`，全部目标）与增量（`incremental`，本轮必审 `prompts` + 关联 `context_prompts` + `affected_handoffs`），并给出 `g1_required/g2_required/g3_required`；增量中 `g3_required=true` 表示由同一次独立艺术审核按本轮变更范围复核接缝与一致性，不另起第二次全片审核或第二个子代理。`h3av review status --project P` 可只读查看当前覆盖与待审目标。G1、G3 必须各有实际判断正文；G2 每批在现有章节登记真实已审文件及当前指纹，支持一批审多段：
```text
审核批次：{"files":{"prompts/job01.md":"实际SHA256","prompts/job02.md":"实际SHA256"},"basis_sha256":"本次审计依据SHA256","status":"PASS"}
此处写本批实际审核依据、发现、修复及复核（无问题可写具体通过依据）。
```
每批实际审完才登记；未审/过期/重复/未知目标或空证据禁止正式推进。`design_slices` 从现有母稿确定性提取每个目标的剧情、分镜、表演/声音与交接设计，不加新文件也不做 AI 摘要；请求格式哈希变化只触发执行依据迁移，不单独使有效的艺术证据失效。审核范围按目标内容与逐目标设计依赖指纹增量失效：提示词变化只重审失效目标与关联上下文；本地分镜/编舞/局部动作修改只重审受影响目标并保留其余证据与 G1；全局意图、整体风格或角色/场景权威变化影响全片时，才回到全集复核并重置 G1。交付范围、预演策略/回执、请求序列化等机制变化只更新执行依据，不触发艺术复审。独立审稿的每次调用写入不可覆盖的 `task/reviews/prompt-review-calls/<call_id>.json`，最终门禁按 `g2_targets` 逐目标登记有效覆盖并与其他历史独立调用组合；旧证据不可改写，手改旧哈希、篡改原评语或增量遗漏必要目标均会拒绝。独立艺术总监必须显式返回覆盖本轮 `prompts` 的 `g2_coverage` 与一一对应的 `g2_targets`；脚本不会根据请求清单自动声称已审核。兼容未返回 `g2_targets` 的旧回执（仅整批 G2 PASS 时登记整批覆盖）。独立性与语义质量仍不可由本地自填回执证明。Runner 提交前复查当前回执。正常生产链只走宿主原生独立子代理/会话，不启动外部 AI CLI。


**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


## 2. 主窗口设计与修复备查

G1 从用户事实与参考权责、业务任务、作品风格和具体风险四层核对。按问题查 [主窗口返修参考](prompt-repair.md)，使用适用原文。G2/G3 只接收各自文字包。

## 3. 审计结果如何落地

只在实际审完当前范围后记录 PASS。FIX 或 BLOCK 给出最小可执行修复，主窗口处理后重审受影响范围，G3 对最终版本复核。模板见 `templates/prompt-audit.template.md`。不得自动转移旧 PASS。

## 4. 交付回执格式与门禁

使用现有 `task/prompt-audit.md`，登记当前对象、依据、哈希、审计方式、评审调用、完整请求 SHA256、G1/G2/G3 结论和 Final Recheck。状态使用 PASS / FIX / BLOCK / REVIEW / NOT_RUN / PARTIAL / UNVERIFIED / WAIVED。旧逐镜记录若继续提交仍须完整有效。旧请求包须按现行 `prompt_art_review/v2` 纯文字合同重新生成并实际复核；原调用证据保留，可经覆盖验证继续组成当前有效证据链。

### 4.1 实际审核证据

G1 主窗口实际核查。G2 每批记录已审文件及指纹、具体简评与必要修复。G3 记录全片艺术结论。文件、状态和调用声明不能证明理解或艺术质量。定位、授权、预演和最终成片验收各自保留原有执行检查。
