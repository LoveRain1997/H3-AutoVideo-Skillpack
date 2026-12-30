# Galgame Mode｜最小可玩视觉小说说明

## 1. 本模式要解决什么

用户提供小说、剧本或故事文本后，AI 将其整理成可点击推进的轻量 Galgame。AI 负责故事理解、路线设计、节点台词、角色/场景资产规划和 ComfyUI 生图工作流参数映射；`galgame_launcher.py` 负责显示剧情、处理下一步/分支/存档，并可在后台提交图片生成任务。

> 用户只有一句话/人物/世界观、还没有完整故事时，先走 `skills/story-developer/SKILL.md`：设计玩家身份、决定权、选择后果与路线因果，再交本模式写 `story-master.json` 与可玩节点。故事层不另造路线图，也不直接生成线性对白节点。

这不是通用游戏引擎，也不是把短剧视频播放器换一个 UI。它不生成视频分镜、不执行 H3 视频工作流、不要求用户接触节点 ID。

## 2. 最小功能

| 功能 | 实现方式 |
|---|---|
| 背景 | 节点 `background` 指向资产 ID |
| 角色立绘 | 节点 `characters[].sprite` 指向资产 ID；位置 left/center/right |
| CG | 节点 `cg` 指向资产 ID，优先覆盖背景显示；资产 `cg_mode=fullscreen` 时不叠加角色立绘（避免 CG 中已画人物又叠一遍），`inline` 时正常叠加 |
| 阅读推进 | 「下一步」按钮，执行节点 `next` |
| 分支 | `choices[]` 展示选项，玩家选择后进入 `target` |
| 路线状态 | `set_flags` 写入变量；`requires` 做简单等值条件判断 |
| 存档 | `saves/slot_1.json` 至 `slot_3.json` |
| 自动存档 | 每次开始、推进、选择、读档后更新 `saves/autosave.json` |
| 图片预生成 | 从当前节点沿可达剧情图规划未来资产，按批次后台生成 |

## 3. 零依赖 UI 的含义

启动器使用 Python 3.9+ 标准库的 `http.server`、`urllib`、`threading`、`json`、`pathlib` 等模块提供本地 HTTP 页面。UI 是内嵌的原生 HTML/CSS/JavaScript，浏览器直接渲染。

不要求安装 Flask/FastAPI、React/Vue、Electron、Node.js、npm、CDN、第三方 JS 包或 Python pip 包。用户仍需要安装 Python 3.9+ 和一个现代浏览器。

默认只监听 `127.0.0.1`。不要为方便访问而默认绑定 `0.0.0.0`，因为存档 API 和本地项目资源不应直接暴露到局域网。

同一份 `galgame.json` 还可用 `tools/galgame_ui_build.py` 生成完全离线的单文件 `galgame.html`（模板 `templates/galgame-ui/player.html`，见 §13）：不启动 Python 服务、不请求网络、无第三方库/CDN/外部字体，图片与音频用相对路径引用工程文件。

## 4. 目录

```text
my-galgame/
├── galgame.json
├── galgame_launcher.py
├── galgame.html                   # 可选：tools/galgame_ui_build.py 生成的离线单文件页面
├── execution-policy.json          # 可选，保存 ComfyUI base_url
├── workflows/
│   ├── image.api.json             # 用户导出的 ComfyUI API 工作流
│   └── image_map.json             # AI 分析并验证后的参数映射
├── assets/
│   ├── backgrounds/
│   ├── characters/
│   └── cg/
├── saves/
│   ├── autosave.json
│   ├── slot_1.json
│   ├── slot_2.json
│   └── slot_3.json
└── .galgame_asset_state.json      # 生图指纹、状态、prompt_id
```

`galgame_launcher.py` 从 Skillpack 根目录复制到游戏项目根目录。`galgame.json` 和工作流文件路径均以项目根目录为基准。

## 5. 图片预生成机制

### 工作流配置

### 随包生图工作流（Qwen2.1，开箱可用）

包内**自带**一套图生成工作流（见 `IMAGE_GEN.md`），无需用户自己导出即可生图：

```
templates/qwen21-image/qwen21-图生图-ui.json       # 底料（UI 格式，经 tools/gen_image.py 现场转换为 API 后使用；仓库不维护 API 副本，见 workflow-to-api §7）
templates/qwen21-image/galgame-image-map.json       # 已验证的真实映射（prompt=9.prompt, seed=27.seed, output=13, 主参考槽=14.image→6，开关=15）
```

**接入步骤**（AI 自动做，生成前仍要用户确认）：

```bash
# 1) 锚点图（文生图）：从底料派生到任务目录，不堆模板
python tools/gen_image.py --export-txt2img --out <任务目录>/workflows/image.api.json
cp templates/qwen21-image/galgame-image-map.json <任务目录>/workflows/image_map.json
# 2) 剧情图（以图生图变体）：直接用底料，母版图注入 node 14.image
```

映射节点 ID 已与随包 API 交叉校验（9/27/13/14/6/15 全部真实存在）；换用户自带工作流时**必须重新分析映射**，示例/随包 ID 不可复用。

### 用户自带工作流

用户也可提供自己的 ComfyUI **API 格式**生图工作流。Agent 通过 `cf-workflow-analyzer` 沿连接关系确认 prompt、seed、参考图输入和 SaveImage 输出节点，然后输出 `image_map.json`。节点 ID 和字段必须来自真实工作流，示例文件里的 `REPLACE_WITH_REAL_*` 不能直接运行。

启动器只修改映射声明的真实输入值，然后通过 ComfyUI HTTP API 提交。它不解析/执行 ComfyUI 图，不提供第二套节点引擎。

### 队列规划

默认 `batch_size=4`、`lookahead_nodes=8`、单并发。

1. 玩家开始新游戏后，从起始节点收集当前和近期可达节点的图片资产。
2. 普通节点按 `next` 向前规划。
3. 遇到选择节点，尚未作出选择时，将各个有效选项视为候选路线，但只预生成有限的一批图片。
4. 玩家选择后，从所选目标节点重新规划，队列转向所选路线；未开始的旧路线任务会被替换。
5. 正在运行的 ComfyUI 任务不强行取消，完成后仍可复用缓存。
6. 资产 ID 去重。已存在且指纹一致的图片跳过；已有用户图片也会作为可用成品保留。
7. UI 不等待图片生成。缺图时显示占位背景，图片完成后自动刷新当前画面。

### 指纹

指纹包括工作流 JSON 哈希、映射哈希、图片 prompt、seed、参考图文件哈希及可选尺寸参数。内容改变后重新生成；只有文件存在还不够，状态和指纹也必须匹配。

状态：
- `intent`：已写提交意图但未持久化 prompt_id；恢复时转为 `unknown`，不盲目重投。
- `submitted`：已记录 prompt_id；重启后查询 `/history/{prompt_id}` 续等。
- `completed`：ComfyUI history 有 image outputs，图片下载并落盘后才标成功。
- `failed`：保存错误，不无限自动重试。
- `unknown`：人工确认后才能清理或重试。

## 6. 配置示例

`galgame.json` 中：

```json
{
  "image_generation": {
    "enabled": true,
    "workflow_api": "workflows/image.api.json",
    "workflow_map": "workflows/image_map.json",
    "batch_size": 4,
    "lookahead_nodes": 8,
    "seed": 20261203,
    "timeout_s": 900,
    "poll_s": 2
  }
}
```

没有配置工作流时，将 `enabled` 设为 `false`。游戏仍然完整可运行；只是不生成尚未存在的图片。

资产条目：

```json
{
  "id": "bg_archive_night",
  "kind": "background",
  "prompt": "完整图片生成提示词……",
  "file": "assets/backgrounds/bg_archive_night.png",
  "seed": 20261203
}
```

可选 `refs` 是项目内参考图片路径。若某资产指定了参考图，但映射里没有 `image_input`，启动器会将该资产标记失败，避免静默丢弃参考图。多张参考图必须映射到真实多槽字段。输出文件扩展名必须与工作流保存的实际图片编码匹配（PNG 用 `.png`、JPEG 用 `.jpg`/`.jpeg`、WebP 用 `.webp`）。

## 7. 启动与检查

```bash
python galgame_launcher.py --check --project galgame.json
python galgame_launcher.py --project galgame.json
python galgame_launcher.py --project galgame.json --base-url http://127.0.0.1:8188
python galgame_launcher.py --project galgame.json --no-prefetch
python galgame_launcher.py --project galgame.json --generate near       # 默认：按剧情可达前批预生成
python galgame_launcher.py --project galgame.json --generate all        # 全量生成所有图片资产
python galgame_launcher.py --project galgame.json --generate 8          # 开局预生成 8 张，后续按进度续补
python galgame_launcher.py --project galgame.json --mock-images          # 模拟图片测试 UI，无需 ComfyUI
python galgame_launcher.py --project galgame.json --mock-images --mock-force  # 覆盖已有图片重生成
```

`--generate`（2026-12-03）：`near`=按当前节点可达路径的前批（等价旧行为，`batch_size` 控制）；`all`=一次性排入全部资产；正整数 N=开局预生成 N 张（仍按剧情可达顺序，后续随进度续补）。`--no-prefetch` 优先级最高，直接关闭生图。

若启用图片预生成，启动时自动检查 ComfyUI 服务地址。无法发现时可以输入地址，直接回车则关闭预生成并继续启动游戏。服务端不可用不会让纯剧情游戏无法启动。

**图片一致性约束**（见 `skills/galgame-director/SKILL.md` §5）：身份与空间锚定，艺术表达放开。同一角色所有立绘共享身份锚点（服装发型可作为登记过的变体随剧情变化）；同一场景所有背景共享空间锚点（时间、天气、光线按剧情作为变体变化）；全项目有默认画风，梦境/回忆等可用登记过的画风变体。身份或空间漂移的图不直接交付。

## 8. 模拟图片 UI 测试模式（无需 ComfyUI）

只想在浏览器里验证 UI（对话框、分支、存档、CG/立绘排版），或还没有真实生图工作流时，用 `--mock-images`：

```bash
python galgame_launcher.py --project galgame.json --mock-images
```

- 启动器用 Python 标准库 `zlib` + `struct` **手写 PNG**，给 `galgame.json` 声明的每个资产生成一张可辨识的占位图，写入资产的 `file` 路径（背景/CG 为带光晕与书架纹理的彩色渐变图，立绘为透明背景的人形剪影）。不同资产按 ID 哈希取不同色相，肉眼能区分。
- 生成后自动关闭 ComfyUI 预生成（等同 `--no-prefetch`），全程不联网、不需要 ComfyUI、不需要 pip 包。
- 已存在的图片默认**不覆盖**；要重生成加 `--mock-force`。
- UI 菜单会显示「【模拟图片测试模式】占位背景/立绘已就绪，可测试分支与存档」，状态栏显示对应标识，避免把占位图误当真实成品。
- 占位图只是 UI 测试素材，不是交付美术；接入真实生图工作流后删掉这些 PNG（或手工替换）即可。

配套自动化测试：`python -m unittest discover -s tests -v`（含模拟图合法性、经 HTTP 提供、mock_mode 标记等用例）。

## 9. 当前刻意不做的功能

- 节点语音类配音支持原生 `voice_file` 自动播放（见「角色配音」节），本节不再把它列为刻意排除项；
- 原 `galgame_launcher.py` 不含跳过已读、自动播放、回看历史文本；
- 静态导出模板（§13）另提供自动播放与历史回看，仍不含跳过已读；
- 不含好感度/数值系统/背包/战斗/成就/图鉴；
- 不含路线编辑器或可视化剧本编辑器；
- 不含视频生成、视频分段、视频合成；
- 不含多用户、云存档、远程账户和联网部署。

这些不是遗漏，而是遵循“先给最基本 Galgame 功能”的范围约束，避免把启动器膨胀成另一个大型导演台。

## 10. 模板项目与 AI 填充约束（2026-12-03 用户定案）

`examples/galgame/galgame.json` 是**模板项目**：所有文本值都是 `【模板占位：…】`，不是可玩成品。
AI 从用户的小说/剧本填充它生成真正的游戏，约束如下（详见 `skills/galgame-director/SKILL.md §0`）：

1. **从模板结构出发**：五段齐全（project / settings / image_generation / assets / nodes），字段名不变，禁止另造格式。
2. **占位即待填**：填充依据 = 原文事实账本（source_canon）→ 角色/场景圣经 → 路线图 → 节点文本；无原文依据的占位如实标缺口，不瞎编。
3. **不把演示残留当内容**：旧示例剧情不是知识来源，禁止复制进新项目。
4. **交付门（两道，2026-12-03 定案）**：
   - **结构门** `--check`：节点可达、分支可见、资产引用存在（模板本身必须通过）；
   - **生成门** `--check --check-filled`：拦截占位残留、dialogue 缺 speaker、缺 text/label、资产缺 prompt、未改 project.id/title——AI 填充后必须通过才可交付，模板/半成品会被拦下并列出问题清单（退出码 1）。

示例目录的 `assets/`、`saves/`、`.galgame_asset_state.json` 都是运行产物，不随包分发（模板自检和测试会临时生成）。

## 11. 验收状态

当前包内已进行：Python 语法检查、Python 3.9 语法兼容检查、JSON 解析检查、剧情 next/choice 流程、route flag、存档/读档、HTTP 本地 UI API、分支感知预生成规划、fake Comfy client 的后台队列测试、模拟图片测试、Ren'Py 导出质量门测试；静态 HTML 模板已用 Chromium 无头浏览器做过端到端交互（新游戏/分支/flags/结局/存读档/历史/设置/菜单/键盘/手机 390×844 布局）与桌面、手机截图检查。

尚未进行：真实 ComfyUI 服务器端到端图片生成测试、不同 H3/自定义节点生图工作流的映射兼容测试、导出脚本在真实 Ren'Py 引擎中的运行验收；静态 HTML 只验证了 Chromium 与手机宽度模拟，Firefox/Safari 与真机未验收。不能把这些未执行项目标记为已验证。

## 12. 点击音效与标准格式导出（2026-12-03 用户定案）

### 点击音效

- 「下一步」与选择分支时播放短促点击音：浏览器 **Web Audio API** 现场合成（无音频文件、无 CDN、零依赖），对齐成熟引擎的 UI 音效惯例；
- 开关在 `galgame.json` 的 `settings.sfx_click`（默认 `true`，改 `false` 静音）；
- 按节点配置背景音乐；角色配音按节点 `voice_file` 原生播放与重播（规则见「角色配音」节）。

### 导出标准 Galgame 格式（Ren'Py）

UI 右上角快捷条新增 **「导出 .rpy」** 按钮（等价 `GET /api/export?format=renpy`），把当前项目导出为
Ren'Py 事实标准的 `script.rpy` 下载。语法逐条引用 Ren'Py 快速入门：

- 图片：`define <资产id> = Image("assets/...")`；说话人：`define spk_N = Character("名字")`（非 ASCII 名自动映射变量）；
- 流程：`label start:` → `jump` 逐节点；节点内 `scene` / `show <立绘> at left|center|right`、say 语句；
- 分支：`menu:` + 条件 `if fl_x == "v"` + `$ fl_x = value` 写 flags；结局节点 `return`；
- 非法资产字符自动转 `_`；node id 与保留字 `start` 冲突自动加后缀。

### 导出质量门（强制）

`build_renpy_script()` 产出后必须通过 `renpy_export_selfcheck()`，任一不过返回 422 并列明问题，**绝不交付半残脚本**：

1. 存在唯一 `label start:` 入口；
2. 所有 `jump` 目标都有对应 label（悬空 = 失败）；
3. 所有 `scene`/`show` 引用的 image 都有 `define`；
4. `menu:` 块数 == choice 节点数；`return` 数 == 结局节点数；
5. 没有「没有 jump 指向的孤立 label」。

导出脚本在真实 Ren'Py 引擎中的运行验收尚未执行（见 §11 诚实声明）。

## 角色配音（voice_file 与官方批处理）

带配音 Galgame 统一走官方运行端与音频 CLI，**导演/AI 不另写项目内配音播放包装脚本**（如自定义 `galgame_voice.py` 替代 launcher）：

1. **节点声明**：在 `galgame.json` 需要发声的节点写可选 `voice_file: "audio/voice/<节点ID>.wav"`（工程内相对 WAV 路径）。设计期配音文件尚未生成时，`galgame_launcher.py --check` 照常通过（路径安全与 `.wav` 后缀照常校验；`bgm_file`/`sfx_file` 仍要求文件已存在）。Web launcher 进入节点自动播放 `voice_file`，界面提供「重播配音」按钮；文件未生成时 `/node-voice/<id>` 返回 404 pending，不影响文字、分支与存档。Ren'Py 导出自动在对应台词前写 `voice` 语句。
2. **音色样本与 voice-map**：正式克隆/换声前，每个发声角色须有经用户授权并确认试听的 `voice_sample` 资产（试音候选先用 `h3av audio render --sample-text ... --character ...` 生成、试听后用 `h3av audio register --kind voice_sample --character <角色ID>` 登记）。角色名到样本 ID 的映射写 `task/galgame/voice-map.json`（`{"角色 speaker": "voice_sample asset_id"}`，speaker 须与 `galgame.json` 节点的 `speaker` 一致）。未写音色样本、用户明确选 H3 原生或想保留纯文字节点也可不给 `voice_file`（不给 `voice_file` 的节点不配音）。
3. **官方批处理命令**：`python scripts/h3av.py audio galgame-voice --project <工程目录>` 默认只预览（返回每个 `voice_file` 节点的 `backend/model_id/text` 计划，缺音色映射时返回 `status=NEEDS_VOICE_SAMPLE` 清单而不报错崩溃，不加载模型不写文件）。用户确认音色与参数并授权本地 TTS 执行后加 `--execute`：内部复用 `prepare()` 与 `audio_batch` 统一音频队列一次会话批量推理、核对候选回执哈希，转成 48kHz 单声道 WAV 写到节点 `voice_file`，旁边写 `.result.json`（`status=CANDIDATE`），并在 `audio/voice/.galgame-voice-generated.json` 记录本工具产物哈希。非本工具生成而已存在于 `voice_file` 的文件不会被覆盖也不会白跑推理（报告 `SKIPPED_UNMANAGED_FILE`）。
   - 可选参数：`--node <ID>`（只处理指定节点，可重复；缺省处理所有写了 `voice_file` 的节点）、`--backend index|qwen`（缺省按能力目录优先级选 IndexTTS；IndexTTS 支持 `--prompt` 或节点 `emo_text` 情绪提示，Qwen 纯声线克隆只锁音色不支持情绪参数）、`--voice-map <工程内相对路径>`、`--prompt`。
   - 候选生成后直接可在 launcher 中听，不需要先手动 `audio register` 才听得见；用户试听不满意可改 `voice-map` 样本或提示词重跑。外部 TTS 仍只用于明确选择外部配音路线的 Galgame/旁白，H3 视频原生对白规则见 [声音导演 §0.1](skills/drama-director/references/audio-direction.md)。
4. **锚点图与批量生图顺序**：立绘/背景/CG 仍按 `galgame_assets.py` 的锚点确认与 `visual-plan.json` 流程推进；配音批处理与图像资产准备相互独立，可并行准备，不互相伪造确认状态。

## 节点音效
可在 galgame.json 的节点设置 `sfx_file`，例如 `audio/knock.wav`。仅 Web Launcher，需工程内已有 WAV。进入节点触发一次，读档不重放。点击音独立，未绑定时无外部依赖。未实现循环声床和 Ren’Py 音效导出。

Web 节点 bgm_file 可引用工程内 WAV。同文件跨节点持续循环，不设则停止。音效独立，读档重新选择对应场景音乐，不恢复精确播放位置。

## 13. 静态单文件 UI 模板与直接构建（2026-12-31 用户定案）

目的：把浏览器界面固定成一份可复用模板，AI 只写剧情与标准 `galgame.json`，不再为每个项目重写 HTML/CSS/JS；再由一条命令生成可离线双击打开的单文件成品。

- **模板**：`templates/galgame-ui/player.html`。HTML/CSS/JS 全内联，四个占位符 `{{TITLE}}`、`{{LANG}}`、`{{THEME}}`、`{{PAYLOAD_JSON}}`；设计 token（色彩/圆角/动效/焦点环）与四套主题都在模板里，界面改动只改模板，不手改生成出的 `galgame.html`。
- **构建脚本**：`tools/galgame_ui_build.py`，复用 `galgame_launcher.Project` 做与 launcher 完全相同的校验（start_node、next/choice target、孤立节点、requires/flags 路线可达性、资产引用、sfx/bgm/voice 路径）。
  ```bash
  python tools/galgame_ui_build.py examples/galgame                 # 输出 examples/galgame/galgame.html
  python tools/galgame_ui_build.py <工程目录> --theme sakura          # 主题：midnight(默认) / sakura / amber / forest
  python tools/galgame_ui_build.py <工程目录> --out dist/galgame.html --json
  python tools/galgame_ui_build.py <工程目录> --check                # 只校验并输出统计，不写文件
  ```
- **分工**：`galgame_launcher.py` 仍是本地服务运行时（ComfyUI 预生成、`saves/`、Ren'Py 导出），保持单文件复制自治；`galgame.html` 是静态预览/分享成品，不替代 launcher，不包含生图与 Ren'Py 导出。构建脚本不修改工程内任何文件，也不改 `galgame.json`。
- **数据对齐**：`background`/`cg`（`cg` 优先；`cg_mode=fullscreen` 不叠立绘，其他模式叠加）、`characters[]` 的 left/center/right、`speaker`/`text`/`chapter`、`next`、`choices[].label/target/requires/set_flags`、节点 `set_flags`、`type=end`、`bgm_file`/`sfx_file`/`voice_file`、`settings.autosave` 与 `settings.sfx_click`。图片与音频 URL 相对输出 HTML 位置计算并做 URL 编码；不存在的图片降级为占位（背景为空、立绘跳过），缺失图片写入构建 `warnings`，不中断构建；`voice_file` 缺失时省略，不产生死链与重播按钮。
- **安全**：所有文本用 `DOM.textContent` 写入；标题进 HTML 前做转义；JSON 内联时把 `<` 转成 `\u003c`，剧情文本出现 `</script>` 也不会截断脚本。模板无外链、无 `fetch`、无第三方字体或库。
- **存档**：写浏览器 `localStorage`，键前缀 `galgame:<project.id>:`，含 `autosave`、`slot_1..3`（槽位保存节点、flags、历史、选择记录与时间；界面显示时间/章节/句数/文本预览，覆盖已有槽位前内联确认），与 launcher 的 `saves/*.json` 互不影响。
- **静态页的 VN 阅读交互**（集中在模板；原 launcher 不强制同步）：四档文本速度、自动播放、隐藏界面（点击画面恢复）、历史回顾（最近 120 条 + 选择记录）、重播配音、标题页继续/新开始/读档、内联确认与 toast（不使用 `alert()/confirm()`）。
- **无障碍与移动端**：`:focus-visible` 可见焦点、模态框焦点陷阱与 `role="dialog" aria-modal="true"`、`aria-live` 台词播报、`prefers-reduced-motion` 下关闭动画并瞬显文本、Esc 关面板/开菜单、空格/回车/→ 推进、数字键选择；手机宽度 HUD 按钮 44×44、选项 ≥ 60px 高、正文 ≥ 16px、无横向溢出。
- **测试**：`tests/test_galgame_ui_build.py`（payload 与 launcher 规则对齐、fullscreen/inline CG、缺图降级、`</script>` 注入与标题转义、非法工程复用 launcher 校验、主题、CLI、模板零依赖与无障碍钩子）。
