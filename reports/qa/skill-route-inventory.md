# QA Skill Route Inventory（Phase A）

HEAD d9f8922 · 审计分支 qa/workspace-e2e-20261206 · 只读盘点，未经真实模型生成验证（明确标注处除外）。

## Dance 路线（入口 AGENT_START_HERE.md → intent-router；权威流程 G0–G8）

| 阶段 | 读取 | 输入 | 预期产物 | 校验 | 用户确认 | ComfyUI | 失败退回 |
|---|---|---|---|---|---|---|---|
| G0 素材清点 | USER_INPUT_GUIDE §0.5/§2 | 用户素材 | 素材清单+确认摘要 | 三秒判断法 | 是（路径/结构参数） | 否 | 重问 |
| G1 知识索引 | KNOWLEDGE_SOURCE_INDEX | — | knowledge_trace | — | 否 | 否 | — |
| G2 引用权责 | reference-mapper | 参考图 | task/reference-map.json | schema + 歧义问用户 | 是（歧义图） | 否 | G0 |
| G3 原文定位 | Rev1.14 动作库 | G2 | 条目编号+来源入 trace | 完整条目铁律 | 否 | 否 | — |
| G4 候选比较 | 动作/运镜库 | G3 | ≥2 真实候选 | 铁律3 | 否 | 否 | — |
| G5 结构展开 | dance-choreography + h3-camera-director + video-segment-planner | 音乐 manifest/参考图 | choreography.json / camera-plan.json / segment-plan.json；LoRA 决策前置门 | 十要素自检门 | LoRA 清单确认 | 否 | G4 |
| G6 质量门 | quality-gates A–G | G1–G5 | 门禁结论 | 逐项勾选 | 否 | 否 | 对应阶段 |
| G7 合规审核 | DANCE_PROMPT_COMPLIANCE_AUDIT 10 项 | 逐段提示词 | task/prompt_audit.json | 10 项全过 | 否 | 否 | 重写时间窗 |
| G8 编译 | h3-multimodal-prompt | 通过审核的计划 | prompts/segNN.md | AddGuide ≤3 连续（§6.1） | P4 确认门后执行 | 仅 P5 | G7 不过禁标最终版 |

已验证冲突：dance-director §2 把 AUDIT 放在 h3-multimodal-prompt 之后，与 G7→G8 顺序相反（见冲突矩阵 D-1）。

## Drama 路线（权威流程 drama-director SD0–SD6）

| 阶段 | 读取 | 预期产物 | 校验 | 用户确认 | 失败退回 |
|---|---|---|---|---|---|
| SD0 前置门 | PRIVATE_LAYER/LORA_DECISION | task/lora_decision.json (approved) | status 检查 | 是（LoRA 候选清单） | 问用户 |
| SD0.5 节奏诊断 | script-craft | 诊断结论（会话工作区） | RHY/LINE 软警告 | 否 | — |
| SD1 剧本分析与资产 | novel-to-assets | assets[] + 节段表 | 资产只三类 | 资产清单确认 | — |
| SD2 空间调度 | decision-cards DC-03~07 | blocking + 美术基调 | — | 否 | SD1 |
| SD3 片型选择 | film-type-state-machine + DC-01 | grammar | — | 否 | SD2 |
| SD4 镜头设计 | 决策卡+总纲分组 | shots[] | 每场 ≤6 镜 + rule_id | 否 | SD3 |
| SD5 时间预算 | shortdrama-defaults | jobs[]（handoff 链） | 容量五项加总=时长 | 否 | SD4 |
| SD6 评审与校验 | h3-multimodal-prompt §9 | director_plan.json → 校验 → drama_score.json → prompts | validate_drama_plan check→score→check --project + validate_prompts | P4 确认门 | blocked/rework 退回对应 SD |

## Motion Transfer 路线（MT-0~9）

| 阶段 | 动作 | 预期产物 | 校验 | 用户确认 | 失败退回 |
|---|---|---|---|---|---|
| MT-0/1 | 意图分流 + P0 结构参数钉死 | P0 清单 | — | 是 | 问用户 |
| MT-2 | 五通道取证 + 能力门控 | task/video_forensics.json、choreography_breakdown.json | ffprobe 实测 | 否 | 重采样 |
| MT-3 | 中文复述 150–300 字 | 确认记录 | — | **是（沉默≠答复）** | 不写提示词 |
| MT-4 | 片型分流 + ≤15s 分段 | task/segment_plan.json | — | 切点确认 | MT-2 |
| MT-5 | 每段定制 H3（Ref2VA+ref_videos） | prompts/segNN.md | — | P4 展示 | MT-4 |
| MT-6~9 | 工作流条件门 → build → 确认门 → Runner | api-analysis、project.json、segments、merged.mp4 | analyze/build/run.log | 是（MT-8 唯一授权点） | 不授权即停 |

## Galgame 路线（GA-0~5）

| 阶段 | 动作 | 预期产物 | 校验 | 用户确认 |
|---|---|---|---|---|
| GA-0/1 | 意图分流 + Canon/路线/节点 | canon_ledger、bible、route_graph | — | 改编尺度 |
| GA-2 | 锚点图→确认→剧情图 | 锚点 PNG、.galgame_assets_state | galgame_assets.py --check | 是（锚点定稿，未定稿阻断） |
| GA-3 | 随包 qwen21 底料或用户工作流 → 现场转换 | workflows/image.api.json、image_map.json | 节点 ID 交叉校验 | 是 |
| GA-4 | 填 galgame.json | galgame.json | --check + --check-filled | 否 |
| GA-5 | 启动器/预生成/Ren'Py 导出 | UI、script.rpy | renpy_export_selfcheck | 可选 |

## 共享执行层（SH-1~5）与 Runner HTTP 行为（源码级，run_all.py）

| 端点 | Runner 行为 |
|---|---|
| POST /prompt | 提交与写 intent 同 try；HTTPError → fail 并落 failed+pre_submit=True（下次自动重试）；node_errors 原样透出；无 prompt_id 即 fail |
| GET /history/{pid} | 严格按 pid 取；error/failed → fail；success/completed 且 outputs 空 → fail；>60s 无 history 查 /queue，队列也无 → fail「任务已丢失」 |
| /ws WebSocket | 收 progress，失败退化为空心等待 |
| pick_output | 视频 kinds=("videos",) 兼容 images+metadata.kind=video；指定节点无产物即 fail |
| GET /view | 落盘 <512B 判无效；视频过 ffprobe 解码校验，否则拒写产物 |
| 防重复 | 产物存在且 >512B → 跳过；unknown fail-closed 禁重投；failed 非传输类需 --retry-failed；传输断连且 CF 无 pid → 自动重投，有 pid → fail 阻止重复 |

共享层阶段：SH-1 服务发现（在线→扫描 main.py→手动兜底）→ SH-2 工作流分析（ui_to_api、能力清单）→ SH-3 build.py（复制/改值/落盘 + validate_prompts，drama 连带 validate_drama_plan）→ SH-4 Runner（预检→资产段→视频段→ffmpeg 合成，.run_state.json）→ SH-5 停止契约（/interrupt + /queue clear）。
