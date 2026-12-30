---
name: galgame-runtime
description: Build and configure the minimal zero-dependency Galgame launcher, simple choice/save runtime, and progress-aware silent ComfyUI image prefetch queue.
---

# Galgame Runtime｜极简启动器与后台图片队列

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


## 运行目标

将 AI 生成的 `galgame.json` 变成可直接玩的本地视觉小说。默认运行命令：

```bash
python galgame_launcher.py --project galgame.json
```

只需要 Python 3.9+ 标准库和系统浏览器。UI 使用原生 HTML/CSS/JavaScript，由 `http.server` 在 `127.0.0.1` 提供；不依赖 Flask、FastAPI、React、Vue、Electron、npm、CDN 或外部字体服务。

## 功能范围

- 背景图、角色立绘、CG 显示；
- 说话人和文本框；
- 下一步推进；
- choices 分支；
- `set_flags` / `requires` 简单状态与条件；
- 三个手动存档槽 + 自动存档；
- 当前节点与选择历史写入存档；
- 点击音效：下一步/分支时用 Web Audio API 合成短促点击音，`settings.sfx_click` 开关（默认开）；无音频文件、零依赖；
- 标准格式导出：`GET /api/export?format=renpy`（UI「导出 .rpy」按钮）把项目导出为 Ren'Py `script.rpy`（define Image/Character、label start、scene/show、say、menu/jump/$flags、return，语法引用 Ren'Py 快速入门）；导出必须先过 `renpy_export_selfcheck()` 质量门，不通过返回 422，绝不交付半残脚本；
- 可选 ComfyUI 图片工作流后台预生成。

不扩展为完整游戏引擎，不执行任意 Python/JS 剧情脚本。

## 静态单文件 UI 模板（galgame.html）

标准 `galgame.json` 不需要每次重写前端：`templates/galgame-ui/player.html` 是固定模板，`tools/galgame_ui_build.py` 复用 `galgame_launcher.Project` 校验后，一条命令生成可离线双击打开的单文件 HTML（详见 `GALGAME_MODE.md` §13）。

```bash
python tools/galgame_ui_build.py <工程目录或 galgame.json> [--theme midnight|sakura|amber|forest] [--out 路径] [--check] [--json]
```

- 默认输出 `<工程目录>/galgame.html`；`--check` 只校验并输出统计、不写文件；`--json` 输出机器可读结果（含 `warnings`：缺失图片清单，不中断构建）。
- 数据放在 `<script id="galgame-data" type="application/json">`，`<` 转义为 `\u003c`；所有文本用 `textContent` 写入。模板零外链、无 `fetch`、无第三方字体/库。
- 静态页遵守与 launcher 相同的节点/分支/flags/CG/音频规则：`cg_mode=fullscreen` 不叠立绘，`requires` 过滤选项，`set_flags` 写入变量；缺图降级为占位，`voice_file` 缺失不显示重播按钮。存档与设置写 `localStorage`（前缀 `galgame:<project.id>:`，`autosave` + `slot_1..3`），不读写 `saves/`。
- 模板自带四档文本速度、自动播放、历史回顾、隐藏界面、重播配音、内联确认/toast、可见焦点、`prefers-reduced-motion`、44px 手机触控目标；改界面只改模板，不手改生成出的 HTML。
- 分工：原 `galgame_launcher.py` 仍是服务端运行时（ComfyUI 预生成、`saves/`、Ren'Py 导出）；`galgame.html` 只作静态预览/分享成品，不含生图与 Ren'Py 导出，不替代 launcher。

## ComfyUI 图像预生成

生图工作流优先使用随包 Qwen 底料现场转换（见 GALGAME_MODE §5 与 galgame-director §0A）；用户自带 API 工作流时直接使用，不再另行导出。AI/CF Workflow Analyzer 负责分析节点映射，ComfyUI HTTP 服务端执行。Launcher 只负责：复制 API 工作流 JSON、填充已确认的 prompt/seed/尺寸参数、POST `/prompt`、轮询 `/history/{prompt_id}`、从 `/view` 下载图片。

配置文件 `galgame.json` 的 `image_generation`：

```json
{
  "enabled": true,
  "workflow_api": "workflows/image.api.json",
  "workflow_map": "workflows/image_map.json",
  "batch_size": 4,
  "lookahead_nodes": 8,
  "seed": 20261203,
  "timeout_s": 900,
  "poll_s": 2
}
```

`workflow_map` 应通过 `schemas/galgame-image-workflow-map.schema.json` 校验。最低要求：

```json
{
  "prompt": {"node": "真实节点 ID", "field": "真实输入字段"},
  "seed": {"node": "真实节点 ID", "field": "真实输入字段"},
  "image_output": {"node": "真实 SaveImage 节点 ID"}
}
```

可选 `width`、`height`、`aspect_ratio`、`megapixels`、`image_input` 映射只在工作流真实存在时提供。不得猜测节点 ID 或字段。多参考图可用 `placeholder_field: "ref_image_{i}"` 映射；不支持映射时明确禁用该能力，不将多个参考图塞进同一槽位。

### 预生成与分支策略

- 第一批：从 start_node 开始，按路线图广度优先收集当前及近未来节点所需图片，最多 `batch_size` 个资产。
- 每次 next/choice：重新计算从当前节点可达的近期资产。
- choice 尚未选择：近期所有可达分支可进入候选，但受 batch_size 限制。
- choice 选择后：下一批只依据选中节点可达路径规划。
- 正在生成的任务不强制取消；未开始的旧路线任务可被新路线计划替换。
- 后台队列单并发，默认不阻塞阅读。UI 只显示轻量状态，不弹窗打断。
- 缺图时可继续游戏；图片生成结束后页面自动刷新对应资产。

### 断点与幂等

`.galgame_asset_state.json` 记录每个资产的工作流哈希、映射哈希、prompt、seed、参考图哈希、状态与 prompt_id。
- `completed` 且文件有效、指纹一致：跳过；
- `submitted` 且有 prompt_id：重启后查询 `/history` 续等；
- `intent` 无 prompt_id：转 `unknown`，禁止盲目重提；
- `failed`：记录原因，不无限自动重试；指纹变化或人工清理后再生成。

### ComfyUI 地址

优先级：命令行 `--base-url` → `COMFYUI_BASE_URL` → `image_generation.base_url` → 项目 `execution-policy.json` → 本机 `127.0.0.1:8188` / `localhost:8188` → 用户输入。只探测本机和显式配置地址，不扫描局域网。

若 CF 不可用，Galgame 本身仍可运行；后台预生成关闭，缺图位置使用占位 UI。

## 验收

1. `python galgame_launcher.py --check --project galgame.json` 通过；
2. 断网/无 ComfyUI 时仍能启动文本 Galgame；
3. 点击 next 能正确切换节点；
4. choice 写入 flags 并进入正确 target；
5. 三个存档槽可保存/读取，自动存档在重启后可继续；
6. 图片预生成不阻塞点击和阅读；
7. ComfyUI 返回 node_errors、history outputs 为空或下载失败时状态如实记录；
8. 选择分支后队列转向该路线，不继续无限预生成未选路线；
9. `settings.sfx_click=false` 时点击静音；默认开启时下一步/分支可听到点击音；
10. 「导出 .rpy」返回的 `script.rpy` 通过导出自检（label/jump/image/menu/return 一致性），坏格式请求返回 400，自检失败返回 422 并带问题清单；
11. `python tools/galgame_ui_build.py <工程> --check` 通过且不写文件；不带 `--check` 生成 `<工程>/galgame.html`，离线双击可完成 新游戏 → 分支 → 结局 → 存档/读档/继续；
12. 静态页不发起外部请求；手机宽度（390×844）下 HUD 按钮 ≥ 44px、正文 ≥ 16px、无横向溢出；`prefers-reduced-motion` 下无动画。

节点一次性音效可用 sfx_file 指向项目内 WAV。进入节点播放，离开时停止，读档与继续游戏不重复触发。保留独立的 sfx_click。可用 audio render --backend moss 预览请求，授权生成并试听后再绑定。

Web 节点 bgm_file 指向已确认 WAV，相同路径延续，不填即停。用 audio music-source --target game 转换已审音乐。导出 Ren’Py 时另核对声音。
