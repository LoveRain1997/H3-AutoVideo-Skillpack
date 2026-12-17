# 评审协议（Review Protocol）

> 适用全部路线。艺术回执正文固定 `task/art-review.md`；投喂固定 `task/review-request.md`。门禁只认正式证据 `task/reviews/receipt.json`（或用户跳过 `skip.json`），`art-review.md` 本身不会把 review 刷成 REVIEWED。投喂与正文两处名字由 `dance-quality-system/review_io_contract.py` 锁定，改名先改那里与测试。

## 1. 独立性

评审与创作必须是**不同会话**：写提示词的人不给自己下结论。评审由 Skill / 编排器在作品定稿送审时**自动启动**，不向用户要评审人，也不要求用户另开一个会话。用户可以说“这版先不审”，但那是跳过一次判断，不等于通过。

## 2. 只审艺术，事实归门禁

结构、引用、时间、哈希、拍点数值这些是 checker 判过的事实，评审不复核、不重测、不重数。评审只回答本业务那几问：动作是否成立、机位与剪辑是否读得通、画面是否分层、有没有记忆点。

## 3. 投喂：导演台 + 实际设计依据 + 提示词（舞蹈另加 cuts_manifest）

1. **导演台**：`core/quality/director-stand.md` 里本业务那一台，原文照贴，是这次审核的判断方向。
2. **提示词**：该业务 `prompts/` 下的全部段落文件，按序号给齐。
3. **切段与节拍**：只有舞蹈加这一项——`task/cuts_manifest.json` 原文，段界、拍点、`accent`、`lyric_events` 都在里面。没有它，“与音乐同拍吗”这一问就只能猜。

编排、分镜、母稿、参考权责与实际导演依据必须随审查范围提供原文；只给提示词无法辨认摄影设计被模板化。图片/音频未实际传入时只审声明与文本，不声称观察素材。短剧 Shot 在 drama-plan 内，不要求另造 storyboard。G2/G3 生成前语义完整性由 prompt-self-audit.md 的现行合同约束；这里的一轮艺术建议不作为审美分数门禁。可用 review audit 显式调用独立进程，复用现有三份文本，不将文本审核签成成片回执。

## 4. 回执

只回 `task/art-review.md`：首行“第几轮 / 被审的是哪一版提示词”；主体按导演台那几问各写一段大白话，点到具体段号；结尾一张清单「第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向」，一行一条，一次列完；末句一句判断：能往下走，还是还不能往下走。

不评分、不编号、不写字段、不写等级枚举、不写哈希、不改提示词。

### 4.1 正式门禁证据

写完 `art-review.md` 后，由同一评审会话落一份可复核的 receipt：

```bash
python scripts/h3av.py review write --project <项目目录> \
  --reviewer <独立评审会话标识> \
  --artifact prompts/seg01.md --artifact prompts/seg02.md
```

- receipt 记录 `task/review-request.md` 与每个被审产物的 SHA256；
  首轮之后任何一份被审提示词改动，都会让状态回到 PENDING。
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
