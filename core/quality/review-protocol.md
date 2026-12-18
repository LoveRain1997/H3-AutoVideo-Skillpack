# 评审协议（Review Protocol）

审核不可跳过：视频仍使用 G1/G2/G3 的 prompt-audit.md；Galgame 使用现有 art-review.md 的 `## G10 — Semantic Review`。G10 正文记录真实审核批次及指纹、实际审查方式、当前依据 SHA256 和结论。audit-basis 输出待审目标；不能直接复制为已审声明。正式执行前重新核对当前回执，独立性或实际视觉结果不得由脚本代签。


> 适用全部路线。艺术回执正文固定 `task/art-review.md`；投喂固定 `task/review-request.md`。门禁只认正式证据 `task/reviews/receipt.json`（或用户跳过 `skip.json`），`art-review.md` 本身不会把 review 刷成 REVIEWED。投喂与正文两处名字由 `dance-quality-system/review_io_contract.py` 锁定，改名先改那里与测试。

## 1. 独立性

当前 AI 必须执行实际语义审查与必要艺术复核。宿主已有原生独立会话时可自动使用同宿主能力做独立复核；没有就由当前 AI 自审并明示 SELF_REVIEW。不同会话才可称独立，不要求不同品牌、模型或第三方 CLI。不要为此搜索、安装、登录外部 AI，或检查其缓存、配置、凭据；外部适配器仅用户明确授权后可用。自审建议不得冒充独立评审回执；用户明确要求独立审核而不可用时如实报告。用户跳过判断也不等于独立通过。生成前 G1/G2/G3 按 prompt-self-audit.md；真实成片验收及授权不因自审而省略。

## 2. 审艺术、合理性、一致性与可执行性；客观事实归门禁

结构、引用、时间、哈希、拍点数值由 checker 验，不重复机械核验。AI 既审艺术表现，也质疑导演决策是否符合用户意图、参考权威、剧情因果、状态连续性、物理及真实能力。共同审核台与本业务台同时生效。不能因为母稿写了、正文照抄了或脚本 PASS 就认定决策合理；具体矛盾转回现有语义审查/资产/能力决策，艺术偏好仍为建议。没有新评分、额外审核轮次或关键词门禁。

## 3. 投喂：导演台 + 实际设计依据 + 提示词（舞蹈另加 cuts_manifest）

1. **导演台**：`core/quality/director-stand.md` 的共通合理性台和本业务台，原文照贴，是这次审核的判断方向。
2. **提示词**：该业务 `prompts/` 下的全部段落文件，按序号给齐。
3. **切段与节拍**：只有舞蹈加这一项——`task/cuts_manifest.json` 原文，段界、拍点、`accent`、`lyric_events` 都在里面。没有它，“与音乐同拍吗”这一问就只能猜。

编排、分镜、母稿、参考权责与实际导演依据必须随审查范围提供原文；只给提示词无法辨认摄影设计被模板化。图片/音频未实际传入时只审声明与文本，不声称观察素材。短剧 Shot 在 drama-plan 内，不要求另造 storyboard。G2/G3 生成前语义完整性由 prompt-self-audit.md 的现行合同约束；这里的一轮艺术建议不作为审美分数门禁。可用 review audit 显式调用独立进程，请求和建议分别保存到 `task/reviews/prompt-audit-request.json` 与 `task/reviews/prompt-audit-advice.md`，保留独立艺术评审包及正文，不将文本审核签成成片回执。

按 review_io_contract.py 内嵌本业务必要的导演设计依据原文，不重复造一份短剧 storyboard；参考图二进制及执行 Context 不入包。不做中间摘要层。由生成器从当前 Job 源及 prompt_file 映射生成完整投喂：

```bash
python scripts/h3av.py review prepare --route drama --project PROJECT
```

配置未建立时，短剧按 drama-plan 的 Job 数、舞蹈按 cuts_manifest 的段数、动作迁移按 master/transfer-plan 的 segments 数使用标准提示词路径；不以已有提示词文件数猜测覆盖。非标准路径用 build-config 的 prompt_file 映射。已有 build-config 时复用配置生成器的真实 Job 与提示词路径。

## 4. 回执

只回 `task/art-review.md`：首行“第几轮 / 被审的是哪一版提示词”；主体覆盖共通合理性及本业务适用问题，点到具体段号/节点/资产；对照用户要求、母稿、实际提示词与可用能力证据，指出根因和修复层；结尾一张清单「第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向」，一行一条，一次列完；末句一句判断：能往下走，还是还不能往下走。

一般艺术建议正文不评分、不编号、不写字段、不写等级枚举、不写哈希、不改提示词；Galgame G10 强制语义章节及其依据、状态和批次哈希是明确例外，按文件首部现行合同及 G10 审核规范执行。用户跳过可选艺术建议不等于豁免正式 G1/G2/G3 或 G10。

### 4.1 正式门禁证据

写完 `art-review.md` 后，由同一评审会话落一份可复核的 receipt：

```bash
python scripts/h3av.py review write --project <项目目录> \
  --reviewer <独立评审会话标识> \
  --request-sha256 <review_prepare_派发前返回的SHA256>
```

- 宿主在派发前保留 `review prepare` 返回的 `request_sha256`，写回时传入 `--request-sha256`，请求若已改变则拒绝绑定旧评语。不要在评审返回后重新计算哈希来冒充派发版本。这是防止误绑定的本地并发校验，不认证独立会话身份。
- receipt 记录 `task/review-request.md`、`task/art-review.md` 与完整当前提示词集的 SHA256；未指定 --artifact 时自动绑定全部当前提示词；指定时必须与完整集合一致。投喂必须与生成器按当前源重建的原文一致，缺失或改动的文件令旧回执失效。旧版未绑定正文的回执须重新核实，不能直接补哈希冒充已审。
- REVIEWED 仅说明本地评审记录及覆盖完整，reviewer 是调用者声明的会话标识，哈希不认证会话独立性或艺术通过。只有真实独立宿主会话证据才能声称独立评审；创作 AI 不得代写。成片后补审只能标明为事后复盘或下一次生成的前置评审，不能追认过去的生成前评审。G1/G2/G3 prompt-audit 和 film-review 成片复核各自独立。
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

全部提示词当一份文档读——它们共用一套艺术要求、一个时钟、一条接续链；分批或拆会话会把“整体成不成立”切成互不相看的碎块。待改点在一次审核里列完，由写提示词的一方一次改完，不拆轮次报问题。

## 6. 返修与重审

- 改完只回来看受影响段：哪几条清单落在哪些段，就看那些段与它们牵连的交接，不全文重审。
- 改完仍不成立的，按标准时间轴（段的切点、镜的边界）重新切分再评；切分是修复手段，不是重审单位，也不是逐段过关的理由。
- 重审仍是一次看完全片、一次列全。

## 7. 评审不得做的事

- 不得用数量、标签、格式完整度当结论。
- 不得替用户决定“要不要这个创作方向”；可以判断，不能代替。
- 不得修改作品；只写判断与清单，返修由写提示词的人执行。
- 不得重测音频、重新数拍：拍点与时长已经由脚本落盘，评审只判提示词写的节奏讲不讲得通。
- 不得把参考词表、编号、高度带当法律：手写机位合法，只有物理描述自相矛盾才算缺陷。
