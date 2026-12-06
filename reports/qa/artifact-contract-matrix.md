# QA Artifact Contract Matrix（Phase A）

HEAD d9f8922 · 产物（文件名）→ 生成阶段 → 校验器 → 缺口。命名冲突详见 doc-conflict-matrix D-3/D-4/D-5/D-6/M-8。

## Dance

| 产物 | 生成阶段 | 校验 | 缺口 |
|---|---|---|---|
| task/reference-map.json | G2 | schemas/reference-map.schema.json + 歧义问用户 | — |
| task/knowledge_trace.json | G1/G3/G4 | 铁律（完整条目/真实候选） | 无 schema |
| task/choreography.json | G5 | 十要素自检门 | 无 schema；不在 scaffold §2 树（D-3 侧） |
| task/camera-plan.json | G5 | NO DEGREE LAW + 两机位法 | 无 schema；不在 scaffold 树 |
| task/segment-plan.json | G5 | video-segment-planner 契约 | 与 segment_plan.json 双名（D-3）；不在 scaffold 树 |
| task/prompt_audit.json | G7 | AUDIT 10 项 | 无 schema |
| prompts/segNN.md | G8 | validate_prompts.py + AUDIT 前置 | — |
| task/lora_decision.json | SD0/G5 前 | status/user_confirmed | 依赖 loras/ 目录（仓库不存在，见缺口） |
| task/manifest（音乐） | music-analysis | 时长/切点契约 | duration vs seconds（D-5） |

## Drama

| 产物 | 生成阶段 | 校验 | 缺口 |
|---|---|---|---|
| assets[]（project 片段） | SD1 | 资产只三类 | — |
| task/director_plan.json | SD6 | validate_drama_plan check（--finalize 门禁） | — |
| task/drama_score.json | SD6 | score G1–G6 + D1–D8 | — |
| prompts/segNN.md | SD6 | validate_prompts.py + Job ID 对应 | — |
| project.json / execution-policy / 合并稿 / variants | build.py | build 内置预检 + validators | — |

## Motion Transfer

| 产物 | 生成阶段 | 校验 | 缺口 |
|---|---|---|---|
| task/video_forensics.json | MT-2 | ffprobe 实测 + 五通道 | 无 schema |
| task/choreography_breakdown.json | MT-2 | 因果链/onset 对账 | 无 schema |
| task/segment_plan.json | MT-4 | ≤15s | 与 dance 命名冲突（D-3） |
| task/confirmation_record.json | MT-3 | 中文复述门 | 任务提示词标注「若现有契约没有此文件，先核对」——仓库无该文件契约，需扩展确认 |
| prompts/segNN.md | MT-5 | Ref2VA 六段式 | — |

## Galgame

| 产物 | 生成阶段 | 校验 | 缺口 |
|---|---|---|---|
| canon/bible/route_graph | GA-1 | — | 无 schema |
| 锚点 PNG + .galgame_assets_state.json | GA-2 | galgame_assets.py --check | — |
| workflows/image.api.json + image_map.json | GA-3 | 节点 ID 交叉校验 | build-config 无 galgame/资产生图示例（M-12 侧） |
| galgame.json | GA-4 | --check + --check-filled | — |
| saves/ + script.rpy | GA-5 | renpy_export_selfcheck | — |

## 共享执行层

| 产物 | 生成阶段 | 校验 | 缺口 |
|---|---|---|---|
| cf-server.log | SH-1 | /system_stats 轮询 | 日志落盘位置未规范（本轮实测曾落任务目录） |
| workflow-analysis / task/api-analysis.md | SH-2 | analyze --check / cf-workflow-analyzer | workflow-analysis.json vs api-analysis.md 双名（D-6）；cf_client.py 死引用（M-10） |
| project.json 等 7 文件 | SH-3 | build 内置 + validators | — |
| segments/Sxx.mp4、output/merged.mp4、run.log、.run_state.json | SH-4 | Runner 512B + ffprobe | comfy_input_dir 为实例属性、需启动前探针校验（本会话实测教训） |
| workflow_validation.json、material_analysis.md | EXPECTED_OUTPUT 声明 | 无生成器/模板/树内位置 | 与 scaffold「不得发明新文件名」矛盾——补入树或删声明 |

## 汇总缺口（文档声明但仓库不存在）

1. runner/cf_client.py（M-10 死引用）
2. loras/ 目录（LoRA 同名 json 读取来源）
3. templates/qwen21-image/qwen21-图生图-api.json（幽灵副本，M-2）
4. SKILLPACK_ROOT 标记文件模板/生成说明
5. task/workflow_validation.json、task/material_analysis.md（无生成器）
6. galgame/资产生图 build-config 示例
7. workspace 机制四件套（schema/example/tool/tests）——Phase C 交付物
8. schemas 缺口：choreography/camera-plan/segment-plan/video_forensics/confirmation_record/prompt_audit 均无 schema，只有文档契约
