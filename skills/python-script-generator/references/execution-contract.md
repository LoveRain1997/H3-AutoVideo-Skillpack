# 统一构建与执行 — execution-contract

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。历史示例仅说明结构；现行引擎锁、能力决策及编译回执优先，旧备用模板不能授权切换引擎。


# Python Script Generator（统一包 · 合同对齐；版本以 VERSION.json 为准）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

## 铁律（2026-12-02 审核修订）

1. **唯一执行入口 = `runner/run_all.py`**（固定、配置驱动、标准库）。
   不存在 `run_cf.py`、`runner/cf_client.py`、`runner/build_run_cf.py`——那是
   H3-Dance 包的旧架构；本包**不使用**，文档与示例一律指向 `run_all.py`。
2. AI 的产物是**工程事实**（段清单、提示词、`reference-map`、音频、ComfyUI 工作流分析结果）
   与 `task/model-plan.json`——`model-plan` 回答“每段用哪条模型路线（Ref2VA / FL2VA / Tela 专用 pi-H3、
   checkpoint、Adapter、LoRA、采样）与为什么”。`task/build-config.json` **只能**由
   `python scripts/h3av.py config generate <工程> --write` 从工程事实生成，禁止手写、禁止手改、
   禁止复制示例或测试夹具。`project.json` 由构建模板 `templates/build.py` 生成，禁止手编，
   也禁止自造或手改 `task/build.py`。ComfyUI 路线的映射字段必须经
   cf-workflow-analyzer/workflow-adapter 沿连线验证后，作为事实交给生成器；确认不了就留空让
   Runner 报错。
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

0. 读 `references/cf-server-bootstrap.md`（服务发现/自动拉起/安装引导合同）与 `references/per-segment-api.md`（每段不同 API、bool 开关识别、LoRA 分类与关闭规则）。两者都是执行前必读。**执行引擎是 Tela 时**，把前者换成 `references/tela-engine.md`（Tela 没有工作流可分析，也不做一段一 API 分析）；不要复制任何 build-config 示例，配置由 `python scripts/h3av.py config generate <工程> --write` 从工程事实生成。
1. 读工作流（分析+映射）+ 分段计划（segment-plan / cuts_manifest.json）+ 模型目录
   （`references/model-profiles/catalog.json`）；先按 `references/model-selection-policy.md`
   为每个 Job 写出 `task/model-plan.json`，再决定本段模板与参数。
2. 写工程事实（段清单、提示词、reference-map、音频、ComfyUI 工作流分析结果），再运行 `config generate`；
   生成器写 `task/build-config.json` 与 `task/build-config.source.json`（schema：`schemas/build-config.schema.json`；
   合同见 `references/build-config.md`）。下面的结构是它落成的 `project.json`（schema：`schemas/project.schema.json`）：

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

