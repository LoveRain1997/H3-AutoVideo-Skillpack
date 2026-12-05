# CF 服务生命周期：三段式发现 + 纯 server 模式自动拉起

适用范围：所有需要 ComfyUI HTTP 服务的单文件生成脚本（MV / 舞蹈 / 短剧 / 动作迁移）。
来源：2026-12-03 实测定案；官方文档确认 ComfyUI 默认即 HTTP server，
`--disable-auto-launch` 只阻止弹浏览器，**不启动任何 GUI**，是真正的纯 server 模式。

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
- 第 3 步必须给出可执行命令：`python main.py --disable-auto-launch --port 8188`。
- 绝不假装成功：health 不通过就是不通过，不返回未验证的地址。

## 二、纯 server 模式拉起（官方参数）

```python
cmd = [python_exe, main_py, "--disable-auto-launch", "--port", str(port)]
creation = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
subprocess.Popen(cmd, cwd=cf_dir, stdout=log_file, stderr=subprocess.STDOUT,
                 stdin=subprocess.DEVNULL, creationflags=creation, close_fds=True)
# 轮询：ComfyClient(url).health() → GET /system_stats，每 2s 一次，至多 240s
```

- **无黑窗**：Windows 用 `CREATE_NO_WINDOW | DETACHED_PROCESS`（禁止用 VBScript 启动脚本）。
- **日志**：重定向到任务目录 `cf-server.log`，启动失败可查。
- **端口**：从 `--base-url` 尾段或 `COMFYUI_PORT` 取，默认 8188。
- **参数**：`--cf-dir` 显式指定安装目录；`--no-auto-start` 关闭自动拉起（只连在线服务）。

## 三、目录扫描（候选优先级）

`_candidate_cf_dirs(explicit)`：

1. `--cf-dir` 显式路径
2. 环境变量 `COMFYUI_DIR` / `COMFYUI_PATH`
3. 盘符根扫描：`D:\ComfyUI`、`D:\ComfyUI_windows_portable`、`D:\ComfyUI_windows_portable_nvidia`、
   `D:\ComfyExe\ComfyUI`（C:/E: 同理），以及便携版里层 `...\ComfyUI\ComfyUI`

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
>
> 该文件含 6 个插件 + 6 个模型的准确下载地址、随包默认工作流路径（`templates/minimax-h3-default-workflow/`）与 Export (API) 的正确步骤。用户说"我不会装/第一次用/没有环境"时同样触发。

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
