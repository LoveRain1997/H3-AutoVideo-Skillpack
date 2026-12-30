# Galgame 模板项目（Ren'Py 原生工程）

Galgame 路线以 **Ren'Py** 为默认原生工程格式、运行引擎和最终交付标准。本目录是**模板**，
不是可玩成品：所有文本值都是 `【模板占位：…】`，由 AI 按 `skills/galgame-director/SKILL.md`
从用户提供的小说/剧本填充，设计母稿是 `task/galgame/story-master.json`（`galgame-story-master/v1`）。

| 文件 | 职责 |
|---|---|
| `task/galgame/story-master.json` | 剧情/角色/分支/场景/资产计划的设计母稿（导演产出，AI 编写） |
| `task/galgame/assets.json` | 资产台账 + 母版/变体链 + 图片生成配置（模板格式 `galgame-assets/v1`，见 `task/galgame/assets.json`） |
| `game/*.rpy` | Ren'Py 原生剧情脚本（`script.rpy` 等）；`game/characters.rpy` 定义 `Character(...)` |
| `game/images/` | 图片资产（`bg_room.png` 自动注册为 Ren'Py 图像 `bg room`，下划线=空格） |
| `game/audio/`、`game/video/` | 音乐/音效/语音与视频资产（voice 路径相对 `game/`） |
| `workflows/` | 生图工作流与映射示例（`image_map.example.json` 只是格式示例） |

## 初始化与验证（模板填充后）

```bash
python scripts/h3av.py galgame init   --project <工程>        # 复制 Ren'Py 默认 GUI 模板 + 按 story-master 生成 characters.rpy/初始 script.rpy
python scripts/h3av.py galgame check  --project <工程>        # 静态自检：.rpy 结构 + 资产台账 + 引用链（无需 SDK）
python scripts/h3av.py galgame check  --project <工程> --filled   # 生成/填充门（build/generate 交付口径）
python scripts/h3av.py galgame mock-images --project <工程>   # 无 ComfyUI 时生成标准库占位图
python scripts/h3av.py galgame lint   --project <工程>        # 调用 Ren'Py SDK lint --error-code
python scripts/h3av.py galgame run    --project <工程>        # 启动 Ren'Py 工程
python scripts/h3av.py galgame build  --project <工程>        # 调用 Ren'Py SDK distribute 打发行包
python scripts/h3av.py galgame web-build --project <工程>     # 调用 Ren'Py SDK web_build（SDK 需带 web 支持）
```

Ren'Py SDK 通过 `RENPY_SDK` 环境变量或 PATH 中的 `renpy` 定位（`tools/galgame_renpy.py` 的 `find_sdk`）。

## AI 填充约束（强制）

1. **两份设计源**：`story-master.json` 管故事/角色/分支/场景/资产计划；`assets.json` 管资产登记与
   生图配置；可玩台词、分支与演出写进 Ren'Py `.rpy`。三者一致性由 `h3av galgame check` 与
   `h3av galgame lint` 验证。
2. **占位即待填**：每个 `【模板占位：…】` 必须替换为来自原文事实账本的真实内容；
   填充依据 = source_canon → characters/locations → route_graph → 对白与演出。
3. **不虚构**：无小说原文不编造剧情；原创分支必须标 `adaptation_proposal` 并在交付说明中列明。
4. **结构纪律**：`label start` 为入口；每条路线可走到 `return` 结局；`menu` 选项通向真实分支；
   `scene`/`show` 只引用 `game/images/` 已登记图像或 `image` 语句定义；资产 ID 复用优先。
5. **交付门**：填充后 `h3av galgame check --filled` 与 `h3av galgame lint` 通过（且实际 `h3av galgame run`
   启动过一次）才可声称可玩。

## 生图接入（可选）

默认 `image_generation.enabled = false`（见 `assets.json`）。接入真实生图：

1. 用户提供 ComfyUI **API 格式**生图工作流 → `workflows/image.api.json`；
2. AI 按 `skills/cf-workflow-analyzer` 分析节点映射 → `workflows/image_map.json`
   （`workflows/image_map.example.json` 只是格式示例，节点 ID 不能直接用）；
3. `assets.json` 里把 `image_generation.enabled` 改为 `true`，资产 `prompt` 填真实提示词；
4. 锚点图经用户确认后（`python galgame_assets.py --project <工程> --phase anchors --confirm`）再生成剧情图；
   缺图在填充门被拦截，阅读阶段可用 `h3av galgame mock-images` 占位（占位图不是交付美术）。

## 存档 / 状态

- Ren'Py 自动存档与手动存档由引擎管理（`game/saves/` 等，随发行包运行时生成）；
- `task/galgame/.assets-state.json`：anchors 确认与生图状态（运行产物，不随包分发）。

自动化测试（Skillpack 根目录）：`python -m unittest discover -s tests -v`。
