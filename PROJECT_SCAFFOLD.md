# PROJECT_SCAFFOLD —— 项目骨架与文件命名（固化，禁止即兴发挥）

> 每个任务的标准目录结构、文件名、脚本模板全部在此固化。P1 建目录时**一次性**按本骨架建全；此后任何阶段不得发明新文件名/新目录。教训：`_boot_server.py` 事件、构建脚本叫 `build_v3.py` 还是 `build.py` 摇摆、日志名随口起——全是随机性浪费。

## 1. 任务目录名

格式：`<主题>_<变体>` 全小写下划线，如 `h3_dance_duo_v3`。P0 定名后不再改；重开版本递增 `_vN`，禁止覆盖旧任务目录。

## 2. 固定目录树（P1 一次建全）

```
<task>/
├── reference/                 # 参考图（保留用户原文件名，禁止重命名）
├── segments/
│   ├── audio/                 # 音频切片 s01.mp3 … sNN.mp3（build.py 从 task/ 拷入）
│   └── S01.mp4 … SNN.mp4      # 段产物（Runner 写，禁止手放）
├── prompts/
│   └── seg01.md … segNN.md    # 每段提示词，必须含 "## H3 BODY (English only)" 分隔标记
├── task/
│   ├── cuts_manifest.json     # 切段清单（id/start_s/end_s/file/section/lead/outfit）
│   ├── generate_design.py     # 分段设计表（动作链/异步/对口配置）
│   ├── build.py               # 唯一构建脚本（历史任务叫 build_v3.py 的不再改名，新任务一律 build.py）
│   └── api-analysis.md        # 工作流分析（P2 产物）
├── workflow_first.api.json    # 首段 API（build.py 产物，禁止手编）
├── workflow_cont.api.json     # 续接 API（单链任务可省）
├── workflow.api.json          # = first 的兼容别名（build.py 产物）
├── project.json               # Runner 工程（build.py 产物，改任何东西都走 build.py 重跑）
├── execution-policy.json      # comfy_input_dir 等（build.py 产物）
├── run_all.py                 # Runner，从 skill 的 runner/run_all.py 原样复制（禁止手改）
├── start_gen.ps1              # 一键启动逻辑（从 templates/ 复制）
├── extra_model_paths.yaml     # 任务内模型搜索路径（从 templates/ 复制，指向本机模型实际目录）
├── 一键启动.bat               # 用户双击入口（从 templates/ 复制，内容纯 ASCII）
├── run.log                    # Runner 追加日志（固定名，禁止新造日志名）
├── cf-server.log              # ComfyUI 服务日志（固定名）
├── .run_state.json            # Runner 状态机（自动生成，清理时删除即可重跑）
└── 全部提示词合并.md          # 交付用合并文件（固定名，段间 --- 分隔）
```

## 3. 固定命名规则

| 对象 | 规则 | 例 |
|---|---|---|
| 段 ID | `S` + 两位序号 | S01、S11 |
| 段提示词 | `seg` + 两位序号 + `.md` | seg01.md |
| 音频切片 | 小写 `s` + 两位序号 + `.mp3` | s01.mp3 |
| 段视频产物 | 段 ID + `.mp4` | S01.mp4 |
| 图槽 | `reference/` 下原文件名 | 璃月夜色中的双姝 cosplay.png |
| Runner 日志 | `run.log`（追加） | — |
| 服务日志 | `cf-server.log`（覆盖） | — |
| Runner 状态 | `.run_state.json` | — |

- **video_map 字段名固定**：`prompt/seconds/audio_input/video_output/video_input`，与 Runner 契约一致，不得改名。
- **project.json 铁律**：它是产物不是源文件。改提示词→改 `prompts/segNN.md`；改分段→改 `cuts_manifest.json`；改图槽/音频→改 `build.py`；然后重跑 `python task/build.py`。禁止直接编辑 project.json。
- **禁止再造一次性脚本**（`_boot_server.py` 教训）：启动一律用一键脚本；agent 代跑等价命令见 `cf-server-bootstrap.md`。

## 4. 一键启动脚本（服务生命周期绑定窗口）

来源：本包 `templates/`（`start_gen.ps1`、`一键启动.bat`），已验证可直接复制。唯一允许的本地化修改：`execution-policy.json` 里的 `comfy_input_dir`（脚本内默认 `E:/Comfy-Desktop/ComfyUI-Shared/input|output`）。

- **不设单独停止脚本**（用户明确要求，2026-12-04）：服务与 Runner 都绑在启动窗口上——**关窗或 Ctrl+C 即全部停止**。
- `一键启动.bat`（入口壳，内容纯 ASCII）→ `start_gen.ps1` 严格照搬 `cf-server-bootstrap.md` 三段式的输出风格：清代理 → 用 `-NoNewWindow` 把**纯 server 模式**（`main.py --disable-auto-launch`，即"cf serve 模式"，不弹 UI）挂到当前控制台拉起，打印 `ComfyUI pid=...`，日志→`cf-server.log` → 轮询 `/system_stats`，打印 `SERVER READY after ~Ns` → 前台跑 `run_all.py --silent`（实时打印时间戳进度，已完段自动跳过）→ 结束打印 `runner exit=N` 并 `taskkill /T` 收掉自己拉起的服务。不要自创"在线复用/倒计时/finally"等变体（用户明确嫌弃）。
- 关窗/Ctrl+C 即全停；唯一例外：服务是别人拉起的时候，才手动走停止契约（`POST /interrupt` + `POST /queue {"clear":true}`）。
- **模型搜索路径必须任务内自带**（教训：2026-12-04 ComfyUI 全局 `extra_model_paths.yaml` 指向空目录，导致 POST /prompt 400 `value_not_in_list`，所有模型列表为空）：复制 `templates/extra_model_paths.yaml` 到任务根，按本机实际模型目录改 `base_path`，启动参数加 `--extra-model-paths-config <任务内yaml>`。**禁止依赖全局配置**。启动前可查 `/object_info/VAELoader` 等确认目标模型在列表里。
- 禁止 VBScript；禁止把服务改成隐藏窗口/独立进程（那会导致用户看不到状态、也无法关窗全停）。

## 5. 回复输出模板（减少输出随机性）

- 每轮涉及生成时，末尾固定附「当前 API 与模型」块：工作流文件名 + UNET/LoRA/CLIP/VAE 文件名。
- 检查/汇报用固定表头：✅ 符合项 / ❌ 问题 / ⚠️ 建议，问题带段号与引用原文。
- 进度播报只看两处：`run.log` 尾部、`/queue` 的 running/pending 计数。
