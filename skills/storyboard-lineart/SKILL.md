---
name: storyboard-lineart
description: Produce on-demand cinematic multi-panel director storyboards (neutral anatomical proxies with camera/blocking annotations) only when the director explicitly selects a lineart_keyframes sequence for an exceptional visual staging problem. Never draw every Shot by default, never generate costume/fashion plates, never merge with Opening Hero Keyframe or action previsualization, and never auto-enter H3 without an explicit reference-map binding; the storyboard is a composition, staging and camera-plan soft reference only.
---

# Cinematic Storyboard Lineart — 影视专业导演分镜规划图

## 定位：稀缺的复杂镜头调度工具

`storyboard-lineart` 的产物不是单张人体姿势示意图，也不是普通静态构图图，而是把一段复杂视频的导演设计转成可阅读的**多格连续专业导演分镜**：人物、分镜、运镜、时间与调度五个维度在一张（或多张）有序 Panel 中同时成立。它服务于真正复杂、文字难以讲清的镜头调度，不是常规分镜产物，不是普通镜头的默认要求。

**普通镜头靠导演设计和提示词，复杂调度才考虑专业分镜。** 不要让 Skill 为了使用图片能力而制造图片需求。

### 先分清四种机制（不得混淆、合并或默认叠加）

| 机制 | 解决的问题 | 产物/入口 | 进入 H3 的方式 |
|---|---|---|---|
| **H3 Direct Prompt** | 普通动作、普通运镜、普通构图 | 不生成图片，直接写导演文字与 H3 时间轴提示词 | 正常提示词 |
| **Opening Hero Keyframe** | 真实的特殊开场画面/第一瞬间视觉状态 | 真实画面资产；`opening_hero_keyframe` / 真实首帧或普通参考 | 按 `reference-authority` 显式登记；可为原生首帧或软参考 |
| **Cinematic Storyboard Lineart** | 复杂镜头调度的静态规划：多人站位、遮挡、镜头切换、运镜路线、时间变化、调度交互 | 导演计划根级 `lineart_keyframes`；本 Skill 的多格专业分镜 | 仅在显式 `reference-map.json` 绑定后作为软参考；不是首帧 |
| **Action Previsualization** | 复杂动作过程：关节、重心、接触、受力、状态变化 | `action_previsualization` 显式三态与动作时刻/动作宫格 | 按动作参考规则显式绑定；不负责完整摄影调度 |

- **线稿不是首帧，不提供真实角色外观**：中性人体代理不含身份/服装/发型/鞋履/场景美术；需要真实特殊开场画面时使用 Opening Hero Keyframe 或真实关键帧，不要先生成白盒分镜再生成真实开场图并把两者都塞给 H3 来解决同一个视觉问题。
- **专业分镜与动作预演不搞成两套重复图片生产**：一段复杂打斗若同一套分镜能同时表达人物站位和动作状态，就在分镜中表达；只有确实存在不同的视觉控制需求（例如需要关节/接触的近距离力学状态）才补充动作预演。不得因需要动作预演默认再生一套分镜，也不得因不需要线稿取消必要的真实关键帧或动作预演。

## 线稿使用原则：只用于复杂镜头调度

### 使用目的（开放场景，不是逐项清单）

只有当镜头调度确实难以通过文字提示词、现有参考图片或普通摄影描述准确表达时才考虑专业分镜，例如：

- **多人舞蹈**：多人站位、队形变化、交错换位、前后景层次。
- **双人舞/身体互动**：相对位置、身体接触、运动路线、重心与支撑变化。
- **武打/对抗**：攻防关系、距离、人物相对位置、摄影机跟随。
- **群体动作**：多人同时行动、进出画面、空间调度。
- **长镜头/复杂追逐**：摄影机路线、主体进出画面、跟拍与转向。
- **多镜头蒙太奇**：景别、机位、切镜和视觉衔接。
- **复杂剧情调度**：多人位置、道具交互、视线关系、遮挡对峙。
- **特殊摄影**：低机位/高机位、环绕、极端透视、特殊倾斜构图及复杂机位空间关系。
- **其他难以用文字传达的特殊静态视觉调度设计**。

普通单人宅舞、普通站立/行走/转身、普通近景/远景、普通推镜/跟拍、普通人物表情/对白、普通场景背景仍然不需要线稿。**不能把所有舞蹈动作都归类为特殊调度，也不能把每次镜头切换都变成线稿需求。**

### 使用判断：特殊性、必要性、收益性

导演必须先完成全片音乐/剧情/表演/摄影/剪辑与 Shot Timeline 的正常设计，再判断是否需要专业分镜。只有同时通过以下三项才声明 `lineart_keyframes`：

1. **特殊性**：存在普通镜头不具备的特殊视觉调度要求？
2. **必要性**：仅靠文字和已有参考图难以准确表达？在条目中写清 `why_text_insufficient`。
3. **收益性**：生成分镜能明显提高 H3 对构图、调度、运镜或空间关系的遵循度？

**关键帧不等于线稿需求。** 普通转身、普通宅舞动作、普通特写、叙事上重要但视觉调度不复杂的时刻，直接用文字、参考素材和 H3 生成。只有同时满足以下执行条件才允许生成：

1. 导演在导演计划根级 `lineart_keyframes` 显式登记一个分镜序列；
2. 条目写明具体 `id`、`shot_id`（锚点 Shot）、`purpose`、`why_text_insufficient`、`subject`、`scene` 与 `panels[]`；
3. `purpose` 写明要解决的具体导演控制问题，`why_text_insufficient` 说明为什么现有文字和参考图片不足；
4. 没有可复用的现成图片资产，且同一视觉问题没有已经登记的有效分镜；
5. 使用已获授权、已配置的本地图片引擎（例如本机 ComfyUI + Qwen2.1，或用户确认可用的本机 Tela 路线）。

不满足就不生成。不允许为了“证明做过视觉规划”、补数量、满足覆盖率或让工程看起来完整而生成图片。

### 明确禁止

| 情况 | 正确处理 |
|---|---|
| 普通单人宅舞、普通站立/行走/转身 | 文字提示词与编舞设计 |
| 普通近景/远景、普通推镜/跟拍 | 摄影与运镜描述 |
| 普通人物表情/对白、普通场景背景 | 表演描述或场景参考 |
| 仅为了增加视觉资料/展示工作量 | 不生成 |
| 每个 Shot 都画一张、每个 Segment 固定生成几张 | 禁止 |
| 为满足覆盖率或按镜头数量/时长计算分镜需求 | 禁止 |
| 用单张姿势图冒充多格导演分镜 | 禁止 |
| 用分镜替代 Opening Hero 真实开场图或动作预演 | 禁止 |
| 生成服装设计稿、角色立绘、时装展示或装饰插画 | 禁止 |

### 数量与窗口原则

- 不设每镜、每段、整片最低/最高数量，不设置覆盖率，不因增加 Shot/Segment/Job 自动增加分镜。
- 允许整部作品没有任何分镜，也允许只有一张或少数特殊场景分别使用分镜。
- 一个多格分镜可以解决多个相关视觉调度问题；同一问题已有参考图足以解决时不重复生成。
- 典型工作窗口是 10～15 秒复杂镜头调度，但这不是硬性时长门槛，由实际调度复杂度与所属 Job 决定；不为凑格数固定六格/九格，不设计固定节奏。面板数量由实际时间变化、剪辑点和调度节点决定，至少两个有序 Panel；内容过多时按时间/Job 拆成多个显式分镜条目，每条仍为多格。

## 唯一触发入口：`lineart_keyframes`

分镜选择写在现有导演计划根级字段，不新增平行系统：

- 舞蹈/MV：`task/storyboard.json` → `lineart_keyframes`
- 短剧：`task/drama/drama-plan.json` → `lineart_keyframes`
- 动作迁移/Galgame 等路线使用同一根级字段与其计划文件。

一个条目代表**同一 Job 内的一个多格分镜序列**；全部 Panel 的 `shot_id` 必须存在于计划且与锚点 `shot_id` 属于同一 Job；跨 Job 的复杂调度拆成多条分别绑定对应 Job。条目格式：

```json
{
  "id": "SB07A",
  "shot_id": "SEG07-SH01",
  "purpose": "让导演与 H3 看懂双人交错换位和镜头跟随路线",
  "why_text_insufficient": "两人相对位置、前后遮挡与摄影机横移路径存在多时刻联动，单靠文字难以稳定对齐空间关系",
  "subject": "美琴（A）与黑子（B）双人全身",
  "scene": "暖金圣诞大厅满幅，中央舞池",
  "panels": [
    {
      "shot_id": "SEG07-SH01",
      "time_start": 0.0,
      "time_end": 2.0,
      "shot_size": "medium full shot",
      "camera_position": "physical camera at hall front-left, eye level, facing center floor",
      "camera_movement": {
        "type": "tracking",
        "direction": "left to right",
        "path": "red solid line along front-left to center-right floor mark",
        "end_framing": "centered two-shot with both bodies full"
      },
      "characters": [
        {"label": "A", "position": "foreground left", "orientation": "facing right toward B", "action": "steps forward"},
        {"label": "B", "position": "midground right", "orientation": "three-quarter left", "action": "waits then shifts weight"}
      ],
      "blocking": "A moves along blue path toward B; B moves along blue path to green target right; dashed sightline between them",
      "action": "A approaches, B gives ground",
      "continuity": "opening state; both upright, clear gap between them"
    },
    {
      "shot_id": "SEG07-SH02",
      "time_start": 0.0,
      "time_end": 2.0,
      "shot_size": "medium shot",
      "camera_position": "physical camera at hall right side, waist height, facing crossing line",
      "camera_movement": {
        "type": "orbit",
        "direction": "quarter arc clockwise around center floor",
        "path": "red arc from right side toward back-right",
        "end_framing": "A foreground crossing in front of B"
      },
      "characters": [
        {"label": "A", "position": "center foreground", "orientation": "facing back-left", "action": "crosses in front of B"},
        {"label": "B", "position": "center background", "orientation": "facing front-right", "action": "turns under A's passing arm"}
      ],
      "blocking": "A passes in front of B at close distance; B briefly occluded then re-emerges; green mark shows swapped end position",
      "action": "crossing and back-to-back rotation",
      "continuity": "continues the crossing trajectory from panel 1; A remains on same screen side before crossing"
    }
  ]
}
```

- `id` 只允许 `[A-Za-z0-9_-]{1,48}`；资产 id 固定为 `LINEART-<id>`。
- `shot_id` 是锚点 Shot，必须等于 `panels[0].shot_id`；全部 Panel 属于同一 Job，按计划 Shot 顺序严格递增，不得回到较早 Shot 或跨 Job 混合；Panel 时间按各自所属 Shot 的本地时间轴校验，跨 Shot 时本地时间允许合法重置/跳跃，不与上一 Shot 的秒数直接比较。
- 同一 Shot 内相邻 Panel 不能重叠或倒退；若存在刻意时间空洞（留白、停顿、动作省略），必须在后一个 Panel 写 `time_gap_reason` 说明导演依据，否则机器检查拒绝；无空洞时不填。同一人物跨格保持同一 `label`，人物进出画面时允许该格不出现该 label，但不得用另一个编号冒充同一人。
- 每条必须写 `purpose` 与 `why_text_insufficient`：缺必要性理由、理由空泛、`purpose` 空泛、没有 `panels`、少于 2 个 Panel、引用不存在的 Shot、时间越界、同 Shot 时间空洞无理由或跨 Job 直接视为设计错误，先修导演计划；不要私自生成。
- 没有 `lineart_keyframes`、空数组或字段省略 = 不需要分镜，`preview --source auto` 返回 `NO_IMAGES_REQUIRED`，不报缺稿。

## 每个 Panel 的必需字段

每个 Panel 必须对应真实计划 Shot，并写清：

| 维度 | 字段 | 必须写清 |
|---|---|---|
| 时间 | `time_start` / `time_end` | 所属 Shot 本地时间轴秒数或 `MM:SS[.mmm]` / `HH:MM:SS[.mmm]` 时间码；落在 `0..Shot 时长` 且 `time_end > time_start` |
| 分镜 | `shot_id`、`shot_size` | 镜头编号、景别、构图主体/视觉焦点 |
| 机位 | `camera_position` | 物理摄影机位置、高度、观察方向、与人物/场景的空间关系 |
| 运镜 | `camera_movement.type` / `direction` / `path` / `end_framing` | 运动类型（`static` / `dolly_in` / `dolly_out` / `pan` / `tilt` / `tracking` / `orbit` / `crane` / `other`）、方向、路径和落幅 |
| 人物 | `characters[]` | 每人的稳定编号（A/B/C…）、位置、朝向、动作；跨格必须保持同一编号 |
| 调度 | `blocking`、`action` | 移动路线、相对距离、遮挡、目标站位、动作变化 |
| 承接 | `continuity`（可选 `time_gap_reason`） | 与上一格的动作/空间/镜头衔接；首格写开场状态；同 Shot 有时间空洞时在后格写 `time_gap_reason` 说明刻意留白/停顿/动作省略的导演依据 |
| 跨 Shot 与机位检查 | 机器验证 + 导演复核 | 机器验证 Shot 严格顺序、本地时间不越界/不重叠、时间空洞有理由、运镜类型与必填字段；运镜落幅与下一格机位是否语义衔接、调度是否合理由导演/验收复核，脚本不猜词语义 |

Panel 设计必须来自现有 `storyboard.json` / `drama-plan.json` 的 Shot 时间轴、摄影设计、人物状态与动作设计，不另写重复故事板文档；结构化 `panels[]` 是分镜图的权威输入，生成的图片只是它的视觉表达。

## 白盒分镜视觉规范

### 必须表达

1. **Panel 与时间**：多格连续分镜，每格有明确时间起止、Shot 编号、景别；格与格在时间和空间上连续可读。
2. **人物**：中性人体代理，多人数量、稳定编号 A/B/C、站位、朝向、相对距离、前后层次、遮挡与接触；同一人物在不同格保持连续身份编号，不串位、不画分身。
3. **分镜与构图**：景别、画面主体、视觉焦点、前景/中景/背景层次、必要场景几何结构。
4. **运镜**：物理摄影机位置、观察方向、运动路径、推拉摇移/跟随/环绕/升降/固定及落幅；不同运动类型分别标明，不能全部画成同一条箭头。
5. **时间变化**：每格的身体姿态、动作状态、位置、构图随时间的变化与承接关系。
6. **调度**：多人同时行动、交错换位、互动、进出画面、朝向与空间关系。
7. **图示标注**：在分镜上使用统一导演标注（见下）；标注是分镜说明，不代表最终影片色彩，也不得进入最终成片。

### 运镜与调度标注约定

| 标记 | 含义 |
|---|---|
| 红色实线 | 摄影机运动路径 |
| 红色箭头 | 摄影机运动方向 |
| 蓝色箭头 | 人物移动路径 |
| 绿色标记 | 人物最终站位或目标位置 |
| 虚线 | 遮挡、视线或空间关系辅助线 |
| 镜头编号/时间标记 | Shot 顺序与对应时间点 |

摄影机运动必须区分：Dolly In / Dolly Out（物理前后移动）、Pan / Tilt（原位水平或垂直转动）、Tracking（跟随主体移动）、Orbit（环绕主体）、Crane（升降）、Static（固定机位）。图示颜色只用于导演分镜标注，不代表成片灯光/服装/场景颜色。

### 必须排除

- 服装款式、裙摆、袖口、褶皱、布料纹理、服装变体、鞋履设计、发型设计、面部美术、角色立绘、服装概念图、时装展示。
- 装饰性插画、成片级材质/灯光/色彩渲染（分镜仅用灰阶中性代理 + 规定标注色）。
- 单张孤立姿势图、无时间/无镜头编号/无调度的“漂亮小图”、与 `panels[]` 不对应的额外格。
- 自行添加的镜头、人物、道具、服装、机位、动作或设计需求；生图模型不得扩展导演给定的 `panels[]` 范围。
- 分镜标注色/线进入最终视频画面；H3 正式提示词必须声明只取构图/调度/机位/单帧姿态规划，不继承线稿纸面、分格、箭头、编号与颜色。

## 规格

- 默认 960×540（16:9），按项目画幅等比例适配；多格分镜需要足够可读性时用更高分辨率，但默认不超分、不输出 2K/4K 线稿。
- 一张（页）分镜包含至少两个有序 Panel；不固定格数；每格直接对应 `panels[]` 中的一条；复杂 Job 可拆成多个显式分镜条目。
- 翻拍模式保留原始分辨率源帧与时间码，只把被选中的复杂调度序列转换成多格分镜；未选中的源帧不自动转分镜。原始抽帧/源视频仍是翻拍的真实证据。

## 工作流程

1. 导演先完成全片音乐/剧情/表演/摄影/剪辑与 Shot Timeline 设计。
2. 导演识别真正的复杂调度难点，判断“直接 H3 提示词 / Opening Hero 真实开场 / 专业分镜 / 动作预演”哪一种能解决问题；只有确实需要专业分镜且通过特殊性、必要性、收益性时，才在 `lineart_keyframes` 写多格条目与 `panels[]`。普通镜头不写条目。
3. 按条目读取 `panels[]`、`purpose` 与 `why_text_insufficient`，按 [references/prompt.md](references/prompt.md) 为每个选中条目写一份提示词到 `previews/storyboard/lineart-prompts/<keyframe_id>.txt`；提示词必须逐格列出时间、Shot、景别、机位、运镜、人物、调度与承接，不得擅自扩展成服装设计稿、单张姿势图或额外分镜。
4. 只有用户明确授权时，才运行 `h3av image --project P lineart-render --prompt-dir previews/storyboard/lineart-prompts --authorized`。它先强制解析并校验本地引擎；未授权返回 `AWAIT_IMAGE_AUTHORIZATION`，本地引擎不可用返回 `BLOCKED_LOCAL_IMAGE`，两种情况都直接停止且不调用任何图片模型。禁止调用宿主云端生图、远程生图 API、子代理绕过或本地不可用时的云端回退。成功后资产自动按关键帧 id 登记为 `LINEART-<id>`。
5. `h3av image --project P preview --source lineart --execute` 只校验已选分镜序列、自动拼纯图总览、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布；不调用任何生图模型。
6. 缺失的已选分镜返回 `REPAIR_LINEART`，只补选中条目；普通未选镜头永远不算缺稿。回执保留真实时间与 `panels[]`、`panel_count`、`panels_sha256`；移动/修改 Panel、`purpose` 或 `why_text_insufficient` 会令旧图失效并要求重做。
7. 看片只作为反馈，不构成“必须人工点确认”；发现设计问题先改导演计划并只重做受影响条目。无意义图片直接删除，不用补图掩盖设计空洞。

## H3 输入：显式选择才绑定

- 只有导演明确需要、且已登记的专业分镜才允许写入 `task/reference-map.json`，角色为 `camera_composition`、`authority_dimensions: [camera_composition, staging_blocking]`，限定到对应 Job；禁止自动把所有分镜绑定到所有 Shot，禁止为每个 Shot 预留 Picture 槽。
- 线稿作为软参考只提供五类有限权责：**Camera**（机位、景别、镜头透视、运镜方向与意图）、**Blocking**（多人站位、朝向、遮挡与空间调度）、**Composition**（跨格构图变化与主体焦点）、**Temporal layout**（镜头顺序、Panel 时间关系与节奏规划，不是硬时间轴）和 **Continuity**（人物位置、动作与前后格承接）；不覆盖人物身份/脸部/发型、服装/鞋履、场景材质、灯光、道具外观或成片画风，也不作首尾帧、`pose_structure` 或 `pose_reference_shots`。
- 固定声明为 **`cinematic multi-panel storyboard and camera-blocking reference only`**；完整第 1–4 块（冲突时第 5 块）见 [h3-multimodal-prompt](../h3-multimodal-prompt/SKILL.md)。提示词逐个受影响 Shot 引用实际 `<Picture N>`，明确读取宫格中的人物空间关系、镜头顺序与构图变化、摄影机运动方向与意图、人物调度与跨格承接；不继承黑白线稿画风、纸张、分格、边框、编号、箭头、注释与标注色；鞋服/身份与权威参考冲突时逐镜写正向覆盖句。
- H3 提示词中的时间、镜头边界、运镜、动作顺序与承接必须复用导演 `panels[]` 与 Shot 时间轴编译，不另写一套与 Panel 冲突的镜头设计；若导演需要改变，先改导演计划并只重做受影响分镜。分镜是软参考，不宣称 H3 会按宫格精确切镜或按每格时间码执行。
- 参考槽不足时优先保留真正被绑定的分镜图，在导演设计层合并或移除次要道具图并用文字补足；不得静默漏绑或因线稿占满槽位删掉身份/场景权威图。

## 禁止事项

- 不默认覆盖全部计划 Shot，不因为某镜存在 Shot ID、镜头切换、动作重要或叙事重要就生成线稿。
- 不按镜头数量、时长或覆盖率计算分镜需求；不设每镜/每段/整片固定数量。
- 已有文字或参考素材足以表达时，不重复生成；同一问题不重复生成真实开场图和白盒分镜。
- 不把线稿当作人物身份、服装、风格或场景权威，不把线稿当作首帧或 H3 精确时间轴姿态控制。
- 不画服装设计稿、裙装变体、角色立绘、时装展示或“服装概念图”。
- 不输出单张孤立姿势图冒充专业导演分镜。
- 不为凑图片数量、证明视觉规划或让预演目录完整而生成图片。
- 不调用宿主云端生图能力、远程图片生成 API、子代理绕过本地限制；不在本地引擎不可用时自动切换线上模型。
- 不将线稿登记为身份、服装、鞋履、场景、道具或画风权威。
- 不混用原创设计与翻拍真实帧；不超分、不输出 2K/4K。

## 当前接入状态

- `tools/storyboard_preview.py` 以 `lineart_keyframes` 为唯一分镜线稿入口；每个条目必须是同一 Job 内至少 2 个有序 `panels[]`，逐格校验 `time_start/time_end` 落在所属 Shot 范围、Panel 顺序、机位/运镜/人物/调度/承接字段以及 `purpose`/`why_text_insufficient`。没有显式条目时 `preview --source auto` 返回 `NO_IMAGES_REQUIRED` / `NO_LINEART_SELECTED`，不要求图片、不调用生图。`lineart_render` 是内置的唯一分镜绘制执行入口，通过 `image_engine_adapter.require_authorized_local_image()` 把显式授权与本地引擎校验绑定在同一执行层；无授权或本地引擎不可用时在启动子进程前停止，不存在云端/远程回退。
- 线稿回执为 `asset_kind: storyboard_lineart`、`source: director_plan`，逐条记录 `keyframe_id/shot_id/asset_id/image/sha256/time_position/time_position_seconds/shot_duration/moment/purpose/why_text_insufficient/panels/panel_count/panels_sha256/content_fingerprint`；机器检查项为 `lineart_assets`、`lineart_keyframes`，核对关键帧 id、镜头、Panel 结构、时间范围、必要性理由与分镜序列指纹。预演与机器检查通过只证明静态规划与输入链成立，不证明分镜已被模型消费、逐格执行或成片通过；实际成片仍按 `REVIEW_POLICY.md` 验收。