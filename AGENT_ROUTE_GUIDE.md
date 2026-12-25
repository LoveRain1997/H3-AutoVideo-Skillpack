# 任务路线与交付边界

用交付物选路线。表中每个业务入口指向 `skills/名称/SKILL.md`。专业模块提供知识，执行工具消费已有决定。当前工程按 `task next P --json --brief` 返回的阶段与来源推进。图片权限遵循 [根入口](SKILL.md#定位与权限)。

## 业务选择

| 要求 | 主责与终点 |
|---|---|
| 一句话、角色概念、世界观，或只交小说改编剧本 | story-developer。已有文本直接进入改编。交付故事包或剧本即停；用户还要视频时把已定事件交业务导演。 |
| 舞蹈、歌曲 MV | dance-director。按整曲事件和人物魅力联动编舞、摄影与剪辑，创作源是 `task/dance-composition.json`。有真实音乐时查 music-analysis 实测证据，按动作需要查 dance-choreography 与动作库。 |
| 短剧视频 | drama-director。以原文事实、忠实度与节奏意图统筹改编、表演、机位和声音，维护 `task/drama/drama-plan.json`。已批准剧本按既定剧情拍摄。 |
| 动作迁移 / 参考视频翻拍 | video-reverse。原动作/分镜/剪辑不改、只换人换景→动作迁移（§6B 固定模板）；要改动作、表情、分镜或剪辑→翻拍（`h3-multimodal-prompt` 逐镜创作规范）。两者都先完成全部源视频取证。 |
| 互动叙事 | galgame-director。按 [Galgame](GALGAME_MODE.md) 输出 galgame.json 和 galgame_launcher.py，运行交 galgame-runtime。 |
| 独立音乐、作词、作曲、配乐或视频前置音乐 | music-director。独立音乐用 `reading plan --skill music-director`，无需建视频工程。配套音乐沿用作品节奏与用途，确认音乐版本后再绑定。 |
| 短剧对白、音效、环境声 | 按[声音导演](skills/drama-director/references/audio-direction.md)和[操作入口](USAGE.md#短剧声音)沿用同一场景时钟，核对角色音色、音源、对白与母带。 |
| 单独图片或预演 | 独立角色、场景、道具或状态设计查 asset-art-director，已有明确单图意图直接走 [执行入口](IMAGE_GEN.md)。仅授权分析时只交分析。 |
| 统一专业分镜线稿 | 原创与翻拍共用 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)：原创依导演镜头计划绘制，翻拍以真实视频抽帧转线稿，默认 960×540；正式线稿默认按 Shot 登记为 H3 `camera_composition` 镜头/站位软参考。 |
| 多业务关联 | creative-orchestrator 组织上下游交付，各作品仍由所属导演决定。 |

小说事实、资产提取、用户指定图库选角按需查 novel-to-assets。已有素材按 [参考权责](core/quality/reference-authority.md) 继承。只有缺少必要视觉资产或需要新状态才进入美术设计。摄影、表演、编舞、特效和剪辑随镜头问题调用，在业务母稿解决，避免串行重写。

## 视频阶段

1. 接收用户原话、素材用途、协作方式与交付上限。记录确定事实和待确认假设。跨段状态遵循 [整体优先](core/quality/whole-work-first.md)。知识查询见 [索引](references/KNOWLEDGE_INDEX.md)，选定技法读完整适用原文并落实到镜头。
2. 设计整片后声明执行意图。按实际素材决定普通参考、精确首尾帧或连续性方案。首帧判断见 [入口准备](references/entry-preparation.md)，摄影问题查 h3-camera-director。分配图号、路径、容量和依赖以编译结果为准。
3. 按 [H3 表达](skills/h3-multimodal-prompt/SKILL.md) 写各 Job，逐段核对人物、动作、时钟、声源和交接。审核按 [独立审核协议](core/quality/review-protocol.md) 和 [交付合同](core/quality/deliverables.md)。`audit-basis --project P --route R --sync` 只同步技术依据，变更后重审受影响范围。
4. 工程准备走 `project prepare P --plan`，授权构建后用 `project prepare P`，恢复可用 `project reconcile P`。按返回的阻断定位具体输入。沿用锁定引擎、已授权 LoRA、逐 Job 参数和真实运行回执。能力以解析、实际工作流和执行证据为准。
5. 交付核查用 `check --project P --stage final`。区分计划、编译、真实执行、机器检查、可选人工视觉反馈与成片验收；人工反馈不查看或不及时回复不得成为自动推进的等待条件。局部重跑后重新核对全片合成范围。

### 执行范围与图片预演边界

| 执行范围 | 真实生图预演 | 引擎调用 |
|---|---|---|
| `design_only` / `prompts` | 不强制 | 不启动引擎；用户明确请求图片预览时按授权范围执行图片流程，需已有当前 `project.json`，不得把图片授权升格为视频生成授权 |
| `build` | 仅交付 build 时不强制；工程声明 `delivery_scope=generate` 时，短剧与舞蹈/MV 在 build 合同阶段即检查预演回执 | 构建脚本不自动启动引擎 |
| `generate` 短剧与舞蹈/MV | 构建后、视频生成前由 AI 自动按 `IMAGE_GEN.md` 完成全部计划镜头/动作时刻的真实视觉分镜、纯图拼版、机器检查与 `task/storyboard-preview.json` 自动登记（不设固定镜数；无强制弹窗、无 `AWAIT_USER_REVIEW`、无人工确认等待门禁） | 经图片能力注册/适配层调用已选图片引擎 |
| Galgame | 依场景、立绘需求按需执行 | 仅按用户授权执行 |
| 动作迁移 | 依当前交付与首帧设计 | 仅按用户授权执行 |

普通预演静帧与正式条件分离。动作时刻、运行时参考及局部恢复详见 [分镜执行](IMAGE_GEN.md)。图片授权不扩展至视频。分镜机器检查通过即自动登记有效资产与参考绑定；用户可随时打开只读画布查看，自主决定是否对某个镜头提出修改意见，查看与否都不影响任务继续推进；用户提出修改时只返修受影响镜头。

**三层分镜与线稿主流程**：第一层专业分镜线稿是普通分镜审阅的默认必需产物，原创与翻拍共用 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 规范；翻拍必须先保留真实抽帧再转线稿，不得用原片截图冒充线稿或让 AI 重画原片。线稿默认 960×540，全部计划 Shot 按 `<shot_id>` 用 `h3av assets add --kind storyboard_lineart --id LINEART-<shot_id>` 登记后，运行 `h3av image --project P preview --source lineart --execute` 自动拼版、机器检查、登记 `task/storyboard-preview.json` 并生成只读画布，不等待人工确认，也不为普通分镜审阅调用 Qwen 写实静帧；缺稿返回 `REPAIR_LINEART`，不得静默回退旧静帧。第二层真实画面锚点（原始抽帧、身份/场景参考、真实首尾帧、动作时刻与舞蹈 `keyframe_shots`）按需用 `preview --source still --execute`，线稿不冒充 hero still、关键帧或身份权威。第三层 H3 输入自动编译：线稿按 Shot 写入 `reference-map.json`（`role: camera_composition`，`effective_scope` 对应 Job），作为镜头/站位控制软参考，只约束机位、景别、透视、人物站位与前景遮挡，禁止继承线稿画风、纸张、标注与箭头；动作、表情、道具与外观仍以提示词和身份/场景/道具权威为准。参考槽不足时优先保留镜头线稿并在导演层合并或移除次要图，不得静默丢线稿。

## 工作流与窗口

用户提供外部 ComfyUI 视频工作流时，用 `workflow 源文件 --intake 新目录` 按 [统一接入步骤](USAGE.md#接入外部-comfyui-视频工作流) 解析。只分析时止于报告。视频提示词以审核后的原文为准，不接入 T8 或其他提示词优化插件。不得把候选图或插件目录当作运行证明。

确定镜头意图和草案工作流后、写视频提示词前，运行 `python scripts/h3av.py capability render-plan --project P`。先读 output_contract 核对所选模板可用画幅、有效尺寸或像素预算。未确认先查工作流，冲突先处理再写词。核对参考图原构图、目标裁切边界和情绪可读性，见 [写词前决策](references/generation-strategy-guide.md#写词前决策)。再读 director 的镜头边界与 compare_continuity，再决定保留分段或合并同镜头。同镜头拆段时核对 [Extend 与 AddGuide](references/generation-continuity-policy.md#跨-job-执行)，依据 extend_candidate 或实际接线选择，不能把两者当作跨任务 latent 传递。审核时按最新 required_comparisons.continuity 在 continuity.comparisons 逐项写取舍。Tela CLI 新草案用同命令加 `--write` 填充未指定的单镜头策略，按返回的 prompt_windows 逐窗编写动作和机位，共享区 repeat_frames 保持同一动作阶段，仅在 advance_start_s 到 action_end_s 推进表演。已有决定、硬切、多镜头、设备未知或缺少执行证据时先核对逐 Job 的 render_advice。CF 用 capability platform 的实际设备和接线证据。详见 [主机与窗口规划](references/generation-continuity-policy.md#主机与窗口规划)。
