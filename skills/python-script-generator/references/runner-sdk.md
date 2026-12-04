# Runner SDK 参考（历史文档，已废弃）

> ⚠️ **本文件描述的 `cf_client.py` / `build_run_cf()` / `run_cf.py` 均已废弃**。
> 唯一执行入口是 `runner/run_all.py`（见 `skills/python-script-generator/SKILL.md`），
> 配置由 `task/build.py` 生成 `project.json`。本文件仅为历史归档，**禁止据此生成脚本**。

固定执行层 API。生成器只消费这些接口，不重写实现。

## analyze_workflow(api, name="detected_workflow") -> dict
启发式 + 连接验证的分析（与 cf-workflow-analyzer 的产出对齐）：
- 识别 image/audio/prompt/seed/duration/resolution（available + node_id + field +
  consumer_path 证据链）；
- 输出识别：输出类在场 → available；只有解码终端 → `missing_reason` + `fix_hint`；
- 返回 `workflow/inputs/parameters/outputs/execution/graph_patches/warnings`。

## apply_patches(api, patches) -> dict
确定性补图：`set_input` / `add_node` / `connect` / `del_node`。analysis 里声明的
graph_patches 在每次构造段图时执行。

## ComfyClient(base_url, timeout=30, generate_timeout=3600)
- `upload_file(path) -> 服务器文件名`（multipart，overwrite=true，图/音频通用）
- `submit(api) -> prompt_id`（node_errors 非空 → RuntimeError 原样透出）
- `history(pid) -> None|entry`；`wait(pid, poll_s=2) -> entry`
- `pick_output(entry) -> (键, {filename, subfolder, type})`（videos/gifs/images/audio 顺序）
- `download(item, dst) -> Path`
- `validate_classes(api) -> 缺失类列表`（可选自查，非强制）

## SegmentRunner(**config)
见 SKILL.md 的 config 结构。`run(only=None)`：
1. 预检 analysis（输出不可用/blocked → 拒绝提交）；
2. 逐段：上传 → 构段图（patches + 映射）→ fingerprint → 幂等判定 → 提交 →
   wait → pick_output → download → state 落盘；
3. `concat=True` 时 ffmpeg 合并（-f concat，需 PATH 有 ffmpeg）。

## build_run_cf(analysis_path, segments_path, server, workflow_path, out_dir, task_name, concat) -> run_cf.py 路径
读 analysis + 段 manifest → 嵌入 config 的薄入口 + 拷贝 runner SDK 到任务目录。
段 manifest 兼容 cuts_manifest.json（id/h3_prompt/audio_file/duration）。

## CLI
```
python cf_client.py analyze <api.json> [--out analysis.json] [--name x]
python cf_client.py gen --analysis a.json [--segments m.json] --server URL --workflow w.json --out-dir D [--task-name n] [--concat]
python cf_client.py run --config run_cf.config.json [--only seg01 seg02]
```
