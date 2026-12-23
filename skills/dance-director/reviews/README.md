# 舞蹈艺术审核

> 先读 `core/quality/review-protocol.md`；导演台在 `core/quality/director-stand.md`，投喂规则在 `core/quality/review-prompt.md`。

> 与导演主权制度 + H3 Prompt Integrity Rev.1 的边界：本审核是**艺术判断**（动作与音乐是否同拍、镜头是否服务动作、有没有记忆点），一轮建议、不评分、不阻断。提示词由主窗口亲自写、禁止 fan-out 子代理代写，不得压缩/简化/替换导演设计（主权制度 `core/quality/director-sovereignty.md`）；几何/时间矛盾（OTS 与可见人物、同一时刻两个位置、机位与动作冲突、服装/道具权威冲突）由独立 AI 生成前用 G2/G3 审计，分级 BLOCK/FIX/REVIEW/PASS，规范 `core/quality/h3-prompt-integrity.md`、指令 `core/quality/prompt-self-audit.md`；艺术审核不代替它，也不被它代替。

舞蹈只做一份审核，不分维度、不评分、不逐段打分。审核对象是 `prompts/seg01–19.md` 全片正本，事实核对读项目指定的音乐分析与编排、分镜、段计划。

六个问题对整部作品各答一次：全片有发展吗（开场到结尾哪一项状态真的改变、后段是否只是重复） / 动作成立吗 / 与音乐同拍吗 / 镜头服务动作吗 / 画面分层吗 / 有记忆点吗。另加一项表演判断：舞者神态是否与音乐及身体动作形成统一表演，面部表达是否自然，有没有值得记住的表情瞬间——仍是艺术判断，不新增打分维度。结论写成 `task/art-review.md`：六问各一段 + 表演判断一段 + 一张待改清单，末句一句能不能往下走。
