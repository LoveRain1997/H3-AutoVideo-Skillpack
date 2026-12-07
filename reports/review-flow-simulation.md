# 艺术审核流程干跑（四条业务）

生成时间：2026-12-08 05:51

只核对“该给的在不在、名字对不对、事实是不是只有一份”。不评作品、不出分数、不写假评语。

## 舞蹈 MV（dance）

项目根：`D:\Users\Administrator\StudioProjects\2026-12-silver-fairy-moonlit-dance-mv`

**投喂包·附件**

- 已有：prompts → prompts/seg01.md（共 19 个）
- 已有：prompt_index → prompts/all_prompts.md
- 已有：music_facts → docs/audio_analysis.json
- 已有：cuts → audio/segments/cuts_manifest.json
- 已有：composition → task/dance-composition.json
- 已有：storyboard → task/storyboard.json
- 已有：plan → task/segment-plan.json
- 已有：trace → task/knowledge_trace.json
- 已有：decisions → task/creative_decisions.json
- 已有：reference_map → task/reference-map.json

**投喂包·固定的题**（5 问，不随项目变）

1. 动作成立吗——重心、支撑、呼吸、惯性讲得通吗
2. 与音乐同拍吗——峰值、停顿、收放落在拍点与乐句上吗
3. 镜头服务动作吗——机位随身体走吗，方向感、距离感读得懂吗
4. 画面分层吗——前景、人物、背景站得住吗，光有来处吗
5. 有记忆点吗——每段至少一个能记住的瞬间吗

**事实单源**：`docs/audio_analysis.json` —— 只给这一份，其余从它派生，数字打架以它为准

**回执**：`task/art-review.md` —— 首行写“第几轮 / 被审的是哪一版提示词”，主体是上面几问的答案，结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），末句一句判断。不写哈希、不写分数

**经验升级**：`task/art-review-upgrade.json` —— 一条写三样：问题、动哪个文件、怎么改

---

## 短剧（drama）

项目根：`C:\Users\Administrator\AppData\Local\Temp\review-flow-xl_hdmf9\drama`（临时占位，只验证名字与结构，不代表真实作品）

**投喂包·附件**

- 已有：plan → task/drama/drama-plan.json
- 已有：storyboard → task/drama/storyboard.json
- 已有：script → task/drama/script.md
- 已有：reference_registry → task/common/reference-registry.json

**投喂包·固定的题**（5 问，不随项目变）

1. 意图读得出来吗——观众要知道的那件事，画面给了吗
2. 关系与权力写出来了吗——站位、视线、距离说清谁强谁弱吗
3. 节奏对吗——每个 beat 都有可见落点吗
4. 表演可信吗——反应先于台词吗，沉默里有内容吗
5. 美术一致吗——光、色、质地在一片里不漂吗

**事实单源**：`task/drama/drama-plan.json` —— 只给这一份，其余从它派生，数字打架以它为准

**回执**：`task/art-review.md` —— 首行写“第几轮 / 被审的是哪一版提示词”，主体是上面几问的答案，结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），末句一句判断。不写哈希、不写分数

**经验升级**：`task/art-review-upgrade.json` —— 一条写三样：问题、动哪个文件、怎么改

---

## 动作迁移（motion_transfer）

项目根：`C:\Users\Administrator\AppData\Local\Temp\review-flow-xl_hdmf9\motion_transfer`（临时占位，只验证名字与结构，不代表真实作品）

**投喂包·附件**

- 已有：prompts → prompts/seg01.md
- 已有：reference_video → refs/reference.mp4
- 已有：mechanism → task/mechanism.json
- 已有：plan → task/segment-plan.json

**投喂包·固定的题**（5 问，不随项目变）

1. 机制保真吗——受力、支点、发力顺序来自参考吗
2. 身份稳吗——脸、发型、体型在运动里漂吗
3. 时空一致吗——速度、惯性、接触点对得上吗
4. 改编可见吗——改动有据、说得清吗
5. 不是描摹吗——是新身体做出这件事吗

**事实单源**：`task/mechanism.json` —— 只给这一份，其余从它派生，数字打架以它为准

**回执**：`task/art-review.md` —— 首行写“第几轮 / 被审的是哪一版提示词”，主体是上面几问的答案，结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），末句一句判断。不写哈希、不写分数

**经验升级**：`task/art-review-upgrade.json` —— 一条写三样：问题、动哪个文件、怎么改

---

## 视觉小说（galgame）

项目根：`C:\Users\Administrator\AppData\Local\Temp\review-flow-xl_hdmf9\galgame`（临时占位，只验证名字与结构，不代表真实作品）

**投喂包·附件**

- 已有：branches → task/galgame/branches.json
- 已有：visual_notes → task/galgame/visual-notes.md
- 已有：assets → task/galgame/assets.json

**投喂包·固定的题**（4 问，不随项目变）

1. 分支有意义吗——不同选择通向不同处境吗
2. 角色声音一致吗——跨分支是同一个人吗
3. 节奏可读吗——文本量、停顿服务于阅读吗
4. 图文分工吗——画面给在场的、文字给不在此处的吗

**事实单源**：`task/galgame/branches.json` —— 只给这一份，其余从它派生，数字打架以它为准

**回执**：`task/art-review.md` —— 首行写“第几轮 / 被审的是哪一版提示词”，主体是上面几问的答案，结尾一张清单（第X段 ／ 引用原句 ／ 哪里不对 ／ 改成什么方向），末句一句判断。不写哈希、不写分数

**经验升级**：`task/art-review-upgrade.json` —— 一条写三样：问题、动哪个文件、怎么改

---

## 结论

四条业务的投喂包都齐，可以交给审核者。

舞蹈用的是真实项目 `D:\Users\Administrator\StudioProjects\2026-12-silver-fairy-moonlit-dance-mv`；其余三条用示例目录核对，缺的用占位补齐验证结构。

下一步：拿这四个投喂包各开一个没参与创作的会话，让它按本业务的题审一遍，回四个 `task/art-review.md`。
