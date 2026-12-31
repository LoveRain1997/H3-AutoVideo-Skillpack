# ASSET-STATES · 人物、服装、道具与参考帧的版本关系

> 本文件只补“资产什么时候是同一个、什么时候是新状态”，不替换现有 `reference-mapper`、`reference-map.json` 或 `<Subject N>` 规则。
>
> 核心：**身份是身份，状态是状态，瞬间动作是动作。** 不要把三者混成一个新人物，也不要让一张参考图越权控制它没有的维度。

## 1. 四层资产

| 层 | 控制什么 | 例子 | 谁说了算 |
|---|---|---|---|
| 身份资产 identity | 脸、骨相、体型比例、稳定识别特征 | 一个人的正脸/半身定妆 | `reference-map.json` 的 `identity_costume` |
| 稳定状态 stable state | 一套服装、发型、伤势、妆容、年龄段 | 外套穿/脱、战损、湿发 | `assets[]` 的新状态资产 + 声明 |
| 运行时状态 runtime state | 某一镜的姿态、手位、道具持有、身体朝向 | 抬手、握杯、被人扶住 | 分镜/镜头设计 + 运行时参考帧声明 |
| 世界资产 world | 场景结构、光向、空间锚点、道具位置 | 房间、街道、桌面 | `world_master` / `environment` / 场景参考图 |

**身份资产**回答“这是谁”；**稳定状态**回答“他现在是什么样”；**运行时状态**回答“这一镜他在做什么”。三者不能互相替代。

## 2. 什么时候新建状态，什么时候不新建

### 新建稳定状态资产

- 服装发生持续性变化：脱掉外套后露出另一套、换装、战损、血迹、湿透、戴上/摘下面具。
- 发型、妆容、年龄感发生持续变化，且后续镜头要延续。
- 同一道具进入不同形态：完好/破损、打开/关闭、干净/沾血。

### 不新建人物身份

- 脱外套是**服装状态变化**，不是新人物；`<Subject N>` 仍然是同一个人。
- 一次抬手、一次转头、一次坐下是**瞬时动作**，不需要新人物资产。
- 表情变化是表演，不是身份变化；不要把每张表情图登记成新角色。

### 重要边界

- 新状态资产可以有新的图片和新的 `asset_id`，但**不能新建 `<Subject N>`**。Subject 编号是身份，不是服装编号。
- 如果新状态只在某一镜出现、之后不再延续，优先写进镜头设计，不必升级为全片资产。
- 如果新状态需要作为真实参考图跨 Job 使用，必须登记为稳定状态资产，并在 `blocking.state_timeline` 对应时间窗快照里声明。

### 2.1 状态包：同一身份可以组合多个状态

一个角色的当前外观可以由多个状态资产组合，不需要把脸、服装、血迹拆成互相冲突的三个“人物”：

```text
CHAR-001
  identity: AST-CHAR-001-IDENTITY
  costume: AST-CHAR-001-COSTUME-EVENING
  hair_makeup: AST-CHAR-001-HAIR-EVENING
  condition: AST-CHAR-001-CONDITION-CLEAN
```

`asset-registry` 的 `state_family` 可选 `identity / costume / hair_makeup / condition / age_stage / disguise / prop`。`state_key` 写项目语义名，不写 `final_v2`。`variant_of` / `canonical_asset_id` 仍然指向同一身份根，不形成环。

### 2.2 状态必须有生效范围，旧状态不会自动续期

每个状态至少能回答“从哪一场/哪一镜到哪一场/哪一镜有效”。`effective_scope` 可写 `all`、`episode:EP01`、`scene:SC04`、`shot:SH12`、`job:S07`。

- 上一场红裙进入下一场制服，必须有一个换装/时间跳跃事件；不能因为 reference-map 自动继承继续用红裙。
- 机位、灯光、色温变化不构成换装；上一 Job 的生成漂移也不构成新状态。
- 当前视觉状态由 `blocking.state_timeline` 的最小快照声明：角色只写 `appearance_state_asset_ids`，道具只写 `visual_state_asset_id`；不再有 `handoff`、`appearance_transition` 或 `APPEARANCE_STATE_CHANGED_WITHOUT_TRANSITION` 文字理由检查。
- 换装、伤妆或时间跳跃的叙事理由写在自然语言母稿和当前 H3 原生提示词中；脚本只核对声明的状态资产是否存在、owner/status/approval 是否合规，以及是否真正进入解析后的 Picture 槽。跨 Scene 的视觉状态是否延续由导演设计与评审判断，不自动比较文本。

### 2.3 身份实例：什么时候可以有两个 Subject

同一故事人物通常只有一个 `<Subject N>`。只有画面同时出现两个可分别呈现的实例（过去的自己与现在的自己、镜面、分屏、双胞胎同框）时，才需要两个 Subject，并显式映射回：

- 两个实例是不是同一 `character_id`；
- 各自对应哪个时间/年龄/状态；
- 谁在说话、谁发出声音；
- 身体互换/附身时，意识身份、身体外观、声音身份分别跟随哪一边。

双胞胎、替身、复制体、伪装身份按故事事实建立不同 Character ID；不能因为脸相似就合并，也不能因为换装就新建 Subject。

### 2.4 连续镜头的多关键帧：同一实例的时间采样

同一角色在同一连续镜头里的多张起始/中间/结束关键帧，是同一 `character_id`、同一 `instance_id`、同一 `<Subject N>` 在不同 `runtime_state` 的采样。**关键帧数量不是人物数量。** 单人镜头的所有关键帧必须共用一个可见实例；出现第二个 `primary` 实例直接报错。镜像、屏幕、照片、克隆、替身、过去/现在同框属于显式的第二个可见表现，必须写 `instance_kind`，并在镜头计划里声明，不能从图片张数推断。

关键帧只控制对应时间位置的姿态、动作、构图与身体状态；身份由身份锚点控制，服装/妆发/场景/灯光仍按各自授权和 `effective_scope` 生效。普通多图参考不是原生时间关键帧，必须标成 `reference_images` 软约束，不能宣称模型已收到时间码硬关键帧。

### 2.5 开场英雄关键帧：衍生资产，不是新身份

`opening_hero_keyframe` 是导演为开场设计并生成的衍生视觉资产，不是新的 `character_id`，也不是第二套资产系统。它通常要拆成两条权责登记：

- **身份/外观/风格**：`effective_scope: ["all"]` 或声明的段范围，继承给后续 Job；
- **开场姿态/表情/构图**：`effective_scope: ["job:S01"]`，只在开场 Job 生效，不把特写裁切和姿势传给后续 Job。

`temporal_role: opening_keyframe` 必须落在 `keyframe_order: 1`、`time_position: 0`。`keyframe_control` 只能是 `native_keyframe`（模型真的接住首帧/原生关键帧）或 `reference_images`（普通软参考）；软参考不能写成硬首帧。完整判断见 `OPENING-HERO-KEYFRAME.md`。

## 3. 参考帧只继承声明的维度

上一段视频提取的参考帧（`generated_video_frame`）不是“万能上一帧”。它只继承声明过的维度：

- 可以继承：姿态、手位、道具持有、身体朝向、动作末态。
- 不继承：身份、脸、服装设计、世界结构、光向、背景，除非另行声明。
- 运行时参考帧必须有 `authority`、来源 Job、`capture.mode`；构建期预留槽位，运行期截图注入。
- 没有真实尾帧时，不要声称“已连续续接”；用普通参考图 + 剪辑设计，或明确 AddGuide 的真实接通条件。

## 4. 与现有参考权责表的关系

| 判断 | 写进哪里 |
|---|---|
| 这张图是谁 | `reference-map.json.assets[].role` + `subject` |
| 它控制哪些维度 | `controls` / `preserve` / `forbid` / `scopes` |
| 这是不是一个新状态 | `assets[]` 新条目 + `state_of` / 说明（若现有 Schema 没有该字段，先用备注，不另建资产系统） |
| 这一镜用哪张图 | `reference-manifest.json` 逐段绑定 |
| 开场英雄特写是谁/控制什么 | `assets[]` 两行：`role: opening_hero_keyframe`，身份 `all` / 开场姿态 `job:S01`；`temporal_role: opening_keyframe` |
| 运行时继承什么 | `generated_video_frame` 的 `authority` + `capture` |

**唯一权威仍是 `reference-map.json`。** 本文件不新增资产 JSON，不替代 `reference-mapper` 的职责表。

## 5. 一人一名、一物一名

- 一个人只有一个身份名；服装状态可以多，但都挂在同一个人名下。
- 一件关键道具只有一个名字；完好/破损/被持有是状态，不是三个道具。
- 场景可以有多套光状态，但空间锚点必须是同一套；不要每镜换一个“房间”。
- 命名要能让人一眼看出“谁/什么 + 哪个状态”，不要用 `final_v2_new` 这类无法追溯的名字。

## 6. 检查

- [ ] 这是身份变化，还是服装/道具状态变化？
- [ ] 这个状态会跨镜/跨 Job 延续吗？需要新资产吗？
- [ ] 状态的生效范围写清了吗？下一场换装后旧图是否被错误继承？
- [ ] 需要真实参考图的跨 Job 视觉状态，在 `state_timeline` 中声明并在 Picture 槽实际绑定了吗？
- [ ] 跨 Scene 的换装、卸妆、伤愈、年龄跳跃是否也写了 transition（机检不会自动比较跨 Scene 状态）？
- [ ] `effective_scope` 是数组时，是否确认每个命中段都真的是该状态的生效段，而不是把“素材可继承”当成“状态续期”？
- [ ] 新建了状态资产，但有没有误新建 `<Subject N>`？
- [ ] 同一人物同框的两个实例，是否映射回同一 Character 及不同时间状态？
- [ ] 运行时参考帧只继承了声明的维度吗？
- [ ] 没有真实尾帧时，有没有假装连续？
- [ ] `reference-map.json` 仍是唯一权威吗？

## 7. 反模式

- 换一套衣服就新建一个 Subject，导致模型认为是两个人。
- 把一张表情图登记成新角色。
- 用上一段尾帧同时继承身份、服装、世界和光向，结果整段被上一段吞掉。
- 同一件道具在三个名字下出现，没人知道哪个是当前状态。
- 用“最终版”“新新版”命名资产，无法追溯。

---

来源：OmniAiLab AI Director v2.4.0 · `references/ASSET-SYSTEM SKILL.md`、`film-art/02-characters-and-casting.md`、`film-art/10-production-design.md`。本文件为 H3 操作化改写，未引入其 `@char_` 命名体系。

## 8. 微小饰物显现｜舌钉、耳钉、微距插入、specular highlight

只有已确认的饰物才写入相应角色状态。让可见性随遮挡、焦平面和反光变化，后一镜看不见也不等于饰物消失。舌钉示例，候选写法未实测：`In a tight insert, a small silver tongue stud catches a single pinpoint reflection as the performer briefly opens her mouth. Her lips close and hide it again.` 复看片段核对位置和数量，排除把亮点画成牙饰。若是表演细节，优先让自然动作带出，不强制插入特写。
