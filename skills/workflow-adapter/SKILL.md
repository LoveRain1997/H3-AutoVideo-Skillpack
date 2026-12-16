---
name: workflow-adapter
description: Analyze a user-supplied ComfyUI API-format workflow and produce the image_map / video_map contract for project.json. Use when mapping user-provided image or video workflows; never invent node IDs.
---

# workflow-adapter —— 用户自带图/视频工作流 → 映射合同

外部 CF 视频图先按 [统一接入步骤](../../USAGE.md#接入外部-comfyui-视频工作流) 运行 `python scripts/h3av.py workflow 源文件 --intake 新目录`。核对报告的活动路径与实际 API 后再采用映射。多分支分别核对最终提示词、参考、音频、LoRA、各级种子和输出，不沿用其他图节点号。

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

分析用户提供或包内底料派生的实际 API 工作流，产出供配置生成器与构建器消费的 `image_map` / `video_map` 事实；不手写 project.json。与 H3-Dance 的 cf-workflow-analyzer 同源经验，但只需映射，不生成独立执行脚本（执行脚本只有一个固定的 run_all.py）。

## 必做

1. **格式守门**：`{nodes:[…],links:[…]}` 界面格式 → 交给 run_all.py 自动转换（会打警告），或让用户在 Dev Mode 重导 API 格式；无输出节点则叫停。
2. **沿连线验证**：不能因名字像输入就认定生效——prompt/seed/时长/尺寸/参考图必须确认其节点到达采样/输出节点。
3. **输出节点**：确认 SaveImage（图）/ SaveVideo 或 VHS_VideoCombine（视频）节点 ID；VAEDecode 终端无消费者=输出不可用，如实留空并告知用户补节点。
4. **多参考图**：若视频工作流用 Ref2VA 多槽（`ref_image_0..8`），在 `image_input` 映射里写 `{"node": "<id>", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"}`；单槽 LoadImage 直接写 `{"node":"<id>","field":"image"}`。
5. **时长/帧数**：如果工作流时长是帧数而非秒，映射写 `{"node":"<id>","field":"value","source":"seconds","transform":"seconds_to_frames_17k5"}`（脚本自动 17k+5 对齐）；否则 `transform` 省略。
6. **不确定就留空**：映射字段必须真实存在；脚本 `--check` 会把指向不存在节点的映射当场报错。**编造映射是本 skill 唯一死罪。**

## Runner 行为合同（写 project.json 前必读）

映射的形状对不等于跑得起来。下面是 `runner/run_all.py` 与两份校验器的实际行为，原先只能读源码确认，这里直接列出（2026-12-05 实测）：

| Runner 的事实 | 对 project.json 的要求 |
|---|---|
| `assets` 非空就要求 `image_map.prompt` 与 `image_map.image_output`，并加载 `image_workflow`，资产阶段会真的去生成每一项 | 现成参考图不走 assets：`assets: []`、`image_workflow: ""`、`image_map: {}`，图片用每个段的 `ref_files` 引用；`ref_assets` 只能引用 assets 里的 id |
| `ref_files` 相对 project.json 所在目录解析，逐个上传到 ComfyUI，再把返回的文件名写进图槽 | 参考图先放进任务目录 `reference/`，`ref_files` 写相对路径，保留原文件名 |
| 单槽 `LoadImage` 走 `{"node": "<id>", "field": "image"}`，给多张图直接报错 | 工作流只有一个图槽时每段只给一张图 |
| 多槽走 `placeholder_field`，多余槽会被摘除 | 槽数以导出的 API 里实际存在的 `ref_image_N` 为准，不按节点名字推测 |
| `field` 必须是该节点 `inputs` 里真实存在的键（含 `ref_images.` 这类前缀） | 写错键名 `--check` 当场报错并列出现有键 |
| `seconds` 映射默认原值写入；只有 `transform: seconds_to_frames_17k5` 才换算 | 时长节点单位是秒、且下游表达式自己做了 17k+5 对齐时，不加 transform；单位是帧数才加 |
| `check_capabilities`：`capabilities.*.values` 非空时，`output` 里的画幅、MP、fps 必须与其中某一项完全相等 | values 只写从工作流确认过的值，combo 写完整字符串；有段配了 `audio_file` 而 `audio_input=unsupported` 会报错 |
| `final_format.py` 只检查 `## H3 BODY` 之后的正文：`<d>…</d>` 之内允许中文，之外不允许；`[Shot N]` 不得大于该段声明的镜头数 | 中文台词按 H3 语法；一个 Job 可含多个真实 Shot，按权威计划与局部时间轴编译，不得增加伪切点 |
| 启动脚本设 `H3AV_BOOTSTRAP_DONE=1` 跳过建虚拟环境；直接 `python run_all.py` 会在任务目录建 `.venv`；`requirements-runner.txt` 缺省即跳过 | AI 自己跑 `--check` 时带上该环境变量，避免在任务目录里建出 `.venv` |
| `run_all.py --check` 不连服务、不提交，只做预检并生成 `workflow-capability.md` | 由构建器生成 project.json 后走 `h3av run --project P --preflight-only`；Runner 的内部检查不代替阶段合同 |
| `run_all.py --config <file>` 指定工程文件（缺省 project.json）；状态文件 `.run_state.json` 仍是任务目录级共用 | 只跑某几段可直接给 `--segments S01,S05`（或 `--from-seg` / `--to-seg`），也可另存一份只含这些段的工程文件；构建配置的 `variants` 会生成它 |
| 分辨率节点 `ResolutionSelector` 的实测取值：1:1、2:3、3:2、3:4、4:3、9:16、16:9、21:9 八个比例，清晰度 0.1 到 16.0 MP | 取值已写进 `tests/fixtures/build-config/build-config.dance.example.json`（测试夹具，不是模板）；模板会检查 `output` 里的取值落在 `capabilities` 声明的范围内。**声明了画幅 / 清晰度就必须把 `aspect_ratio` / `megapixels` 映射到该节点**，否则构建期报「没接到分辨率节点」 |

以上合同已固化在 `templates/build.py`：写 `task/build-config.json` 时不必重新推导，配置写错会在构建期被拦下（合同见 `skills/python-script-generator/references/build-config.md`）。

## 导演需求到真实图的核对

- 音频直驱不是简单合并音轨。若 Job 有实际 audio_file，核对 audio_input 映射节点/字段、音频到有效条件链、实际输入文件与模式支持；画内音乐、生成对白和后期配乐按设计区分。无音频不虚构槽或标签。最终由现有工作流预检、DICI 音频轴和 Runner 检查，不凭 LoadAudio 名称断言直驱。
- 动态/静态只是导演目标。CF direct/extended Sigma 路径可能同时切换主干、Turbo LoRA、调度器和续接链，按 `references/generation-strategy-guide.md` §2 及实际 `capability context --project P --job JOB` 比较完整组合。需要另一组合时显式派生 API 并重新 discover/resolve/platform；不得把共享开关伪装成独立 Sigma 参数。
- 首尾帧、Ref2VA 图槽、runtime_refs、原生 pins 与 AddGuide 分别查 `references/generation-continuity-policy.md`；按实际连线与锁定引擎验证，不能从节点存在推断可用。非连续长镜头不默认启用 AddGuide 或窗口化。

## 参考

下列踩坑经验已内化为仓库机制，不再依赖外部文档：

- **子图 widget 槽位错位 / bypass 死边**：`tools/workflow-tools/ui_to_api.py` 转换期诊断（警告明示"已转连线的槽位仍占位（COMBO 名错位）"、"源头为空（bypass 死边）"）。
- **bypass 的 LoadImage 不产生可用参考槽位**：同上工具 docstring 明文——需要参考图生效时必须先解除 bypass 再重新导出。
- **object_info 双层 COMBO 校验**：转换后逐节点校验合法值（转换期诊断见 `tools/workflow-tools/ui_to_api.py`，提交期拦截见 Runner `validate_combos()`）；坑位总清单见 `skills/python-script-generator/references/workflow-to-api.md`。
- **提交前预检（写 project.json 之前该跑的）**：`tools/verify_workflow_inputs.py` 按 `references/workflow-preflight-contract.md` 出错误码与退出码——结构/孤儿/悬空/映射 + 活跃度分级 + COMBO 合法值（只给建议不改值）+ 节点注册性与模型文件存在性（`--server` / `--models-root` / `--ui`，缺事实源时只记 `NOTE:` 不算 problem）。手上只有一张 ComfyUI 出图时，先用 `tools/read_comfy_png.py` 把 `prompt`（API）与 `workflow`（界面）分别取出来，再走预检；对外发布前用 `tools/sanitize_workflow.py` 擦路径、剔私有 LoRA，并把需人工确认项过一遍。

（历史：本节原先引用某台开发机上旧 ComfyUI 工作台目录里的一份 WORKFLOW-ADAPT-PLAYBOOK.md §6——该目录随安装清理已散佚，经验要点已并入上述仓库机制，2026-12-06 改为仓库内引用。分发件禁止引用任何机器特定路径。）

## DICI 能力接口

| 项 | 内容 |
|---|---|
| capabilities | `execution.workflow_analysis` |
| input_contract | `comfyui_api_workflow` |
| output_contract | `workflow_facts` |
| does_not_own | 导演计划、模型路线选择、能力请求的硬/偏好裁决 |

本 Skill 是**执行适配层的工作流分析功能**，不是导演必须学习的工作流配置知识。导演只需在能力请求里说“这段需要人物参考图、音频条件和视频输出”；本 Skill 负责找实际节点与输入槽，脚本负责验证映射。找不到映射时报告缺少实现，不编造节点号，也不把工作流文件名写回导演文件。

