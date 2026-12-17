# 评审协议（Review Protocol）

> 适用全部路线。艺术回执正文固定 `task/art-review.md`；投喂固定 `task/review-request.md`。门禁只认正式证据 `task/reviews/receipt.json`（或用户跳过 `skip.json`），`art-review.md` 本身不会把 review 刷成 REVIEWED。投喂与正文两处名字由 `dance-quality-system/review_io_contract.py` 锁定，改名先改那里与测试。

## 1. 独立性

评审与创作必须是**不同会话**：写提示词的人不给自己下结论。有独立会话调度能力的宿主由 Skill / 编排器自动启动评审；没有此能力时如实保持 PENDING，说明宿主限制，不能由创作会话自评冒充，不能代用户确认跳过。用户可以说“这版先不审”，但那是跳过一次判断，不等于通过。

## 2. 只审艺术，事实归门禁

结构、引用、时间、哈希、拍点数值这些是 checker 判过的事实，评审不复核、不重测、不重数。评审只回答本业务那几问：动作是否成立、机位与剪辑是否读得通、画面是否分层、有没有记忆点。

## 3. 投喂：导演台 + 提示词（舞蹈另加 cuts_manifest）

1. **导演台**：`core/quality/director-stand.md` 里本业务那一台，原文照贴，是这次审核的判断方向。
2. **提示词**：该业务 `prompts/` 下的全部段落文件，按序号给齐。
3. **切段与节拍**：只有舞蹈加这一项——`task/cuts_manifest.json` 原文，段界、拍点、`accent`、`lyric_events` 都在里面。没有它，“与音乐同拍吗”这一问就只能猜。

按 review_io_contract.py 内嵌本业务必要的导演设计依据原文，不重复造一份短剧 storyboard；参考图二进制及执行 Context 不入包。不做中间摘要层。由生成器从当前 Job 源及 prompt_file 映射生成完整投喂：

```bash
python dance-quality-system/build_review_request.py --route drama --project PROJECT --write
```

配置未建立时，短剧按 drama-plan 的 Job 数、舞蹈按 cuts_manifest 的段数、动作迁移按 master/transfer-plan 的 segments 数使用标准提示词路径；不以已有提示词文件数猜测覆盖。非标准路径用 build-config 的 prompt_file 映射。已有 build-config 时复用配置生成器的真实 Job 与提示词路径。

## 4. 回执

只回 `task/art-review.md`：首行“第几轮 / 被审的是哪一版提示词”；主体按导演台那几问各写一段大白话，点到具体段号；结尾一张清单「第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向」，一行一条，一次列完；末句一句判断：能往下走，还是还不能往下走。

不评分、不编号、不写字段、不写等级枚举、不写哈希、不改提示词。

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
