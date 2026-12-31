---
name: galgame-runtime
description: Run, lint and distribute the native Ren'Py Galgame project (game/*.rpy + game/images) through the `h3av galgame` CLI and tools/galgame_renpy.py; includes static project check, mock images and ComfyUI/Tela image generation helpers.
---

# Galgame Runtime｜Ren'Py 原生工程运行与构建

**已有图默认继承，不重绘视觉设计**；完整规则、授权变更与状态图派生见 `core/quality/reference-authority.md`。


## 运行目标

Galgame 的默认原生工程格式、运行引擎与最终交付标准是 **Ren'Py**。AI 交付 `task/galgame/story-master.json`（设计母稿）、`task/galgame/assets.json`（资产台账）与 Ren'Py 原生工程 `game/*.rpy`；运行、存档、历史回滚、设置界面、发行包与 Web 构建全部由本机 Ren'Py SDK 完成。

```bash
python scripts/h3av.py galgame init        --project <工程>       # 复制 Ren'Py 默认 GUI 模板 + 按 story-master 生成 characters.rpy/script.rpy
python scripts/h3av.py galgame check       --project <工程>       # 静态自检（不依赖 SDK）
python scripts/h3av.py galgame mock-images --project <工程>       # 标准库占位图（无 ComfyUI 时跑通界面）
python scripts/h3av.py galgame lint        --project <工程>       # renpy.py <basedir> lint --error-code
python scripts/h3av.py galgame run         --project <工程>       # 启动 Ren'Py 引擎
python scripts/h3av.py galgame build       --project <工程>       # launcher distribute 打发行包
python scripts/h3av.py galgame web-build   --project <工程>       # launcher web_build（SDK 需带 web/ 支持）
```

实现集中在 `tools/galgame_renpy.py`（经 `h3av galgame` 挂载子命令）；不再有自研 launcher、本地 HTTP 服务、单文件 HTML 播放器或 HTML 模板。

## SDK 定位

`find_sdk()` 依次检查 `RENPY_SDK`、`RENPY_SDK_PY`、PATH 中的 `renpy`/`renpy.sh`/`renpy.exe`，以及常见安装目录（`~/renpy*`、`C:/renpy*`、`D:/renpy*`、`C:/Tools/renpy*`、`D:/Tools/renpy*`、`/opt/renpy*`、`/usr/local/renpy*`）。Windows 使用 SDK 自带 `lib/py3-windows-x86_64/python.exe renpy.py <basedir> <cmd>`；`lint` 带 `--error-code`，有错误时退出码 1。`web_build` 需要 SDK 根目录存在 `web/manifest.json`（官方 `renpy-<版本>-web.zip` 解压到 SDK 根），Web 产物需 HTTP 托管，不是双击单文件 HTML。

## 功能范围

- Ren'Py 原生能力：背景 `scene`、立绘 `show/hide`、CG、say 文本、`menu` 分支、`jump/call/return`、`default/$` 状态、`voice` 语音、`play music/sound`、引擎存档与回滚、设置界面；
- `h3av galgame check`：静态读取 `game/*.rpy`（label/scene/show/menu/jump/call/return/voice/flag 投影）+ `assets.json` 资产台账，检查入口、悬空跳转、未登记图像、menu 选项、资产母版/变体链与 owner 一致、引用类别（场景只用 background/cg，立绘只用 character/character_anchor）；`--filled` 追加占位残留、缺 prompt、图片缺失/无效等填充门；
- `h3av galgame check --filled` 与 `h3av check --stage build` 的 Galgame 静态校验（`galgame.renpy-static-check`）；语法权威仍是 Ren'Py `lint`；
- 图片生产：`galgame_assets.py` 两阶段（锚点确认 → 剧情图变体）与 ComfyUI/Tela 客户端、工作流映射、指纹和状态（`task/galgame/.assets-state.json`）。

不扩展为完整游戏引擎，不在 Ren'Py 脚本里注入任意非剧情代码。

## ComfyUI / Tela 图片生成

生图工作流优先使用随包 Qwen 底料现场转换（见 `GALGAME_MODE.md` §6）；用户自带 API 工作流时直接使用，不再另行导出。AI/CF Workflow Analyzer 负责分析节点映射，ComfyUI HTTP 服务端或 Tela CLI 执行。`tools/galgame_renpy.py` 的客户端只负责：读取 API 工作流 JSON、填充已确认的 prompt/seed/尺寸/参考图参数、POST `/prompt`、轮询 `/history/{prompt_id}`、从 `/view` 下载图片并写到资产 `file`。

配置在 `task/galgame/assets.json` 的 `image_generation`：

```json
{
  "enabled": true,
  "engine": "comfyui",
  "workflow_api": "workflows/image.api.json",
  "workflow_map": "workflows/image_map.json",
  "batch_size": 4,
  "seed": 20261203,
  "timeout_s": 900,
  "poll_s": 2
}
```

`engine` 可为 `comfyui`（HTTP）或 `tela`（CLI，`image_generation.tela.{bin,workdir,models}` 或命令行 `--tela-bin`）。`workflow_map` 应通过 `schemas/galgame-image-workflow-map.schema.json` 校验。最低要求：

```json
{
  "prompt": {"node": "真实节点 ID", "field": "真实输入字段"},
  "seed": {"node": "真实节点 ID", "field": "真实输入字段"},
  "image_output": {"node": "真实 SaveImage 节点 ID"}
}
```

可选 `width`、`height`、`aspect_ratio`、`megapixels`、`image_input` 映射只在工作流真实存在时提供。不得猜测节点 ID 或字段。多参考图可用 `placeholder_field: "ref_image_{i}"` 映射；不支持映射时明确禁用该能力，不将多个参考图塞进同一槽位。

### 地址与授权

- ComfyUI 地址优先级：命令行 `--base-url` → `COMFYUI_BASE_URL` → `image_generation.base_url`，缺省本机 `127.0.0.1:8188`（只探测本机和显式配置地址，不扫描局域网）；
- 正式出图前须完成 G10 审核（`require_generation_review` 读取实际 `task/galgame/assets.json` 的审核执行记录），不得用其他配置绕过；
- 阶段 2 未确认锚点、或母版图不存在时阻断变体生成；旧锚点文件保持原样，新状态使用新资产 ID 与文件；
- 锚点/变体生成状态写入 `task/galgame/.assets-state.json`（状态 `completed` + 指纹一致则跳过）。

若 CF/Tela 不可用，Galgame 工程仍可 `mock-images` 占位或用已有图片 `h3av galgame run` 运行，只是不生成新图。

## 验收

1. `h3av galgame check --project <工程>` 通过；填充后 `--filled` 通过；
2. 无 ComfyUI 时 `h3av galgame mock-images` 后 `h3av galgame run` 可启动文本 Galgame；
3. `h3av galgame lint --project <工程>` 经 Ren'Py SDK 退出码 0（无 lint 报告错误）；
4. `menu` 分支与 `$ flags` 生效，多结局均可到达 `return`；
5. 存档/读档/回滚/设置由 Ren'Py 引擎提供并可用；
6. `h3av galgame build` 产出 win/pc/mac/linux/market 分发包（缺对应分发资源时如实报告失败）；
7. `h3av galgame web-build` 在 SDK 含 `web/` 时产出 Web 构建，提示需 HTTP 托管；
8. 图片生成不阻塞阅读（离线批处理）；ComfyUI 返回错误、history 为空或下载失败时状态如实记录；
9. `voice "audio/voice/xx.wav"` 文件存在时进入该台词自动播放，缺失不阻塞文字与分支；`h3av audio galgame-voice` 预览/`--execute` 候选落盘到脚本指定路径。

节点一次性音效与音乐直接写 Ren'Py `play sound`/`play music`；BGM/SFX 素材先用 `h3av audio music-source --target game` 等官方音频流程转换为工程内格式并登记。
