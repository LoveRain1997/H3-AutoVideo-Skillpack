---
name: python-script-generator
description: Per-task execution uses the single fixed Runner run_all.py (config-driven). The AI only produces project.json (mode/assets/scenes/workflow maps); it never writes HTTP logic, never rewrites polling, and never invents mappings.
---

# Python Script Generator（统一包 · Rev0.2 契约对齐）

## 铁律（2026-12-02 审核修订）

1. **唯一执行入口 = `runner/run_all.py`**（固定、配置驱动、标准库）。
   不存在 `run_cf.py`、`runner/cf_client.py`、`runner/build_run_cf.py`——那是
   H3-Dance 包的旧架构；本包**不使用**，文档与示例一律指向 `run_all.py`。
2. AI 的产物只有 `project.json`（意图/资产/段/两份工作流映射）——映射字段必须
   经 cf-workflow-analyzer/workflow-adapter 沿连线验证；确认不了就留空让 Runner 报错。
3. 前置条件：目标工作流（API 格式）存在可用输出链；**缺失时阶段 1 阻断并给修复
   建议，而不是写 graph_patches 期待 Runner 偷偷补图**——Runner 不在执行时改图
   （P0-03 定案：分析可以给出修复建议文字，但执行图永远以用户重导出的 API JSON 为准）。
4. 借鉴本仓现有脚本风格（标准库、诚实失败、不静默兜底）。
5. **CF 服务生命周期统一按三段式**（2026-12-03 定案，见
   `references/cf-server-bootstrap.md`）：① 先检查服务是否在线；② 没启动就扫描本机
   CF 安装并以纯 server 模式（`--disable-auto-launch`，无界面/无黑窗）自动拉起；
   ③ 仍不行**明确提示用户手动启动**（给可执行命令 + 安装/API 导出引导），绝不静默 fail。
   生成脚本必须包含目录扫描、无窗口拉起、安装引导三件套；禁止让用户自己猜怎么起 CF。

## 工作流（每次任务）

0. 读 `references/cf-server-bootstrap.md`（服务发现/自动拉起/安装引导契约）与 `references/per-segment-api.md`（每段不同 API、bool 开关识别、LoRA 分类与关闭规则）。两者都是执行前必读。
1. 读工作流（分析+映射）+ 分段计划（segment-plan / cuts_manifest.json）。
2. 产出 `project.json`（schema：`schemas/project.schema.json`）：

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

3. 任务目录最终只有 `run_all.py` + `project.json`（+ 素材）。用户执行
   `python run_all.py`；断点续跑重跑同一条命令。

## Runner 能力边界（引用 `runner/run_all.py` 实际实现）

- 服务发现：CLI > `COMFYUI_BASE_URL` > `project.json.server` > `execution-policy.json` > 本机探测 > 交互。
- 映射：`{node, field}` 只改值不动拓扑；`{i}` 占位符多槽逐位注入；单槽多图直接报错。
- 视频段产物只接受 `videos`（gif 需显式 `allow_gif_outputs`；绝不回退 images）；
  下载后有 ffprobe 可解码校验。
- 指纹含工作流哈希+映射哈希+参数+本段参考图/音频内容哈希。
- 状态：intent→submitted→completed；failed 默认不自动重投（`--retry-failed`）；
  状态文件损坏 fail closed。
- 音频注入走 `execution-policy.comfy_input_dir`（**仅支持本机 CF**；远端 CF 无
  共享目录时明确报错，不假装支持）。
