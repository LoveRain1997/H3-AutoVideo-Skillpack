# Galgame Mode｜Ren'Py 原生视觉小说说明

## 1. 本模式要解决什么

用户提供小说、剧本或故事文本后，AI 将其整理成可玩的视觉小说。AI 负责故事理解、路线设计、对白台词、角色/场景资产规划、Ren'Py 原生脚本编写与 ComfyUI 生图工作流参数映射；**Ren'Py 是默认原生工程格式、运行引擎与最终交付标准**，运行、存档、UI、发行包和 Web 构建都由本机 Ren'Py SDK 完成。

> 用户只有一句话/人物/世界观、还没有完整故事时，先走 `skills/story-developer/SKILL.md`：设计玩家身份、决定权、选择后果与路线因果，再交本模式写 `task/galgame/story-master.json`、`task/galgame/assets.json` 与 `game/*.rpy`。故事层不另造路线图，也不直接生成线性对白节点。

这不是通用游戏引擎，也不是把短剧视频播放器换一个 UI。它不生成视频分镜、不执行 H3 视频工作流、不要求用户接触节点 ID。

## 2. 三份职责文件

| 文件 | 职责 | 谁写 |
|---|---|---|
| `task/galgame/story-master.json` | 设计母稿：原文事实账本、改编授权、角色/场景设定、route_graph、node_script、visual_asset_plan、image_prompts（`galgame-story-master/v1`） | 导演/AI |
| `task/galgame/assets.json` | 资产台账：资产 ID、`kind`、`owner_id`、`file`（默认 `game/images/<文件名>.png`）、`prompt`、母版/变体链（`canonical_asset_id`/`variant_of`/`refs`）、`image_generation` 配置（`galgame-assets/v1`） | 导演/AI |
| `game/*.rpy` | Ren'Py 原生工程：`script.rpy`（label/scene/show/hide/menu/jump/return/voice/$/play）、`characters.rpy`（`Character`）、`options.rpy`/`gui.rpy`/`screens.rpy` 等默认 GUI 文件 | `h3av galgame init` 生成骨架，导演/AI 改写 |

设计只认一份 story-master 母稿与一份资产台账，禁止再写互相冲突的路线图或人物账本。`task/galgame/visual-plan.json` 由 `tools/galgame_visual_plan.py <project> --write`（或编译链）从三者派生，只读，不构成第二份创作母稿。

## 3. 最小功能（Ren'Py 原生能力）

| 功能 | Ren'Py 实现 |
|---|---|
| 背景 | 节点 `scene bg <name>`；`game/images/bg_<name>.png` 自动注册为图像 `bg <name>` |
| 角色立绘 | `show <tag> <attrs> at left/center/right`；立绘文件 `game/images/<tag>_<attrs>.png`；`game/characters.rpy` 定义 `Character(...)` |
| CG | 以 `cg` 资产作图 `scene cg <name>`（或登记 `renpy_name`）；全屏 CG 不叠立绘 |
| 阅读推进 | Ren'Py 标准对话 say 语句；玩家点击/空格/回车推进 |
| 分支 | `menu:` 块 + 选项 label + `jump <label>`；可选 `if <flag>:` 条件选项、`$ flag = value` 写状态、`default flag = ...` 声明 |
| 存档 | Ren'Py 引擎自带（自动存档、手动存档槽、回滚、历史记录、设置界面） |
| 语音 | 台词前 `voice "audio/voice/xx.wav"`（路径相对 `game/`） |
| 音乐/音效 | `play music "audio/bgm.ogg"`、`play sound "audio/sfx.wav"`（或经 `play music` 通道） |
| 提示词/配音/生图队列 | 不进入引擎的离线批处理：`prompts/sceneNN.md`、`h3av audio galgame-voice`、`galgame_assets.py` 锚点→剧情图生图 |

## 4. 目录

```text
my-galgame/
├── task/
│   └── galgame/
│       ├── story-master.json       # 设计母稿
│       ├── assets.json             # 资产台账 + 图片生成配置
│       ├── voice-map.json          # 可选：角色 → voice_sample 资产 ID
│       └── .assets-state.json      # 运行产物：锚点确认与生图状态
├── game/
│   ├── script.rpy                  # 剧情脚本（label / scene / show / menu / jump / voice）
│   ├── characters.rpy              # Character 定义
│   ├── options.rpy / gui.rpy / screens.rpy / guisupport.rpy   # Ren'Py GUI 默认文件
│   ├── gui/                        # 模板资源（气泡等）
│   ├── libs/libs.txt
│   ├── images/                     # 图片资产：文件名=数据图像名（下划线=空格）
│   ├── audio/                      # bgm / sfx / voice（voice 路径相对 game/）
│   ├── video/                      # 可选：视频资产
│   └── saves/                      # 引擎运行存档（不提交/不分发模板）
├── workflows/
│   ├── image.api.json              # 用户导出的 ComfyUI API 工作流
│   └── image_map.json              # AI 分析并验证后的参数映射
├── prompts/sceneNN.md              # 场景图像提示词
└── distributions/                  # h3av galgame build / web-build 产物
```

`game/options.rpy`、`gui.rpy`、`screens.rpy`、`guisupport.rpy`、`gui/*.png`、`libs/libs.txt` 由 `h3av galgame init` 从 `templates/galgame-renpy/`（Ren'Py 官方 GUI 模板，MIT）复制。资产 `file`、工作流文件路径均以项目根目录为基准；Ren'Py 脚本内的 `voice`/`play music` 路径相对 `game/`。

## 5. Ren'Py SDK 与命令

`tools/galgame_renpy.py` 定位 Ren'Py SDK：`RENPY_SDK` 环境变量 → `RENPY_SDK_PY` → PATH 中的 `renpy`/`renpy.sh`/`renpy.exe` → 常见安装目录（`~/renpy*`、`C:/renpy*`、`D:/renpy*`、`C:/Tools/renpy*`、`D:/Tools/renpy*`、`/opt/renpy*`、`/usr/local/renpy*`）。Windows 下用 SDK 自带的 `lib/py3-windows-x86_64/python.exe renpy.py <basedir> <cmd>`。

```bash
python scripts/h3av.py galgame init        --project <工程> [--title 标题] [--force]
python scripts/h3av.py galgame starter     --project <工程> [--force]   # 从 story-master 重写初始 script.rpy
python scripts/h3av.py galgame check       --project <工程> [--filled]  # 静态自检（无需 SDK）
python scripts/h3av.py galgame mock-images --project <工程> [--force]   # 标准库占位图（无需 ComfyUI）
python scripts/h3av.py galgame lint        --project <工程>             # renpy.py <basedir> lint --error-code
python scripts/h3av.py galgame run         --project <工程>             # renpy.py <basedir> run
python scripts/h3av.py galgame build       --project <工程> [--dest D]  # launcher distribute（win/pc/mac/linux/market 包；需 SDK 带对应分发资源）
python scripts/h3av.py galgame web-build   --project <工程> [--dest D]  # launcher web_build（需 SDK 根目录有 web/ 支持，产物需 HTTP 托管）
```

`h3av galgame check` 是静态读取（不运行 Ren'Py）：检查 `label start` 入口、`jump`/`call` 悬空、`scene`/`show` 引用图像是否在 `image` 语句、`game/images/` 或 `assets.json` 中登记、`menu` 块选项、资产台账 schema 与母版/变体链/owner 一致、场景只用 background/cg 资产、立绘只用 character/character_anchor 资产；`--filled` 追加模板占位残留、缺 prompt、图片未生成/无效等填充门。语法权威仍是 `h3av galgame lint`。

## 6. 图片预生成机制

### 随包生图工作流（Qwen2.1，开箱可用）

包内自带一套图生成工作流（见 `IMAGE_GEN.md`），无需用户自己导出即可生图：

```
templates/qwen21-image/qwen21-图生图-ui.json       # 底料（UI 格式，经 tools/gen_image.py 现场转换为 API 后使用）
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

用户也可提供自己的 ComfyUI **API 格式**生图工作流。Agent 通过 `cf-workflow-analyzer` 沿连接关系确认 prompt、seed、参考图输入和 SaveImage 输出节点，然后输出 `workflows/image_map.json`。节点 ID 和字段必须来自真实工作流，示例文件里的 `REPLACE_WITH_REAL_*` 不能直接运行。

`tools/galgame_renpy.py` 的图片客户端（ComfyUI HTTP 或 Tela CLI）只修改映射声明的真实输入值，然后提交。它不解析/执行 ComfyUI 图，不提供第二套节点引擎。

### 两阶段资产生产（`galgame_assets.py`）

1. **阶段 1 锚点图**：`is_canonical` 或 `kind=character_anchor/scene_anchor` 的母版图，生成后由用户确认定稿；
2. **阶段 2 剧情图**：以锚点图为参考（`refs[0]` 约定为母版）以图生图生成表情立绘、场景变体与 CG；阶段 2 未确认锚点会被阻断。

```bash
python galgame_assets.py --project <工程> --plan                          # 资产盘点预览
python galgame_assets.py --project <工程> --authorized --phase anchors    # 阶段1：只生成锚点
python galgame_assets.py --project <工程> --phase anchors --confirm       # 人工确认锚点定稿
python galgame_assets.py --project <工程> --authorized --phase story --scope all       # 阶段2：全量
python galgame_assets.py --project <工程> --authorized --phase story --scope count --n 10
python galgame_assets.py --project <工程> --authorized --phase story --scope chapter --chapter SC02
python galgame_assets.py --project <工程> --authorized --phase story --scope route --route route_a
python galgame_assets.py --project <工程> --phase anchors --mock-images   # 占位图流程演示
```

只有用户授权对应范围的本地生图后才传 --authorized。--plan、演示和锚点确认不启动引擎。按需模式 --scope ondemand 不预生成。正式图片解码检查需要 Pillow。

### 指纹与状态

指纹包括工作流 JSON 哈希、映射哈希、图片 prompt、seed、参考图文件哈希及可选尺寸参数。内容改变后重新生成；只有文件存在还不够，状态和指纹也必须匹配。旧资产保持原文件，新状态使用新资产 ID 与文件（视觉权责不静默覆盖）。

`task/galgame/.assets-state.json` 记录锚点文件内容、归属、确认时间与每张资产的生成状态（`completed` 等）。

锚点发生变化或旧记录只有确认标志时，须重新核对锚点。refs 可写资产 ID 或工程内相对路径，程序按母版优先去重，缺图、占位或槽数不足时先修复再提交。正式检查复核已有生成指纹与输出内容，外部导入图无需伪造生成记录。

## 7. 配置示例

`task/galgame/assets.json` 中：

```json
{
  "schema_version": "galgame-assets/v1",
  "project": {"id": "my-galgame", "title": "标题"},
  "image_generation": {
    "enabled": true,
    "engine": "comfyui",
    "workflow_api": "workflows/image.api.json",
    "workflow_map": "workflows/image_map.json",
    "batch_size": 4,
    "seed": 20261203,
    "timeout_s": 900,
    "poll_s": 2
  },
  "assets": [
    {
      "id": "bg_archive_night",
      "kind": "background",
      "owner_id": "LOC01",
      "prompt": "完整图片生成提示词……",
      "file": "game/images/bg_archive_night.png",
      "refs": ["bg_archive_anchor"],
      "seed": 20261203
    }
  ]
}
```

没有配置工作流时，将 `enabled` 设为 `false`。游戏仍然完整可运行；只是不生成尚未存在的图片。

`refs` 是参考图（项目内路径或资产 ID）。若某资产指定了参考图，但映射里没有 `image_input`，生成会将该资产标记失败，避免静默丢弃参考图。多张参考图必须映射到真实多槽字段。输出文件扩展名必须与工作流保存的实际图片编码匹配（PNG 用 `.png`、JPEG 用 `.jpg`/`.jpeg`、WebP 用 `.webp`）。

**图片一致性约束**（见 `skills/galgame-director/SKILL.md` §5）：身份与空间锚定，艺术表达放开。同一角色所有立绘共享身份锚点（服装发型可作为登记过的变体随剧情变化）；同一场景所有背景共享空间锚点（时间、天气、光线按剧情作为变体变化）；全项目有默认画风，梦境/回忆等可用登记过的画风变体。身份或空间漂移的图不直接交付。

## 8. 占位图测试模式（无需 ComfyUI）

```bash
python scripts/h3av.py galgame mock-images --project <工程>
python scripts/h3av.py galgame mock-images --project <工程> --force
```

- `tools/galgame_renpy.py` 用 Python 标准库 `zlib` + `struct` 手写 PNG，为 `assets.json` 声明的每张图片资产生成占位图，写入资产的 `file` 路径（`game/images/`）。
- 仅重新生成已有占位图时加 `--force`。
- 全程不联网、不需要 ComfyUI、不需要 pip 包；生成后可直接 `h3av galgame run` 查看界面与分支。
- 占位图只是 UI/流程测试素材，不是交付美术；`h3av galgame check --filled` 与 `h3av check --stage build` 会用真实图片校验拦截。

## 9. 当前刻意不做的功能

- 跳过已读、自动播放、回看历史文本等阅读增强：不在本路线默认范围（Ren'Py 引擎自带回滚/历史）；
- 不含好感度/数值系统/背包/战斗/成就/图鉴；
- 不含路线编辑器或可视化剧本编辑器；
- 不含视频生成、视频分段、视频合成；
- 不含多用户、云存档、远程账户和联网部署。

这些不是遗漏，而是范围约束：UI/存档/发行交给 Ren'Py，Skillpack 只负责故事设计、资产生产与工程校验。

## 10. 模板项目与 AI 填充约束

`examples/galgame/` 是**模板项目**（`task/galgame/assets.json` + `game/script.rpy`）：所有文本值都是 `【模板占位：…】`，不是可玩成品。AI 从用户的小说/剧本填充它生成真正的游戏：

1. **从模板结构出发**：story-master（设计母稿）、assets.json（资产台账，`galgame-assets/v1`）、game/*.rpy（原生脚本）三段齐全，禁止另造格式。
2. **占位即待填**：填充依据 = 原文事实账本（source_canon）→ 角色/场景圣经 → 路线图 → 对白与演出；无原文依据的占位如实标缺口，不瞎编。
3. **不把演示残留当内容**：旧示例剧情不是知识来源，禁止复制进新项目。
4. **交付门（两道）**：
   - **结构门** `h3av galgame check`：label start 入口、jump/call 不悬空、图像可解析、menu 选项、资产登记与引用链一致（模板本身必须通过）；
   - **生成门** `h3av galgame check --filled`（等价 `h3av check --stage build` 的 Galgame 静态校验）：拦截占位残留、缺 prompt、未改 project.id/title、图片未生成/无效，并须通过 `h3av galgame lint` 且实际 `h3av galgame run` 启动过才可交付。

`game/images/`、`task/galgame/.assets-state.json`、`distributions/`、`game/saves/` 都是运行/生成产物，不随模板分发。

## 11. 验收声明

模板与测试环境已验证：`h3av galgame check/init/starter/mock-images`、`check_lint` 经本机 Ren'Py 8.6.2 SDK 对演示工程 `lint --error-code` 退出码 0、`distribute` 产出 win/pc/mac/linux/market 发行包、`web_build`（SDK 含 `web/` 支持）产出 Web 构建。真实 ComfyUI/Tela 服务器端到端生图、不同自定义节点工作流的映射兼容仍需按具体项目实测；未执行的项目不得标记为已验证。

## 角色配音（voice 语句与官方批处理）

带配音 Galgame 统一走 Ren'Py 原生 `voice` 语句与官方音频 CLI，**导演/AI 不另写项目内配音播放包装脚本**：

1. **脚本声明**：在 `game/script.rpy` 需要发声的台词前一行写 `voice "audio/voice/<name>.wav"`（工程内相对 `game/` 的 WAV 路径）。设计期配音文件尚未生成时 `h3av galgame check` 照常通过（缺失仅记 warning，Ren'Py 播放时若文件不存在也不阻塞剧情）；文件生成后 Ren'Py 自动播放，界面自带「重播」按钮。`play music "audio/bgm.ogg"`、`play sound "audio/knock.wav"` 同理。
2. **音色样本与 voice-map**：正式克隆/换声前，每个发声角色须有经用户授权并确认试听的 `voice_sample` 资产（试音候选先用 `h3av audio render --sample-text ... --character ...` 生成、试听后用 `h3av audio register --kind voice_sample --character <角色ID>` 登记）。角色名到样本 ID 的映射写 `task/galgame/voice-map.json`（`{"角色名": "voice_sample asset_id"}`，键与 `characters.rpy` 的 `Character("角色名")` 或变量名一致）。未写音色样本或用户明确选 H3 原生、或想保留纯文字台词时可以不写 `voice` 语句。
3. **官方批处理命令**：`python scripts/h3av.py audio galgame-voice --project <工程目录>` 默认只预览（解析 Ren'Py 脚本的 voice 台词行，返回每个 `label@line` 的 `backend/model_id/text/voice_file` 计划，缺音色映射时返回 `status=NEEDS_VOICE_SAMPLE` 清单而不报错崩溃，不加载模型不写文件）。用户确认音色与参数并授权本地 TTS 执行后加 `--execute`：内部复用 `prepare()` 与 `audio_batch` 统一音频队列一次会话批量推理、核对候选回执哈希，转成 48kHz 单声道 WAV 写到脚本指定路径（相对项目根为 `game/...`），旁边写 `.result.json`（`status=CANDIDATE`），并在 `task/galgame/.voice-generated.json` 记录本工具产物哈希。非本工具生成而已存在于目标路径的文件不会被覆盖也不会白跑推理（报告 `SKIPPED_UNMANAGED_FILE`）。
   - 可选参数：`--script <工程内脚本>`（默认 `game/script.rpy`；也兼容旧式节点 JSON，节点 `voice_file` 相对工程根）、`--node <label>` 或 `--node <label@line>`（只处理指定台词，可重复）、`--backend index|qwen`（缺省按能力目录优先级选 IndexTTS；IndexTTS 支持 `--prompt` 情绪提示，Qwen 纯声线克隆只锁音色）、`--voice-map <工程内相对路径>`、`--prompt`。
   - 候选生成后直接在 Ren'Py 里听，不需要先手动 `audio register`；用户试听不满意可改 `voice-map` 样本或提示词重跑。外部 TTS 仍只用于明确选择外部配音路线的 Galgame/旁白，H3 视频原生对白规则见 [声音导演 §0.1](skills/drama-director/references/audio-direction.md)。
4. **锚点图与批量生图顺序**：立绘/背景/CG 仍按 `galgame_assets.py` 的锚点确认与 `visual-plan.json` 流程推进；配音批处理与图像资产准备相互独立，可并行准备，不互相伪造确认状态。
