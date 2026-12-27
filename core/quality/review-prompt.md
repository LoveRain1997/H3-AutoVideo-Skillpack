# 艺术与合理性审核提示

本文件说明如何为一个项目动态组装并交出自己的艺术评议会话。审核政策与独立审核职责见 [REVIEW_POLICY.md](../../REVIEW_POLICY.md) 与 [review-protocol.md](review-protocol.md)。

## 生成请求

在项目根目录运行：

```bash
python dance-quality-system/build_review_request.py --route <dance|drama|motion_transfer|galgame> --project <项目根>
```

命令把“导演台 + 导演意图 + 设计依据 + 当前提示词全文 + 当前轮次问题”直接打印到 stdout；**不默认写入 `task/review-request.md`**。把 stdout 中的文字交给未参与导演、编舞和写提示词的另一位评审者（或用户在会话中临时开启的独立评议）即可。

提示词独立审核使用：

```bash
python scripts/h3av.py review audit --project <项目根> --route <route> --native CREATOR_SESSION
```

CLI 会动态组装 `prompt_art_review/v2` 请求，由宿主转交独立子代理/会话，返回的 JSON 写入既有 `task/reviews/prompt-review-calls/`；不需要 `task/prompt-review-request.md` 或 `task/prompt-audit.md`。

## 评审者要做什么

- 把整部作品作为一件作品通读，先判断创意、导演意图、结构、节奏、人物/动作/表演与镜头/声音设计是否成立，再判断提示词是否真正表达并兑现了这些设计。
- 指出具体段落/镜头/位置、实际问题和最小修改方向；对照设计依据说明哪一处意图没有被实现，而不是只检查“有没有写”。
- 只在存在根本问题（BLOCKER）或明显损害作品质量的 MAJOR 问题时阻断受影响目标；MINOR 与机会建议写在反馈中，不阻断。
- 点评结论直接返回当前会话，不默认生成或修改项目内的 Markdown 报告文件。确实需要给用户留档时，由用户明确要求后按需导出，不作为门禁或默认产物。
- 评审正文直接按"位置 + 实际问题 + 影响 + 最小修改"生成：不写空泛赞美、意义拔高与模糊归因，证据不足保持不确定（生成时要求，不是写完再删；去 AI 味写法见[去 AI 味写作规范](../../references/writing-anti-ai-slop.md) §2、§5）。

## 边界

- 机器合同、哈希、引用、时间轴与结构由 CLI 检查；评审者把精力放在艺术判断和设计落地上，不复核或重测机器事实。
- 不为了凑格式、镜头数或固定套路要求导演修改；没有实质问题可以明确说“整体成立，无需修改”。
- 图片、视频等视觉产物是否实际看过必须诚实区分：纯文字评议不能声称已验收成片画面；最终成片验收见 `REVIEW_POLICY.md` 与 `h3av film-review`。