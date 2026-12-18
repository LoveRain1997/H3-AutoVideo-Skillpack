# 生成策略知识：导演如何选择模型、采样与控制组合

> P4 · 2026-12-16。适用于 dance / drama / motion_transfer。
> 本文是导演知识，不是新能力注册表、参数配方或视觉评分脚本。真实能力、模型与工作流以现有目录、逐 Job 发现和平台预检为准。

## 1. 决策纪律

先完整设计作品，再根据每个 Job 的表演、镜头、参考、音频、连续性和交付目标筛选方案。LoRA 若影响提示词，仍按 LORA_DECISION.md 在提示词之前完成用户确认；本阶段复核最终绑定，不重新发明强度。
设计阶段先看 task next 的 director_opportunities（现有能力目录投影），发现可用的专业技法、参考条件、模型路线和执行组合，不要求把候选全部写成请求。目录默认等级不是本 Job 的硬需求，声明请求也不是可用证据；实际选择在原有 DICI 逐 Job 核对。先满足硬需求，再比较创作效果、证据可靠性、资源和速度。不得为了展示能力而每段换模型，也不得把某种画风硬编码成一个采样器。
引擎已锁定：任何候选都只能在当前引擎内比较；不同引擎的节点、采样参数、适配器实现不得直接移植。

证据需分清：

| 证据 | 可以说明 | 不能说明 |
|---|---|---|
| 上游文档或论文 | 原理、公开支持条件、推荐组合 | 本机可运行、特定作品画质 |
| 源码 / 当前 API 图 / 节点定义 | 结构、映射、参数和耦合 | 实际出片成功、视觉优势 |
| 真实平台预检 | 当前环境可见依赖及部分兼容性 | 绝不 OOM、稳定成片 |
| 带版本与配置的真实生成日志 | 这一次运行成功或失败 | 所有内容、分辨率、平台都可靠 |
| 同条件对照样片 + 独立视觉评审 | 这组条件下的取舍证据 | 脱离条件的通用画质排名 |

## 2. CF Sigma 必须与模型路径一起比较

依据包内 `audit/ai-director-capability-audit/sigma-workflow-topology.md`：
默认 UI 模板的主链存在以下两条**观测组合**（工程派生 API 以实际发现为准）。

| 路径 | 调度事实 | 模型路径事实 |
|---|---|---|
| direct | simple / 20 / denoise 1.0 | 共享开关 false，指向基础主干分支 |
| extended | beta / 12 / denoise 1.0；ExtendIntermediateSigmas 的参数为 2 / 0.75 / 0 / linear | 共享开关 true，指向 Turbo LoRA 分支 |

共享控制还关联被旁路的续接链。上表的 12 是基础 Scheduler 步数，不是承诺的实际总采样步数；实际扩展后 Sigma 数量须取自运行证据。
这是 **两套完整生成组合**，不是一个独立的动态/静态滑块。自定义工程可能增加风格 LoRA、修改编码器、节点结构和参数，因此不能用默认表代替实际 API 图。
导演可将“高动态”和“低动态”作为待验证的视觉目标，但不能把 direct 或 extended 的视觉特性标成已验证。用户给出的风格意图、模板注释和单次成片都不能建立因果关系。

选择步骤：

1. 从 capability-discovery.json 中看本段 strategy_review.sampling 与 shared_controls。
2. 核对采样器、Scheduler、实际主干、加速及风格 LoRA、编码器/解码、参考与音频条件。
3. 比较整套组合。已活动路径不等于最好；未活动路径不等于可直接执行。
4. 若选择另一路，采用显式派生的 API 工作流，保留原始图，检查所有受共享开关影响的分支，重新核对 LoRA 授权与硬需求，并 discover/platform/resolve。禁止把耦合开关作为纯 Sigma 参数写入账本。
5. 若要单独研究 Sigma 效果，先建立经验证的可独立调度工作流；固定模型和全部其它条件再做对照。原耦合组合对比只能归因于整体方案。

上游 Diffusers 文档说明调度决定去噪过程，噪声步序与训练/采样方式有关；它的示例并非 H3 的最佳参数，不应复制到 H3。见来源 A。

## 3. 模型族、适配器与加速组合

现有 `references/model-profiles/catalog.json` 与 `references/model-selection-policy.md` 是模型事实权威。下面只列导演选择时应关注的差异。

- Ref2VA：优先检查多参考角色、服装、场景权责是否满足；软参考并非严格首帧。硬时间码关键帧需实际引擎槽与映射证明。
- 标准 FL2VA：原生首尾帧是应优先考察的条件路线；不能把它当作多参考 Ref2VA。Tela 原生帧条件与参考图、引导视频、pins 存在组合限制，按当前模板和合同检查。
- 仅 Tela 可选 pi-H3 / DWD：上游提供 2/4 步蒸馏与直接视频解码组合。DWD Adapter 是专用输出头/权重路线，不是风格 LoRA。主干、适配器版本、采样器、步数、shift 与解码须配套。严禁将 1.0 与 1.5 的 Adapter 混用，或将 piFlow 参数当作通用 Sigma 值。
- 当前仓库报告中的 Tela 1.0 legacy 小分辨率样片是有限运行证据；1.5 仍以目录中的实际证据为准，不因上游示例或新权重文件存在而提升为本机已验证。严格关键帧条件仍按 Profile 的真实 native/limited 状态过滤。速度不是硬条件的替代品。
- LoRA：从同名元数据读取用途、基础模型、触发词、建议强度。保持用户已批准的文件和强度；新启用或修改强度重新确认。风格漂移需要区分提示词、参考权责、LoRA、采样组合和模型能力，不能仅凭文件名判定原因。
- CF 与 Tela 的同名权重也可能有不同加载与采样实现。不能拿 CF 参数直接填 Tela；使用各自已登记、已绑定的组合。
- GPU 与速度：P3 的真实平台报告用于判断依赖是否可用，不是画质排序。不要用硬件型号预测成片美学，不自动换精度或引擎。

### Tela 0.5.22 画质核查

- 先核对每个 Job 的有效模型、LoRA、采样及输出尺寸。包内 Ref2VA 的 Pika 曲线含 7 个节点，对应 6 个区间。指定曲线时只下发 `knots`。要按 `steps + shift` 自动推导，请在对应模板覆盖中清空 `knots` 并复查模型绑定。不要单独增加步数。依据见 [上游参数顺序测试](https://github.com/sfumato-ai/tela/blob/v0.5.22/native/tests/cpu/engine_interactions.cpp#L146-L177)。
- 以实际请求的宽高为准。默认 9:16、1.0 MP 经 32 对齐得到 736×1344。普通 Ref2VA 参考图按画布面积限制缩小，低清图不会自动补足细节。优先检查主体占比和源图清晰度。视频引导另有独立的像素预算。见 [上游参考几何处理](https://github.com/sfumato-ai/tela/blob/v0.5.22/native/src/models/h3/geometry.cpp#L343-L392)。
- 先对比原始段和合并版。模板 CRF 16。查看 Runner 合并日志，兼容的 Tela MP4 直接复制视频流，回退时用 H.264 CRF 16。若只有合并版损失细节，优先查回退重编码、字幕烧录和超分。若原始段就有纹理闪烁或人物漂移，在用户允许生成后分别单变量对照 Spark 开关、INT8/FP16 视频解码和原生分辨率，记录相同输入、种子、时间段和成本。保留未验证状态，直至拿到实际片段。
- 原生对照顺序建议为基线 → 仅将输出预算从 1.0 改为 1.2 MP（9:16、32 对齐约 832×1472）→ 恢复基线后仅换 `vae-video-dec=fp16`（需对应权重）→ 恢复基线后仅测试 `spark=off`。各次沿用同一主干、LoRA 和采样曲线，复核 Job 绑定。Spark 在小布局可能已走稠密计算，先核对实际日志。仅对不超过 4 步的多窗口长片，另查上游的 `spark-reblock-reuse=off` 建议，勿套用到默认 6 步。见 [Tela 0.5.22 窗口与稀疏注意力说明](https://github.com/sfumato-ai/tela/blob/v0.5.22/docs/cli.md#L756-L763)。

#### 首次画质探测（Blackwell 16GB，Tela CLI 0.5.22）

先查看工程测试记录和已有原片。运行 `python scripts/h3av.py quality-probe --project P` 只打印独立测试计划。指定 `--samples D --out 新目录` 核验已有样片，输出 report.json 和本地 index.html。页面随机隐藏版本标签，播放同一秒 24 帧、完整 56 帧或逐帧查看原始像素和 200% 放大。原始 MP4 含提示词和本机路径，报告留在本机。退出 1 表示对照条件未核实，2 表示输入或环境错误。该命令不提交生成，不授予执行权限。

1. 仅用户另行授权后才可采样。先确认无其他 GPU 占用，核实 resolve-ref2va、NVFP4 主干和 branch LoRA、文本编码器、音视频 VAE、工程能力决策、实际执行回执与 preflight。工程参数不同需独立构建并检查，不改原工程。HTTP 与 CLI 必须核对等价请求。固定非零 seed（默认 336），[0.5.22 CLI 会随机化 0](https://github.com/sfumato-ai/tela/blob/v0.5.22/native/apps/tela/render.cpp#L321)。以 MP4 内实际值为准。
2. 临时目录复用 S01 实际下发的提示词、参考图和外部音频前 2.4 秒 audio_2s.wav。原生 2 秒向上对齐 56 帧。依次保存 nvfp4_{base,1p2mp,decode-fp16,spark-off}.mp4 与 render_同名后缀.log。每次从基线只改一项。OOM 如实记录。不得降档、缩时或偷偷切窗。保留 measurements.json 的 date、commit、skill_version、driver、input_hashes（绝对路径映射 SHA256）和 runs（按小写视频 SHA256 记录 exit_code、wall_s）。缺失字段留空。事后文件哈希不能证明运行时内容。
3. 短样仅验加载、规格和可比性。使用完整最长段核实 single_pass、峰值显存和时长，区分请求秒数与帧数 ÷ 24。由人或独立审核 AI 看原片，记录首尾、四分点、高动作段的身份、手部、漂移、闪烁、切镜和音画同步问题。复核合并前后帧数、时长和音轨。仅在同种子单变量复现并修复缺陷后才建议改默认值。

## 4. 业务线决策问题（不是参数硬编码）

| 场景 | 优先比较的硬条件和视觉目标 | 需要检验的取舍 |
|---|---|---|
| 高动态舞蹈 / 卡点 MV | 身份与服装、真实音频条件、动作落点、可读性 | 身体重心、手脚、节拍、镜头跟随；完整采样/加速/动作 LoRA 组合 |
| 低动态近景写真 / 微表情 | 脸部可读、眼神、背景不漂移、局部动作清楚 | 表情变化、非预期动作、纹理、时间稳定；不能把低步数当静态保证 |
| 古风舞蹈 | 服装身份、背景、真实动作机制与音乐 | 是否出现现代服装/风格污染，区分提示词和 LoRA 影响 |
| 短剧对白 / 双人表演 | 角色身份隔离、说话人、空间连续性、所需首尾帧 | 唇形、表情、视线与接触、镜头间状态；评估蒸馏路线保真度 |
| 动作迁移 | 源视频控制接通，动作结构与节奏保留 | 风格 LoRA 是否改变动作，参考图是否把动作带偏 |
| 长镜头或段间承接 | 区分真实不中断镜头、普通关键帧参考和硬切 | 实际 AddGuide/pins/原生首尾帧与时长上限；不把软参考冒充续接 |

每段根据整片设计提出要验证的具体目标，不把此表机械复制进每段提示词。优先延续可用且符合需求的组合；只在需求有实质变化时改变路线。

## 5. 最小对照实验与知识回写

优先选三个代表性片段：快速动作、静态微表情、带身份与空间要求的对白或双人镜头；动作迁移另外用同一源视频。根据实际项目选择，不要求每段都重复实验。

- 先定义比较对象：整套组合 A/B，或固定其它条件后的单变量实验。耦合图不得称为单变量实验。
- 两组使用相同提示词、参考权责与文件内容、音频、时长、分辨率、FPS、配对 seed；记录全部未控制变量。不同引擎同 seed 不保证同一噪声。
- 建议多个配对 seed，先短样片做加载/槽位验证，再在目标分辨率、真实时长验证；小样不能当最终画质证据。若资源有限只跑一对，应标明样本局限。
- 保存实际运行配置/参数快照、工作流指纹、checkpoint/LoRA/Adapter 真实文件身份、引擎/插件版本、GPU、运行日志、生成耗时与显存观测方式、样片路径及哈希。
- 由独立评审 AI 看真实视频与音频，结合本段设计和源参考做比较；使用盲评或隐藏方案标签减少预设偏见。人工负责最终审美取舍。脚本只做事实校验和证据关联，禁止输出审美排名或将任意运动量指标当动作质量。
- 回写既有 audit/reports 及对应模型/能力目录的证据链接、验证范围与限制；不同组合或版本不可共享结论。只有对应实际运行与视觉复核证据才允许提升该项证据等级。没有实验不填虚构结果，不新增自动全局选型阈值。

## 6. 公开资料与本仓库证据

- A. [Hugging Face Diffusers — Scheduler features](https://huggingface.co/docs/diffusers/main/using-diffusers/scheduler_features)：调度与噪声步序、模型适配限制。通用扩散原理参考，不是 H3 参数依据。
- B. [ComfyUI custom sampler implementation](https://github.com/comfyanonymous/ComfyUI/blob/master/comfy_extras/nodes_custom_sampler.py)：源码核查入口，实际节点定义仍以目标服务为准。
- 本包：`audit/ai-director-capability-audit/sigma-workflow-topology.md`、`LORA_DECISION.md`、`references/model-selection-policy.md`、实际工程的 capability discovery / platform report / parameter snapshot。

公开来源为本轮查阅入口（2026-12-16），不固定未核实的上游最新 commit。本文没有新增真机对照数据，不应作为动态/静态、2/4 步质量排名的实测依据。

## 逐 Job 连续性与 LoRA 决策证据

在现有 capability context 中查看 execution_conditions 和 lora_review。CF AddGuide 是后续 Job 的真实前序视频引导；Tela 窗口是同一 Job 内的重叠窗口，不得互换，也不得宣称同步 AV latent 延续。普通状态关键帧无需启用这些能力。实际需要时使用注册的 video.continuity.addguide_chain 或 video.continuity.windowed_long_video，并对正确 Job 提出请求。原有窗口算术、prompt blocks、接线及政策由同一构建工具校验。LoRA 先比较实际选中 loader、强度、CLIP 值与同名资料和确认记录；未选分支仍查 sampling 的完整组合。decision-only 匹配不是权重哈希认证，正式构建继续执行原校验。不把实际启用的 LoRA 或连续镜头标为 not_applicable。不要为短镜头默认启用窗口化。

## 官方 Tela Ref2VA 档位进入现有 Model Profile

`h3-ref2va-int8` / `h3-ref2va-nvfp4` 对应 `templates/tela/profiles.json` 的两个官方档位。模型目录与官方主干、量化、Pika 模式、六步采样及 knots 必须一致；配方变更不得继承旧运行证据。Spark 从模板获取默认值，可单独调优，不作为视觉质量承诺。NVFP4 档位仅登记 documented，现有用户报告尚无可复核配置及样片；需真实试跑授权（model-plan 的 allow_unverified=true 只是显式声明，不是授权凭据）。原生 NVFP4 不直接移植到 CF；pins 与窗口化仍需相应证据。

```bash
python scripts/h3av.py capability platform --project P --out P/task/platform-report.json
python scripts/h3av.py capability context --project P --job S01 --platform-report P/task/platform-report.json
```

报告路径可自选（在 --out 中使用实际工程路径）；context 中的平台报告亦使用同一路径。若命令在 Skillpack 根运行，不要把相对路径误写到包内。候选 selection 与 hardware_tier_preference 只是当前平台预检提示，不是 Job 条件的最终解，也不自动换引擎或降分辨率。导演从已登记 profile_id 中选择，在现有 model-plan 写理由、硬需求和必要的用户授权记录。未选路线仍按现有 required_comparisons 记录，不得把平台缺失当成视觉缺陷。随后重新 discover、resolve、platform 和编译；检查实际 Job 图。切换非 Pika 路线时默认清空旧 knots；显式覆盖冲突应修正，不静默抹掉用户授权的配置。项目/Job 的 LoRA 列表仍按现有替换语义，保留风格 LoRA 需明确纳入并核对授权，不自动迁移。

来源：[Tela 官方 CLI](https://github.com/sfumato-ai/tela/blob/main/docs/cli.md)、[官方 Skill](https://github.com/sfumato-ai/tela/blob/main/skills/tela/SKILL.md)。本次沿用包内已登记的六步配方，不将上游新版本的其他量化/采样默认值直接套用。
