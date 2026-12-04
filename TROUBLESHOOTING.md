# 排障手册：本包执行链路的真实踩坑与固化对策

> 来源：2026-12-04 h3_dance_duo_v3 从零到启动的完整排障过程。每一条都是真实失败→定位→修复的闭环，按"现象 / 根因 / 固化对策"记录。遇到同类症状先查这里，**禁止翻历史会话找命令**。

## 一、启动脚本类

### 1. 一键脚本看不到进度、还要单独停止脚本
- **现象**：隐藏窗口拉起服务 + `--silent` 跑 Runner → 窗口空白，停止要靠另一个脚本。
- **根因**：自创的"复用/隐藏/finally"变体偏离了已验证的三段式；用户要求服务生命周期绑定启动窗口。
- **对策**：`start_gen.ps1` 用 `-NoNewWindow` 把服务挂当前控制台（关窗/Ctrl+C 全停），打印 `ComfyUI pid=…` → `SERVER READY after ~Ns` → Runner 实时进度 → `runner exit=N`；**不设停止脚本**。见 `PROJECT_SCAFFOLD.md §4`。

### 2. `在设置字符串格式时出错：输入字符串的格式不正确`
- **现象**：等待服务就绪时 PS 抛 FormatError，脚本中断。
- **根因**：`{0,3:s}` 不是 PowerShell 5.1 的合法格式符（TimeSpan 格式化写法）。
- **对策**：用 `{0,3}s` + 整数秒；所有 ps1 写入后必须做 `[PSParser]::Tokenize` 语法校验（本包模板已校验通过）。

### 3. `SERVER FAILED` + `UnicodeEncodeError: 'gbk' codec can't encode character '\U0001f4ca'`
- **现象**：服务起了又崩，日志里 GBK 编码错误。
- **根因**：ComfyUI 启动日志含 emoji（📊），`cmd` 重定向到文件时按 GBK 编码，Python 抛异常终止。bash 环境天然 UTF-8 所以之前没暴露。
- **对策**：启动脚本必须设 `PYTHONIOENCODING=utf-8` + `PYTHONUTF8=1`。已固化进模板。

### 4. ComfyUI 目录硬编码导致换机/换路径就失效
- **现象**：脚本写死 `E:\comfycache\ComfyUI\ComfyUI`，之前 v2 能跑是因为恰好装在那里。
- **根因**：没按 `cf-server-bootstrap.md §3` 的扫描契约实现。
- **对策**：模板 `start_gen.ps1` 的 `Find-ComfyDir` 按契约扫描——`COMFYUI_DIR` 环境变量 → 各盘已知候选 → 有限递归 fallback；Python 解释器按 embedded > venv > system 顺序发现；input/output 从 `execution-policy.json` 读（环境变量可覆盖）。**禁止硬编码安装路径**。
- PS 5.1 注意：`$drv:` 要写 `${drv}:`（否则被解析成变量作用域）；`Get-ChildItem` 没有 `-Depth` 参数，递归要限定根目录。

### 5. `--silent` 用在用户双击脚本上
- **现象**：静默是 AI 专用模式，误用到用户入口导致无交互反馈。
- **对策**：模板脚本用 `python run_all.py --base-url $base`（无 `--silent`）；显式 `--base-url` 已消除服务发现的交互等待，不会卡住。`--silent` 仅 agent 代跑时用。见 `FIXED_PIPELINE.md P5`。

## 二、模型加载类

### 6. `POST /prompt` HTTP 400：`value_not_in_list`（所有模型列表为空）
- **现象**：UNET/CLIP/VAE 全部报 `not in []` 或 `not in ['pixel_space']`，Runner 立即中止。
- **根因**：全局 `extra_model_paths.yaml` 指向 `D:/ComfyExe/workbench/models`（该目录后来被清空），模型实际在 `E:/Users/Administrator/Documents/ComfyUI/models`。之前能跑是因为旧目录当时有模型。
- **对策**：任务内自带 `extra_model_paths.yaml`（模板提供，按本机实际目录改 `base_path`），启动加 `--extra-model-paths-config <任务内yaml>`，**禁止依赖全局配置**。启动后可查 `/object_info/VAELoader` 等确认目标模型在列表里。见 `PROJECT_SCAFFOLD.md §4`。

## 三、Runner 状态机类

### 7. `ERROR scene:S01 上次在记录 prompt_id 前中断——进入 unknown，禁止重复提交`
- **现象**：失败重跑卡在状态机，拒绝提交；清了视频还是卡。
- **根因**：`.run_state.json` 被多次中断污染——S01 卡 `intent`（HTTP 400 那次留下）、S02/S03 标 completed 但产物早被删、S04 卡 `submitted`。
- **对策**：确认 `segments/` 无产物后删除 `.run_state.json`（或备份移走）即全新重跑。种子：**全新生成 = 状态文件清空 + 段产物清空 + 当次旧输出清空**，三者缺一不可。见 `FIXED_PIPELINE.md P7`。

## 四、提示词与素材类（速记，详见各分 skill）

- **图槽语义错位**：`<Picture N>` 的文字必须与该槽实际文件一致；coated 段写"清凉图=外套 look"导致服装错乱 → P3 强制图槽语义自检。
- **LEFT/RIGHT 当身份锁**：转身/拥抱后屏幕位置变化会触发身份互换 → 用"初始位于参考图左/右侧的表演者"作永久身份标签。
- **固定全身一镜到底 vs 特写对口冲突**：拆成"全身主镜头 + 唱句独立切镜特写"，不能同时写"禁切镜"和"Face close-up only"。
- **异步加入点写成备注**：必须写成动作事件（`At exactly 00:03.0, Subject 1 begins…`），且有具体观察姿态；禁止"先写牵手又说观察到 3 秒"的自相矛盾。
- **跨段承接缺失**：S02→S03、S09→S10 的拥抱解开/收势要给足时间窗，不能瞬移。
- **剪影参考图带舞台背景**：与"背景全程锁图1"冲突 → 剪影改纯文字指令（保留身体轮廓 + 头饰 + 图1定义的角色特征，服装完全消失）。

## 五、信息获取纪律（防发散）

- 信息优先级：**问用户 > 查本包文档 > 翻历史会话**。为找服务启动命令翻数百行 jsonl 全是无用功——命令早已固化在 `cf-server-bootstrap.md`。
- 启动参数唯一来源：`cf-server-bootstrap.md` + `templates/start_gen.ps1`，禁止自造 `_boot_server.py` 之类一次性脚本。
- 已确认产物不重复校验；改动只落在本任务范围，不碰其他 agent 的文件。
