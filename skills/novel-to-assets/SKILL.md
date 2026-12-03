---
name: novel-to-assets
description: Extract characters, scenes and props from a novel into generation-ready assets plus drama segments, never storyboards. Use when the user supplies a novel/script for short-drama video generation.
---

# novel-to-assets —— 小说 → 角色/场景/道具 + 剧情节段（无分镜）

用导演台 `novel-script` 的 P1–P5 方法论处理小说正文：拆章取爽点 → 心理叙述视觉化 → 人物场景合并 → 单集化切分与卡点 → 台词口语化。但**产物只有资产与剧情节段，绝不出分镜**。

## 用户选项（先过 USER_INPUT_GUIDE.md）

- **改编范围**：完整文本 / 当前章节 / 指定剧情 / 先做一集试片（推荐首次）/ 按集数时长。没有文本时请上传 TXT/DOCX/Markdown 或粘贴正文；不要让用户输入 P1–P5 流程参数。
- **改编忠实度（写 `project.json.user_options.adaptation_fidelity`）**：`strict` 严格忠于原文（默认）/ `light` 轻度短剧化（推荐，轻微口语化）/ `fast` 强节奏改编（可重排合并，核心设定不变）/ `visual_only` 只视觉化不改文字。选 `strict` 或 `visual_only` 时**禁止自动润色台词和原文**——此项决定「逐字保留」与 P5「台词口语化」的优先级。
- **时长/节奏**：只问成片范围（30–60 秒 / 1–3 分钟推荐 / 3–5 分钟 / 完整故事 / 自定义）与节奏偏好（快冲突 / 标准有铺垫推荐 / 慢氛围 / 自动）；AI 按剧情节点与对白长度拆段，服从工作流单段上限。这些是体验预设，不是 H3 保证规格。
- **资产策略**：已有图锁定（推荐）/ 部分图+缺失补齐 / 全部生成 / 只出角色设定图。AI 先给资产清单与合并建议，同一角色不得因场景不同重复建身份；用户只确认名称、重要形象差异和关键道具。
- **声音/口型**：保留原音原对白 / 生成角色对白（**仅工作流确有音频生成能力时开放，提示词请求不等于工作流能力**）/ 旁白 / 无对白环境声 / 先无声后配音；口型=全部同步（推荐正面镜头）/ 指定角色台词 / 旁白不需要 / 不做。语言默认沿用原文或用户明确指定，方言口音须明确，不按角色姓名猜测；音色默认「自动匹配角色（推荐）」。
- **字幕**：当前包与 Runner 无字幕输出契约——只记录用户意图并标注「当前工作流/Runner 暂不支持」，主流程不承诺字幕文件或烧录。

## 硬规则

1. **只产三类资产**：character（角色，含身份/服装/体貌）、scene（场景，含时间/光线/空间）、prop（道具，含材质/持物关系）。每项写一条完整、自包含、可直接送生图工作流的英文 prompt（身份/空间/光线/风格锁定，不写「同上」）。
2. **参考图职责**：角色图=身份与服装；场景图=世界与光线；道具图=可争夺证据。不要拿角色图当场景图，不要把拼版/站姿/灰底继承进成片。
3. **剧情节段**来自 P4 的分集地图：每段 `{id, prompt, seconds, ref_assets[]}`。prompt 是给用户视频工作流的完整 H3 提示词（六段式；参考标签与 ref_assets 顺序同源）；段落有局部状态变化与卡点，但**不拆成镜号**。
4. **P2 视觉化阶梯**：内心戏优先行动后果/可争夺证据，禁止无信息量的假运动。
5. **台词与原文**：可见文字/歌词一律逐字保留不编造；对白按用户选定的 `adaptation_fidelity` 执行——`strict`/`visual_only` 逐字不改，`light` 仅轻微口语化，`fast` 可压缩但不改核心设定。未询问用户时默认 `light`，不得静默偏向强改编。

## 输出

写进 `project.json` 的 `assets[]` 与 `scenes[]`（schema 见 `schemas/project.schema.json`）。每段 `ref_assets` 只能引用已定义的资产 id，否则 run_all.py 会指名报错。
