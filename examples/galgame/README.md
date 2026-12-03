# Galgame 模板项目

`galgame.json` 是**模板**，不是可玩成品：所有文本值都是 `【模板占位：…】`，由 AI 按
`skills/galgame-director/SKILL.md` 从用户提供的小说/剧本填充。模板已通过
`galgame_launcher.py --check` 的全部结构校验（节点可达、分支可见、资产引用存在），
可直接作为填充起点——**改内容，不改结构与字段名**。

## 启动（验证模板/填充后的项目）

```bash
python galgame_launcher.py --check --project galgame.json          # 校验剧情数据
python galgame_launcher.py --project galgame.json                  # 正式启动（自动开浏览器）
python galgame_launcher.py --project galgame.json --mock-images    # 模拟图片测 UI，无需 ComfyUI
python galgame_launcher.py --project galgame.json --no-prefetch    # 只读剧情，不连生图
```

## AI 填充约束（强制）

1. **模板起步**：AI 生成项目必须从本模板结构出发（project / settings / image_generation /
   assets / nodes 五段齐全），禁止另造格式。
2. **占位即待填**：每个 `【模板占位：…】` 必须替换为来自原文事实账本的真实内容；
   填充依据 = source_canon（原文事实）→ character_bible / world_scene_bible → route_graph → 节点文本。
3. **不虚构**：无小说原文不编造剧情；原创分支必须标 `adaptation_proposal` 并在交付说明中列明。
4. **结构纪律**：节点类型只用 dialogue/narration/choice/end；每条路线可达 end；
   资产 ID 复用优先（同一场景/角色不重复建资产）；`set_flags`/`requires` 只做等值判断。
5. **交付门**：填充后必须 `--check` 通过 + 实际启动过一次，才可声称可玩。
   引用数据失败（孤儿节点、悬空分支、缺失资产）= 退回重填。

## 生图接入（可选）

默认 `image_generation.enabled=false`。接入真实生图：

1. 用户提供 ComfyUI **API 格式**生图工作流 → `workflows/image.api.json`；
2. AI 按 `skills/cf-workflow-analyzer` 分析节点映射 → `workflows/image_map.json`
   （`workflows/image_map.example.json` 只是格式示例，节点 ID 不能直接用）；
3. 把 `enabled` 改为 `true`，资产 `prompt` 填真实提示词；
4. 启动器按玩家进度后台预生成，缺图占位不阻塞阅读。

只想先看 UI 效果用 `--mock-images`（标准库生成占位图，菜单会标注模拟模式；占位图不是交付美术）。

## 存档 / 状态

- `saves/autosave.json`：自动存档；`saves/slot_1..3.json`：手动存档；
- `.galgame_asset_state.json`：生图指纹/队列状态（运行产物，不随包分发）。

自动化测试（Skillpack 根目录）：`python -m unittest discover -s tests -v`。
