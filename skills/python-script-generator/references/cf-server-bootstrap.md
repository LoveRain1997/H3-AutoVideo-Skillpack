# CF 服务生命周期：三段式发现 + 纯 server 模式自动拉起

适用范围：所有需要 ComfyUI HTTP 服务的单文件生成脚本（MV / 舞蹈 / 短剧 / 动作迁移）。
ComfyUI 默认即 HTTP server，
`--disable-auto-launch` 只阻止弹浏览器，**不启动任何 GUI**，是真正的纯 server 模式。
推荐启动参数固定带上 `--high-ram --disable-fast-disk`：让模型常驻内存并关闭高速磁盘缓存，避免每个 prompt 重新 staging 大模型。本机实测冷启首张约 126 秒、热态约 56 秒（旧默认约 145–172 秒/张）；内存不足出现 OOM 时去掉 `--high-ram`，保留 `--disable-fast-disk`。

> **执行引擎是 Tela 时不适用本文**：Tela 没有 ComfyUI 式的目录扫描、venv 选择与交互式服务发现，也不做「在线复用」。对应规则见同目录 `tela-engine.md` 第 7 节与文末「六、Tela 引擎的对应做法」。

## 一、三段式服务发现（顺序固定，不许跳步）

```
1. 检查在线  → 候选：--base-url > COMFYUI_BASE_URL > 默认 127.0.0.1:8188
                逐个 GET /system_stats（3s 超时）；唯一命中直接返回，多个命中要求 --base-url
2. 没启动    → 扫描本机 ComfyUI 安装目录，找到含 main.py 的那一层，
                以 server 模式无窗口后台拉起，轮询 health 直到就绪（默认 240s）
3. 仍不行    → 明确提示用户手动启动（给出命令），附安装引导；
                交互模式允许用户输入地址重试，非交互直接报错退出
```

**关键行为约束**：
- 自动拉起失败**不得直接 fail 退出**，必须落到第 3 步提示用户（用户要的是"提示启动"，不是静默失败）。
- 第 3 步必须给出可执行命令：`python main.py --disable-auto-launch --port 8188 --high-ram --disable-fast-disk`。
- 绝不假装成功：health 不通过就是不通过，不返回未验证的地址。

## 二、纯 server 模式拉起（官方参数）

```python
cmd = [python_exe, main_py, "--disable-auto-launch", "--port", str(port),
       "--high-ram", "--disable-fast-disk"]
creation = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
subprocess.Popen(cmd, cwd=cf_dir, stdout=log_file, stderr=subprocess.STDOUT,
                 stdin=subprocess.DEVNULL, creationflags=creation, close_fds=True)
# 轮询：ComfyClient(url).health() → GET /system_stats，每 2s 一次，至多 240s
```

- **无黑窗**：Windows 用 `CREATE_NO_WINDOW | DETACHED_PROCESS`（禁止用 VBScript 启动脚本）。
- **日志**：重定向到任务目录 `cf-server.log`，启动失败可查。
- **启动环境**：子进程环境必须设 `PYTHONIOENCODING=utf-8`、`PYTHONUTF8=1`、`PYTHONUNBUFFERED=1`，并移除 `HTTP(S)_PROXY` 等代理变量（启动器同款三件套）。实测：ComfyUI 日志含 emoji（📊），不带 UTF-8 时重定向 stdout 在首个 emoji 上抛 `UnicodeEncodeError: 'gbk' codec`，进程秒死且无 health。
- **端口**：从 `--base-url` 尾段或 `COMFYUI_PORT` 取，默认 8188。
- **参数**：`--cf-dir` 显式指定安装目录；`--no-auto-start` 关闭自动拉起（只连在线服务）。

## 三、目录扫描（标准识别顺序，不写死任何本机/用户名路径——本包分发给其他用户）

`_candidate_cf_dirs(explicit)`：

1. `--cf-dir` 显式路径
2. 环境变量 `COMFYUI_DIR` / `COMFYUI_PATH`
3. ComfyUI Desktop 官方配置：`%APPDATA%\ComfyUI\config.json` 的 `basePath`（Desktop 版把安装根写在这里；补探 `basePath\ComfyUI` 一层）
4. ComfyUI Desktop 构建目录：`%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Installs\*`（旧版 `%USERPROFILE%\ComfyUI-Installs\*`）下逐个构建（含里层 `ComfyUI`）
5. 通用盘根约定（C–G 各盘，不带用户名）：`\ComfyUI`、`\ComfyUI_windows_portable`、`\ComfyUI_windows_portable_nvidia`，加 `%USERPROFILE%\ComfyUI`；便携版里层 `...\ComfyUI\ComfyUI`
6. 兜底：限定递归扫描 `%LOCALAPPDATA%\Comfy-Desktop` 与 `%USERPROFILE%`（`main.py` 且路径含 ComfyUI）；全失败 → 落到第 3 步让用户给路径或设 `COMFYUI_DIR`
7. 若用户装有 comfy-cli，`comfy which` 的 workspace 也是合法候选（有则采用）

`find_cf_dir()` = 第一个含 `main.py` 的候选目录。

`_cf_python(cf_dir)` = 便携版 `..\python_embeded\python.exe` > `python_embeded\python.exe` >
`runtime\python\python.exe` > venv > `sys.executable`（系统 Python）。

## 四、未安装时的引导模板（`CF_INSTALL_HINT`）

> **强制触发**：检测到本机没有 ComfyUI（扫描不到 `main.py`）、或端口 8188 不可达且无安装目录、或工作流报缺节点/缺模型时，**必须先读 `COMFYUI_SETUP_GUIDE.md`**，按其中的"自动安装"流程引导用户——**禁止**只丢一句"请自行安装 ComfyUI"或只给 GitHub 首页。
>
> **安装确认门（设计级，不可跳过）**：
> 1. 先跑 `python tools/setup_comfyui.py plan --gpu nvidia --mirror-hf --out plan.json`（只读扫描，出缺失清单与总大小）。
> 2. 把 plan 给用户过目，**明确问："是否安装这些（约 XX GB）？"** 等用户明确回答。
> 3. 用户说"装/是/开始"后，才跑 `apply --plan plan.json --confirmed`。**没有用户确认就执行 apply = 违规**；`--confirmed` 标记只能由用户授权后加，AI 不得自行加。
> 4. 用户拒绝或没回答 → 停在那里，不下载、不安装。

**模型在场核对**：文件存在性检查会被 `extra_model_paths.yaml` 指向空目录骗过（检查工具报「All present」，运行实例 `object_info` 却全部缺失）。权威核对 = 服务健康后查 `object_info` 逐类比对，字段映射：`UNETLoader→unet_name`、`CLIPLoader→clip_name`、`VAELoader→vae_name`、LoRA 在 `LoraLoader(ModelOnly)→lora_name` 的并集；缺任何一项 → 走本节安装引导。任务级 `extra_model_paths.yaml` + `--extra-model-paths-config` 是接模型根的标准方式（见舞蹈任务模式），不要改全局 yaml。
>
> 该文件含 6 个插件 + 6 个模型的准确下载地址、随包默认工作流路径（`templates/drama-default-workflow/`）与 Export (API) 的正确步骤。用户说"我不会装/第一次用/没有环境"时同样触发。

引导时按用户当前状态从对应步骤切入（不要每次都从第 0 步重讲）：

1. **完全没装** → 教程第 1 步（按显卡选包、解压、启动）+ 第 2 步（插件）+ 第 3 步（模型）。
2. **装了但缺节点** → 教程第 2 步表格逐个对照（尤其 `comfyui-minimax-h3-audio-T8`，它带 `taeh3` 与续接节点）。
3. **缺模型** → 教程第 3 步表格（注意两个 VAE 必须都下）。
4. **工作流格式不对** → 教程第 4 步（Export **(API)**，不是 Export；或直接复制随包 API 工作流）。
5. **让脚本找到** → `--cf-dir` / `COMFYUI_DIR` / 放到常见位置 / 自己先启动。

不论从哪步切入，结尾都要说明随包有可直接 `--check` 的默认工作流，降低用户门槛。

## 五、UX 检查清单（生成脚本时逐条对照）

- [ ] 用户没装 CF：脚本打印的是**可执行的四步引导**，不是一句"服务不可达"。
- [ ] 用户装了但没启动：脚本**自动拉起**，不需要用户手动开 CF。
- [ ] 拉起失败：脚本**提示手动启动命令**并保留安装引导，不是静默 fail。
- [ ] 已有 CF 在跑：脚本**直接连接**，不重复拉起。
- [ ] 全程无黑窗、无 GUI、不弹浏览器。
- [ ] 日志落到 `cf-server.log`，排障有据。

## 六、Tela 引擎的对应做法（`engine: "tela"`）

同一个问题的 Tela 答案，精神一致（诚实、不静默失败、日志落任务目录），做法不同：

| | ComfyUI | Tela |
|---|---|---|
| 怎么找到可执行文件 | 扫描本机含 `main.py` 的目录（本文第三节） | 不扫描：`execution-policy.json.tela_bin` > `TELA_BIN` > `PATH`；找不到就报错并指向 `TELA_SETUP_GUIDE.md` |
| 没装时怎么引导 | `COMFYUI_SETUP_GUIDE.md` + `tools/setup_comfyui.py`（确认后可自动安装） | `TELA_SETUP_GUIDE.md` + 只读探针 `tools/tela_env.py check`（出清单，用户确认后手动下载，不自动安装） |
| 服务怎么起 | 任务目录的 `start_gen.ps1` 拉起 `main.py --server` | 同一个 `start_gen.ps1` 的 Tela 分支拉起 `tela serve --listen <host:port>`；或 `tela_transport=cli` 不起服务 |
| 在线服务 | 逐个探测 `/system_stats`，多个命中要求 `--base-url` | 不探测：按固定优先级取一个地址；连不上直接报错 |
| 地址 | `--base-url` > `COMFYUI_BASE_URL` > `project.server` > 策略 > 8188 探测 > 交互 | `--base-url` > `TELA_BASE_URL` > `project.server` > 策略 > `127.0.0.1:8791` |
| 没起来时 | 落到第 3 步提示手动启动 | 启动器打印 `SERVER FAILED` 并指向 `tela-server.log`；Runner 直接报错 |
| 模型是否就位 | 服务健康后查 `object_info` 逐类比对 | Runner 启动时查 `/v1/models`（cli 通道读 `tela doctor --json`），缺什么列什么 |
| 日志 | `cf-server.log` | `tela-server.log` |
| 停止 | `/interrupt` + `/queue {"clear":true}` | 删除排队任务（`DELETE /v1/videos/{id}`，进行中的删不掉）+ 关启动窗口 |

**引擎选谁（启动器问一次，默认 ComfyUI）**：启动器按 `--engine`（命令行）> `project.json` 的 `engine` > 交互问一次的顺序定引擎；问句固定为 `引擎：[1] ComfyUI   [2] Tela`，**回车 = 默认**（`project.json` 声明了 `engine` 就用它，没声明就是 ComfyUI）。`--silent` / `--no-interactive` 不问，直接用 `project.json` 的 `engine`（缺省 ComfyUI）。选定的引擎以 `--engine <engine>` 交给 Runner——**启动器是引擎的唯一决定方**，Runner 不再自己从 `project.json` 猜；工程声明与实际选择不一致时启动器先打一行「警告」。读 `project.json` / `execution-policy.json` 必须带 `-Encoding UTF8`（PS 5.1 按 ANSI 读会把含中文的 JSON 读坏，`engine` 会被静默忽略）。

要手动给用户一条启动命令时，Tela 的等价写法是：`tela serve --listen 127.0.0.1:8791 --models <模型目录>`（`--models` 在模型目录不是 `~/.tela/models` 时才需要），并在 `execution-policy.json` 里设 `tela_autostart: false`。
