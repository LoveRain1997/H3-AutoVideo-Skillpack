# 参考图权责映射 — multi-person

> 原章节号保留，跨章节查 [核心入口](../SKILL.md)。原文内未加链接的相对路径按原 SKILL.md 所在目录或仓库根解释。v2 先读核心入口及适用条款；旧版全文覆盖仅适用 v1。

## 5. 图1本身含多人时的锚定（WHO / WHERE / WHEN，强制）

**触发条件**：`<Picture 1>` 一张图里就出现 2+ 人物（合照、双人设定图、多人海报），且没有参考视频。注意与 motion_transfer 的「源视频多 performer → 图1角色映射」区分：那里编号锚的是源视频 performer，这里编号直接锚图1里的每个人。

**核心原则**：先给每个人建立独立 Subject 身份 → 再建立人物之间的位置关系 → 把身份锚定贯穿整个视频。**禁止用「左边的人 / 右边的人」代替人物身份**——左右只是初始定位，不是身份。

### 5.1 分配唯一身份（WHO）

- 以图1为人物和场景的主要依据，按画面**初始位置从左到右**分配 `<Subject 1>` / `<Subject 2>` / `<Subject 3>`…。
- **Subject 编号 = 人物身份，一旦分配不可改变**；左/中/右只是图1中的初始空间定位。
- 后续人物移动、交换站位、镜头切换，编号都不变。不得因为某人后来走到画面右侧就把他从 `<Subject 1>` 改成 `<Subject 2>`。
- **确认门**：若用户知道角色名或有明确身份主张，必须先问用户确认「哪个 Subject 对应谁」，不能只凭左右自行认定；无人可问时按初始位置分配并在 `reference-map.json` 标注 `identity_source: "initial_position"`。

### 5.2 每人独立身份特征（禁止合并描述）

每个 Subject 单独写：绑定到该人的参考图（脸部只引用参考图，不写五官/脸型/肤色）、发型与发色、服装、配饰、体型与身高、初始位置、人物关系。目的是让模型能区分每一个人；多人同框也不能靠五官文字区分，靠独立编号 + 参考图绑定 + 非五官特征（发型发色/服装/配饰/体型）+ 站位。

- 反例（禁止）：`Two beautiful characters standing together, wearing their original outfits.`
- 正例：分别定义 `<Subject 1>` = 图1左侧人物（其脸部如 <Picture 1> 所示，保留图中发型/服装/身体比例），`<Subject 2>` = 图1右侧人物（其脸部如 <Picture 1> 所示，同样各自独立）。
- 不得把两个角色的特征合并成一段共同描述，否则会出现串脸、趋同、服装互换。

### 5.3 空间关系锚定（WHERE）

除身份外，明确图1的原始构图：谁左谁右、谁前景谁背景、两人距离、是否遮挡/接触/牵手、各自身体朝向与视线方向。

- **身份与站位是两个独立约束**。若动作要求交换位置，允许空间位置变化，但禁止交换身份、参考绑定、服装（脸部始终跟随各自绑定的参考图，不靠五官文字追踪）。
- 沿用原图互动关系，不擅加图1里没有的身体接触。

### 5.4 Picture → Subject 映射（防止外观串位）

按 Picture → Video → Audio 三参考分层：

| 参考 | 权限 |
|---|---|
| `<Picture 1>` | 多人原始构图、人物身份、环境与场景的权威依据 |
| `<Picture 2>` / `<Picture 3>` | 指定 Subject 的人物外观补充，必须显式声明对应谁 |
| `<Video 1>` | 只提供动作、镜头、剪辑与运动参考 |
| `<Audio 1>` | 只提供节奏、时间与声音参考 |

- 必须写死 `<Picture 2> → <Subject 1>`、`<Picture 3> → <Subject 2>` 之类的映射。
- 不得只把多张人物图丢给模型却不指定对应，否则必然串位。
- **图1本身就是多人最终效果图时**：图1是多人身份与原始构图的权威；其他人像只能补充对应角色，不能重新解释或覆盖图1里其他人物。

### 5.5 提示词组织（交给 h3-multimodal-prompt 落地）

本 Skill 只产出 Ref2VA 六段字段族（`subject_definitions` → `summary` → `retention_analysis` → `detailed_description` → `overall_soundscape` → `non_diegetic_music`，见 h3-multimodal-prompt §2/§4）。每张参考图的权责在 `retention_analysis` 里逐条声明，正文按 `subject_definitions` 定义的角色使用标签。

Ref2VA 的多人锚定写法：`subject_definitions` 里写死 `<Picture N> → <Subject M>`，`retention_analysis` 逐图给关系词（`fully_preserved` 等），身份与场景的绑定落到 `detailed_description`。可直接照下面这段：

```text
subject_definitions:

<Subject 1>:
The person initially positioned on the left side of <Picture 1>.
Maintain this subject's own facial identity, hairstyle, hair color,
clothing, body proportions and distinctive visual appearance.

<Subject 2>:
The person initially positioned on the right side of <Picture 1>.
Maintain this subject's own facial identity, hairstyle, hair color,
clothing, body proportions and distinctive visual appearance.

summary:
Two distinct people from <Picture 1> carry their own identities through the described actions.

retention_analysis:
<Picture 1> — fully_preserved: identities, hairstyles, clothing, body proportions and the original composition.
<Picture 2> — partially_preserved: [只补第二角色的外观，不覆盖图1构图；没有则删掉本行]

detailed_description:
[Shot 1]
<Picture 1> is the authoritative visual reference for the original
multi-person composition, character identities, environment and scene.

Keep <Subject 1> and <Subject 2> as two distinct, individually
identified people throughout the entire sequence.

Their Subject identities remain unchanged even when their screen
positions, poses, body orientations or interactions change.

Preserve each person's original visual identity independently.
Maintain the intended spatial relationships and interactions
between the subjects according to the described actions.

overall_soundscape: [环境声；无则 explicit silence]

non_diegetic_music: [配乐；无则 explicit silence]
```

人数必须显式锁定（`<Picture 1>` 有 N 人就定义 N 个 Subject，不增不减）。

### 5.6 防错表

| 常见问题 | 正确处理方式 |
|---|---|
| 两人长相逐渐趋同 | 每人独立定义身份特征 |
| 左右身份互换 | Subject 编号固定，不随位置变化 |
| 服装互换 | 服装归属于各自 Subject |
| 生成第三个人 | 明确图1人数及各 Subject 对应关系 |
| 两人变成一人 | 明确每个 Subject 独立且持续存在 |
| 参考图导致串位 | 显式声明 Picture → Subject 映射 |
| 移动后身份丢失 | 以身份特征追踪，不只依赖画面位置 |

**三层锚定记忆法**：WHO（谁是谁：独立编号+各自参考图绑定+非五官特征（发型发色/服装/配饰/体型），不写五官）→ WHERE（谁在哪里：初始站位/前后/距离/遮挡/互动）→ WHEN（动作之后是否同一个人：跨镜头/跨动作/跨场景的身份连续性）。

