# 本地图片生成与分镜执行

## 职责和权限

IMAGE_GEN 是导演意图到静帧图像的专业转译层（Director-to-Image Translation），不是独立导演、第二套分镜系统或单纯提示词扩写器。它消费导演已确定的画面意图与参考资产，把导演设计转成生图模型能够准确理解并执行的视觉描述；缺少角色状态、场景覆盖或镜头决策时返回所属业务导演。按 [图片权限](SKILL.md#定位与权限) 和 [交付范围](AGENT_ROUTE_GUIDE.md#执行范围与图片预演边界) 执行。默认只把本地文件路径交用户，用户指定读图的范围只适用于当次主窗口。

### 权责表

| 项目 | 导演 | IMAGE_GEN |
|---|---|---|
| 舞蹈动作选择、剧情与表演意图 | 决定 | 不得擅自改变 |
| 镜头数量、摄影创意、当前静帧时刻 | 决定（可授权协助选择时刻） | 忠实执行，不增加镜头或替换摄影方案 |
| 身体姿态细节、构图与透视实现 | 提出意图 | 专业细化成可见描述 |
| 参考图权责与继承范围 | 决定 | 检查实际绑定与模型输入 |
| 视觉转译与模型适配 | 提供目标与依据 | 负责转译、提示词编译和画面完整性检查 |
| 发现设计缺憾或单帧无法表达 | 共同讨论并由导演决定 | 提出建议与备选方案，不偷偷改设计 |

三个原则：**忠实性优先**（准确实现导演设计，不让提示词看起来比设计更专业）；**最小必要补充**（只补模型理解导演意图所必需的视觉信息，不重复扩写、不堆术语）；**专业能力增益**（能发现构图、姿态、透视和表达问题，但创意方向的修改交回导演决定）。

### 转译流程

1. **读取导演原始设计**：`still_design`、`director_still_context`、`film_context`、相邻镜头及适用母稿。
2. **识别镜头目的**：这一帧让观众先看到什么、承担什么叙事/情绪/节奏功能。
3. **提取五类信息**：人物与关系、动作当前时刻、摄影方式与视角、空间与接触、情绪与视线。
4. **核对参考与继承状态**：按 `reference-map` 和编译出的实际参考确认身份、服装、场景、道具哪些必须继承、哪些是新增可见区域。
5. **判断静帧表达是否充分**：若导演要求的是连续过程或单帧会丢失关键信息，向导演反馈并给出选项（选最有表现力的动作关键状态、增加必要的动作状态静帧、改用动作宫格表现发展）；是否增加静帧或剪辑点由导演决定，IMAGE_GEN 不擅自扩镜。
6. **做专业视觉转译**：从下方六项能力中按需选用当前设计实际涉及的维度，把导演意图细化为可见、可生成的视觉事实，只补充实现意图所必需的信息。
7. **编译生图提示词并生成**：按实际参考顺序使用 `<image1>` 等，一个 packet 一段连续自然语言的静帧描述。
8. **对账并分类问题**：看片后按下方“看片对账与职责分工”的五类归因（设计问题、转译问题、模型能力问题、参考冲突、随机生成偏差）分别处理，不把所有偏离都当成设计问题或提示词问题。

### 六项视觉转译能力

六项能力是按需调用的专业转译能力，不是每张静帧的固定检查清单，仅处理当前导演设计实际涉及的维度：面部特写不必展开完整身体动力，空场镜头不必描写人物情绪，单人舞蹈不必强行描述双人空间关系，没有前序状态依赖的独立镜头不必扩写继承关系。

| 能力 | 导演原始要求示例 | IMAGE_GEN 的转译 |
|---|---|---|
| 动作视觉化 | 优雅旋转、回身摊手 | 写明支撑腿与重心、自由腿方向、躯干扭转、手臂轨迹当前姿态与接触点；只细化导演指定的动作，不换动作 |
| 摄影视觉化 | 低机位侧后方跟随、缓慢推近 | 转化为可生成的机位角度、透视关系、主体占比、景别与构图；不因“好看”替换机位 |
| 情绪视觉化 | 期待、压住怒意 | 转为眼神落点、眉眼状态、嘴角、下颌与身体张力等可见细节 |
| 空间视觉化 | 两人对峙、一人靠近 | 明确左右前后位置、距离、视线、遮挡与接触关系 |
| 连续性视觉化 | 承接上一镜的姿态或场景 | 判断哪些人物状态、服装、道具与空间事实需继承；新进入画面的衣袜、身体区域补充为明确外观事实 |
| 画面完整性 | 全身舞蹈、双人同框 | 检查画幅边界、肢体完整性、鞋袜与可见区域、是否误带字幕水印 |

## 引擎

默认使用本机 ComfyUI + Qwen2.1。视频引擎锁独立。图片适配器依据 DICI 的 `visual.image_generation` 和项目图片引擎解析实现，当前分镜执行只支持本机 Qwen。用户指定 Tela + H3-Image 时，仅按 [Tela 指南](TELA_SETUP_GUIDE.md) 核实可用的独立本机路线，不把模板存在当成分镜后端已接通。引擎不支持时保留待执行状态，不切换或回退。

## 输入

以 [参考权责](core/quality/reference-authority.md) 和编译出的局部参考为准。角色设定板、空间覆盖与状态设计查 [美术模块](skills/asset-art-director/SKILL.md)。角色、场景、关键帧的画幅由 `tools/asset_canvas.py` 按用途派生。图片默认 2.0MP，视频输出独立。文生图只提供文字，图生图按实际输入顺序说明各图的权责。引擎适配器检查参考容量和接线。

## 资产与候选

命令均在仓库根执行。P 代表工程目录。仅在已获本地生图授权时执行。无参考时省略 `--image`，多个参考重复传参。候选数和种子按实际要求传入。

```text
python scripts/h3av.py image asset --prompt-file P/character.txt --asset-role character_sheet --image P/source.png --out-dir P/candidates --count 4 --seed 100
```

给用户候选路径和用途，等待选定。按 `assets add --help` 登记选定文件，按 [参考映射](skills/reference-mapper/SKILL.md) 声明消费范围，编译后查实际绑定。正式关键帧必须经过对应能力路径。

## 分镜预演

镜头来源按路线区分：舞蹈/MV 以导演的 `task/storyboard.json` Shot 时间轴为准，短剧以 `task/drama/drama-plan.json` 的计划镜头为准；两者都可在没有 `project.json`、最终 H3 提示词或已生成视频时直接由导演计划 + 参考图准备故事板（`source: director_plan` 回执按导演计划与参考图对账，build 出现 `project.json` 后继续有效）。旧工程没有计划文件时才兼容读取 `project.json` 提示词的 `[Shot N]`。短剧 generate 与舞蹈/MV 都必须覆盖全部计划镜头，包括已声明的复杂动作时刻；舞蹈 MV 的视觉分镜设计是正式阶段（`previsualization.policy=required`，缺省即 required，不再接受 none/advisory 跳过），build/generate 前必须完成全部计划镜头/动作时刻，由机器检查通过后自动拼版并登记 `task/storyboard-preview.json`，见 `skills/dance-director/references/deliverables.md`。分镜静帧是否升级为 H3 参考由独立的 `keyframe_shots` 决定；所有选中静帧默认只作构图参考，姿态参考由 `pose_reference_shots` 显式选择，不影响分镜覆盖要求。默认命令准备文本包并输出 JSON，不连接图片服务。分镜预演不设人工确认必经门禁：用户可随时在只读画布查看产物并决定是否提出返修，不查看也不阻塞自动推进。

```text
python scripts/h3av.py image --project P preview
python scripts/h3av.py image --project P preview --execute
```

1. `WRITE_STILL_PROMPTS` 给出 draft 和 missing。按每个 packet、同名 .raw.txt、适用的 .context.json 及导演的 still_design，按“职责和权限”的权责表与转译流程写对应 UTF-8 .txt。保留选定时刻的事实、构图与叙事作用；每张只写一幅静止画面，角色用自然语言，参考用实际顺序的 `<image1>` 等；音轨、时间码、H3 标签及工作流字段留在工程。AI 写完提示词后直接继续，不等待用户确认。
2. 重复第一条查看依赖计划。先核对 shot_returns 中回切的叙事差异，不按相似度删镜。stills 为计划静帧数，new_candidates_upper 为本次新增候选上界，拼版、复用和重新选择不计入生成。可用 --max-new N 限制本次新增数，CHECK_IMAGE_BUDGET 时先核对范围。锁定 Tela 的工程实际预演后自动请求空闲的本机 ComfyUI 卸载，其他路线按需加 --release-idle。短剧 Tela CLI 首次渲染前核对最近输出是否属于本工程拼版。若出现 OOM，仅当未写出产物、空闲服务匹配且卸载后可用显存实测回升，才原参数重试一次。当前任务已包含生成/预演范围时直接加 `--execute` 自动推进，不额外等待确认；独立图片任务仍按图片权限。沿用同一 `--moment`、种子和候选数。独立静帧默认串行提交（`--workers 1`）；实测有提速时才显式用 `--workers 2`，有视觉依赖链的仍按顺序，提交并发不等于 GPU 推理并行；短剧已有执行回执时预演同时后台核对执行输入，结果见 execution_inputs。默认 hero，运行时替代帧需要准确入口或出口时改用 entry 或 exit。多候选由用户选定后传 `--select STEM=N`。不得擅自授权近似替代。
3. `preview --execute` 自动完成生图、纯图拼版、机器检查和 `task/storyboard-preview.json` 自动登记；检查通过即返回 `READY`，不进入 `AWAIT_USER_REVIEW`、不弹窗、不等待人工输入。用户可随时用只读画布查看 pack 路径下的纯图片页、动作宫格与候选；用户可以检查某个镜头并提出修改意见，也可以完全不查看，任务继续按当前有效设计推进。`approve` 仅是可选的显式审核记录命令：用户本人明确给出看图反馈时，按实际范围记录 `--reviewer user --notes "..."`；只有用户明确要求主窗口读图并实际核对时才用 `--reviewer ai --ai-image-authorization "原话及范围"`。自动流程不得伪造 `review` 或 `reviewer=user`，`validation`（机器检查）与 `review`（可选人工/授权 AI 审核）分开记录，`approve` 不是生成或构建的必经步骤。机器检查失败时按错误码局部修复并重跑 `preview --execute`，复用未受影响的静帧即可。独立提示词审核仍只读文字。
**看片对账与职责分工**：分镜静帧不是交差或只供通过的凭证。看片时先问四件事：第一眼读到什么、和这一镜的导演功能是否一致；人物动作/表演/关系是否忠实于设计；相邻静帧之间是否有导演想要的状态或视觉推进；摄影位置/景别是否来自导演决策。诊断时按五类归因，不混为一谈：
- **设计问题**：原始构思存在缺陷，或设计本身无法被单帧成立、需要改动作/调度/机位/母题——向导演反馈，由导演修改母稿后再用 `--invalidate KEY` 只重做受影响镜头。
- **转译问题**：视觉描述没有准确表达设计——重写该镜视觉描述并局部重渲。
- **模型能力问题**：提示词正确，但模型无法可靠实现（如复杂手部动作）——不无限修改提示词，记录能力边界并向导演说明，改选模型可实现的替代表现或由导演调整设计。
- **参考冲突**：输入参考互相矛盾——回查参考权责与实际绑定，消除冲突后再重做。
- **随机生成偏差**：设计与输入均合理，本次结果偏离设计——保持参数重抽或换种子即可，不算设计或转译错误。

IMAGE_GEN 不越权改导演设计，也不用随机重抽或堆提示词掩盖设计、转译问题。

**把导演设计写成可画的静帧**：静帧提示词是对导演设计的视觉转译，不是重新导演。用正向、可见的物理描述替代“不看镜头”“不高于头顶”这类否定句；动作、摄影、情绪、空间与连续性等维度按上方能力按需细化到模型能理解的程度即可（不逐项填满），不再重复扩写导演已经定下的意图。承担叙事或母题功能的道具、服饰与标识写明当前构图中的位置、可见范围与外观依据；参考图中的世界内文字（门牌、招牌）用形状和方位锚定，不逐字重打。发丝、衣袖和裙摆的运动按身体动力、惯性、环境风向与摄影视角描述，不指定机械的屏幕方向。只写当前画面可见或会被带入后续的连续性事实，不逐镜复述无关道具与机位；双人同框写清当前空间关系、左右位置与动作方向，让模型不重新分配角色。鞋袜等会进入画面的外观事实必须清晰，跨镜保持一致。

4. 普通预演保持 preview_only，不自动进入模型。舞蹈 MV 在 `art-direction.previsualization.keyframe_shots` 选定的镜头，在机器检查通过并自动登记 `task/storyboard-preview.json` 时自动以 `storyboard_keyframe` 登记到资产清单，默认按 `camera_composition` / `composition_only` 软参考权责绑定到对应 Job 的 `reference-map.json`，同时写入回执的 `keyframe_bindings`；只有 `previsualization.pose_reference_shots` 显式选中的镜头才登记为 `pose_structure`，不由排序自动分配姿态参考；未选定的静帧只作导演审查，不进入 H3。若镜头 id 找不到、静帧缺失或绑定被删，自动登记/交付检查会报 `E_STORYBOARD_KEYFRAME_UNBOUND`。导演声明 required_model_input 时，机器检查通过的动作图按 action_storyboard 用途登记，按编译的 Picture 号说明是同一主体的连续动作参考，正文时间轴决定动作。重新构建、复用有效渲染、自动拼版并登记；无需人工确认。动作宫格和静帧软参考都不充当首尾帧。

## 统一专业分镜线稿（镜头控制软参考）

原创与翻拍的统一专业分镜线稿按 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 执行：原创依导演 Shot Timeline 绘制，翻拍从原视频真实抽帧再转线稿，默认 **960×540**，复杂多人/动作细节才单镜升到 1280×720，不超分、不生成 2K/4K。翻拍必须保留 `source-frames/` 原始分辨率抽帧，按切点、动作起峰收、运镜和构图变化选帧；同一 Shot 可多张线稿，但不能把每张抽帧当新 Shot。运镜由连续视频分析，单帧不能确认时标记待分析。

这套线稿与本节 hero still 预演是两种独立资产：正式线稿默认按 Shot 用 `h3av assets add --kind storyboard_lineart` 登记为资产，并写入 `reference-map.json` 的 `camera_composition` 软参考槽（`authority_dimensions: camera_composition / staging_blocking`）；每个 Job 的提示词逐 Shot 声明只取机位、景别、透视、人物站位与前景遮挡，禁止继承黑白线稿画风、纸张、分格、标注与箭头，动作/表情/道具状态以提示词和权威参考为准。线稿**不进入** `storyboard-preview.json`，不冒充 hero still、首尾帧或身份权威；参考槽不足时优先保留镜头线稿并合并或移除次要道具图，不得静默漏绑。当前工程里的静帧或拼版不能冒充线稿。正式提示词见 [references/prompt.md](skills/storyboard-lineart/references/prompt.md)。

## 无限画布、交互选图与局部返修

`canvas` 从当前 `project.json`、预演包、候选图和最新 `pack.json` 生成一份自包含本地 HTML，不调用模型、不改工程状态、不签发任何回执，也不承担流程控制；它只是只读查看与反馈入口。打开后可按 Segment/Job 查看全部计划镜头（缺图镜头也保留占位），拖动画布平移、滚轮缩放、点击卡片在右侧查看镜头时间/状态/提示词锚点/对账问题，比较同一镜头的多个候选图并选择，标记局部返修并填写意见；顶部导出 `storyboard-selection.json`。

```text
python scripts/h3av.py image --project P canvas
python scripts/h3av.py image --project P apply-selection --selection SELECTION.json
python scripts/h3av.py image --project P preview --execute --invalidate SEG01-shot03
```

- `canvas` 默认写到 `P/previews/storyboard/review/storyboard-canvas.html`，可用 `--out`、`--pack` 指定。HTML 中的图片路径相对该 HTML 所在地解析，移动 HTML 后重新生成。
- `apply-selection` 只接受导出文件中 `decision=select|rework|keep` 的条目：`select` 校验候选文件名、渲染回执与图片哈希后更新对应 `preview-run.json` 的 `selected_candidate`；`rework` 把镜头键与备注写入 `P/previews/storyboard/review/rework.json`；`keep` 跳过。候选被删除、路径越界或哈希不符会报错，不修改回执。
- 选完候选后重新运行 `preview --execute` 以拼版新板；标记返修的镜头按返回的 `rerender_hint` 将键传给 `preview --execute --invalidate KEY`（可重复）局部重渲、自动拼版并重新登记。局部返修不重置其他有效静帧，机器检查通过后自动更新回执，不等待人工确认；用户随时可查看新拼版，未提出修改时继续使用当前有效设计。`rework.json` 只是待返修记录，不参与机器检查或最终验收。

## 局部恢复

同一来源重入 preview 复用有效静帧。改分页用 `--per-page`，要看接缝加 `--continuity-board`。旧版或自定义目录仍支持逐步执行，D、R、B 为 P/previews/storyboard 下的草稿、渲染、拼版目录。prepare 和 pack 使用新目录。

```text
python scripts/h3av.py image --project P --out-dir D prepare --shot all --moment hero
python scripts/h3av.py image --project P --out-dir R render-all --draft D --dry-run --resume
python scripts/h3av.py image --project P --out-dir R render-all --draft D --resume
python scripts/h3av.py image --project P --out-dir B pack --draft D --renders R
```

按需用 render-all 的 `--jobs`、`--include-dependencies`、`--invalidate`。单帧精调查 render，离线排版查 grid，手工拼图不能替代工程机器检查与自动登记。

## 异常

环境或节点缺失查 [ComfyUI 安装](COMFYUI_SETUP_GUIDE.md)。容量冲突回查实际参考权责；回执过期先定位源数据再恢复。保留失败诊断，不能用占位图、删参考或手改回执放行。
