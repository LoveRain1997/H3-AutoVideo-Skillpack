# 统一构建与执行 — runner-and-build

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。历史示例仅说明结构；现行引擎锁、能力决策及编译回执优先，旧备用模板不能授权切换引擎。

## Runner 能力边界（引用 `runner/run_all.py` 实际实现）

- 服务发现：CLI > `COMFYUI_BASE_URL` > `project.json.server` > `execution-policy.json` > 本机探测 > 交互。
- 映射：`{node, field}` 只改值不动拓扑；`{i}` 占位符多槽逐位注入；单槽多图直接报错。
  多图按语义绑槽用 `image_input_slots: [{node, field, match}]`，`match` 写完整文件名（精确比，
  不按 `ref_files` 顺序）；多 guide 用 `video_input_slots: [{node, field, rate_field, width_field,
  height_field, cap_field}]` 逐槽写 CF 的 `VHS_LoadVideo`，并配 `guide_link: {node, field:
  "ref_videos.ref_video_{i}"}` 只接有素材的槽（空槽不摘链会 `video=""` 解码失败）。
  独立生成段之间按标准影视转场设计（硬切景别反差、局部特写开场、视线引导、动作匹配剪辑、前景遮挡、甩镜、声音桥等）；需要外观/动作相位辅助时用 `runtime_refs` 显式截 `start` / `end` / `seconds`，作为本段普通 `<Picture N>` 软参考；普通参考是软约束，不保证支撑脚、手位、重心、衣摆或发丝运动精确复现，不当作精确继承。
  ComfyUI 普通单窗 15 秒；超过 15 秒的同一不中断镜头优先段内显式 `render_strategy=windowed_long_video`（Runner 自动注入 `MiniMaxH3ContextWindows`，工程上限 600 秒，旧版按 live `object_info` 降级），确需跨 Job 且满足政策时才显式 `addguide: true`（同段二者互斥），并把前段视频送进 `video_input` 的 VHS_LoadVideo 链；
  Tela 不支持 AddGuide：预先整体规划的连续长镜头用同一 Job `windowed_long_video`（生成过程内部窗口携带，`video.continuity.long_shot`）；基于前次实际出片做分阶段迭代或基于已有媒体继续延长时，相邻同 `shot_id`（无切镜）Job 用 `tela_extend`（`extend_from` 默认媒体尾部重编码桥接，配 `latent_extend: true` 走 `video.latent_extend` 视频潜空间直传）；都不等于跨 Job 同步音视频 AV latent 整体延续。参考视频默认只送 1 条（多条直接报错；显式 `guide_mode: "concat"` 且合计 ≤10 s 才拼）；每条参考视频（翻拍直传与动作迁移统一）须是工程内独立切片，单条 2–10 秒、24 fps；
  `guide_mode: "slots"` 才分槽，且多条 guide 会吃爆显存。音频用 `audio_input_slots` +
  `audio_link`（`LoadAudio` → `ref_audios`）与 `guide_audio_link`（VHS 音轨 →
  `ref_video_audios`），都按本段有没有音频动态接/摘。
- 视频段产物只接受 `videos`（工作流用 `SaveVideo` 输出；绝不回退 images）；
  下载后有 ffprobe 可解码校验。
- 指纹含工作流哈希+映射哈希+参数+本段参考图/音频内容哈希。
- 状态：intent→submitted→completed；failed 默认不自动重投（`--retry-failed`）；
  状态文件损坏 fail closed。
- 音频注入走 `execution-policy.comfy_input_dir`（**仅支持本机 CF**；远端 CF 无
  共享目录时明确报错，不假装支持）。留空 = 工程目录下的 `input`（与启动器一致）。
- 运行层参数：段范围（`--segments` / `--from-seg` / `--to-seg`）、段间休息
  （`--rest-every` / `--rest-minutes`，ComfyUI 走 `POST /free` 释放显存）、完成后关机
  （`--shutdown`，缺省关）。优先级 **启动参数 > `project.json` 的 `runtime` > 包默认**；
  不弹交互询问，也不参与段指纹。
- **Tela 引擎**（`--engine` > `project.json.engine` > `comfyui`）：通道 `tela_transport`（`server` 走
  `tela serve` 的 `/v1/*`，`cli` 每段起一个 `tela render`）；地址 `--base-url` > `TELA_BASE_URL` >
  `project.tela_server` > 策略 `tela_base_url` > `127.0.0.1:8791`（ComfyUI 的 `base_url` 不继承），
  可执行文件 `tela_bin` > `TELA_BIN` > `PATH`；
  启动时先解析 checkpoint + quant（工程记录 > `resolve-ref2va` 自动选 > 停止，绝不落发行包 preset），
  再跑 `tela_env.py check` 与端口预检才起服；缺权重列清单、不静默换模型；输入先暂存到纯 ASCII 工作目录
  `.tela-work/`；渲染失败同样要 `--retry-failed`，但「服务端已没有该任务」会自动重投、等待超时的段下次
  启动时续等取回而不是重新提交。构建时探测到 Tela 会额外产出 `project.tela.json`，切引擎用它。
  全文见 `references/tela-engine.md`。

## 构建模板（2026-12-05 定案）

- 构建器为 Skillpack 共享 `templates/build.py`（不复制进工程，禁止手改），由 `h3av build --project <工程>` 或 `python templates/build.py --project-root <工程>` 执行；Runner 为共享 `runner/run_all.py --project-root <工程>`。AI 写 `task/model-plan.json` 与工程事实（段清单、提示词、reference-map、音频、工作流分析），`task/build-config.json` 由 `python scripts/h3av.py config generate <工程> --write` 生成，禁止手写。字段、段来源、规则与占位符见 `references/build-config.md`。
- 构建把 Runner 的提交前预检提前到构建期（映射、参考图槽、文件存在性、时长、能力取值），并补上 Runner 会静默放过的情况（不存在的参考图槽）；全部通过才写文件，末尾调用 `tools/final_format.py` 做输出格式检查。
- 加节点、补连线一类的工作流定制不进构建：由 AI 直接编辑 API 文件后落盘，配置里只声明 `file` 与 `expect_output`；构建只做复制、`remove_nodes`、`set_inputs`。
- 只跑某几段用 `variants` 另存工程文件，运行 `python run_all.py --config <file>`；启动入口会把参数透传给 Runner。
- `workflows[].source` 支持 `skillpack://<仓库相对路径>`（如 `skillpack://templates/tela/tela-video-ref2va.json`），直接引用包内模板，配置里因此不带任何机器路径；解析不到就构建失败。Tela 路线统一用 `skillpack://` 引用，但模板要按 `generation_strategy.mode` / `job.h3_mode` 选 `ref2va` / `i2va` / `l2va` / `fl2va`，不能一律写 `ref2va`。
- 实测：13 段短剧与 11 段舞蹈（首段加续接）两个真实任务的 `project.json` 均已用「模板加配置」逐键复现；动作迁移与资产生图路径有测试覆盖、未经完整实跑。Tela 路线（三份示例经构建模板落盘）有测试覆盖，**未经真机实跑**。

