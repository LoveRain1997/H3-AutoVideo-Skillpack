# Whole-Work-First Principle（完整作品优先原则）

**适用**：dance / drama / motion_transfer / galgame 四条业务线。优先级高于各业务内部流程，任何分段写作都不得绕过。

## 一、原则

1. 创作单位是**完整作品**，不是模型的执行片段。15 秒、20 拍、一次生成上限都只是执行限制。
2. 开工前一次性注入：本业务**全部 Skill 有效指令**（读原文，不读 README 摘要、不读目录）、**动作/摄影/剧本/人物等知识库真实条目**、**全部参考物料**（图、参考视频、音频、剧本、上一集结尾帧）、**用户约束**、**引擎与实际工作流能力**。
3. 在同一个创作上下文里一次性完成整件作品：结构、节奏、动作/剧情发展、人物、镜头与转场、连续性、完整时间轴，写成**母稿**（第一帧到最后一帧的连续稿）。
4. 母稿通过艺术评审后，才按音频切片、镜头长度、帧数与模型时长切成 N 个执行单元。
5. **分段是交付格式转换，不是第二次创作**：不许重新编舞、重新编剧、换镜头、加转场、改人物行为、改摄影语言。

## 二、四条线的创作单位

| 路线 | 完整理解和创作的单位 | 母稿文件 | 执行单位 |
|---|---|---|---|
| 舞蹈 | 整支舞 / 完整 MV | `task/master-prompt.md` | 按音频切片与时长切段 |
| 短剧 | 整集剧情 | `task/episode-master.md` | 按镜头与时长切段（常见 15s 级，按实际镜头长度定） |
| 动作迁移 | 完整源动作序列与迁移方案 | `task/transfer-master.md` | 按模型能力切段 |
| Galgame | 完整故事、角色关系与分支结构 | `task/story-master.md` | 场景 / 节点 / CG / 对白资源 |

## 三、注入清单（缺一项即视为前置未完成）

- Skills：本业务导演 + 编舞/编剧 + 摄影 + 音乐/剧本分析 + H3 提示词规范 + 质量评审，全部读原文。
- 知识库：动作库 Rev.1.14 的逐条身体机制、摄影库的机位与运镜规则、人物锚定与连续性规则；只给标题等于没给。
- 物料：人物/服装/场景图、参考视频、完整音频、剧本或小说原文、上一集结尾帧。
- 约束：用户要求、引擎能力（例如 Ref2VA 只接受图像参考，就不能假设存在视频 guide）。
- 区分两层：Skill 与知识库是创作指导，物料是本次真实依据；**都不许整段复制进最终提示词**。

## 四、分割的双向上下文

每个执行单元必须同时拿到：

1. 母稿对应时间段；
2. 上一段出口状态：位置、支撑、朝向、手脚、服装/道具余动、光线条件；
3. 本段原定动作或剧情、镜头路径、对白与时间位置；
4. 下一段入口状态，确保本段收得住。

禁止为了让单段跑通而把人拉回标准站姿、正面机位或固定初始位；禁止在分段阶段补写母稿里没有的动作或台词。

**上一段实际生成帧**可提取 2–3 张作为下一段参考，必须明确标注"上一段生成帧"，不得被当成新的人物或场景参考图。

## 五、能力诚实

引擎装不下母稿里的设计时（例如需要视频 guide 但工作流只吃图），必须在母稿阶段就改写为可执行方案并写明损失，不许在转换时谎称能力没有损失。

## 六、硬门

两套门，任一不过不得编译提示词、不得交给 Runner：

- `python -I -X utf8 -B tools\check_creative_context.py <项目根>`——输入完整性：六个 Skill 是否全文读过（比对文件哈希与行数）、图片是否真的看过（哈希 + 看见什么）、音频是否真的听过、约束与引擎能力是否记录在案。
- `python -I -X utf8 -B tools\check_prompt_batch.py <项目根>`——产物完整性：段数与 `cuts_manifest.json` 一致、段号连续唯一、全部提示词与母稿同一 `version`、时长与切片一致、全部晚于母稿。

## 七、输入完整性确认（强制，不许 AI 自勾）

开工前把 `task/creative_context.json` 写出来，每个状态都要有可核验证据；`check_creative_context.py` 会拿文件哈希与行数对账。

```yaml
CREATIVE_CONTEXT_CHECK
skills:            # 六个 Skill 全文，不是开头 40 行
  dance-director:        {path, sha256, total_lines, read: full}
  dance-choreography:    {path, sha256, total_lines, read: full}
  music-analysis:        {path, sha256, total_lines, read: full}
  h3-camera-director:    {path, sha256, total_lines, read: full}
  reference-mapper:      {path, sha256, total_lines, read: full}
  h3-multimodal-prompt:  {path, sha256, total_lines, read: full}
knowledge:         # 条目级，不是目录级
  motion-catalog:        {path, sha256, sections_read: [A, B, C, D], entries: [...]}
  camera-position-catalog: {path, sha256, section: I}
  camera-discipline:     {path, sha256, section: E}
assets:
  images:                [{path, sha256, inspected: true, what_i_saw: "…"}]
  audio:                 {path, sha256, listened: true, what_i_heard: "…"}
  cuts_manifest:         {path, sha256}
  lyrics:                {path, sha256}
  lyric_analysis:        {path, sha256}
  user_constraints:      [{text, source: user_message}]
execution:
  workflow_graph:        {path, sha256}
  engine_capabilities:   ["9:16", "1.0MP", "24fps", "audio_input", "ref_image_slots:8"]
design:
  dance_composition:     {path, sha256}
  storyboard:            {path, sha256}
gate:
  contract:              {status: CONTRACT_PASS, file: "…"}
```

缺一项就是 `CONTEXT_INCOMPLETE`：不许开始编舞，不许写母稿，不许写分段。

这些记录只用于流程对账，**不是画面禁令**：用户要求放开创作（换景、加道具、加天体、改调色、加特效）就按用户意图执行，不拿参考图或记录去卡创作，也不把否定清单写进提示词。

## 八、正式创作链（九步，顺序不可换）

1. 完整注入（第六、七节的门）。
2. 完整音乐分析：以 `music-analysis` 与实际音频为准，出乐句、强拍、情绪、高潮、留白、切点；`cuts_manifest.json` 只提供时间事实，不代替音乐理解。
3. 全片编舞设计：跨 A/B/C/D 章比较候选，按身体机制、入态出态、空间路径、服装物理写 `dance-composition.json`。**不为填满段数强造 Hero**；过渡、细节、留白段允许没有 Hero。
4. 全片摄影设计：按 `h3-camera-director` 与 E、I 章写 `storyboard.json`，与编舞共用同一条段内时间轴。
5. 合同检查：`check_composition.py contract` 必须得到真实 `CONTRACT_PASS`；`CONTRACT_BLOCKED` / `NOT_RUN` 一律停。
6. 全片母稿：在已通过的编舞与分镜上一次性编译，不重新编舞。
7. 切分 N 段：按切片时间与执行上限派生，继承上一段出口与下一段入口。
8. 双重验收：`validate_prompts.py` 查结构，独立评审查身体、摄影、音乐关系、参考保真、段间连续；确认 19 个文件同一版本。
9. 执行：通过验收才交 Runner；执行失败单独记录，不许拿 `BUILD OK` 反证提示词质量。

## 九、批量写出完整性（防止新旧混版）

- 写前记录预期段数与段号清单；写后逐项对账：数量、段号、时长、版本号。
- 每份提示词与母稿都带 `version:`，同一批必须完全一致。
- 任一段写入失败或漏写 → 整批标记 `INCOMPLETE`，不许进入验收。
- 临时脚本可以存在，但只能当"写入器"，不许成为第二套创作权威；写入结果必须过 `check_prompt_batch.py`。

