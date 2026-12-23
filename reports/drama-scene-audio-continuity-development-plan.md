# 短剧场景连续性与 H3 音色先行开发计划

日期：2026-12-19 | 修订：Rev3.1（免费开源项目的轻量依赖策略） | 状态：已部分实现，真机验收待做 | 优先级：P0/P1
本文件为开发资料，不是运行时 Skill 指令；不改变现行合同或默认配置，待实现和验收后再同步。

## 1. 已确认的产品决策
- 正式视频生成前，AI 导演统一规划所有需要发声的角色的音色，默认使用 H3 生成单人试音，确认后登记为角色声音权威资产。不是从第一次正式出片默认采集。
- 后续所有场景、Job 和集数复用当前有效音色；表演情绪变化不等于音色变化。禁止用后续随机生成音频滚动覆盖权威样本。
- 保留 H3 原生声画生成优势；复杂对白可选择完整音轨先行。新增专业配音直驱路线：默认候选 IndexTTS2 系列，独立于 ComfyUI；原生声画路线不强制 TTS。后期剪辑、混音和局部修复按需启用。
- 复用现有 voice_profiles、asset-registry、reference-map、Scene 七轨、DICI、Runner 和审核体系，不创建平行权威，不新增审美关键词门禁。

## 2. 研究资料与证据等级
| 来源 | 启示 | 证据限制 |
|---|---|---|
| [ComfyUI H3 工作流文档候选链接](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/minimax/minimax-h3-native.mdx) | 前序研究报告称支持 soundtrack-first、低分辨率预生成声音、音频导出及再输入 | 本次未重新取得原文，路径、节点名称、32×32 与 40–50 步等参数必须复核，不得直接作为已验证默认 |
| [MiniMax 官方网站](https://www.minimax.io/) | 查 H3 对音频参考、完整复制、部分复制、弱参考及角色绑定的正式定义 | 前序研究提及 reference / fully_copy / partially_copy / weak_reference；本次未重新取得对应官方原文，语法及本地支持均待核实 |
| 前序社区创作者经验 | 单人短试音复用；可能出现参考台词复述、沉默角色误开口 | 原始帖子未重新定位，作为待复现实验假设而非事实 |
| [Adobe Premiere Pro 帮助](https://helpx.adobe.com/premiere-pro/user-guide.html) | 调研对白剪辑、J/L cut、room tone、声画分离及混音 | 传统影视方法，不代表 H3 已支持 |
| [FFmpeg 文档](https://ffmpeg.org/ffmpeg-filters.html) | atrim、asetpts、aresample、acrossfade、amix 等候选实现 | 具体参数须实测；不得对对白盲目交叉淡化 |

传统影视原则：对白保持完整语义、呼吸与停顿；同一空间维持合理声床与混响，声源距离随镜头变化；动作音效同步；配乐可独立管理；声音可跨画面切点；ADR 是局部修复选项而非默认。上述原则是导演设计知识，不是固定评分阈值。

## 3. 当前仓库核查
- [导演入口](../skills/drama-director/SKILL.md)：已有 Scene 唯一时钟、blocking.state_timeline、voice_profiles、continuity_anchor、handoff、entry_preparation；允许多 Shot Job，换机位不得硬钉旧画面。
- [dramatic-design](../skills/drama-director/references/dramatic-design.md)：已有逐字复用 voice_description、description_hash、vocal_mode、delivery、sound_events、audio_direction；明确不安排后期配音、视频续接只续画面不续声音；Job 区间不重叠。上述规则与新策略需在实现阶段有条件调整。
- [参考权责](../core/quality/reference-authority.md)：已有角色视觉状态资产、授权变化及参考绑定。
- [首帧准备](../references/entry-preparation.md)：已有 inherit_state、derived_keyframe 等策略；普通 runtime_refs 是软参考，不强制识图。
- [Runner](../runner/run_all.py)：已见 audio_input/audio_input_slots/audio_link、Tela forced/generate/none、_bridge_media、concat_extended、--extend、音轨存在性检查和拼接归一化代码。仅证明代码路径存在，尚未确认短剧调用链、音色绑定、实际无缝音频或多人参考支持。
- 尚待完整追踪：schema、Job 编译器、reference-map 到工作流映射、能力注册、最终合成及 film-review。不能将文档或字段存在视为实现证据。

## 4. 目标架构与权威
用户合同 → 故事与角色 → 音色规划 → H3 试音 → 确认/登记 → Scene 七轨导演计划 → Job 编译与 DICI → 引擎生成 → 剪辑/合成 → 成片审核。
允许先形成场景和语言需求草案再试音；最终 Job 编译前必须确定适用声音资产。无发声角色不要求试音。视觉原始资产始终保留身份权责；同场景按可见角色绑定资产子集，画外人物仍保留世界状态。
音色资产建议扩展现有登记字段（具体命名待 schema 核查）：asset_id、character_id、language、voice_family_id、variant/scope、path、sha256、source_job、model/version、duration、approval/status、授权来源。voice_profiles 引用资产 ID，禁止复制多份权威定义。声音样本只控制音色，不授权复制台词；情绪、呼吸、语速由 delivery 控制。角色变声、设备声等采用明确 scope 的 variant。缺少合格音色或能力时明确 blocked/unknown 或经确认降级，不伪造锁定。

## 5. H3 音色生成实现
1. 从角色表和语言需求生成试音请求：年龄感、音域、音质、口音、发声习惯、性格辨识度，选中性且能表现自然语速的原创短句。
2. 优先验证 H3 低成本声音预生成路径；建议 5–10 秒，非硬阈值。单人、无音乐、无明显环境声、无其他说话者；不硬编码未验证分辨率/步数。
3. 导出 WAV，记录模型、种子、模板、参数、原始文件和哈希。FFmpeg 可按时间轴裁切、探测格式/时长/静音/削波；不能证明身份或音色好坏。
4. 人或具备听觉能力的审核确认清晰度、自然度、角色匹配、无混入；不强制 AI 听音。不合格重试，确认后冻结权威样本。无需每个 Job 重复试音。
5. 多角色场景按实际发声者及能力绑定，沉默角色不默认挂音频；若引擎仅支持单音频槽，不拼接多音色冒充独立绑定。比较拆 Job、单 Job 原生生成、完整对白先行或经确认降级。
6. 首次正式发声采集仅作为明确授权的补救，不是默认路径。

## 6. 场景连续性决策矩阵
| 关系 | 视觉 | 声音 |
|---|---|---|
| 同镜头连续 | 原生窗口/extend/AddGuide 或有效首尾帧，保持动作相位 | 优先验证原生声音续接；不可用时按完整对白边界拆分 |
| 正反打 | 原始资产＋Scene 状态，新机位独立构图 | 同角色音色、声源方向和声床，优先完整句边界 |
| 动作中切镜 | 匹配姿态、支撑、道具与动量 | 动作音效同步，允许有意声画异步 |
| 一句对白跨 Shot | 优先比较单 Job 多 Shot | 原生连续对白；必要时完整音轨先行或 L-cut |
| 时间/空间跳跃 | 明确剧情变化及新状态 | 允许有意硬切或新声床 |

导演在拆 Job 前比较引擎窗口、镜头控制、对白完整性、动作状态及生成成本。不得为了合并牺牲叙事。画外对白不驱动听者口型；私人独白不泄露给剧中其他人物。尾帧不是身份权威；不强制每段识图。

## 7. DICI 与引擎实现
分别发现并实测：H3 试音生成、音频导出、音色参考、完整音轨驱动、部分音轨复制、多个音色与角色绑定、画外音/口型控制、原生音频续接、音视频独立裁切与合成。能力 ID 沿现有注册规范确定，不用 audio_input=supported 代替上述细粒度证据。
ComfyUI：核查实际节点、音频 VAE、LoadAudio、参考/直驱路径、AddGuide 是否携带音频、可达性和输出链。Tela：核查版本、CLI/HTTP 参数、forced/generate/none、ref_audio_0、--extend 与 :no-audio 的实际语义、windowed_long_video 音频边界。不得假设两个引擎等效；不自动切换锁定引擎。主机 RTX 5080 16GB 上验证峰值显存、耗时及最小模型集合。
编译器从 Scene/voice_profiles/asset-registry 派生每 Job 音频映射、真实 Audio 标签、说话者 ID、引用用途、有效时间范围；校验文件存在、哈希、槽位、输出链和模式一致。缺工具/输入为 CONTRACT_NOT_RUN；确定冲突为 CONTRACT_BLOCKED；合同通过不代表生成质量通过。

## 8. 声音剪辑与合成
P0 保持现有 Scene 时钟与 Job 区间合同；先修复实际音频间隙、重复采样、PTS、采样率/声道不一致、音视频长度偏差、桥接裁切。检查原始及最终产物，不通过强行补静音掩盖缺陷。
P1 如有实际需求，扩展现有时间映射以区分剧情/生成/采用区间，允许生成重叠但成片时间唯一。J/L cut 允许保留原生完整对白而换用另一镜头画面；混合音轨不能假设可无损分离对白、音乐、音效。可用独立声床时维持同场空间连续；避免重复混音、双重对白及对语音盲目 crossfade。完整音轨先行仅在真实音频驱动与角色控制能力验证后启用。局部补录/修复需记录授权与来源，不默认外部 TTS。

## 9. 开发路线图
| 阶段 | 工作 | 退出证据 |
|---|---|---|
| P0-A 基线 | 完整追踪 schema、编译器、Runner、能力注册；复核官方文档并保存链接/版本/摘录；录制当前缺陷样本 | 路径级证据、引擎能力矩阵、可复现实验 |
| P0-B 音色资产 | 复用现有登记与 voice_profiles；试音工作流、导出、确认、冻结、恢复 | 两角色独立试音与哈希登记，重复运行不覆盖 |
| P0-C 绑定 | DICI、Job 编译、真实音频槽、说话者与用途映射、缺失降级 | CF/Tela 各自真实工作流或明确不支持证据 |
| P0-D 连续性 | 导演拆分决策、同场状态继承、Runner 音频边界与拼接修复 | 同镜头/正反打/跨句/沉默反应实机样本 |
| P0-E 审核 | 合同事实检查、独立语义审核、实际成片听看或人工确认 | 证据绑定、无 blocker、FINAL_ACCEPTED |
| P1 | 多区间对白锁定、独立轨道、J/L cut、声床及局部修复 | 对照样本证明收益且不破坏 P0 |
| P2 | 系列音色复用、缓存与整合包 UI | 跨集一致性、用户可管理与回滚 |

实施顺序 A→B→B2→C→D→E；B2 为下文独立 TTS 与对白母轨 P0 工作包；P1/P2 不阻塞 P0。每阶段更新本计划状态、提交 SHA、测试命令、产物路径、失败原因；未验证不得标已完成。旧工程兼容，不静默改引擎或覆盖资产。正式发布时同步根入口、适用导演/声音文档、manifest 及安装分发规则；开发报告不进入运行时必读链。

## 10. 验收矩阵
| 用例 | 预期 | 证据 |
|---|---|---|
| 单人跨三 Job | 同一权威音色、无复述试音 | 资产哈希、实际接线、成片听审 |
| 双人正反打 | 不串脸/串声，站位与视线合理 | Scene 状态、参考映射、成片 |
| 听者反应/画外对白 | 听者不误开口，声源正确 | 音频用途与实际口型审核 |
| 一句跨镜头 | 不截词、不重复、自然停顿 | 时间轴、实际音频及剪辑证据 |
| 同镜头续接 | 动作、环境声、对白无非预期跳变 | 引擎参数、桥接与成片 |
| 音色样本缺失/篡改 | 明确拦截或经确认降级 | 合同结果、哈希 |
| 单槽多人限制 | 不伪造多角色绑定 | 能力解析、实际工作流 |
| 无对白场景 | 不强制音色，不误发声 | Job 映射、成片 |
| 音频拼接 | 无非预期空隙、重复、PTS 错误或漂移 | ffprobe、采样/帧计数、听审 |
| 旧项目/舞蹈/动作迁移 | 原有行为不被破坏 | 回归测试及样本 |

脚本只验证确定性事实；审美、实际声线相似、表演和空间连续性由具备相应能力的独立审核或人确认。沿用 REVIEW_APPROVED/REPAIR/WAIVERED/UNSCORED 与 FINAL_ACCEPTED，不能以描述哈希、文件存在或脚本通过替代成片验收。

## 11. 当前状态与下一步
本次只提交开发计划，不修改生产代码。P0-A 部分完成（已读上述文件和 Runner 部分代码）；官方原文、社区原帖、编译器全链路及本地引擎实测仍待核实。下一步优先复核 H3 音色参考、IndexTTS2 情绪文本接口及 Tela 原生直驱版本，定位现有编译/能力接口，再做最小双角色试音与正反打验证。未验证参数不得写入默认模板。

## 12. Rev2：独立 TTS 与双引擎音频直驱（最新决策，冲突处以本节为准）

### 12.1 产品路线
不再以单一项目级策略为默认。采用 Voice Identity First：先为每个角色选角、试音、建立唯一 Voice Profile（base/variant，状态机 CANDIDATE→VALIDATED→LOCKED/FROZEN，换声走 MIGRATION 新版本），再在 `audio_production_plan` 中逐角色、逐台词事件独立选择 `index_tts` / `h3_native` / `h3_voice_reference` / `audio_lock`，同一作品可混合。取消无设计依据时静默默认 `native_av`；`h3_voice_reference` 与 `audio_lock` 未实测前标记 `UNVERIFIED` 并阻断。旧计划仍可显式声明 `audio_strategy`，但不再继承默认值。用户选择或导演基于实际能力决定路线；锁定后不静默切换引擎或声音策略。对白同时采用 Speaker / Addressee / Listener / Gaze Target / Blocking 五维关系模型与 Scene 账本对账，防止台词错配、受话人错误与站位互换。

### 12.2 TTS 选型与研究索引
| 项目 | 取舍 |
|---|---|
| [IndexTTS](https://github.com/index-tts/index-tts) | 唯一首选集成候选：固定音色与情绪分离，优先验证自然语言情绪控制、情绪强度、中文、时长控制。2.0/2.5 具体版本待核实，不能将论文能力当作已发布接口。 |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | 对照：VoiceDesign 自然语言音色设计优秀；需验证 Base 克隆与指令情绪能否同时使用，不作为首期依赖。 |
| [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) | 对照：轻量、中文及指令控制；不作为首期依赖。 |
| [Fish Speech](https://github.com/fishaudio/fish-speech) | 多人对话研究候选；权重许可及部署成本需核实，不集成。 |
| [TTS-Audio-Suite](https://github.com/diodiogod/TTS-Audio-Suite) | 可参考角色与字幕管理，不作为依赖，禁止要求 Tela 安装 CF。 |
| [H3-ExactAudioLock](https://github.com/badgids/ComfyUI-H3-ExactAudioLock) | CF 完整/局部锁定候选；验证源码、节点、许可证、版本和实际输出。 |
| [H3 Audio Drive Auto](https://github.com/lebao-arch/comfyui-h3-audio-drive-auto) | CF 音频窗口及帧数对齐参考。 |
| [H3 Director](https://github.com/ajufeng/ComfyUI-MiniMaxH3-Director) | 参考对白驱动工作流，不替换 Skillpack 导演。 |

以上为前序研究收集的链接与选型判断，本次未重新逐项取得原文；不声称已验证兼容性、许可或性能。P0-A 必须固定官方仓库 commit/tag、权重版本与许可证，保存实际 API 签名、最小调用及输出。若 IndexTTS 许可不允许目标分发或自然语言控制实测失败，记录 blocker 并重新评审，不自动引入其他模型。用户自备权重与整合包再分发分别核查。

### 12.3 独立架构及接口
导演 → H3 试音/权威音色 → 独立 IndexTTS worker → Scene 对白母轨 → Job 音频派生 → Tela 原生适配 OR CF 工作流适配 → 统一合成/审核。
TTS 采用独立 Python 环境或本地进程/API，优先复用上游推理代码；不导入 CF 节点，不依赖 CF 服务。平台 Skill 不捆绑 TTS 模型，整合包可选安装；Windows 路径、模型缓存和依赖按现有用户空间规范管理。RTX 5080 16GB 默认 TTS 批量生成后退出进程释放显存，再启动 H3；实测峰值与耗时，不预设显存保证。

建议内部请求字段（非上游 API）：speaker_id、voice_asset_id、voice_sha256、language、text、delivery_prompt、emotion_strength（可选）、target_duration（可选软目标）、seed（如支持）。示例 delivery_prompt：“压抑愤怒，带有失望，声音轻微颤抖，末句加重语气”。文本与表演指令分开，禁止把指令读出来。适配器映射真实参数；未支持字段报告，不伪造成功。输出 WAV、实际采样率/采样数/时长、模型版本、参数、输入与输出哈希、日志。参考文本如后端需要则从试音原始台词取得，不强制 ASR。缓存键包含模型、音色哈希、文本及有效参数；视频重试不重生成已确认对白。

### 12.4 时间轴与声音权威
先形成剧情/表演草案，再逐角色生成对白并确认；以实际音频采样数确定对白时长，导演据此完成 Scene 七轨与 Shot/Job 拆分。完整句优先生成一次，跨镜头只派生切片，不按 Job 重新朗读。多人对白分角色生成，显式安排停顿、抢话、重叠及画外声；保存各原始片段和 Scene 对白母轨，混合不等于引擎能识别说话人。所有区间用统一半开时钟，采样与帧边界确定性换算，避免累积舍入；记录派生关系和哈希。优先调整分镜适应自然对白，必要时重生成，禁止默认大幅拉伸语音。
完整锁定模式：最终优先采用原始对白母轨，避免 VAE 重建损失；环境声/音效/配乐独立合成。局部锁定模式：先验证 H3 能否生成未锁区声音，锁区内环境声保留与否须实测；若仅有混合输出，不叠加母轨造成双重对白，不声称可无损分离。画外声和沉默听者需专门验证口型。J/L cut 不改变对白母轨时钟。

### 12.5 双引擎独立直驱
Tela 是独立一等后端，不需要 CF、ExactAudioLock 或 TTS-Audio-Suite。前序研究报告提及原生 CLI --audio voice.wav、forced/generate/none、--audio voice.wav:0.4s-2.8s、--extend、--window-frames；这些为待复核语法，不能直接写入生产命令。核查安装版本 help、CLI/HTTP API、完整与局部锁定、单/多区间、窗口、续接、输入时长和实际输出。若局部锁定未支持，完整直驱加独立声床为明确可选方案；不可静默换 CF。
CF 优先核查原生工作流，必要时适配 ExactAudioLock 等插件；验证 latent 锁定、遮罩、音频 VAE、输出可达性、AddGuide 与音频时钟。两后端统一语义但各自接线。DICI 区分 reference_only、lock_source、dialogue_lock、remix_source（建议语义，最终 ID 复用现有规范），不以 audio_input=supported 代替能力。只有真实执行路径及版本证据才可声明支持。局部锁定不保证逐音素同步或正确说话人。

### 12.6 新增 P0-B2 工作包与验收
- A：复核上游 IndexTTS 与 Tela 版本/许可/接口，定位现有能力与编译器；建立基线。
- B：H3 试音、确认、冻结、复用。
- B2：独立 IndexTTS worker、自然语言情绪映射、缓存、对白母轨与采样时钟；同一音色中性/愤怒/悲伤三种试音，人工或具备听觉能力的独立审核确认角色一致与情绪可辨。
- C：Tela 完整直驱优先实测（无 CF 安装环境）；CF 独立直驱；局部锁定分别验证，单区间与多区间分别登记。两角色正反打、画外对白、重叠对白、沉默反应、跨 Job 完整句。
- D：长窗口、extend、音频间隙、帧/采样对齐、重试不改变母轨、最终混音。
- E：实机证据、回归、独立审核、FINAL_ACCEPTED。P1 再完善多区间、专业剪辑及复杂混音。
额外验收：无 CF 环境独立 TTS→Tela 成片；CF 路线不依赖 Tela；两引擎同一对白母轨哈希；视频重试母轨不变；无指令误读、无试音台词复述、无错说话者；许可与 Windows 安装验证。事实检查由脚本完成，听感/口型/表演由审核完成。未跑实机一律待验证。

本修订仅更新开发计划，未修改生产代码、未安装模型或插件、未执行实机测试。此前 P1 中完整对白先行的基础能力提升为专业配音路线 P0，复杂多轨剪辑仍为 P1。

## 13. Rev3：音乐 / 特效音 / 氛围 / Galgame 全域声音制作与部署方案（2026-12-19）
> 本节为研究确认后的开发蓝图，并未实施。若与前文“短剧没有后期配音”“不默认外部 TTS”等旧文字冲突，以 Rev2/Rev3 的可选生产路线为目标；正式执行前必须再修改运行时导演与合同，不可把开发计划视为已生效规则。不要把乐曲生成与声音效果生成混为一谈。目标始终是不依赖 ComfyUI：Tela 单独可用；Galgame 在未安装 CF/任何音频 AI 时仍可阅读和播放现有点击反馈音。

### 13.1 权责与模型选型
| 声音生产线 | 默认候选 | 任务 | 非目标 |
|---|---|---|---|
| VOICE / TTS | IndexTTS2 系列、H3 预生成权威音色 | 配音、对白、旁白、语速情绪，供 H3 直驱或 Galgame 播放 | 不生成全部环境声/背景乐 |
| MUSIC | ACE Music V1 Flash | 片头、片尾、主题曲、器乐 BGM、Galgame 路线/场景主题、舞蹈音乐 | 不负责一两百毫秒的 UI 点击音或精确拟音 |
| SFX / AMBIENCE | MOSS-SoundEffect v2.0 | 脚步、开关门、衣料、风雨、鸟虫、室内环境、场景氛围等非语音音频 | 不用生成随机长音乐代替 ACE |
| UI-SFX | 现有 Galgame Web Audio 合成器＋授权/生成音效资产 | 点击、悬停、确认、取消、分支、存读档、通知 | 不为每次鼠标点击实时调度生成模型 |
| POST / MIX | FFmpeg＋项目统一声音时间轴 | 音轨裁切、对齐、淡入淡出、响度、采样率、导出、预听 | 不用波形规则冒充艺术审核 |

ACE 官方来源：
- [GitHub](https://github.com/ACE-Music/ACE-Music-V1-Flash)、[Hugging Face](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash)、[ModelScope（用户提供）](https://www.modelscope.cn/models/acemusic/ACE-Music-V1-Flash)。
- [安装手册](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/INSTALL.md)、[HTTP API](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/API.md)、[桌面/CLI](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/desktop.md)、[权重许可证](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/blob/main/LICENSE)。
- 官方确认：Rust CLI/服务＋独立 Python 推理环境、Windows 原生安装、loopback HTTP API，约 13GB 权重磁盘起点、8GB GPU 起点（以官方硬件配置为准），适配 RTX 5080 16GB 的推理精度需实测。
- API 已提供 POST /api/sessions 的 caption/lyrics/duration/seed/abc/bpm/keyscale/timesignature、轮询会话、FLAC 导出；地址默认 127.0.0.1:23765，但可能上移端口，须通过服务查询/身份验证发现，不写死。
- 完整歌曲和长 BGM 是优势；生成结果不等于无缝循环、精确 hit point 或无声泄漏；必须后处理并验收。
MOSS 官方来源：
- [OpenMOSS/MOSS-TTS 源码与独立安装](https://github.com/OpenMOSS/MOSS-TTS/blob/main/moss_soundeffect_v2/README.md)、[v2.0 权重](https://huggingface.co/OpenMOSS-Team/MOSS-SoundEffect-v2.0)、[MOSS 官方介绍](https://www.moss.cn/en/models/moss-sound-effect)。
- 官方注明独立 Python 3.12 环境，最小推理包用 [torch-cu128]，MossSoundEffectPipeline.from_pretrained、seconds/num_inference_steps/cfg_scale 与 save_audio API；可生成最高约 30 秒、48kHz 的中文/英文文本音效和氛围。权重页标记 Apache-2.0，但发布/分发仍需核查最终代码与所有依赖。
- MOSS 的 RTX 5080 16GB 性能、峰值显存、长声床拼接和 Win11 兼容尚未实测；不能将模型接口存在视为“可一键整合”。
可比候选：[Stable Audio Open Small](https://huggingface.co/stabilityai/stable-audio-open-small) 偏短音效，最长约 11 秒；其社区许可证与商业条件不同，暂列备用，不额外增加默认依赖。

### 13.2 统一声音导演合同（复用现有 Scene 七轨与项目资产）
建立逻辑层的 AudioPlan，由现有 Scene 设计派生，不额外制造一个平行的剧情真相。每个音频事件建议含：event_id、type(voice/music/sfx/ambience/ui)、scope(series/episode/scene/shot/job/node/choice)、source_kind(user_asset/generated/procedural/h3_native)、canonical_asset_id、backend、prompt、start/end（Scene 时钟或 Galgame 节点/动作触发）、loop_mode、gain/ducking、spatial_direction、diegetic、priority、rights、status、hash、generated_from；具体字段名须先核对现有 schema 再注册。音频文件和项目描述分开；资产身份由 canonical ID 与真实哈希确定，生成后保存原始母版与可派生的适配版本（如 WAV/OGG）。
声音职责优先级：对白可懂度 > 必要交互反馈 > 叙事音效 > 氛围 > 音乐（不是统一响度常数；特殊剧情允许 AI 导演有依据地调整）。任何音轨的文字风格、歌词、情绪禁止写回 H3 场景/时间/天气/光照/服装视觉参数；只能在音乐与表演语义轨上起作用。动作音效按真实动作触发点，不能因为提示词出现“开门”就永久循环开门声。
支持不生成：无音乐、不需要的 UI 音、剧情静默等是显式合法状态；无素材时可以音频降级，不能伪造生成成功。

### 13.3 音乐（ACE）制作路线
1. AI 导演先规划 series_theme、character_motif、scene_bgm、transition_stinger、ending、Galgame route_theme 与 battle/tension/romance 变体；记录曲目用途、情绪曲线、配器、语言、是否人声、关键对白避让、预期段落与大致目标时长。
2. 对于短剧普通 BGM 默认 **器乐优先**，不要与对白竞争；有歌词的歌曲必须显式指定用户授权/原创歌词。舞蹈音乐保留音乐作为节奏权威，已有用户提供音乐不因 ACE 接入而被擅自替换。
3. 通过 ACE CLI 或 HTTP 发送 **音乐专用** prompt（caption、可选歌词、duration、seed、BPM/调性/拍号），记录真实 request/response/session id、源 FLAC、模型版本、哈希，审听候选后确认。版本更新时不静默替换。
4. 将选中母版按需要制作淡入淡出、短促转场、可循环片段和混音版。循环音轨必须检查首尾波形与听感，不假设模型生成天然无缝；音乐段落点与镜头点不强制对齐，导演可重新安排剪辑。
5. Galgame 支持按章节/节点/路线切换 BGM、跨节点持续、淡出、分支条件切歌与回读存档恢复；避免“每点一下就重新播放背景乐”。
6. ACE 服务可在分发包外独立安装或由整合包可选安装，平台 Skill 只依赖可发现的 CLI/API 能力，不依赖 CF 节点。
候选 API 示例（以官方 docs/API.md 为准，不是已实现 Skill 参数）：
```json
{"caption":"Instrumental intimate chamber strings and soft piano, restrained tension, 82 BPM, no vocals","duration":90,"seed":42,"abc":true}
```
可通过 POST /api/sessions 发起并从 GET /api/sessions/{id}/flac 取得结果；服务需以 GET /api/identity 识别，且应查询会话状态。不要用任意网页任意 Origin 打开本地无鉴权 API。

### 13.4 特效音（MOSS）与环境声音
定义三类可用来源：（A）现有用户许可音效/程序合成，适合确定性点击、通知、精确节拍；（B）MOSS 按需离线批量生成，适合特定材料声与自然氛围；（C）H3 原生动作/环境声，适合贴合视频动作，前提是该模式实际支持且未锁掉相关声轨。优先使用已合格资产缓存，不为每个 Job/每次播放重复生成。
示例分类：UI 点击/确认/取消/通知、脚步/门/碰撞/衣物、动物与天气、室内/街道/森林/海滩/夜雨等氛围、心跳/呼吸（注意与对白不重叠）、过场 stinger、失败/成功 feedback。每次生成单个声事件或可控持续声床，原始录音资产独立归档；不把包含语音的混合音频冒充干净背景。连续氛围使用 loopable 或定长多段拼接策略，按听感审查接缝、噪声、空间透视、音量。
触发音效时：使用节点/动作/时间轴 event_id 绑定（例如开门接触门把/门扇动作）；镜头切换不重复事件；跨 Scene 延续声床时，声音时间线可与视频切点错开；明确 J/L cut 权责。H3 音频直驱对白 + 后期 SFX 时需避免 H3 已生成同一撞击/对白造成重复。若 H3 是单一混音音轨，不能假设能无损去除音乐后替换。
MOSS 推理候选示意（源自官方 README，独立进程，不导入 CF）：
```python
from moss_soundeffect_v2 import MossSoundEffectPipeline
import torch
pipe = MossSoundEffectPipeline.from_pretrained(
    "OpenMOSS-Team/MOSS-SoundEffect-v2.0",
    torch_dtype=torch.bfloat16, device="cuda")
audio = pipe(prompt="轻微木门关闭，短促低沉，没有人声与背景音乐。",
             seconds=4, num_inference_steps=100, cfg_scale=4.0)
pipe.save_audio(audio, "door_close.wav")
```
上述参数是官方示例风格；生产服务需使用 pin 版本和白名单路径，并验证不污染 TTS/ACE/H3 环境。

### 13.5 Galgame 声音路线（原有功能兼容为第一约束）
真实现状：当前 GALGAME_MODE.md §8/§12、skills/galgame-runtime/SKILL.md 已明示 *点击音已实现*（浏览器 Web Audio API 合成，settings.sfx_click 默认 true），**尚无 BGM 播放、语音播放或配音合成**；不要把本计划说成 Galgame 已支持音乐/配音。当前 Launcher 仍可零 AI 音频依赖运行，现有 Ren'Py 导出需要继续过 renpy_export_selfcheck。
逐层增强： 
- P0 保持现有 sfx_click=true/false 兼容；新增可选确认/取消/通知等 UI 类别、素材音色替换、总音量及单类别静音。程序合成是零依赖 fallback。不要让任何生成服务在玩家点击时阻塞 UI。
- P1 音频资产预构建：每个角色可按 node_id+line_id 关联已生成 IndexTTS 语音，播放台词时与文字推进和立绘表情同步；用户可关闭语音或跳过，快速点击须取消上一条语音，自动播放/手动点下一条策略须与用户设置一致，不能无条件强制等待语音播完。
- P1 节点/场景 BGM：系列/场景/角色/路线曲目声明，scene enter 时播放并跨 node 持续；同曲不重启，分支切换按淡出淡入策略，暂停/恢复及存读档重建当前 BGM 与音量/播放位置（是否恢复精确位置为显式可配置能力）。
- P1 ambience：可与 BGM 并行循环，场景变更时可独立换声床；雨声/风声/街道的人物位置变化由游戏 state 触发，不按台词随机重置。
- P1 interaction cue：choice hover、confirm/cancel、notification、branch_selected、item_acquired、save/load 等，避免同一个 UI 动作重复触发多音；文本打字声可选且限速，默认不每字符响；浏览器自动播放策略下用户首次交互后才解锁音频，静音设置持久保存。
- Ren'Py export：从同一音频资产与事件映射派生对应 play music / play sound / voice / stop / fade，路径、许可证、选项和分支触发要与 Launcher 语义一致；目前输出不支持这些功能，设计后需专项回归。
- 缺失音频资产不能阻止剧情阅读，除非用户指定音频必需；走静音或合成 fallback 并记录状态；不凭空引用音频文件。
Galgame 与短剧复用角色 voice_family_id 和音乐/声床资产，但 runtime 节点触发和短剧 Scene 时间轴是不同的执行模式，不能互相伪装。

### 13.6 独立部署与可选整合包（Windows 11 / RTX 5080 16GB）
模块逻辑建议：
```text
H3-AutoVideo/
  skillpack/                  # 纯 Skill 与 Runner；平台安装可独立存在
  engines/tela/              # 可选的独立 H3 生成后端
  engines/comfyui/           # 可选：不安装也能使用 Tela
  services/tts-index/        # 独立 Python 虚拟环境/进程
  services/music-ace/        # 官方 ACE CLI/Rust HTTP 服务及私有 Python 环境
  services/sfx-moss/         # 独立 Python 3.12 虚拟环境/进程
  models/                    # 用适配器把各模型目录映射到既有模型根
  user-data/                 # 便携模式选项；常规模式遵守 ~/.h3-autovideo
```
以上为逻辑层，不要求在 Git 仓库真的创建所有目录；用户创作项目根位置由用户自己维护，models/ 与用户数据按原整合包规划映射。服务可在包外任意位置安装：注册 executable/API/weights 路径、版本、能力和健康状态，禁止强依赖固定绝对路径。平台 Skill 不直接捆绑大型权重或多个 Python 环境，不因安装未选模块而运行失败。依赖锁定在各自环境中：IndexTTS / ACE / MOSS / Tela / CF 相互隔离；同一张 16GB 显卡采用任务队列，VOICE→MUSIC→SFX→H3 分阶段启动、释放与显存回收，允许复用既有生成资产；并发只在实际验证有资源余量时启用。
推荐部署模式：
- minimal：仅 Skillpack + 已有 Tela（或 CF），保留 H3 原生声画与 Galgame 合成点击，无新增模型；
- voice：再安装 IndexTTS worker，支持专业对白；
- soundtrack：再安装 ACE Music CLI/本地服务，支持原创音乐与 BGM；
- full-audio：按需加装 MOSS SFX worker；没有它依旧可用用户资产和内建点击音。
Windows ACE 官方提供 setup EXE/MSI 与安装脚本；**不要在产品启动时静默执行远程 PowerShell 管道**，先展示来源、模型下载体积与许可，在明确授权后按固定发行版 checksum 安装。ACE 官方安装说明称原生 Windows NVIDIA 支持 vLLM 路线；官方提供 acemusic hardware、acemusic setup、acemusic service start、acemusic run、HTTP API，实际 RTX 5080 的精度、显存预算与 shutdown 回收需要实机记录。音频生成服务只监听 127.0.0.1，发现/请求失败可明确降级；录制日志不得包含私人歌词/剧本全文（除用户授权）。对每个引擎分别设置队列、超时、取消、状态、缓存、版本 Pin 与恢复，不能假设其 HTTP 请求是同步完成。
输出：项目目录保留原始音轨、音色/音乐/SFX 母版、派生剪辑轨、manifest、event timeline 与合成产物。可使用 FFmpeg 统一输出采样率/声道并按项目采样时钟合成；监听 UI 的格式可输出 OGG/WAV/兼容格式，但不要无损格式假设所有浏览器支持。固定录音源/音乐母版哈希，重渲染画面不重生音频。

### 13.7 许可审查——ACE 权重绝非无条件 Apache
截至本次查阅的 [ACE 权重许可证](https://huggingface.co/ACE-Music/ACE-Music-V1-Flash/blob/main/LICENSE)：代码 Apache-2.0；模型权重使用 ACE Music v1 Flash Community License，存在分发 NOTICE/协议、界面/README 标注链接、商业总收入条件。许可证对过去 12 个月关联总收入超过 USD 500,000 的使用规定通知及后续单独许可；主要提供音乐生成的自助 API/服务另有许可限制，**不等于**综合视频编辑器的附属音乐功能必然受同样限制，具体产品形态需逐条判断。禁止用该模型输出训练其他不被许可的 AI 模型。整合包分发前须审查权重再分发、安装同意、UI attribution、第三方歌词版权与声音克隆授权。MOSS 权重页面标 Apache-2.0、ACE 代码 Apache-2.0，但各服务整体依赖及商业发布仍需逐项保留许可证记录。尚未完成法律/分发验收前不把完整模型权重直接提交 Git 或预捆绑至发行包。

### 13.8 任务分期与验收清单
| 阶段 | 任务 | 可验证交付 |
|---|---|---|
| P0-F 音频基础 | 检查 Scene/Galgame 当前声音契约、既有 Web Audio 点击、音轨资产结构；定义可选接口 | 原有 Galgame 点击/短剧回归不退化；无 CF 场景正常启动 |
| P0-G 音乐 | ACE 官方 CLI/API 独立安装、设备识别、提示词与进度/导出适配、缓存/授权 | 无 CF 的 RTX 5080 完成原创器乐/歌词测试、FLAC 验证、BGM 播放；失败能恢复 |
| P0-H 音效 | MOSS 独立推理、单发 SFX/氛围、录音缓存、与自带点击音 fallback | 门/脚步/雨三类 SFX；触发时机符合场景；Galgame 不安装 MOSS 仍可点击 |
| P1-Galgame | 语音/BGM/环境循环/节点音效、暂停/跳过/存档/路线切换、Ren'Py 导出 | 连续 10+ 节点无异常重播，分支切换与语音跳过正确，存读档结果一致 |
| P1-Scene | 音乐避让对白，配乐主题复用，跨 Job 声床，J/L cut、响度混音 | 原音轨与最终轨哈希/对齐证据；实听无异常接缝 |
| P2-Pack | 可选安装/卸载、磁盘与显存预算、许可展示、模型下载与更新策略 | minimal/voice/soundtrack/full-audio 四种安装配置的 Windows 回归 |

优先顺序：保留原有 P0-A/B/B2/C/D/E 计划（专业配音主线）→ F（统一声音合同）→ G（ACE 音乐，可独立并行）→ H（MOSS SFX）→ P1 Galgame/后期精修。所有模型必须用实际 checkpoint/版本和可复现命令测量 RTX 5080 显存、安装/启动/首音时间，不能以项目 README 参数替代测试证据。脚本检查音频长度、路径、时间区间、哈希与音轨重复；艺术层审核音乐风格/声音可懂度/交互反馈/氛围连续性。逐阶段记录状态、实测证据、Git SHA 和阻塞事项；未运行不能写“已实现”。

### 13.9 状态结论
已确认（上游官方资料）：ACE 独立 Windows CLI/本地服务/API 与音乐生成控制字段；MOSS 独立 Python 文本音效接口；仓库现有 Galgame 点击音、零依赖阅读模式。待验证：本机 Tela/CF 的音频直驱、IndexTTS 情绪提示词映射、ACE 与 MOSS 的 RTX5080 性能、最终分发许可、跨平台音轨集成。**本次仅开发文档，不修改任何生产源码、不安装权重、不声称端到端链路已完成。**

## 14. Rev3.1：免费开源项目与依赖处理口径（用户确认）
- H3-AutoVideo-Skillpack 是免费开源项目；选型与开发以效果、提示词控制、资源占用、可维护性、独立部署为主，不围绕收费许可设计工作流。不增加商业审查审批、许可评分、法律验收作为日常开发门禁。
- 第三方代码与模型权重仍可能有不同的再分发条款。这一事实仅作为外部依赖的最小记录（来源、版本、上游下载地址、必要声明），不妨碍实现、测试或用户自备安装；默认使用上游模型官方下载，不将全部大权重写进 Git 仓库。
- 将前节 P2-Pack 的“许可展示”缩减为“上游来源及许可链接”；将“尚未完成法律/分发验收前不把权重直接提交 Git”的严格说法改为“默认不预捆绑大型权重，确有需要再核对上游分发条件”。不对免费开源项目强加商业收入流程。
- ACE Music 独立 CLI/API、IndexTTS 独立服务、MOSS 独立 SFX 服务与 Tela/ComfyUI 各自音频直驱仍为目标方案；原有 Galgame Web Audio 点击音保持零依赖兼容。
- 本节是项目级策略补丁；前文涉及商业收入阈值与复杂许可证判断仅作来源研究记录，不作为实施优先级或验收门禁。所有模块实际可运行性仍须以源码接线和实机输出为证据。

## 实现进度（基线 231ddd6）

首批接入根 CLI、v2 计划、角色样本与对白登记、场景编排、Tela CLI 的 Job 对白绑定、DICI 校验和独立终混候选。操作见 USAGE.md。保留旧工程原生声音。IndexTTS d9e41aa 的 infer_v2_5、MOSS 6d24d68 的本地 pipeline、ACE 0.3.2 run 为本轮适配依据。文件探测与接口核对不能证明推理成功。

离线回归用合成波形和色块检查跨 Job 切片、静默段、资产变更及网格余帧。真实 H3 试音生成、三个声音后端推理、Tela 实际口型与音画验收均未运行。ComfyUI 插件接线、voice_reference、自动响度处理及最终交付自动化仍待验证或开发。

### 导演与配音反馈

task next 在短剧路线提供 audio direct 和 timing，沿用 voice_profiles、dialogue_lines 与资产清单。bind 显式选声或绑定台词，换绑需确认原 ID。定镜前可按解码样本获得场景发声结束点，合成仍禁止截断对白。DICI 按 Job 区分全片策略与实际对白切片。H3 试音仅提供设计请求、已有媒体提取和确认复用，自动生成、跨工程自动导入与真实听感验收尚未完成。

### P1-Scene 离线混音

scene-v2 在原场景时钟上处理显式跨场续播、淡入淡出、配乐侧链避让和 PCM 限幅。合成波形回归检查触发采样点、续播源偏移、配乐恢复与峰值。旧工程使用外部声音时重新 compose。未验收真实素材听感、编码后真峰值及 LUFS 归一化。
