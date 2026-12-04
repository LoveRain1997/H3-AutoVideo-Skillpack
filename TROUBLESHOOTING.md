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
- **设计性修复（已进 runner/run_all.py）**：① submit 放进 try，失败写 `failed + pre_submit=True`，不再留死 `intent`；② `pre_submit` 的 failed 段下次自动重试，不需要 `--retry-failed`；③ 历史遗留 `intent`（无 prompt_id）自动重试。**根因消除，不再靠"记住删状态文件"**。
- **残留场景才手动清**：`unknown`（有 prompt_id 但结果未知）仍需查 CF /history 后人工处理（这是合理的 fail-closed）；用户要求"全新生成"时按三段清空：状态文件 + 段产物 + 当次旧输出。见 `FIXED_PIPELINE.md P7`。

## 四、提示词与素材类（已从"记忆自检"升级为"构建期硬校验"）

以下违规模式已写进 `tools/validate_prompts.py`，并在 `task/build.py` 末尾自动调用——**违规即构建失败**，不再靠人记住逐项检查：

- `LEFT performer` / `Identity never swaps` → LEFT/RIGHT 身份锁（转身后互换）
- `Face close-up only` → 与全身主镜头冲突
- `re-clasp` → 已牵手却重新抓
- `45/90/180 degrees` → 数值角度违反运镜规则
- `<Video 1>` → 旧模板残留
- `burst of scattered light` → 变装段特效污染
- H3 BODY 正文 CJK（`<d>...</d>` 歌词标签豁免）→ 正文必须纯英文
- `<Picture N>` 引用超出 `ref_files` 槽数 → 图槽错位
- 缺 `<Audio 1>` 绑定 → 无音频权威

仍需在创作阶段做对（校验器查不出的语义项）：异步加入点写成动作事件而非备注、跨段拥抱/收势给足时间窗、剪影只留轮廓+头饰+图1定义特征且服装全消。详见 `skills/video-reverse/SKILL.md §4C` 与 `DANCE_PROMPT_COMPLIANCE_AUDIT.md`。

### 换装图没实际看图 → 变装失败（2026-12-04 实锤）
- **现象**：用户要求"图1 猫耳刻晴 → 图2 换装"，成片里刻晴全程旧服装，甘雨却换装成功。
- **根因**：AI 未实际看图、凭文件名判定"图2 脸型不同→身份冲突"，在提示词里同时写 `faces permanent authority from Picture 1` 和笼统的 `transition appearance to Picture 2`，两句冲突后模型整体放弃变装。**实际图2 是裁掉脸的服装写真（画面从锁骨以下开始），根本没有脸**——需求天然就是"脸锁图1，只换服装"。
- **对策**：收到图片先逐张实际查看，判定脸/发型/服装/背景的可见性（见 `skills/reference-mapper/SKILL.md §2`）；无脸的变装图 = 纯服装参考，提示词明确 `<Picture N> ONLY supplies the clothing revealed after the coat is removed: <列出上衣/下装/袜子>; do NOT adopt its face, hairstyle, headwear or background`，禁止笼统 `appearance` 措辞。甘雨能成功仅因图1 与图3 恰好是同一张脸，属巧合，不能作为映射依据。
- **"变装"≠"换装"**：用户说变装时，服装变化必须是跳舞过程中**可见的物理动作**（举臂时拉开外套→转身甩脱→外套滑落露出里面那套），不是遮脸瞬间切换/剪辑/淡入淡出。S06 原提示词写的是 `sleeve veil over face → transition at occlusion`（换装写法），与需求不符，需改成脱衣动作链。

## 五、信息获取纪律（防发散）

- 信息优先级：**问用户 > 查本包文档 > 翻历史会话**。为找服务启动命令翻数百行 jsonl 全是无用功——命令早已固化在 `cf-server-bootstrap.md`。
- 启动参数唯一来源：`cf-server-bootstrap.md` + `templates/start_gen.ps1`，禁止自造 `_boot_server.py` 之类一次性脚本。
- 已确认产物不重复校验；改动只落在本任务范围，不碰其他 agent 的文件。
