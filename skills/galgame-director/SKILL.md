---
name: galgame-director
description: Adapt a complete story into a playable visual novel with authoritative canon, route graph, node script and continuity-safe asset bindings; use the independent Galgame runtime.
---

# 视觉小说导演

## 阶段执行卡

1. 接收完整小说、剧本或互动故事方案；只有种子先走 story-developer。以整个章节/剧情弧为单位，完整理解人物、关系、事件和世界，保留原文事实与改编授权，不把玩家选择当无后果菜单。
2. 建立唯一 Canon 事实账本（已有共享 Core 时复用），在 task/galgame/story-master.json 组织 source_canon、adaptation_policy、character_bible、world_scene_bible、route_graph、node_script、visual_asset_plan、image_prompts；这些是同一次反复推演的设计内容，不是相互割裂的审批步骤。导入已有 Ren'Py 先走现有转换入口，不能冒充已完成 Canon。
3. 用玩家目标、选择后果、路线因果、角色状态、节奏和结局反推节点。修改任意分支时同步检查其他受影响设定、伏笔、资产和结局。冻结后只按母稿拆节点，不偷偷改变剧情。
4. 按 asset-preparation 原文及已有模板准备身份/场景锚点，视觉权责和已确认素材优先；图片生成需用户同意，不因设计或纯文本交付强制启用。可预生成的图片按实际可达节点、指纹和选中路线去重，不无限生成所有分支。未生成资产如实标 pending。
5. 输出 story-master JSON、task/story-master.md、Canon、galgame.json、prompts/sceneNN.md、适用图片工作流与资产，以及独立 galgame_launcher.py。设计只认一份 story-master，禁止再写互相冲突的独立路线图或人物账本。
6. 走 h3av check --stage design / prompts 与既有 Galgame 校验、独立艺术审核。实际启动和 Ren'Py 导出按 runtime 的验证方式执行；未运行不能称可玩或已导出通过。Galgame 不走 H3 build/run，不创建伪 project.json，不使用视频引擎锁。

## 成品边界

H3 通用 GUI 已移除，Galgame 的本地标准库服务及浏览器游玩界面是作品运行时，不是通用工程控制台。保留原 launcher、存档和可选 CF 图片生成路线。纯文本任务可在设计/剧本阶段交付，不自动生成图片。

## 详细原文索引

| 文件（相对本 Skill） | 用途 |
|---|---|
| [references/story-and-workflow.md](references/story-and-workflow.md) | 上游故事、整弧创作、转换流程 |
| [references/asset-preparation.md](references/asset-preparation.md) | 锚点、导入 Ren'Py、模板与前置视觉资产 |
| [references/canon-and-routes.md](references/canon-and-routes.md) | 原文事实、改编授权、路线分支与节点节奏 |
| [references/visual-assets-and-delivery.md](references/visual-assets-and-delivery.md) | 视觉资产、预生成、最终交付及质量门 |

先读核心执行卡，再读实际任务适用原文。`reading plan --skill galgame-director` 查询清单，`reading page --skill galgame-director --path PATH --outline` 定位并按行续读；无需视频工程。 未建工程时可直接打开上表文件。核心卡不是完整专业知识；v2 按需读取、阶段绑定原文身份，v1 视频路线仍保留原文全文覆盖。与现行根入口和真实合同冲突的旧示例不具新权威。

## 能力交接（DICI）

Galgame 的路线节点、分支与演出计划仍由本 Skill 负责；需要背景图、角色立绘、场景变体或配音等能力时，写 `task/capability-requests.json` 并走 `python scripts/h3av.py capability resolve`。视觉小说不因调用 DICI 就强制进入 H3 视频工程，也不把 `project.json`、Tela/CF 节点或模型路线写进 `galgame.json`。

