# 艺术与合理性审核的投喂（导演台 + 导演构思与设计依据 + 提示词；舞蹈另加 cuts_manifest）

审核只做三件事：**看完整设计和正文、同时回答艺术性与合理性问题、列一张待改清单**。不查字段、不算分、不写 JSON、不数哈希。

三种角色不许混：导演写、审核者判、脚本验事实。一个人干两件，结论就会变形。

## 一、发什么

1. **审核边界**——`core/quality/director-stand.md` 里共通合理性台及本业务台，原文照贴。它是按项目意图动态加载的方法边界，不是固定题面；题面由 `director_intent`、用户要求与创作重点生成。
2. **导演意图与风格契约**——`director_intent`（从现有母稿解析，含 declared/source/strategy/style_brief/review_focus/intent_sha256），用于按 L0 事实 / L1 任务类型 / L2 风格适配 / L3 项目专项动态审查。慢/快、静/动、固定/运动、无/有配乐本身不是缺陷；检查其是否符合总导演意图并落到具体声画。`declared=false` 时指出缺失决策，不套默认审美。详见 `core/quality/director-intent.md`。
3. **导演构思与设计依据**——导演原本的设计，同时也是合理性评审对象：`task/art-direction.json`（导演构思）、`task/dance-composition.json`（编排）、`task/storyboard.json`（镜头时间轴）、`task/reference-map.json`（参考权责）等，按 `dance-quality-system/review_io_contract.py` 的 `ROUTE_INPUTS` 取本业务那一份，原文内嵌。审核者先判断设计本身是否合理，再核对：设计想达到的，提示词做到了没有；提示词里出现的，设计里有没有依据。已有参考权责、状态资产、授权及 DICI/实际绑定证据随包提供（存在时），未提供明确未验证，不将缺少后续执行产物当成设计错误。**只给提示词，审核只能判文字写得好不好，判不了设计有没有落实。**
4. **提示词**——该业务 `prompts/` 下的全部文件，按序号给齐。这是评审对象。
5. **切段与节拍**——只有舞蹈加这一项：`task/cuts_manifest.json` 原文（段界、`beats[].local/global`、`accent`、`lyric_events`、`meta` 的 bpm/拍长/总时长）。舞蹈的节奏与音乐对照以此为事实依据，没有拍点就标未验证。

默认参考图片本身不入包（不强制视觉能力）；它管什么由 `reference-map.json` 说明。歌词分析、段计划、生成上下文不入包；事实（引用、时间、拍点数值、结构）由脚本在门禁里验，审核不复核、不重测、不重数。

| 业务 | 导演台 | 设计依据（原文内嵌） | 评审对象 | 附带 |
|---|---|---|---|---|
| 舞蹈 | 舞蹈导演台 | art-direction、dance-composition、storyboard、reference-map、music-analysis | `prompts/segNN.md` 全部段落 | `task/cuts_manifest.json` |
| 短剧 | 短剧导演台 | drama-plan（含 Shot）、episode-master、已有 reference-map/registry/canon 与用户要求 | `prompts/jobNN.md` 全部 job | 无 |
| 动作迁移 | 动作迁移导演台 | reverse-engineering 证据 JSON、motion-sequence、transfer-plan、reference-map | `prompts/segNN.md` 全部段落 | 无 |
| 视觉小说 | 视觉小说导演台 | story-master、原文事实账本 | `prompts/sceneNN.md` 全部分支 | 无 |

缺文件就写明“缺”，不许让审核者自己找；题面随项目变更，由 `director_intent`、用户要求与创作重点生成。作品艺术评议是可选的独立层，不替代 G1/G2/G3，也不替代最终成片验收。

## 二、回执

只回一个文件 `task/art-review.md`：首行“第几轮 / 被审的是哪一版提示词”；主体覆盖共通合理性和本业务适用问题，必须点到具体段号/节点/资产，并且对照设计依据说清「哪一处设计选择没有在提示词里实现它自己的意图」；结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），一行一条，一次列完；末句一句判断。

拿到清单的人一次改完，不再回头确认；改完进格式审计——格式是脚本的事，不占审核者的时间。

## 三、落到具体项目

`dance-quality-system/build_review_request.py --route <业务> --project <项目根> --write` 生成艺术评审的 `task/review-request.md`：导演台原文 + 导演意图与风格契约 + 切段与节拍（舞蹈）+ **导演构思与设计依据全文内嵌** + **提示词全文内嵌**（分节，提示词一节标明是评审对象）+ 回执要求，一份文件自足。审核读完这一份就作答，不再打开别的文件——每多开一个文件就多一轮，19 段散读就是 19 轮，慢的是这个。这份生成物是艺术评审投喂的唯一入口，不手抄、不改写。

提示词语义审核（G1/G2/G3）使用独立的 `task/prompt-review-request.md`（`build_review_request.py --prompt-audit --write` 或 `h3av review audit` 生成），回执写 `task/prompt-audit.md`；不要与艺术评审的 `task/review-request.md` / `task/art-review.md` 混用或互相覆盖。G1/G2/G3 方法与独立性分别见 `prompt-self-audit.md`、`review-protocol.md`。

回执只留判断与清单，不留分数、不留等级枚举、不留哈希。下一轮看首行就知道审的是哪一版。
