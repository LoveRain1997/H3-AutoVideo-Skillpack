# 本地图片生成与分镜执行

## 职责和权限

消费已确定的画面意图、资产与镜头计划。缺少角色状态、场景覆盖或镜头决策时返回所属业务导演。按 [图片权限](SKILL.md#定位与权限) 和 [交付范围](AGENT_ROUTE_GUIDE.md#执行范围与图片预演边界) 执行。默认只把本地文件路径交用户，用户指定读图的范围只适用于当次主窗口。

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

镜头来源按路线区分：舞蹈/MV 以导演的 `task/storyboard.json` Shot 时间轴为准，短剧以 `task/drama/drama-plan.json` 的计划镜头为准；两者都可在没有 `project.json`、最终 H3 提示词或已生成视频时直接由导演计划 + 参考图准备故事板（`source: director_plan` 回执按导演计划与参考图对账，build 出现 `project.json` 后继续有效）。旧工程没有计划文件时才兼容读取 `project.json` 提示词的 `[Shot N]`。短剧 generate 与舞蹈/MV 都必须覆盖全部计划镜头，包括已声明的复杂动作时刻；舞蹈 MV 的视觉分镜设计是正式阶段（`previsualization.policy=required`，缺省即 required，不再接受 none/advisory 跳过），build/generate 前必须完成全部计划镜头/动作时刻并签发 `task/storyboard-preview.json`，见 `skills/dance-director/references/deliverables.md`。分镜静帧是否升级为 H3 参考由独立的 `keyframe_shots` 决定；所有选中静帧默认只作构图参考，姿态参考由 `pose_reference_shots` 显式选择，不影响分镜覆盖要求。默认命令准备文本包并输出 JSON，不连接图片服务。

```text
python scripts/h3av.py image --project P preview
python scripts/h3av.py image --project P preview --execute
python scripts/h3av.py image --project P approve --pack PACK --reviewer user --notes "用户实际确认的范围和反馈"
```

1. `WRITE_STILL_PROMPTS` 给出 draft 和 missing。按每个 packet、同名 .raw.txt、适用的 .context.json 及导演的 still_design 写对应 UTF-8 .txt。保留选定时刻的事实、构图与叙事作用。每张只写一幅静止画面，角色用自然语言，参考用实际顺序的 `<image1>` 等；音轨、时间码、H3 标签及工作流字段留在工程。已有决定互相冲突时先修母稿。
2. 重复第一条查看依赖计划。先核对 shot_returns 中回切的叙事差异，不按相似度删镜。stills 为计划静帧数，new_candidates_upper 为本次新增候选上界，拼版、复用和重新选择不计入生成。可用 --max-new N 限制本次新增数，CHECK_IMAGE_BUDGET 时先核对范围。锁定 Tela 的工程实际预演后自动请求空闲的本机 ComfyUI 卸载，其他路线按需加 --release-idle。短剧 Tela CLI 首次渲染前核对最近输出是否属于本工程拼版。若出现 OOM，仅当未写出产物、空闲服务匹配且卸载后可用显存实测回升，才原参数重试一次。明确获准后才加 `--execute`。沿用同一 `--moment`、种子和候选数。独立静帧默认串行提交（`--workers 1`）；实测有提速时才显式用 `--workers 2`，有视觉依赖链的仍按顺序，提交并发不等于 GPU 推理并行；短剧已有执行回执时预演同时后台核对执行输入，结果见 execution_inputs。默认 hero，运行时替代帧需要准确入口或出口时改用 entry 或 exit。多候选由用户选定后传 `--select STEM=N`。不得擅自授权近似替代。
3. `AWAIT_USER_REVIEW` 返回 pack 路径。交用户查看该目录下的纯图片页和动作宫格（需要按镜头筛选、比较候选或做局部返修标记时，可先生成本地无限画布，见下节；画布不替代用户确认）。确认后用实际路径替换 PACK，据实记录反馈。两种审核都需用户在本机交互确认，禁止代点。无人值守时停在此处。旧回执缺交互记录时复核原拼版再签发，无需重画。只有用户明确要求主窗口读图并实际核对时才用 `--reviewer ai --ai-image-authorization "原话及范围"`。签发 `task/storyboard-preview.json` 后复查 build。独立提示词审核仍只读文字。
**看片反哺导演设计**：分镜静帧不是交差或只供通过的凭证。看片时先问四件事：第一眼读到什么、和这一镜的导演功能是否一致；人物动作/表演/关系是否成立；相邻静帧之间是否有状态或视觉推进；摄影位置/景别是否来自内容而非套路。若问题出在设计，先改 `art-direction` / `storyboard` / `drama-plan` 中的动作、调度、机位、母题或节奏，再用 `--invalidate KEY` 只重做受影响镜头；不要用随机重抽或堆提示词掩盖导演问题。看片后的重大取舍记录在现有计划/`creative_decisions` 中，不新建平行文件。

**把导演设计写成可画的静帧**：动作写到身体部位、方向、高度、接触点和重心（手掌按住胸口、前臂抬到腹前、双脚并拢、手贴门框边），用正向物理位置代替“不看镜头”“不高于头顶”这类否定句。画面中承担叙事或母题功能的道具、服饰与标识，按当前构图写明位置、可见范围与外观依据；参考图中的世界内文字（门牌、招牌）用形状和方位锚定，不逐字重打。静帧描述服务于当前镜头的导演功能，不把同一套身体结构、摄影方式或道具复述套用到所有镜头；相邻画面需要区分、呼应还是复现，由导演的设计决定（例如要避免相邻镜相同，就把状态变化落到身体轮廓与接触关系上）。双人同框写明本镜的空间关系、谁在画面左/右，以及动作由哪只手朝哪个方向完成，让角色身份和空间位置不被重新分配；背景与道具的连续性只在当前构图可见或会被带入后续的范围写明，不机械逐镜复述无关元素；固定机位、跟拍或运动镜头按导演的摄影决策描述。舞蹈或动作静帧写清支撑腿、重心、自由腿方向、躯干扭转和手臂端点，以及指向镜头手势的透视；发丝、衣袖和裙摆的运动遵循身体动力、惯性、环境风向与摄影视角，不机械指定屏幕方向。鞋袜等会进入画面的外观事实必须写明并保持跨镜连续。慢舞、长镜头与身体表现：根据音乐、人物气质和导演命题选择能表现呼吸与情绪变化的动作状态——重心转移、身体高度变化、躯干延伸、指尖轨迹、停顿与回收都可以是手段，不强制某套动作结构；长镜头是时间上的连续性，摄影可采用固定机位、连续跟拍、推进、弧形移动或其他有明确观看目的的方式，视觉分镜表现同一镜头内部的身体发展与构图变化。

4. 普通预演保持 preview_only，不自动进入模型。舞蹈 MV 在 `art-direction.previsualization.keyframe_shots` 选定的镜头，经用户确认并执行 `approve` 时自动以 `storyboard_keyframe` 登记到资产清单，默认按 `camera_composition` / `composition_only` 软参考权责绑定到对应 Job 的 `reference-map.json`，同时写入回执的 `keyframe_bindings`；只有 `previsualization.pose_reference_shots` 显式选中的镜头才登记为 `pose_structure`，不由排序自动分配姿态参考；未选定的静帧只作导演审查，不进入 H3。若镜头 id 找不到、静帧缺失或绑定被删，`approve`/交付检查会报 `E_STORYBOARD_KEYFRAME_UNBOUND`。导演声明 required_model_input 时，经用户确认的动作图按 action_storyboard 用途登记，按编译的 Picture 号说明是同一主体的连续动作参考，正文时间轴决定动作。重新构建、复用有效渲染、拼版并确认。动作宫格和静帧软参考都不充当首尾帧。

## 无限画布、交互选图与局部返修

`canvas` 从当前 `project.json`、预演包、候选图和最新 `pack.json` 生成一份自包含本地 HTML，不调用模型、不改工程状态、不签发批准。打开后可按 Segment/Job 查看全部计划镜头（缺图镜头也保留占位），拖动画布平移、滚轮缩放、点击卡片在右侧查看镜头时间/状态/提示词锚点/对账问题，比较同一镜头的多个候选图并选择，标记局部返修并填写意见；顶部导出 `storyboard-selection.json`。

```text
python scripts/h3av.py image --project P canvas
python scripts/h3av.py image --project P apply-selection --selection SELECTION.json
python scripts/h3av.py image --project P preview --execute --invalidate SEG01-shot03
```

- `canvas` 默认写到 `P/previews/storyboard/review/storyboard-canvas.html`，可用 `--out`、`--pack` 指定。HTML 中的图片路径相对该 HTML 所在地解析，移动 HTML 后重新生成。
- `apply-selection` 只接受导出文件中 `decision=select|rework|keep` 的条目：`select` 校验候选文件名、渲染回执与图片哈希后更新对应 `preview-run.json` 的 `selected_candidate`；`rework` 把镜头键与备注写入 `P/previews/storyboard/review/rework.json`；`keep` 跳过。候选被删除、路径越界或哈希不符会报错，不修改回执。
- 选完候选后重新运行 `preview --execute` 以拼版新板；标记返修的镜头按返回的 `rerender_hint` 将键传给 `preview --execute --invalidate KEY`（可重复）局部重渲并重新拼版。局部返修不重置其他有效静帧，不绕过 `approve`；用户仍须查看新拼版并完成本机确认。`rework.json` 只是待返修记录，不参与批准或最终验收。

## 局部恢复

同一来源重入 preview 复用有效静帧。改分页用 `--per-page`，要看接缝加 `--continuity-board`。旧版或自定义目录仍支持逐步执行，D、R、B 为 P/previews/storyboard 下的草稿、渲染、拼版目录。prepare 和 pack 使用新目录。

```text
python scripts/h3av.py image --project P --out-dir D prepare --shot all --moment hero
python scripts/h3av.py image --project P --out-dir R render-all --draft D --dry-run --resume
python scripts/h3av.py image --project P --out-dir R render-all --draft D --resume
python scripts/h3av.py image --project P --out-dir B pack --draft D --renders R
```

按需用 render-all 的 `--jobs`、`--include-dependencies`、`--invalidate`。单帧精调查 render，离线排版查 grid，手工拼图不能替代工程批准。

## 异常

环境或节点缺失查 [ComfyUI 安装](COMFYUI_SETUP_GUIDE.md)。容量冲突回查实际参考权责；回执过期先定位源数据再恢复。保留失败诊断，不能用占位图、删参考或手改回执放行。
