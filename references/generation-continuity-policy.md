# 生成连续性政策（Generation Continuity Policy）

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


> 2026-12-12 修订。舞蹈、短剧、动作迁移共用这一份规则。
>
> 一句话：**先决定这个接缝要继承什么，再决定用什么技术。关键帧/动作状态参考不是长镜头专属；只要不是彻底硬切到新场景，即使下一段换机位，也必须判断哪些世界状态需要承接、哪些截图信息有帮助。普通参考图、软关键帧、原生硬关键帧、真正连续长镜头是四种不同能力，不能互相冒充。**

---

## 0. 总则：先有作品，再有生成任务

本节是全部路线共用的一致性总则。首帧、关键帧、运行时截图、长镜头都只是执行手段，不反过来定义作品需要怎样保持一致。

三条原则：

1. **需求不会因为实现方法改变而消失，但独立生成段不能靠文字或软参考假装精确继承。** 物理分段之间只有两条合法路线：① **真正的一镜到底无缝**：必须有真实引擎机制（同 Job `windowed_long_video`、Tela `extend_from`、ComfyUI `AddGuide` 等）承载，不能只写“承接上一段”；② **标准影视转场**：把它当作一次真正的剪辑，每个独立 Job 自足建立自己的第一帧，写明硬切景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、前景遮挡揭示、甩镜、插入/反应镜头、声音桥等具体转场语法。不要要求独立 H3 Job 精确继承上一段的支撑脚、重心、手位、衣摆、裙摆、发丝余势或镜头位置；这些是生成结果，不是可继承字段。`transition.type=hard_cut` 是剪辑方式，不等于必须继承身体状态；把 `entry_preparation.method` 改来改去也不能把伪继承变成真连续。`camera_relation=continue` 同样在声明摄影机连续，只有真实无缝机制成立时才能使用；独立段改用 `new_angle` / `new_distance` / `reset` / `n/a` 并写标准影视转场，且不能一边写 `continuity_reference: ["none"]` 一边声称 `camera_relation: continue`。
2. **能力不足先做合法适配，不默认降低连续性要求。** 参考图超过工作流槽位时先扩槽：ComfyUI 用 `tools/expand_workflow_image_slots.py` 派生并登记，Tela 用 set_inputs 加槽或换槽数更多的模板；仍不够才在导演设计层合并静态参考。但扩槽只解决静态参考，不把文字或单张截图变成精确动作继承；确实要无缝的镜头按真实机制走，否则设计成标准影视转场。
3. **上游产物或输入资产变了，依赖它的下游必须跟着变。** 运行记录 `.run_state.json` 的 `deps` 记下每段生成时所用上游段产物哈希（`<段ID>`）以及实际输入文件哈希（`file:<工程内路径>`：人物/场景/状态图、首尾帧、声音与外部导引视频）。上游重跑、角色重新定妆、状态图或音色换版后，运行器点名仍用旧输入生成的下游段，交付门禁以 `E_DEPENDENCY_STALE` 拦截，直到它们重新生成。截图文件更新不等于已生成的下游视频更新了；运行记录损坏以 `E_DEPENDENCY_STATE_CORRUPT` 阻断，不当作“没有依赖”。

段界需求按设计本身解析，三种级别：

| 设计怎么说 | 需要什么 | 最少载体 |
|---|---|---|
| 导演显式声明 `continuity_reference: ["none"]`（或短剧明确的叙事/空间跳跃） | 这个段界不承接前段画面 | 无段界载体；身份、服装、场景与持续剧情状态仍由参考权责、状态资产和状态时间轴承担 |
| continued_from、`transition.type=addguide`、build 配置里的 addguide / extend_from、`continuity_mode=same_shot_continuation` | 同一镜头真正延续 | 真实连续机制：AddGuide（video_ref 指到源段）、extend_from 指到源段、或同一 Job 的窗口化。一张软参考或几句文字不算 |
| 其余独立生成段：硬切、局部特写开场、视线引导、动作匹配、前景遮挡、甩镜、声音桥、反应/插入镜头、换机位或换景别 | 标准影视转场，下一段自足建立第一帧 | 无跨段身体继承要求；可选来自前序单元的 `runtime_refs` 软参考仅作外观/构图辅助锚点，不保证精确复现姿态、支撑、衣摆或发丝余势 |

**硬切是剪辑方式，不是精确继承身体状态的合同。** 同一动作在正面与侧面之间切镜时，可以用动作匹配剪辑让观众感到节奏连贯，但不能要求独立 H3 Job 精确复制上一段尾帧的支撑、手位、重心或衣摆余势；下一段写自己的剪辑转场和起始画面。只有导演确实需要一镜到底无缝时才使用真实连续机制。`runtime_refs` 截帧是软参考视觉锚，取哪一帧按需要辅助的外观/构图选择，并用 `authority` 说明用途；脚本只核对来源、时间和绑定关系，不看图。来源可以是较早持有该状态的单元（例如第四场回到第一场的伤势，不应机械引用第三场空镜），也可以是非相邻关键帧或登记了 `state_key` 的正式状态资产；不强制紧邻前段，也不强制某个固定技术。`same_shot` 与普通软参考分开检查：软参考、首帧、首尾帧、pins、AddGuide、extend 不压缩成一个布尔值。段内分窗（windowed_long_video 的 overlap）只延续这一段自己的窗口，不是段界载体。

四个概念各自成立，不能由一个推断另一个：

| 概念 | 含义 | 由什么承担 |
|---|---|---|
| 作品一致性 | 身份、服装、世界、画风等持久事实全片不变 | 参考权责（reference-map；静态参考每段重传）与状态时间轴 |
| 表演连续性（软辅助） | 相邻段的动作/表演看起来属于同一场戏或同一支舞 | 标准影视转场设计（动作匹配剪辑、视线引导、局部特写开场、遮挡、甩镜、声音桥等）+ 可选软状态参考；不承诺精确物理继承 |
| 镜头连续性 | 同一机位同一镜头不间断 | render_strategy（windowed_long_video）、AddGuide、extend |
| 生成连续性 | 同一任务内 latent 延续 | 引擎能力；是技术手段，不等于前三种成立 |

声明了软参考不等于精确复现；独立生成段之间的正常做法是标准影视转场，只有必须一镜到底时才使用真实连续机制并把前段媒体真实送进输入。`one_take=false` 不禁止某个局部用长镜头；`single_pass` 只说明该段单窗，不说明段间是否承接。`per_segment.inherit_from` 与 `inherit_chain` 只是静态参考清单的配置继承，不承接任何段界状态。

一致性依赖不一定来自紧邻前段，也不一定来自上一段视频：第四场回到第一场受伤的人物，承接的是第一场的伤势，不是第三场的末帧；舞蹈第六段回到第一段的机位，可能同时需要第一段的空间参考和第五段的身体状态。持久事实由参考权责与状态时间轴跨全片承担；表演/世界状态可以由已生成的前序单元（不限于紧邻前段）或正式状态关键帧承担，段界载体只负责当前这一刀所需的状态接得上。

每个段界分三种记录，不得互相冒充：

- **计划**：导演声明——boundaries、entry_preparation、handoff 文字、target_state。
- **绑定**：本次请求实际携带的前序真实状态输入——reference-resolution.json 里 type=generated_video_frame 的条目，以及真实来源的首尾帧、pins、video_ref、extend、正式状态关键帧。字段存在不等于绑定；首帧/尾帧/pins 若不是来自声明来源，不计入。
- **观察**：成片里是否真的接上。由用户或获授权的评审看片判断；AI 不看图时保持“未验证”，不得用计划或绑定代替。

脚本只核对计划与绑定是否一致、绑定与请求是否一致、下游是否仍对得上它用过的上游，永远不输出“画面一致”的结论。

**跨镜光色**由[摄影基准](physical-camera-and-movement.md#光色连续性与曝光漂移)统一定义。段界只记录需要延续的关系或刻意变化的触发与恢复。

---

## 1. 先做连续性决策，不要先选技术

- **首帧准备从属于全片导演设计。** 每个独立生成段都有自己的第一张可见画面，都要做该起点状态推演：不只第一段，也不是每段重新开拍。首段可做特别开场；真正一镜到底的连续段只能用真实无缝机制并承接上一段实际出口；标准影视转场的下一段按该段设计的第一帧、景别、视线和构图重建，可用派生首图建立新起点。不把“软参考/文字 handoff”当作精确姿态继承；每个起点是否需要重新生图按该段目标状态与现有参考匹配度判断。详细合同见 [首帧准备](entry-preparation.md)。

按实际接口区分以下承接对象：

| 维度 | 要回答的问题 | 可用手段 |
|---|---|---|
| 人物身份 | 还是不是同一个人 | 身份参考图 / Subject |
| 服装状态 | 服装是否延续、是否变装、是否有破损/水渍 | 服装参考图 / 状态资产 |
| 环境空间 | 是否同一场景、同一空间布局 | 场景主图 / 空间锚点 |
| 身体状态 | 只有真实一镜到底才要求同一动作相位连续；独立段按所选影视转场自足开场 | 无缝机制（同 Job 窗口化 / Tela extend / ComfyUI AddGuide）；独立段不需要继承，软参考仅辅助外观 |
| 摄影机 | 同一机位，还是有意换机位/景别/观察侧 | 真实摄影设计；标准转场可有意换机位/景别，不继承旧镜头 |
| 光线与色彩 | 场景光色如何延续或有意变化 | 导演母稿的摄影基准与本镜实际绑定 |
| 剪辑关系 | 真实无缝一镜到底，还是标准影视转场（局部特写开场、视线引导、动作匹配、遮挡揭示、甩镜、硬切景别反差、声音桥等） | Shot Timeline / 自然语言导演母稿与镜头提示词 / `transition` 设计（不写 `edit_relation` JSON） |
| 声音 | 对白、环境声、音乐是否连续 | 音频交接 / 独立音频输入 / J-cut 或 L-cut 声音桥 |

**硬切到全新场景**：按标准影视转场写，不要求身体状态承接；同一角色的身份与服装事实仍由静态参考和状态资产承担。
**同一场景内换机位、换景别、反应镜头**：按标准影视转场设计新镜头的第一帧、景别、视线落点或遮挡；不要让下一段回到说明性站姿/跪姿重新起势，也不要求独立 H3 复现上一段衣摆或发丝余势。

---

## 2. 四种参考用途，可以同时使用

| 类型 | 作用 | 典型输入 | 不保证什么 |
|---|---|---|---|
| A. 静态视觉锚点 | 锁人物身份、服装、场景、道具 | 人物图、服装图、场景主图、道具图 | 不保证动作、姿态、机位 |
| B. 外观/动作相位软参考 | 给下一段提供近似的外观、构图或动作相位辅助锚点，不承诺精确继承身体状态 | 上一段视频截帧、用户姿态图，作为普通 `<Picture N>` | 普通参考是软约束，不保证精确复现支撑脚、手位、重心、衣摆或发丝运动；不替代标准影视转场或真实无缝机制 |
| C. 多关键帧时间序列 | 同一镜头内按时间顺序给出起始/中间/峰值/结束状态 | 同一 Subject 的多张有序关键帧 | 普通多图只是软时间排序；原生时间码控制必须另有引擎证据 |
| D. 真正连续镜头 | 观众不应感到中断，摄影机/人物/空间连续 | ComfyUI AddGuide、Tela 同 Job 窗口化 | 不是“多放几张参考图”的同义词 |

一个任务可以同时用 A+B：人物图锁脸和服装，场景图锁空间，上一段结束状态图锁身体，摄影机按新设计走。它们控制不同维度，不互斥。

---

## 3. 情况 A：标准影视转场（独立 Job 自足；软参考只作辅助）

独立生成段之间的默认路线是**标准影视转场**，不是“精确继承动作”。允许的转场语法包括：硬切景别/角度反差、局部特写开场、视线引导/视线匹配剪辑、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜/运动模糊、插入镜头/反应镜头/切出镜头、拍点硬切、J-cut/L-cut 声音桥等。把它们写进分段计划和相邻两段提示词，明确切点两侧各自的第一帧与景别；下一段自足建立自己的动作和镜头，不要求复现上一段支撑脚、重心、手位、衣摆、裙摆、发丝余势或镜头位置。

如果导演为了动作匹配剪辑或外观一致性，愿意附加一个软参考，按以下方式处理；它是辅助锚点，不是精确继承：

导演在生成前根据源 Job 的实际提示词时间轴选取有意义的时刻（如卧床可见、门开启、人物揭示、道具交接、动作收势），使用源 Job 本地秒数，严格升序，最多9个，不按均匀比例机械截图，不强制填满9格。先判断原始参考图与文字能否满足当前段的设计；只缺一个外观锚点时用单帧，多时刻确有互补信息才用一个 timeline_grid。不把宫格作为默认接力链，不为了凑满格数而加图：

```json
{
  "source_job": "S01",
  "source_type": "generated_video_frame",
  "capture": {"mode": "timeline_grid", "points": [0.8, 3.4, 7.6, 11.2]},
  "authority": ["body_pose", "prop_state", "scene_layout"],
  "inherit_camera": false,
  "required": true
}
```

时间点必须位于源计划时长内，并在运行时核对实际视频时长。Python/FFmpeg 截图、按时间从左到右/从上到下拼成一张图（单点保留原始分辨率；多点最多3×3，每格最长边512像素，保持比例），作为一个普通 Picture 槽直接传给生成模型。无需 AI 查看图片或识别人物；仅使用母稿、时间轴、原始素材声明、路径和技术事实。模型可能没有按提示词实现实际状态，故不声称截图内容已核实。宫格重复人物只是不同时间，不是多个角色；它不规定目标段动作时间、机位、可见性或硬首帧，不用于 pins。不得让截图覆盖导演计划。未做视觉审查不阻断生成，不写视觉 PASS。依据源提示词与计划中的可见性选取实际相关的时刻：源段计划未呈现的角色/道具不能由宫格补足；不同机位或互斥状态不为凑格而混合。普通生成截图不接管身份、五官、发型、服装设计、场景设计或光线权威；costume_state 仅兼容已设计的暂态衣物状态（如湿、脏、受损、布料动作），不是重新定妆，默认不选。scene_layout/light_state 也只作有需要的补充，不能覆盖原始图。已知源段存在漂移或缺人时，改用原始权威图和目标设计，必要时减少或取消该软参考，不沿链传播已知错误；此时用原始权威图 + 经授权的正式状态资产/目标状态关键帧承接所需状态，或由导演显式声明该段界不承接（continuity_reference=["none"]）——不能既取消软参考又保留隐含的前序状态要求。可选人工诊断与生成参考分离。现有 start/end/seconds 单帧兼容保留，明确的原生首帧/续接另行选择。

适用：

- 同一支舞的相邻段落，下一段换机位、换景别、换观察侧；
- 同一场戏的相邻 Job，中间有剪辑、反应镜头、视线切换；
- 时间跳跃、地点变化、硬切；
- 任何“观众应该感觉到一次剪切”的边界。

做法：

1. **先给段界选一个标准影视转场，并让下一段自足开场。** 在计划和两段提示词里写明转场类型：硬切+景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜/运动模糊、插入镜头/反应镜头、拍点硬切或声音桥。下一段按自己的第一帧、景别和构图写，不要求上一段的支撑脚、衣摆、发丝余势跨段自动延续。
2. **需要外观锚定时才取软参考。** 例如动作匹配剪辑需要接近的动作相位或道具外观时，从上一段选有意义的一帧或时间轴拼图（结束姿态、道具离手/入手点、动作峰值），而不是机械取 10%/30%。这只是帮助模型接近外观/姿态的软参考，不是精确继承；已知源段漂移或画面不清时改用原始权威图和目标设计，不把错误沿链传播。
3. 用 `runtime_refs` 显式声明软参考截帧：
   ```json
   {
     "source_job": "S01",
     "source_type": "generated_video_frame",
     "capture": {"mode": "end"},
     "authority": ["body_pose", "prop_state"],
     "inherit_camera": false,
     "required": true
   }
   ```
   `capture.mode` 支持 `start` / `end` / `seconds` / `timeline_grid`。`end` 表示显式截取上一段最后一帧作为普通参考。
4. 这张图与人物图、场景图一起，按普通 `<Picture N>` 送进 Ref2VA 或对应多参考模式，并在提示词里写清它只是外观/姿态的软视觉锚，不保证精确复现支撑脚、手位、重心或衣摆/发丝运动，也不定义本段机位、构图、光线。
5. 不需要外观锚定时，用标准转场直接切到下一段；如需空间参考，可从上一段前部取不超过 2 张，说明只负责空间、陈设、光线、颜色关系。
6. 段间记录写在自然语言导演母稿、各自原生提示词与 `transition`/`continuity_mode` 执行字段中；不写 `handoff_in`/`handoff_out`/`edit_relation` JSON，不把衣摆、发丝、裙摆余势或精确支撑写成必须继承的字段。
7. 若误用了 `continuity_reference: previous_early_frames`，把它改写为明确的软参考并落到 `runtime_refs`，或改成标准转场/真实无缝机制；设计上不承接时写 `continuity_reference: ["none"]`。只写决定而不声明，check 阻断。段界需求级别与三条原则见本文 §0。

**边界**：普通参考图是软约束。它只是补充信息，不锁定目标段，也不能保证 H3 精确复现支撑脚、手位、重心或衣摆/发丝/裙摆余势。只有真正的一镜到底才使用真实无缝机制（同 Job 窗口化、Tela extend_from、ComfyUI AddGuide）；如果引擎没有无缝能力，就按标准影视转场设计，不能把软参考或文字说成精确连续。

禁止：

- 把上一段画面带入本段时未经显式声明，或写成未声明的自动接入方式；
- 用“从上一段最后一帧开始”“继承上一段衣摆/发丝余势”这类文字代替真实参考图或标准转场设计；
- 因为“都是同一支舞”就自动认定必须视频续接；动作链连续不等于摄影机连续；
- 把独立生成段写成能精确继承上一段支撑、重心、手位、服装摆动或镜头位置；要么真实无缝，要么写清标准影视转场。

### 参考继承（配置继承，不是视频继承）

同一组人物/服装/场景参考图要在每一段都做全参考时，用**配置继承**而不是视频续接：

- 写在 `task/reference-map.json` 的 `per_segment`：`inherit_from`（段 id 或 `null` 解除继承）、`add`、`remove`。没有声明的段默认自动继承上一段的清单。
- 继承只发生在配置层：上游改图 → 下游继承结果跟着变；下游段不依赖上游视频产物，可以任意单独重跑、乱序重跑。
- 构建期展开成 `reference-resolution.json`（每段最终图片、`<Picture N>` 编号、真实输入槽、`inherited_from`），并把继承来的图写进该段 `ref_files`；Runner 只消费这份清单，不再二次推断。
- 继承的是图片与权责，不是上一段视频、末帧或 latent。
- `inherit_from` / `inherit_chain` 只表示静态参考清单的继承，与段界连续性无关，不会把上一段的任何画面带给下一段。需要外观/动作软辅助时在本段显式声明 `runtime_refs`；真正一镜到底则用真实无缝机制。`reference-resolution.json` 里 `inherited_from` 指向上一段，只说明这张静态图是从它的清单继承来的。

---

## 4. 情况 B：同一镜头内多关键帧（不要求长镜头）

适用：

- 同一镜头内动作有明显起点/峰值/终点，需要同一人物按顺序经过多个姿态；
- 舞蹈一个镜头内的连续动作、短剧一个镜头内的坐下→拿起→转身；
- 即使总时长没超过单窗上限，也可以使用。

做法：

1. 每张关键帧写 `shot_id`、`character_id`、`instance_id`、`subject_binding`、`keyframe_order`、`time_position`、`temporal_role`、`keyframe_control`。
2. 同一 Subject 的多张图必须在提示词里声明为**同一人物的时间序列**，不是三个人、不是同时出现的多个姿态。
3. `keyframe_control` 三选一：
   - `reference_images`：普通图片参考，软时间排序；提示词只能写“soft temporal ordering”。
   - `storyboard_panels`：分镜面板，按面板顺序读，不当作同时发生。
   - `native_keyframe`：**只有当前锁定引擎的真实工作流/Tela 模板存在并被证明接通原生时间码关键帧输入时才允许**。没有证据时构建必须失败，不能只在提示词里写 “native temporal keyframes / hard temporal control”。
4. 能力证据只认：
   - 工作流里真实存在原生时间码关键帧输入槽；
   - 该槽接到实际采样链；
   - 至少一次真实运行成功；
   - 视觉上确认关键帧按时间生效。
   文档、字段名、测试断言都不算。

**Tela 的真实路径**：Ref2VA 模板的 `pins` / `keyframe_until` 是原生时间码槽。构建期把每张 `native_keyframe` 的 `time_position` 编译成 `pins` 的帧号，Runner 原样传给 `tela render --pins`；不是只写提示词。段级 `keyframe_until` 可写 0–1，构建期只在段里声明时才映射，未声明保持模板默认 0。2026-12-12 已用两点钉帧实测通过，`--keyframe-until 0.5` 也已真实出片，证据见 `references/continuity-evidence.md`。FL2VA 没有 `ref_image_*`，不能用 pins，首尾帧走 `first_frame` / `last_frame`，两者不得混用。

---

### 主机与窗口规划

1. 确定镜头、锁定引擎、准备 Job 和工作流草案后，在目标主机运行 `python scripts/h3av.py capability render-plan --project P`。只设计不执行时无需建工程。指定 `--job ID` 可查看单段。已有模型、画质和时长保持不变。CF 使用 `capability platform --project P --out REPORT` 后将 `--platform-report REPORT` 传给 `capability context`，按实际设备、节点与输出路径复核。
2. Tela CLI 新工程在写提示词前加 `--write` 将候选写进原 `task/build-config.json` 的 scenes.overrides。已有明确策略、已审核、内存不足、设备不明、多镜 Job 都保留原设计。显存与像素档来自 tela_window_plan.py 的 RESOURCE_CANDIDATES，属于经验估计。单卡读 nvidia-smi，多卡无法确定目标时标为未知。窗口区间用左闭右开帧数，最后一窗贴齐末尾，动作以导演原时钟为准。每个窗口都覆盖重叠动作，按时段推进，不复写上一窗全文。
3. 启用窗口、Tela Extend 或 AddGuide 时，给对应 Job 添加同一项硬请求 `video.continuity.long_shot`（内部机制按实际接线选择），重新 discover、resolve、decisions-check 和 build。CF 仅在同一长镜头跨 Job 时取紧邻前段真实尾部，核对加载器、取帧、加噪、有效采样路径；Tela Extend 已在跨 Job 执行路径接入，由前段真实媒体生成后段前缀并检查前段指纹；窗口化只处理同一 Tela Job 内部。不得以单图或窗口替代跨 Job 音画状态，也不得把媒体桥接称为 `native_av_latent_continuation`。
4. Tela CLI 视频在实际渲染时约每两秒采样一次整卡显存，跳过缓存命中。整卡读数含其他进程，短峰可能漏采。无可识别设备时不推测峰值。H3AV_HOME/renders 按设备、模型、分辨率、时长等条件保留最近 20 次记录，规划只读取 30 天内样本。performance 给出成功率、成功平均耗时、OOM 次数及采样峰值。当前可用显存不足以覆盖上次同窗宽成功样本的整卡增量时，先复核，禁止自动写入。记录不包含提示词和素材。运行时沿用已审核参数。舞蹈母带路径只在无对白、全段有音频且清单有效时生效，帧数相符的兼容流优先复制。

### 分镜到窗口

- 先看 director.boundary、source_job 与 shot_seconds。同场景相邻的同一镜头才能合并。换机位和反应镜头保留人物状态和新视角，跳时、换场及明确切镜处断开旧机位。多镜 Job 保留剪辑设计。
- Tela 同镜头已拆段时比较保留锚点分段与合并为一次渲染。合并前复核音频区间、参考条件、台词、授权及重试成本。合并后用新时长重跑 render-plan。CF 同一不中断长镜头可先比较“同一 Job 内 `windowed_long_video`（工程上限 600 秒）”与“按动作/资源拆成多个单窗 Job + AddGuide/状态锚点”；超过普通单窗且确需不中断时优先同 Job `MiniMaxH3ContextWindows` 窗口化（工程上限 600 秒），跨 Job AddGuide 仍需真实接线，候选不证明可用。
- 按最新 capability context 的 required_comparisons.continuity 原样取候选 ID，在该 Job 的 continuity.comparisons 对每项写理由，包括不采用的选项。理由说明动作、机位或资源取舍。不得用 not_applicable 跳过，变更策略后重新发现并审核。
- AI 只写一份完整单 Shot 的带时间码正文；构建期由 `tela_window_plan.compile_window_prompts()` 按真实窗口机械编译为一窗一块、以 ` || ` 连接的局部提示词（§12）。repeat_frames 是需要复现的前窗尾部，按同一 Job 时钟保持人物位置、受力、表情和机位路径。advance_frames 是新增帧，仅在 advance_start_s 至 action_end_s 安排新动作。末窗贴尾会扩大重叠，网格补帧不追加剧情或歌词。审核时对照两窗重叠区，防止动作重启、重唱和镜头复位；编译检查空块、缺少新增正文与相邻全文重复，语义由导演与独立评审核对。

## 5. 情况 C：真正连续镜头与三种执行机制

适用：

- 导演明确设计了一个**不中断**的镜头；
- 必须让观众感觉摄影机、人物、空间没有断。
- 单窗时长上限只是**执行可行性边界**，不是导演拆分镜头的艺术规则。导演先决定这个镜头是否应当不中断，再按已锁定引擎与真实接线选择 Windowed / Extend / AddGuide；也可以在艺术判断需要切镜时把长动作拆成真正的多个 Shot，但那是剪辑决定，不是为了凑窗口。

三种机制的技术性质必须分开：

| 机制 | 能力标识 | 作用域 | 携带什么 | 不是什么 |
|---|---|---|---|---|
| 同 Job 窗口化 | `video.continuity.long_shot` | 同一 Job 内（Tela CLI / ComfyUI ≥0.44） | 重叠窗口的 latent/状态携带（依赖 `window_latent_carry`；Tela 由 `tela_window_plan.py`、ComfyUI 由 `cf_window_plan.py` 规划，CF Runner 自动注入 `MiniMaxH3ContextWindows`） | 不是跨 Job 续接；窗口边界不是剪辑点，不新增 Shot |
| Tela 跨 Job 媒体续接 | `video.continuity.long_shot` | Tela CLI 相邻 Job 之间 | 前段交付媒体尾部重新编码为后段前缀；按规则处理重叠与音频 | 不是跨 Job 同步 AV latent 延续，也不是 AddGuide/EOS 图片链 |
| ComfyUI AddGuide 引导 | `video.continuity.long_shot` | ComfyUI 相邻 Job 之间 | 前段真实视频尾部 22 帧（过加噪）进入 `MiniMaxH3AddGuide` 条件链 | 不是同步 AV latent 延续，不是单张尾帧软参考 |

三者都是通过真实引擎参数、媒体或工作流节点实现的**媒体/条件桥接或任务内窗口携带**；本包仍不支持 `native_av_latent_continuation`（跨 Job 同时携带同步视频与音频 latent）。音频延续始终单独声明并核对。

**约 5 秒（如 124 帧 @24fps）只是生成质量/资源实验的参考值**，不是硬编码拆分规则，也不代替 `tela_window_plan.py` 按实际帧数、窗口网格和引擎能力计算。（当前实验记录与窗口档位见 `tools/tela_window_plan.py` 与 `references/continuity-evidence.md`。）

**Tela 做法（同一任务内窗口化）**：

1. 段级写 `render_strategy=windowed_long_video`，由 `tools/tela_window_plan.py` 按 `17j+5` 网格算窗口、overlap、`expected_windows`。
2. 提示词用 ` || ` 一窗一块，块数必须等于窗口数；R3 起 AI 只写一份完整单 Shot 的带时间码正文，构建期按实际窗口自动编译出每窗局部提示词（§12），不再要求手写 ` || `。`rope=global` 保留同一连续时间轴，`blend` 用 `warmup:4:5` 或 `pin`。先完成导演的 Shot 时间轴，再按计算窗口适配正文；窗口边界不是剪辑点，不新增 Shot、不重复入场/动作起势，不重置机位或重新设计参考图。窗口重叠区承接原动作状态。分隔符是引擎协议，不是镜头语法；不把 planning 标签当成模型指令。
   `seconds` 是导演目标时长，`window_plan.total_frames` / `duration_seconds` 是网格对齐的生成长度。二者可能不同。关键收势必须落在目标交付时间内，不安排在额外生成余量中。现有 `make_concat` 不按目标时长自动裁去 Tela 的网格余量；音乐/字幕同步需要核对实际输出并按明确剪辑方案处理，不能凭窗口规划 PASS 宣称最终时长已对齐。
3. 窗口参数由 Runner 逐 Job 追加到 `tela render`；第一阶段只允许 `tela_transport=cli`，server 只支持 single_pass。
4. 窗口日志 `windows=N` 必须等于 `expected_windows`，否则中止并把产物改名 `*.badwindows.mp4`。这不是跨 Job 的 AV latent 延续；跨 Job 续接由 Tela Extend 或 ComfyUI AddGuide 处理，不靠窗口化冒充。

**ComfyUI 做法（同 Job 窗口化，ComfyUI ≥0.44，0.50.0 已验证）**：

1. 导演显式在段（或 override）写 `render_strategy=windowed_long_video`。ComfyUI 普通单窗 15 秒；超过 15 秒的单 Job 由 `tools/cf_window_plan.py` 按 `17j+5` 帧网格规划窗口（默认 `context_length=124`、`context_overlap=39`、`sequential_steps=0`、`carry_frames=5`、`fuse_method=pyramid`、`freenoise=true`），windowed 工程上限 600 秒，至少 2 个窗口；`templates/build.py::apply_window_plans()` 写入并校验 `window_plan`，`addguide` 与 `windowed_long_video` 同一段互斥。
2. 窗口边界不是剪辑点，不新增 Shot：AI 只为整段写一份完整单 Shot 的带时间码提示词（`prompt_blocks=1`），不写 Tela 的 ` || ` 逐窗块；`window_plan.windows` 给出每窗帧区间，窗口重叠区承接同一动作状态。
3. Runner 提交前在渲染副本的 `BasicGuider.model` 输入前自动注入 `MiniMaxH3ContextWindows`（必要时再注入 `BlockSparseAttention`），不要求用户手改原工作流；提交前读取 live `object_info` 核对 schema：旧版缺少 `sequential_steps` / `carry_frames` 时自动去掉并告警，节点整体缺失或版本低于 0.44 时明确报错而不是静默退化成单窗。
4. `sparse_attention` 可选优化（工程级或段级）由 `tools/cf_optimizations.py` 解析：默认 `spark-attn`、`keep_percent=20`、`sink_conditioning=exact_kv_and_rows`；也支持 `sol-attn`、`tau`、`sla` / `vsa`（需权重已训练）；实际可选值以 live `object_info` 为准，字段不支持时自动降级，节点缺失时明确提示。
5. 旧版兼容（最低 0.44，0.47.3 基线兼容）：HTTP 优先 `/api<path>`，遇 404/405 自动回退裸路径并记住 legacy；旧版节点 schema 缺少新字段时按 live `object_info` 过滤；0.50.0 为当前验证版本，新能力默认全部通过，只有需要超过 16 GB 显存的路径才降档/窗口化。

**ComfyUI 做法（跨 Job AddGuide）**：

1. 导演决定同一不中断镜头跨 Job 时，才把长镜头拆成多个符合当前工作流能力的 Job，共享同一个 `shot_id`（或同一 Shot 的生成单元映射）。单窗上限不是自动拆分指令。
2. 前一个 Job 正常生成；后一个 Job 通过 `MiniMaxH3AddGuide` 接收前一段视频/引导帧。
3. 工作流必须同时满足：
   - 存在 `MiniMaxH3AddGuide` 节点；
   - 该节点不是 bypass（UI `mode=0`，API 中存在）；
   - 它的 `CONDITIONING` 输出确实接到 `BasicGuider.conditioning`；
   - `BasicGuider` 的 `GUIDER` 输出接到实际采样器；
   - 前一段视频确实进入 AddGuide 的引导链。
4. 引导链必须是**尾 22 帧 + 加噪**，不是单张尾帧：
   `VHS_LoadVideo`（`skip_first_frames=0`、`frame_load_cap=0`、`format=None`）→ `GetImageRangeFromBatch`（`start_index=-1`、`num_frames=22`）→ `ImageAddNoise`（`seed=567`、`strength=0.5`，0.2–0.5 可调）→ `MiniMaxH3AddGuide.image`，`frame_idx=0`。
   - 22 是 `17k+5` 网格上的有效档位；只喂 5 帧会在接缝处顶出换姿，喂 1 张尾帧则只是软贴图。
   - 加噪是为了压住“帧复制”带来的偏亮偏油（过度干净的高光过渡）；强度过高会吃掉细节。
5. 这 22 帧是上一段的复刻，属于**重复内容**：生成端不裁（会破坏音频与帧数对齐），在剪辑/合并阶段按段头裁掉 22 帧再拼，成片里不应出现这段重复。
6. 以上不是建议而是**构建/提交两次硬校验**（`addguide_wiring_errors()`）：引导帧不足 22 帧、没有取帧节点、没过加噪节点、VHS 的 `frame_load_cap` 被截到 22 帧以下，都会直接失败并点名节点。修复入口就是生成本身：`tools/enable_continue_chain.py` 转 API 时会顺手把这两个节点补进图里（取尾 22 帧 + 加噪），再走同一次接线校验；补不进去（image 不是视频链）就报错，不静默写出。
7. 只有以上全部成立，才允许在提示词里写 `CONTINUOUS HANDOFF` 或“同一不中断镜头”。

构建期强制项（`templates/build.py`，与接线检查同一处）：

- 写了 `addguide: true` 的段必须写 `shot_id`；同一不中断镜头拆出的各 Job 共用一个值。
- 该 `shot_id` 下所有段的 `seconds` 之和必须 **>15 秒**；不足 15 秒不许用 AddGuide。
- `video_ref` 指向的上一段必须存在，且 `shot_id` 与本段一致；跨 `shot_id` 用 AddGuide 直接失败。
- 接线（节点未 bypass、CONDITIONING→BasicGuider→采样器、image 来自视频）另由 `addguide_wiring_errors()` 校验；两者都过才算这条长镜头成立。

禁止：

- 只在文档里写 AddGuide，实际工作流节点仍 bypass；
- 只因为节点存在就宣称支持；
- 用单张图片输入冒充“视频引导”；
- 在 AddGuide 段再挂同一张尾帧图片；
- 只喂 1 张或 5 帧尾帧就当“尾 22 帧连续”；
- 把 22 帧重复段留在成片里，或以“生成端裁帧”替代剪辑裁头；
- 不写 `shot_id`、或让不同镜头共用 AddGuide 硬凑“连续”；
- 连续超过 3 段还在续接（除非用户明确要求并接受风险）。

---

## 6. 连续性字段只写当前合同

新舞蹈 / 短剧项目只使用本文已定义的连续性机制：普通参考图（含显式 `runtime_refs`）、FL2VA 首尾帧、原生时间码关键帧、`addguide`、`windowed_long_video`、`tela_extend`。

- **不自动带入**：未显式声明的上一段视频或帧，不会被自动当作本段参考。
- **报告迁移**：构建或预检发现未声明的连续性字段，给出 `LEGACY_CONTINUITY_FIELD` 提示，要求改成普通参考图、显式 `runtime_refs` 或显式 `addguide`。
- **保留引擎能力**：FL2VA / L2VA / Tela 首尾帧槽的技术说明留在引擎参考里，供明确使用这些模式的独立工作流查询；它们不能作为舞蹈/短剧导演的默认连续性方案。
- **旧项目迁移**：先按当前字段改写，再进入构建；改写不等于自动续接，改写后仍按本政策重新判断。

---

## 7. 字段映射

### 7.1 标准影视转场：可选动作/外观软参考（换机位也可用）

先写清本段界采用的标准影视转场（例如动作匹配剪辑、局部特写开场或视线引导），再决定是否附加软参考：

```json
{
  "id": "S02",
  "runtime_refs": [
    {
      "source_job": "S01",
      "source_type": "generated_video_frame",
      "capture": {"mode": "end"},
      "authority": ["body_pose", "prop_state"],
      "inherit_camera": false,
      "required": true
    }
  ]
}
```

提示词里正常写：

```text
<Picture 3> is a soft visual reference only, showing the approximate body pose,
prop appearance and placement from S01. It is not an exact physical-state
transfer and does not guarantee the same support foot, hand position, weight,
hair, skirt or sleeve momentum. It does not define this segment's camera,
framing, lens, light direction or composition, which are designed independently
for a [standard transition name] cut.
```

### 7.2 首尾帧硬锚定（FL2VA）

```json
{
  "id": "S03",
  "first_frame": "reference/s02_end_state.png",
  "last_frame": "reference/s03_target_end.png"
}
```

要求：

- 只有锁定引擎真实支持 FL2VA / I2VA / L2VA 帧槽时才可用；
- 首帧会同时锁构图与机位，**如果这一镜要换机位，不要用首帧硬锚定身体**，改用 7.1 的软参考；
- 尾帧只约束结束视觉状态，不替代中间动作、表演、摄影机与声音设计；两端已经确定时仍要写清发展机制、身体机制、节拍和目标收束，不缩成“自然过渡”。成对设计、变化维度与避免运动矛盾见 `references/film-directing-knowledge/KEYFRAME-DIRECTING.md`；
- 尾帧是目标结束边界，不自动成为下一独立段的参考或首帧；下一段是否继承按本政策 §0 的段界判断执行；
- 严格首尾帧优先标准 FL2VA，不要把 pi-H3 DWD 当成官方质量保证；Tela 0.6.1 支持首尾帧与参考图/视频/不冲突 pins 组合，按真实模板槽位与预检执行（显存不足时降档），不因缺少运行记录禁用组合。

### 7.3 ComfyUI 真正连续长镜头（跨 Job，显式 AddGuide）

```json
{
  "id": "S02",
  "addguide": true,
  "video_ref": "segments/S01.mp4",
  "video_map": {
    "video_input": {"node": "193", "field": "video", "source": "source_video"}
  }
}
```

要求：

- `addguide: true` 只写在需要连续长镜头的后段；
- `video_ref` 指向前一段的真实产物；
- `video_map.video_input` 指向 `VHS_LoadVideo` 的视频输入；
- 引导帧必须是那一整段视频的**尾 22 帧**（`GetImageRangeFromBatch` 取 `[-1, 22]`）再过 `ImageAddNoise`（0.2–0.5）；单张尾帧或 5 帧都不算；
- 这 22 帧是重复段，合并时按段头裁掉；生成端不裁；
- 构建/预检会核对 AddGuide 是否真实接通（含上述取帧与加噪节点）。

---

## 8. 导演判断清单

写分镜前逐条问：

- [ ] 这个接缝是真正的一镜到底无缝，还是一次标准影视转场？不要同时要求“这是剪辑”和“精确继承上一段姿态/衣摆/发丝”。
- [ ] 若选标准影视转场：写清用的是哪一种语法——硬切景别反差、局部特写开场、视线引导/视线匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡揭示、甩镜、插入/反应镜头、拍点硬切或声音桥？两侧第一帧分别是什么？
- [ ] 若选真正一镜到底：是否有实际可用的引擎机制（Tela 同 Job 窗口化、Tela `extend_from`、ComfyUI AddGuide）且确实接通？单窗时长上限只用于确认执行可行性，不自动决定拆分。
- [ ] 是否误把软参考/文字 handoff 当成能精确继承支撑脚、重心、手位、衣摆或发丝余势？需要外观辅助才加软参考，否则直接按标准转场写。
- [ ] 这一镜换不换机位？换机位时不要用首帧硬锚定去锁旧构图；按新景别、视线或动作匹配转场设计。
- [ ] 如果用 Tela 窗口化，是否由导演明确选择并在同一 Job 内写 `render_strategy=windowed_long_video`，AI 只写一份完整 Shot 正文，构建期由 `tela_window_plan.compile_window_prompts()` 按实际窗口编译为 ` || ` 块并核对块数（§12）？窗口数由实际帧数与窗口网格计算，不按“约 5 秒”硬切。
- [ ] 如果用 ComfyUI 同一不中断长镜头，是否先比较同 Job `windowed_long_video`（`MiniMaxH3ContextWindows`，≤600 秒工程上限，一份完整时间码提示词）与拆段策略？同 Job 窗口化与 `addguide` 互斥；旧版 ComfyUI 的可选窗口字段由 Runner 按 live `object_info` 降级，节点缺失应报错而不是静默单窗。
- [ ] 如果用 Tela Extend，是否按相邻 Job 的 `extend_from` / `render_strategy=single_pass` 接入真实前段媒体，并核对重叠区、前段指纹、音频前缀与裁切？Extend 是媒体续接，不是 AV latent 延续。
- [ ] 如果用 ComfyUI AddGuide，工作流是否真的接通，而不是节点旁路？引导帧是不是上一段尾 22 帧且过了加噪（0.2–0.5）？
- [ ] 这 22 帧重复段在合并时是否已按段头裁掉？（生成端不裁）
- [ ] 如果用普通参考，是否明确写了它只是软外观锚、不保证精确复现、不定义本段机位？
- [ ] 如果写 `native_keyframe`，当前引擎是否真的有原生时间码输入与真实运行证据？

---

## 9. 验收标准

| 场景 | 预期 |
|---|---|
| 舞蹈两个 Job，同一舞台、不同机位 | 用标准影视转场（拍点硬切、动作匹配剪辑、局部特写开场或甩镜/前景遮挡）；下一段自足建立第一帧，不要求精确继承上一段支撑、手位、衣摆或镜头 |
| 舞蹈两个 Job，动作链连续但镜头剪切 | 写清动作匹配剪辑或拍点转场；软姿态参考可选，只作外观辅助，不承诺精确复现 |
| 短剧同一房间切换机位 | 标准影视转场（视线引导、反应镜头、局部特写开场或硬切景别反差）；需要空间辅助时前段视频前部最多两张空间参考图，软姿态参考不当作精确继承 |
| 短剧同一人物的反应镜头 | 标准反应镜头/视线剪辑；人物/服装参考固定，软姿态参考只作辅助 |
| 同一镜头内三个姿态 | 多关键帧按同一 Subject 时间序列绑定；`reference_images` 只能写软排序 |
| 声明 `native_keyframe` 但引擎无原生时间码槽 | 构建失败，不得只改提示词冒充硬控制 |
| 20 秒同一个不中断镜头（ComfyUI） | 导演确需不中断才拆 Job 并显式启用 AddGuide；若艺术上允许切镜，则写成真实多 Shot 与标准转场 |
| 20 秒同一个不中断镜头（Tela） | 由连续生成能力承接：构建层按 Provider 内部机制走同一 Job `windowed_long_video`，跨 Job 用 `tela_extend`；不把单次直出整条长镜头当作长镜头路线 |
| 47 秒同一个不中断舞蹈镜头（Tela） | 同一 Job、同一段；`windowed_long_video`，窗口数按实际帧数、窗口长度和重叠计算；不按计算窗口拆影视段落。约 5 秒仅是质量参考，不是拆分规则 |
| AddGuide 节点不存在或未连接 | 明确报告当前工作流不支持，不能伪称连续引导 |
| 普通任务带有未声明的连续性字段 | 不自动转成参考图，报告该字段需要迁移 |
| 独立生成段写了“继承衣摆/发丝/重心” | 不成立；改为标准影视转场，或改走真实无缝机制并绑定前段媒体 |

---

## 10. 一句话总结

**段界只有两类合法设计：真正的一镜到底无缝（同 Job 窗口化、Tela Extend 或 ComfyUI AddGuide 真实接通），或标准影视转场（硬切景别反差、局部特写开场、视线引导/匹配、动作匹配剪辑、图形/构图/色彩匹配、前景遮挡、甩镜、插入/反应镜头、声音桥等，下一段自足开第一帧）。软参考只作外观辅助，不能声称精确继承支撑脚、重心、衣摆、裙摆或发丝余势；同一镜头多关键帧不是长镜头专属；真正连续长镜头按导演意图和引擎真实能力选择。软参考、硬首尾帧、原生时间码关键帧、三种执行机制不能互相冒充，也都不等于跨 Job 同步 AV latent 延续。**

## 短剧持续状态与执行对账（现行补充）

多镜或多 Job Scene 的 `blocking.state_timeline` 只保存稳定视觉状态资产的生效快照：每行 `state_id`、`at`、`characters[{character_id, appearance_state_asset_ids}]`、`props[{asset_id, visual_state_asset_id}]`。没有视觉状态资产需要绑定时可以不写。位置、姿态、朝向、支撑、眼神、道具持有、剧情与表演状态由自然语言导演母稿和 H3 原生提示词承载；JSON 不保存 `event_refs`、`state_after/state_before`、`handoff` 文字或事件理由。独立 Job 之间不因快照或文字相同宣称连续性成立；显式 `time_jump/location_change` 由 Job 的 `continuity_mode` 声明，下一段按导演设计的标准影视转场或真实续接机制建立第一帧。

同一 Scene 的相邻 Job 需要真实视觉承接时必须声明 `continuity_anchor: {method}`（不写艺术理由 `reason`）。在锁定引擎内比较减少 Job、软状态参考、目标机位正式参考帧及原生条件；选择以下真实路线：

- runtime_ref：reference-map.per_segment 中显式 required=true、相关参考用途、source_job 为上一 Job。按目标段所缺的状态选择单帧或确有互补信息的 timeline_grid（1–9点）；inherit_camera=false，不锁定下一段。DICI 要求 video.condition.runtime_ref。
- native_start：仅同一镜头、实际 Tela Ref2VA 原生 pins。runtime_refs 额外写 pin_start=true、capture=end、inherit_camera=true、required=true、authority 含 body_pose。DICI 要求 runtime_ref + timed_keyframe；构建器按实际图片槽编译 frame 0，Runner 将 pins 写进实际请求。不能把不同机位旧图钉到新镜头。硬钉帧不是 latent 连续；实际画质仍待验证。
- target_keyframe：reference_id 为 reference-map 解析资产键（例如实际登记的 Picture label，重复 label 时带解析后后缀）；对应目标 Shot 的 time_position=0、reference_images 或 native_keyframe，不是普通定妆图。实际绑定到相应 ref_files 或 first_frame；DICI 选择对应 soft_reference / timed_keyframe / first_frame。
- addguide：CF 真正同镜头且实际接线/时长符合原规则，DICI 必需 `video.continuity.long_shot`（由真实 AddGuide 接线实现）。
- 标准影视转场：不需要真实承接的独立 Job 直接把下一段设计成标准转场（硬切景别反差、局部特写开场、视线/动作匹配等），由本段参考与原生提示词自足建立第一帧；不写 `text_only`。需要真实观察角度或状态承接时，使用 runtime_ref、target_keyframe 或真实连续机制，不由文字冒充视觉承接。

依赖真实上一段的 runtime_ref / native_start / addguide 不触发 AI 视觉验收放行；`source_review_required=false`。源产物、时长、实际绑定和技术合同仍须检查。Python 截图拼图直接给生成模型，不把图读回 AI；已知错误不得刻意传播，未观察的视觉效果如实未验证。DICI discovery 预览引用，构建核对实际槽；reference-resolution.json 被执行回执绑定。静态绑定不是成片通过。仅用户明确要求时，目标 Job 可声明 continuity_anchor.require_user_source_confirmation=true，使用现有 film-review seam 回执的显式用户确认（见 film-review-policy.md）；默认关闭。

示例（S02 换新机位；不自动使用固定 Picture 编号）：

```json
{"S02":{"runtime_refs":[{"source_job":"S01","capture":{"mode":"timeline_grid","points":[0.8,3.4,7.6]},"authority":["body_pose","prop_state"],"inherit_camera":false,"required":true}]}}
```

这是 per_segment 的片段，完整 reference-map 仍登记身份/服装/场景及真实权责。实际 Picture 顺序以解析清单为准。DICI 的未来源视频是计划依赖，不伪造静态 asset_id 或尚未生成的文件；源 Job 顺序和真实运行输入由构建/Runner 校验。

## 跨 Job 执行

导演先确认一个镜头是否真的要跨段延续。给紧邻的单镜头 Job 同一个 shot_id，短剧在后段声明 same_shot_continuation。换机位、反应镜头、跳时或硬切不继承旧机位。先用 capability render-plan 比较同 Job 窗口、状态锚点与实际候选，保留重试边界、音频责任与能力边界。选定后更新 task/build-config.json 的 scenes.overrides，再跑发现、决策、构建与静态预检。技术参数由脚本推导。

- Tela CLI 0.5.22 起，本路径限 24 fps 单窗。后段 B 接 A 时填 `{"extend_from":"A","render_strategy":"single_pass"}`，请求 `video.continuity.long_shot`。短剧的 continuity_anchor.method 选 tela_extend。两段一起纳入执行范围以验证前段指纹。先复现重叠区的姿态和动量，后段正文只推进新动作。不得再绑定硬首尾帧、时间码 pins 或额外引导视频。若含前缀后超过单窗能力，重新评估合并分窗或调整段界。
- 依据 Tela v0.5.22 的 long-video.md 和 native/src/models/h3/pack.cpp，默认硬桥读取媒体并重新编码。生成音频取源段交付边界前 39 帧和对应音轨。已有分段音频时只用 22 帧画面，附 :no-audio 并延迟分段音频。检查 extend count 日志、网格帧数和音轨，去除重叠与尾部网格余量。裁剪会重编码，兼容流拼接可复制视频，配乐按原母带时间轴合并。时间规格通过仍需审看动作、对白和接缝。
- ComfyUI 的同镜头续接可用 `python tools/enable_continue_chain.py 原图.json --out 派生.api.json`。路径不唯一时按实际图指定 --group 或 --output。将输出的 video_map patch 合入该段映射，保留提示词、参考和其他必需槽位，选择派生 video_workflow，填 `{"addguide":true,"video_ref":"segments/A.mp4"}`，请求 `video.continuity.long_shot`。引导从前段画面进入条件链，音频单独绑定。核对真实平台节点、采样器、保存路径和工作流自带裁剪，不能套用 Tela 的重叠裁剪。

---

## 11. 统一生成意图编译（R2 现行）

R2 统一编译只做**确定性的执行候选与参数编译**：不改写导演镜头、不执行模型、不替导演判断艺术好坏，也不是新的 Continuity Engine。它复用 `tools/tela_window_plan.py` 的窗口/Extend 计划、`tools/continuity_capability.py` 的能力与执行机制事实、R1 `Shot → Generation Unit → Job` 映射，并把结果附着到现有能力决策流程。

- 命令：`python scripts/h3av.py capability compile-plan --project P [--job ID] [--out FILE]`；输出 schema `generation-compilation/v1`。
- 输入：`task/build-config.json`、导演源（`shot_id`、`continuity_mode`、可选 `continuity_contract`、R1 `generation_units`/`unit_refs`）以及实际工作流图；没有工作流图时不会假装 AddGuide 已接通。
- 三种执行机制分别计算，不互相顶替：
  - `single_pass`：仅普通短片段单次生成；它不是长镜头连续生成路线，Tela 只有 ≤124 帧（普通短片段）可用 `single_pass`（651 帧仅是引擎单次采样边界，不是单窗长视频路线），CF 按 ≤15 s 判断普通生成能力。
  - `windowed_long_video`：Tela CLI 同一 Job 内自动计算 `frames` / `overlap` / `blend` / `rope` / `expected_windows` 与逐窗区间；不支持时返回原因（如 server、单窗、多镜头 Job）。
  - `tela_extend`：Tela CLI 相邻同 Shot Job 的媒体桥接，自动计算 `source_start` / `overlap` / `keep` / `render_frames`；没有紧邻同 Shot 上一 Job 或冲突硬锚定/分窗时返回原因。
  - `addguide_chain`：CF 相邻同 Shot Job，必须真实接通 `MiniMaxH3AddGuide` 且同 Shot 总时长 >15 s；自动计算 `source_job` / `video_ref` / `shot_id` / 单 Job 上限；未接通、节点旁路、链首/单 Job 或总时长不足时明确不支持。
- 选择规则：已声明 `extend_from` / `addguide` / `render_strategy` / `continuity_contract.generation_preference` 时按声明检查，不可用就标为 `declared_unsupported` 并写明原因，不静默替换；未声明时给出推荐 `recommended` 与 `selection`，无法形成真实跨 Job 续接时返回 `unsupported`，不得把独立 `single_pass` 伪装成连续续接。
- `continuity_contract` 只表达导演高层意图（如 `shot_type=continuous_take`、`visual_continuity=uninterrupted`、`generation_preference`）；`templates/build.py::apply_window_plans` 可据此确定 Tela 高层策略并自动计算 `window_plan`。**AI 不需要也不应手填 Tela 的 `frames` / `overlap` / `blend` / `rope` / `expected_windows` 等底层帧参数**；CF AddGuide / Tela Extend 仍由编译结果给出需要声明的高层绑定字段。
- R3 已实现逐窗提示词正文编译：AI 只需写完整 Shot 的带时间码正文，构建期由 `tela_window_plan.compile_window_prompts()` 按真实窗口切出每窗局部提示词；跨 Job 区间可用 `compile_prompt_blocks()`。真实 Runner 执行与媒体合并仍归 R4。

## 12. 提示词区间编译（R3 现行）

R3 只做**机械切分**：完整 Shot 的导演意图、动作阶段、摄影、人物与音画约束仍由 AI 写进同一份 H3 正文；Python 按 R2 实际生成区间取用带时间码的正文段，不改写动作、不替 AI 选艺术表达。

- Tela `windowed_long_video`：AI 在 `prompts/segNN.md` / `prompts/jobNN.md` 写一次完整单 Shot 正文（不得含 `[Shot 2]`），时间码使用标准 `At MM:SS.mmm` / `From MM:SS.mmm to MM:SS.mmm`，覆盖到目标时长结束。正文必须在每个窗口新增时段内都有推进动作（通常按实际窗口尺度写清动作阶段，不能把整段只写成一个长时间段）。
- 构建期 `templates/build.py::apply_window_plans` 调 `tela_window_plan.compile_window_prompts()`：每个窗口共享 preamble（参考权责、人物/服装、机位设定、`overall_soundscape`、`non_diegetic_music` 等约束），再纳入与窗口重叠的时间码正文段——重叠区复用上一窗尾部动作，advance 区推进新动作；输出以 ` || ` 连接并写入编译后 `project.json` 的 `scenes[].prompt`，编译摘要写入顶层 `prompt_compilation`（schema `tela-window-prompt-compilation/v1`）。
- 禁止：AI 手填 Tela 帧数/`expected_windows`；整段复制相邻窗口；某个窗口没有新增时间码正文；用脚本语义猜测句子归属。没有时间码、时间码超出 Job 时长、窗口无新增正文或相邻块相同都会明确报错。
- 手工预编译的 ` || ` prompt 仍兼容（按 `precompiled_prompt_blocks` 记录），但新工程默认由完整 Shot 自动编译；编译后 `check_deliverables` 的 `E_COMPILED_PROMPT_DRIFT` 用确定性重编译核对源文件与 `project.json`，不要求二者字面相同。
- 跨 Job 续接（Tela Extend / ComfyUI AddGuide）：每个 Job 的提示词仍是本地区间，AI 从完整 Shot 设计出发写清起态承接、推进动作、终态 handoff、摄影轨迹、人物状态与音画约束；有共享完整 Shot 正文时可用 `compile_prompt_blocks()` 按实际 Job 区间机械切分。Extend / AddGuide 的媒体桥接与接缝裁切归 R4，不由提示词编译器替代。

---

## 10. 时长与生成策略的分层合同（2026-12-31）

- 镜头时长由创作目的决定：整片策略 → 镜头时长 → 生成策略 → Python 帧数/窗口编译四层分离。约 5 秒（124 帧）是质量与资源参考，15 秒是常规单次生成生产策略上限，10 秒是实际传入 Video 参考的单次执行硬限制。
- Tela `ordinary_single_pass_max_seconds = 15`，按目标秒数判断后上取 17j+5 网格（24 fps 15 秒 = 362 帧）；`recommended_short_window_frames = 124`；`single_pass_frames = 651` 只是引擎单次采样技术边界。ComfyUI 普通单 Job 上限 15 秒，windowed_long_video / tela_extend 不支持 COMfyUI 原生机制；缺能力时明确标记不可用，不伪装成文字承接。
- 所有实际绑定 `video_ref` / `video_refs` / `source_video` 的生成，单次目标时长不得超过 10 秒；多窗机制不得绕过；源视频仅作离线分析、图片参考或首尾帧时恢复普通生成策略。判断依据是实际生成输入，不是任务名称。
- 超过 15 秒的 Tela 镜头必须由导演显式选择 `windowed_long_video`（或按导演镜头拆分）；`gen_build_config.py` / `templates/build.py` 不再按秒数自动写入或静默覆盖策略。存在 single_pass 与 windowed 两个可行候选时，输出候选与选择要求给导演，不默认代选。
- 动作迁移与翻拍仍需各自做导演决策：动作迁移以动作完整性与源动作忠实为主，翻拍允许重设动作、分镜、摄影机与剪辑；例如 30 秒翻拍可以是 3 秒图片参考 + 7 秒 Video 参考 + 12 秒首尾帧原创连续 + 2 秒特写 + 6 秒 Video 参考的混合方案，而不是全片统一 5/10/15 秒。
