# 上游故事开发 — package-and-boundaries

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。适用任务才读取，不将原文的示例或历史做法视为新门禁。

## 4. 产物组织

故事开发使用独立工作区，不与 H3 执行工程混用。建议目录：

```text
story/
  00-package.md            # 故事包索引 + 路由记录 + 决策状态（交棒必须）
  brief.md                 # 用户事实、授权、AI 提案、未知项
  premise.md               # 命题、梗概、故事引擎、结局方向
  characters.md            # 人物档案与人物弧
  relationships.md         # 关系图：欲望、债务、秘密、误解、权力差
  world.md                 # 规则、代价、社会后果
  information.md           # 信息不对称账本：谁知道/误以为什么/何时揭示/揭示后改变什么
  outline.md               # 结构、章节/剧集/路线功能表
  style.md                 # 文风或对白基准
  state.md                 # 已发生事实、人物状态、认知与未完成事项（小说用 novel-project-state.md 的 05-state.md）
  summaries.md             # 小说章节摘要：发生了什么、留下什么后果（或 novel-project-state.md 的 06-summaries.md）
  manuscript/              # 小说章节正文
  screenplay/
    00-delivery.md         # 作品形态、交付级别、完成度、文件索引
    04-screenplay.md       # 短剧剧本正文，不是大纲
    05-continuity.md       # 时间、地点、道具、人物状态、信息边界
```

这是**建议布局**，不是新 Schema，也不是执行合同。**`00-package.md` 是交棒索引与流程记录，必须存在**；其余文件可按项目合并，但故事核心、人物档案、关系图、世界规则、信息不对称账本的内容不能缺。项目已有 `task/common/canon.json`、`decisions.jsonl` 时，故事事实应写回既有权威，不复制成第二套。Galgame 路线与节点最终只落 `task/galgame/story-master.json`。

`00-package.md` 至少包含：

```text
## 路由记录
| 阶段 | 状态 | 触发/跳过原因 | 输入素材 | 上游产物 | 实际 Skill | 输出文件 | 决策依据 |
|---|---|---|---|---|---|---|---|
| 故事开发 | executed | ... | ... | ... | story-developer | ... | ... |
| 故事交棒 | executed | ... | ... | ... | story-developer | ... | ... |

## 决策状态
decision_mode: interactive | unattended
user_confirmation: confirmed | not_obtained
assumptions: ...
tradeoffs: ...
open_risks: ...
```

## 5. 硬边界

- 不因“全自动 / 无人值守 / 不要打断”跳过本 Skill；授权只改变等待方式，不改变故事开发阶段。
- 不把用户未回答的问题写成已确认；无人值守时必须自答并标记 `user_confirmation: not_obtained`。
- 不把角色图、设定图、场景图当作完整故事；素材只支持视觉判断，不替代故事方向、人物关系、冲突与结构。
- 交棒必须带 `story/00-package.md`；没有路由记录的故事包不算完成。
- 不写 `prompts/jobNN.md`、Scene/Shot/Job、镜头表、H3 提示词、音频时间轴或资产清单。
- 不把大纲、梗概、分集表或“省略关键场面”冒充完整剧本；完整剧本必须有场景正文、动作与对白。
- 不探测 ComfyUI、Tela、模型、工作流、显存或运行环境。
- 不生成图片、视频、音频；不调用生成工具。
- 不创建第二份 Canon、第二份人物权威、第二份 route graph、第二份导演计划。
- 不静默保存用户的私人偏好为长期记忆；需要记忆时先说明并得到确认。
- 不复制现有作品的人物、情节、对白或作者声音；参考只提取可观察的技法。
- 不把“字数达标”“分支很多”“每章有钩子”“能跑”当成故事成立。

## 6. 交付前自检

```text
[ ] 我能用一句话说清这个故事，而不是只列设定
[ ] 主角有想要的、需要的、害怕的，且三者发生冲突
[ ] 对抗者有合理逻辑，不是等待被打败
[ ] 关键事件由人物选择导致，不是巧合堆叠
[ ] 信息揭示改变了关系、选择或代价
[ ] 每个主要人物有可区分的声音
[ ] 每个章节/场景/节点有明确功能
[ ] 短剧已明确单集/多集，交付的是剧本正文，不是大纲或梗概
[ ] 小说正文、章节摘要与状态账本三者同步，不用摘要冒充章节
[ ] 没有把提案写成事实，没有越过改编授权
[ ] 无人值守时完成了 2–3 个方向的比较，并自答了高影响问题
[ ] `00-package.md` 记录了路由、输入、输出、假设、取舍、未解决风险
[ ] 没有把 AI 的选择写成用户确认
[ ] 没有提前进入镜头、提示词、资产或引擎
[ ] 交接写清了已确认、待确认、下一步
```

## 7. 与其他 Skill 的关系

| Skill | 关系 |
|---|---|
| `intent-router` | 识别“故事种子/原创写作”状态，先路由到本 Skill；故事方案成立后再进入具体媒介与执行路线 |
| `novel-to-assets` | 接收已完成小说/剧本，抽资产与剧情节段；本 Skill 不替它做资产 |
| `drama-director` | 接收成立的故事与剧本，做整集导演、Scene/Shot/Job 与 H3 提示词 |
| `galgame-director` | 接收故事、人物、路线因果，写 `story-master.json` 与可玩节点 |
| `creative-orchestrator` | 在故事方案确定、用户明确要做视频项目后，管理 H3 项目生命周期；故事开发本身不建 H3 工程 |

## 8. 参考

以下路径相对 **Skillpack 根目录** `SKILLPACK_ROOT`（不是 `skills/story-developer/`）。

- `references/creator-interview-protocol.md`：提问、分层、失败模式与首轮话术。
- `references/narrative/story-architecture.md`：故事引擎、人物弧、因果、信息差与结构选择。
- `references/narrative/novel-writing.md`：视角、场景、章节功能、文风、续写与修订。
- `references/narrative/novel-project-state.md`：小说状态账本、章节摘要、逐章循环、完成门槛与 retcon。
- `references/narrative/screenplay-writing.md`：短剧剧本格式、场景事件、对白、潜台词与交棒。
- `references/narrative/screenplay-delivery.md`：完整短剧九项、单集/多集分流、交付模板与交棒清单。
- `references/narrative/visual-novel-writing.md`：玩家决定权、选择后果、路线与节点文本。
- `references/narrative/story-regression-cases.md`：STORY-01–19 行为评估输入与期望。
