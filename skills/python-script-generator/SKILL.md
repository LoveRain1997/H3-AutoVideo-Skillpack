---
name: python-script-generator
description: Per-task execution uses the single fixed Runner run_all.py (config-driven). The AI writes task/model-plan.json (Job → model profile) and task/build-config.json (engine/assets/scenes/workflow maps); templates/build.py validates both and turns them into project.json. With ComfyUI the maps come from analysing the user's own API workflow; with Tela (engine "tela") the AI picks a bundled single-node template from templates/tela/ after the model profile decides Ref2VA / FL2VA / pi-H3. The AI never writes HTTP logic, never rewrites polling, never edits the build template, and never invents mappings.
---

# Python Script Generator（统一包 · Rev0.2 契约对齐）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

## 铁律（2026-12-02 审核修订）

1. **唯一执行入口 = `runner/run_all.py`**（固定、配置驱动、标准库）。
   不存在 `run_cf.py`、`runner/cf_client.py`、`runner/build_run_cf.py`——那是
   H3-Dance 包的旧架构；本包**不使用**，文档与示例一律指向 `run_all.py`。
2. AI 的产物是 `task/model-plan.json` + `task/build-config.json`（以及它们引用的文件）——
   `model-plan` 先回答“每段用哪条模型路线（Ref2VA / FL2VA / pi-H3、checkpoint、Adapter、
   LoRA、采样）”，`build-config` 再回答“这条路线在本引擎怎么接线”。`project.json` 由构建模板
   `templates/build.py` 生成，禁止手编，也禁止自造或手改 `task/build.py`。映射字段必须
   经 cf-workflow-analyzer/workflow-adapter 沿连线验证；确认不了就留空让 Runner 报错。
3. 前置条件：目标工作流（API 格式）存在可用输出链；**缺失时阶段 1 阻断并给修复
   建议，而不是写 graph_patches 期待 Runner 偷偷补图**——Runner 不在执行时改图
   （P0-03 定案：分析可以给出修复建议文字，但执行图永远以用户重导出的 API JSON 为准）。
   **执行引擎是 Tela（`engine: "tela"`）时没有这一步**：不存在用户工作流，用的是包内单节点模板
   （`templates/tela/`）。AI 先按 `references/model-selection-policy.md` 选定模型方案，再选与该
   方案匹配的模板，按 `references/tela-engine.md` 的固定表写映射、用 `workflows[].set_inputs`
   改参数；不分析任何工作流，也不向用户索取工作流。模板不允许把已选路线偷偷降回 Ref2VA。
4. 借鉴本仓现有脚本风格（标准库、诚实失败、不静默兜底）。
5. **CF 服务生命周期统一按三段式**（2026-12-03 定案，见
   `references/cf-server-bootstrap.md`）：① 先检查服务是否在线；② 没启动就扫描本机
   CF 安装并以纯 server 模式（`--disable-auto-launch`，无界面/无黑窗）自动拉起；
   ③ 仍不行**明确提示用户手动启动**（给可执行命令 + 安装/API 导出引导），绝不静默 fail。
   生成脚本必须包含目录扫描、无窗口拉起、安装引导三件套；禁止让用户自己猜怎么起 CF。
6. **Tela 引擎的服务生命周期**（`engine: "tela"`，2026-12-06 定案，见
   `references/tela-engine.md`）：通道由 `execution-policy.json.tela_transport` 决定。`server`（缺省）时
   服务是 `tela serve`，只由任务目录的 `一键启动.bat`（`start_gen.ps1` 的 Tela 分支）拉起并随窗口结束；
   AI 不手工拼命令拉服务。缺 `tela` 或缺权重时先跑只读探针 `python tools/tela_env.py check`，
   **把缺失清单给用户看并取得明确同意后才下载**——Tela 没有自动安装工具，AI 不得自行下载。
   连不上服务直接报错，不做交互询问。

## 工作流（每次任务）

0. 读 `references/cf-server-bootstrap.md`（服务发现/自动拉起/安装引导契约）与 `references/per-segment-api.md`（每段不同 API、bool 开关识别、LoRA 分类与关闭规则）。两者都是执行前必读。**执行引擎是 Tela 时**，把前者换成 `references/tela-engine.md`（Tela 没有工作流可分析，也不做一段一 API 分析）；不要复制任何 build-config 示例，配置由 `python scripts/h3av.py config generate <工程> --write` 从工程事实生成。
1. 读工作流（分析+映射）+ 分段计划（segment-plan / cuts_manifest.json）+ 模型目录
   （`references/model-profiles/catalog.json`）；先按 `references/model-selection-policy.md`
   为每个 Job 写出 `task/model-plan.json`，再决定本段模板与参数。
2. 写工程事实（段清单、提示词、reference-map、音频、ComfyUI 工作流分析结果），再运行 `config generate`；
   生成器写 `task/build-config.json` 与 `task/build-config.source.json`（schema：`schemas/build-config.schema.json`；
   契约见 `references/build-config.md`）。下面的结构是它落成的 `project.json`（schema：`schemas/project.schema.json`）：

```json
{
  "mode": "dance",
  "server": "http://127.0.0.1:8188",
  "video_workflow": "workflow.api.json",
  "video_map": {"prompt": {"node": "238", "field": "value"},
                "seed": {"node": "129", "field": "noise_seed"},
                "seconds": {"node": "227", "field": "value",
                            "source": "seconds", "transform": "seconds_to_frames_17k5"},
                "image_input": {"node": "136", "field": "ref_image_{i}",
                                "placeholder_field": "ref_image_{i}"},
                "video_output": {"node": "148"}},
  "defaults": {"seed": 336, "fps": 24},
  "scenes": [{"id": "seg01", "prompt": "<完整 H3 提示词>", "seconds": 12.5,
              "ref_files": ["input/picture/a.jpg"], "audio_file": "cuts/seg01.mp3",
              "file": "segments/seg01.mp4"}]
}
```

3. 任务目录里与执行有关的只有 `run_all.py` + `task/build.py`（模板）+ `task/build-config.json` + `project.json`（+ 素材）。用户执行
   `python run_all.py`；断点续跑重跑同一条命令。

## Runner 能力边界（引用 `runner/run_all.py` 实际实现）

- 服务发现：CLI > `COMFYUI_BASE_URL` > `project.json.server` > `execution-policy.json` > 本机探测 > 交互。
- 映射：`{node, field}` 只改值不动拓扑；`{i}` 占位符多槽逐位注入；单槽多图直接报错。
  多图按语义绑槽用 `image_input_slots: [{node, field, match}]`，`match` 写完整文件名（精确比，
  不按 `ref_files` 顺序）；多 guide 用 `video_input_slots: [{node, field, rate_field, width_field,
  height_field, cap_field}]` 逐槽写 CF 的 `VHS_LoadVideo`，并配 `guide_link: {node, field:
  "ref_videos.ref_video_{i}"}` 只接有素材的槽（空槽不摘链会 `video=""` 解码失败）。
  CF 的普通连续性不再用 `chain_input` 把上一段末帧自动写进 AddGuide。需要上一段身体状态时，
  用 `runtime_refs` 显式截 `start` / `end` / `seconds`，作为本段普通 `<Picture N>` 软参考；
  自动 `chain_last_frame` / `tail_frame_chain` 禁用。普通参考是软约束，不保证支撑脚/手位精确复现。
  ComfyUI 只有 >15 秒同一不中断镜头才显式 `addguide: true`，并把前段视频送进 `video_input` 的 VHS_LoadVideo 链；
  Tela 不支持 AddGuide，自动 `chain_last_frame` 已废弃；Tela 超过 `single_pass` 27.125 秒的同一不中断镜头走同一 Job 的 `windowed_long_video`。参考视频默认只送 1 条（多条直接报错；显式 `guide_mode: "concat"` 且合计 ≤12 s 才拼）；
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

- `task/build.py` 从 `templates/build.py` 原样复制，禁止手改；AI 写 `task/model-plan.json` + `task/build-config.json`。字段、段来源、规则与占位符见 `references/build-config.md`。
- 构建把 Runner 的提交前预检提前到构建期（映射、参考图槽、文件存在性、时长、能力取值），并补上 Runner 会静默放过的情况（不存在的参考图槽）；全部通过才写文件，末尾调用 `tools/final_format.py` 做输出格式检查（不再调用不存在的 `tools/gate.py check`）。
- 加节点、补连线一类的工作流定制不进构建：由 AI 直接编辑 API 文件后落盘，配置里只声明 `file` 与 `expect_output`；构建只做复制、`remove_nodes`、`set_inputs`。
- 只跑某几段用 `variants` 另存工程文件，运行 `python run_all.py --config <file>`；启动入口会把参数透传给 Runner。
- `workflows[].source` 支持 `skillpack://<仓库相对路径>`（如 `skillpack://templates/tela/tela-video-ref2va.json`），直接引用包内模板，配置里因此不带任何机器路径；解析不到就构建失败。Tela 路线统一用 `skillpack://` 引用，但模板要按 `generation_strategy.mode` / `job.h3_mode` 选 `ref2va` / `i2va` / `l2va` / `fl2va`，不能一律写 `ref2va`。
- 实测：13 段短剧与 11 段舞蹈（首段加续接）两个真实任务的 `project.json` 均已用「模板加配置」逐键复现；动作迁移与资产生图路径有测试覆盖、未经完整实跑。Tela 路线（三份示例经构建模板落盘）有测试覆盖，**未经真机实跑**。


