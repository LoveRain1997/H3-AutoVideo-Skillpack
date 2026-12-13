# 分段生成一致性体系：美术层、槽位注册表、账本与参考

> **定位**：从脚本到提示词的全链一致性约束。五层单向依赖——美术层定义「长什么样」，槽位注册表定义「有什么」，逻辑账本定义「每段谁在场、什么状态」，提示词层只允许引用前两层。**改设定 = 改注册表 + 重算受影响段，禁止只改单个提示词。**
> **权威边界**：普通连续性 / AddGuide 的两档判定权在 `references/generation-continuity-policy.md`，`h3-multimodal-prompt/SKILL.md` §6.1 与 `drama-director` 的 Scene → Shot → Job 编译只负责把决定落到提示词；本文件不设第二套判定；参考权责分配见 `skills/reference-mapper/`；美术层的数据来源是 `novel-to-assets` 的美术产出（本文件定义其必须包含的契约字段）；一段一 API 见 `per-segment-api.md`；工作流定制变体见 `workflow-to-api.md`；`video_ref` 构建语义见 `build-config.md`。

## 一、五层总览（依赖单向，禁止跨层引用）

```
第 0 层 美术层      视觉圣经 + 角色/场景/道具视觉条目 ——「长什么样」（锚图的生图配方）
第 1 层 槽位注册表   角色槽 / 场景槽 / 道具槽 / 称呼表 ——「有什么」（唯一事实源）
第 2 层 逻辑账本     presence / 道具状态机 / 称呼变更 / 光线档 ——「每段谁在场、什么状态」
第 3 层 提示词层     只引用注册表 ID；身份与观感委托锚图；美术档位承接不复述
（执行层）           video_ref / keyframes 按 §六命名契约挂载
```

依赖方向：3 → 2 → 1 → 0。上层改动向下传播（改美术条目 → 受影响的锚图与段全部重算）；下层禁止反向自创上层没有的东西。

## 二、第 0 层：美术层

### 2.1 全片视觉圣经（一份文档，先于一切锚图定稿）

| 字段 | 说明 |
|---|---|
| 时代/地域 | 如「现代中国，2020 年代」 |
| 全片 palette | 主色域与禁色；肤色/暖源策略 |
| 质感 | 颗粒、反差、锐度基线 |
| 光线哲学 | 光源策略与明暗语义（如明暗边界=道德边界） |
| 镜头语言基调 | 全片倾向的景别节奏与运动约束 |

### 2.2 角色 / 场景 / 道具视觉条目

| 条目 | 必含字段 | 一致性作用 |
|---|---|---|
| 角色视觉 | 服装基线（材质/色相/磨损度）、妆造规则（**妆面变化 = 剧情事件**，登记状态机）、AU 年龄/职业 | 锚图的生图提示词从这里编译；换装/妆容才有「增量」可写 |
| 场景视觉 | 设计意图、固定元素清单（**白名单**：正文不得出现清单外物件）、光线档（白天/夜晚可变体，每档一张锚图） | 场景观感权威；多光线档 = 多锚图变体 |
| 道具视觉 | 材质锚点（氧化层、使用划痕、刻字等可跨场核对的细节，逐项登记）、scale、磨损状态 | 道具特写跨场一致：同一细节在每张图里是同一处 |

来源：`novel-to-assets` 的美术产出（设计意图/锚点/时代设定）+ 用户确认的风格条款（私有层条款登记时标注来源）。**AU 改写前置**：原作角色卡涉及未成年人时，本项目内停用；AU 角色卡（姓名沿用、年龄/职业/服装改写）先于锚图生成——锚图参照未成年卡生成即污染。

## 三、第 1 层：槽位注册表

| 槽 | 键 | 必含字段 |
|---|---|---|
| 角色槽 | `{CHAR_ID}` | 指向角色视觉条目、出场集数/场次清单、 AU 声明 |
| 场景槽 | `{SCENE_ID}`（光线变体后缀 `_day/_night`） | 指向场景视觉条目、白名单 |
| 道具槽 | `{PROP_ID}` | 指向道具视觉条目、状态机（位置/持有者/状态） |
| 称呼表 | `(说话人, 受称人)` | 当前称呼、生效起始事件、历史称呼链 |

生命周期：任务初始化建立 → 按集冻结 → 变更走流程（改表 → 重算受影响段 → 批量改段）。**锚定图唯一**：每槽的锚图生成一次、永久复用，禁止重新生成（防漂移）。

**任务侧标准产物**（实测命名）：`art-bible.md`（第 0 层视觉圣经与条目定稿，先于锚图）、`reference-map.json`（锚图登记 + 称呼表）、`knowledge_trace.json`（私有层与知识台账，只记 id/文件名）、`segment-chain.md`（AddGuide 分组与导出清单）。注册表变更时同步更新对应产物。

## 四、第 2 层：逻辑账本（从导演计划自动导出，逐 Job 对账）

| 账本 | 内容 | lint 规则（违者打回） |
|---|---|---|
| presence | 每 Job 在场的角色/场景/道具 | 新角色首次在场必须有引入事件，或 `budget_note` 显式声明省略 |
| 道具状态机 | 每 Job 结束时各道具的位置/持有者/状态 | 道具状态跨 Job 不允许跳变；状态变化必须发生在画面内或写明画外事件 |
| 称呼变更 | 每次改口事件的前置使用记录 | 称呼翻转必须有先行称呼被建立（「别叫那个」的「那个」无所指 = 违规） |
| 光线档 | 每 Job 的场景光线档 | 同场同档；换档必须有时间/事件桥 |

现阶段人工表格执行；`lint_registry` 校验器扩展为待办工具。

## 五、第 3 层：提示词层

- **引用纪律**：正文出现的每个角色/场景/道具必须能解析到注册表 ID；注册表外的东西不得自创。
- **锚定委托**：身份与观感委托锚图（`<Subject N>` + `fully_preserved` identity），正文**不复述外貌**；只写剧情增量（换装/妆容/道具状态变化），且增量必须已登记。
- **美术承接**：光线/色温/palette/景深从美术层继承（Scene 层 `art_direction`），不复述场景观感；正文里的家具位置是调度语言，不是场景重画。
- 说话人编号按 Job 内首发声顺序（§10）；交付说明声明该约定。

## 六、图像分批策略（避免一次全画）

排序键：出场频次 × 跨场次数 × 叙事权重。

| 批次 | 内容 | 触发点 |
|---|---|---|
| 美术圣经 | 全片视觉圣经定稿（一份文档） | 锚图生成**之前**，顺序不可反 |
| 批次 0 | 男女主锚 + 本集场景锚（能开始生成的最小集） | 本集进入执行路线前 |
| 批次 1 | 本集其余出场角色（出场 ≥2 次才画；单次出现用文字描述） | 本集收尾前 |
| 批次 2 | 下一集要复现的角色/场景 | 该集进入执行路线前 |
| 不预生成 | 关键帧、段尾帧、上一段末帧 | 普通连续性改用上一段前部最多 2 张普通参考图（§七）；只有显式 AddGuide 才准备视频引导 |

**规模推荐公式**（生成前告知用户）：角色锚 = 出场 ≥3 次的角色数；场景锚 = 本集场景数 × 光线档数；道具锚 = 仅被争夺/被特写的道具。示例：60 集、27 角色、15 场景的项目理论满配 42 张，按频次收敛后核心约 10 角色 + 15 场景 ≈ 25 张封顶；单集首批通常 4 张（2 角色 + 2 场景）± 道具。

## 七、普通连续性参考与 AddGuide 引导

- **判定权**：某个接缝走普通参考还是 AddGuide，只有 `references/generation-continuity-policy.md` 一套判定；本文件只负责执行与命名，不设第二套。
- **普通连续性（默认）**：从上一段视频**前部**取最多 2 张画面（建议 10% / 30% 处，禁止取最后一帧），与人物图、场景图一起作为普通 `<Picture N>`。它们只提供空间、陈设、光线、颜色、人物位置；不提供机位、景别、构图、姿态、支撑、动量。提示词必须逐张声明弃权。
- **实现方式**：`ffmpeg -ss <early_time> -frames:v 1` 落盘到 `reference/continuity/{上一段}_early01.png` / `_early02.png`，构建配置把它们放进 `ref_files`。不需要 `chain_last_frame`，不需要 `keyframes/*_last.png`。
- **AddGuide（例外）**：只有同一个不中断镜头、总时长 >15 秒才使用。`video_ref` 指上一段 `segments/{JOB_ID}.mp4`，`project.json` 写 `addguide: true`，`video_map.video_input` 指向 AddGuide 链上的视频加载节点；构建/预检必须确认 AddGuide 未 bypass，且输出 `CONDITIONING` 接到实际 `BasicGuider` / 采样器。没接通就报 `unsupported`，不能伪称连续。
- **互斥**：AddGuide 段不再挂同一张尾帧图；普通参考段不声明首帧/尾帧。硬切（跨场/时间跳/大越轴）不用上一段任何画面。
- **不要抽帧续接**：人物/服装/场景跨段一致靠**参考图继承**——同一组图在每段重做全参考，`reference-map.json` 的 `per_segment` 默认自动继承上一段，构建期展开为 `reference-resolution.json`。继承是配置继承，不读上一段视频、不产生产物依赖；`previous_segment_frame` 角色已从 schema 移除。抽前部帧只用于「需要上一段真实布景/光位」的普通参考，不是续接手段。
- **防误读三重保险**：模式权威（所有段走 Ref2VA）+ retention 逐类弃权（丢弃 camera/framing/pose/support/composition，只留 space/set/light/colour/blocking）+ 正文首句否认边界帧身份。
- **旧字段**：`tail_frame_chain` / `chain_last_frame` / `keyframe_reconstruction` / `previous_tail_frame` / `previous_near_tail_frame` / `motion_start_anchor` 不再进入新工程；旧工程迁移按 policy 执行。

### 命名契约（先于一切提示词固定）

```text
segments/{JOB_ID}.mp4                    # 段视频；AddGuide 的 video_ref
reference/continuity/{PREV}_early01.png  # 上一段前部普通参考（最多 2 张）
reference/continuity/{PREV}_early02.png
refs/chars/{CHAR_ID}_anchor.png          # 角色锚定图（长篇 drama 注册表）
refs/scenes/{SCENE_ID}{_variant}_anchor.png
```

> **适用边界（2026-12-06 冲突矩阵 C-7）**：本节 `refs/` 路径约定仅适用于长篇 drama 的角色注册表/关键帧工作流（五层体系）；常规任务的参考图一律放 `reference/` 用原文件名，见 `PROJECT_SCAFFOLD.md` §3——两套体系不得在同一任务混用。`keyframes/*_last.png` 是旧版关键帧工作流的产物，不再是舞蹈/短剧默认路径。

### 变体导出的开关纪律（`workflow-to-api.md` §5 对称规则）

开关状态以任务输入为准，底模旁路状态只是快照——本段声明的每个输入（锚图 / 关键帧 / `video_ref` / 音频）其加载与消费链路必须启用并沿连线走到成片输出节点（音频要进成片音轨，不只是作 H3 参考）；成片输出统一 `SaveVideo`（`videos` 键）。导出后逐项核对：project.json 声明的每个 `audio_file` / `ref_files` / `video_ref` 都能沿连线走到输出。

## 八、提示词表述模板（Ref2VA 六段式，关键帧参考段）

```text
subject_definitions:
  <Picture 1> the male lead, an adult man in his {AU_AGE}s, identity authority per refs/chars/{MALE}_anchor.png.
  <Picture 2> the female lead, an adult woman in her {AU_AGE}s, identity authority per refs/chars/{FEMALE}_anchor.png.
  <Picture 3> the room, environment authority per refs/scenes/{SCENE}_anchor.png.
  <Picture 4> the final frame of the previous segment (keyframes/{PREV}_last.png) — a continuity
              reference for identity, wardrobe, hairstyle and lighting ONLY. It is NOT the first
              frame and NOT the last frame of this segment; this segment does not start from it,
              does not end on it, and does not inherit its camera, framing or pose.
summary: ...
retention_analysis:
  <Picture 1> fully_preserved — identity (face, hair, build, outfit).
  <Picture 3> partially_preserved — environment and lighting mood only.
  <Picture 4> partially_preserved — identity, wardrobe, hairstyle and lighting continuity only;
              camera, framing, pose and composition are discarded. The segment opens from the
              composition described in detailed_description, not from this frame.
detailed_description:
  Identity and outfit follow <Subject 1>/<Subject 2>; appearance is not restated.
  The room follows <Picture 3>. The segment opens on [handoff_in 的可见状态] — not on <Picture 4>. ...
overall_soundscape: ...
non_diegetic_music: ...
```

AU 年龄在 `subject_definitions` 用一句话锁定（来源：注册表角色槽）；除此之外正文不复述外貌。

## 九、与其他机制的关系

- **novel-to-assets**：美术层与槽位注册表的数据来源（美术产出 + 角色表）；AU 改写在任务初始化完成。
- **drama-director**：Scene 层 `art_direction` 从美术层继承；Scene → Shot → Job 编译与 handoff 账本对接；§6.1 与 Job 编译持有 AddGuide 判定权。
- **reference-mapper**：L1 身份权威 / L2 环境权威 / L3 连续性参考（明确不给 pose/camera/world 权威）。
- **忠实度**：`adaptation_fidelity` 为 `strict` / `visual_only` 时锚图照挂、关键帧照挂、台词规则不变。
- **私有层**：视觉条款（色调/光线基线）可汇入视觉圣经，登记时标注来源；优先级 L2 > L0。
