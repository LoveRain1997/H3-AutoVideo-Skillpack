# QA Issues（e2e-20261206）

## 会话实测修复（生产侧，已上 main 的 d9f8922 与任务侧修复，附证据）

| ID | 分类 | 问题 | 修复 | 回归 |
|---|---|---|---|---|
| I-1 | WORKFLOW_INVALID/IMPLEMENTATION_BUG | enable_continue_chain 叶子优先 VHS（gifs 键被 Runner 拒收）；disable 循环误杀链内 CreateVideo | 叶子优先 SaveVideo + reach 感知 disable + VHS→CreateVideo/SaveVideo 图内替换 | 双底稿派生实测（舞蹈 cont 39 节点、短剧 cont 36 节点全 SaveVideo） |
| I-2 | IMPLEMENTATION_BUG | 替换出的 SaveVideo 缺 format/codec → `SaveVideo.execute() missing 'format'`（S01 采样完成后崩溃） | 补 format/codec/format.codec 三参 | 舞蹈 v4 六段全出片 |
| I-3 | WORKFLOW_INVALID | Ref2VA 第三族参考槽 `ref_video_audios.*` 未随手术摘除 → 悬空 KeyError '154'（HTTP 400） | 五变体全量清理 | verify_workflow_inputs 悬空检查 |
| I-4 | WORKFLOW_INVALID | 孤儿 LoadVideo/LoadAudio（输入已摘、节点残留）执行时因示例文件缺失炸段 | 孤儿删除 | verify_workflow_inputs 孤儿检查 |
| I-5 | ARTIFACT_CONTRACT | 舞蹈音乐断链：首段 LoadAudio 孤儿化 + 续接 CreateVideo.audio 错接生成音轨（音乐未传入成片） | 按 v3 实战语义恢复（首段 130.audio←155；续接 213_cv.audio←155 + 191.ref_audios←155） | 六段产物 ffprobe 全部 video+audio |
| I-6 | ENVIRONMENT | comfy_input_dir 照抄旧任务值（Comfy-Desktop 共享目录），运行实例是 comfycache → Runner 暂存后 ComfyUI 读不到 | 改为运行实例真实 input 目录；登记为实例属性约束 | S02 注入成功 |
| I-7 | TEST_INFRASTRUCTURE | Runner 自建 .venv re-exec 在后台 pwsh 下必崩 | 使用 .venv 解释器直启（已验证）；bootstrap 行为待独立修复 | 舞蹈六段以直启方式全跑通 |
| I-8 | IMPLEMENTATION_BUG | ImageAddNoise strength 残留控制字 "fixed"（named widget 恢复缺陷） | 任务侧消毒为数值 | S02–S06 出片 |

## 文档/流程问题（Phase A 登记的 22 项冲突 + 8 组缺口，未在本分支实施修订）

| ID | 分类 | 级 | 摘要 |
|---|---|---|---|
| C-1 | DOC_CONTRADICTION | P1 | galgame-runtime：生图「必须用户提供」与 GALGAME_MODE/galgame-director「随包自带」相反 |
| C-2 | DOC_CONTRADICTION | P1 | GALGAME_MODE 引用不存在的 qwen21-图生图-api.json（幽灵副本） |
| C-3 | DOC_CONTRADICTION | P1 | AUDIT 与组装的先后顺序两说（dance-director §2 相反） |
| C-4 | DOC_CONTRADICTION | P1 | PROJECT_SCAFFOLD 与 EXPECTED_OUTPUT 两套「最终目录」样板 |
| C-5 | ARTIFACT_CONTRACT | P1 | segment_plan.json / segment-plan.json 双名；api-analysis.md / workflow-analysis.json 双名 |
| C-6 | DOC_CONTRADICTION | P1 | cf-workflow-analyzer 引用不存在的 runner/cf_client.py |
| C-7 | ARTIFACT_CONTRACT | P1 | reference-strategy refs/、keyframes/ 目录体系与 scaffold reference/ 固定树冲突 |
| C-8..C-22 | P2/P3 | | EXPECTED_OUTPUT 与 run_all.py 源码的 5 处行为描述滞后（阈值 512B/1KB、服务发现链、intent 重试、0.4s 下限、qwen21 清单）；段 ID S01/SEG01 示例违反固化规则；music-analysis duration 字段；GALGAME_MODE 章节乱序；reference-mapper 编号排版；lora_decision 依赖的 loras/ 目录不存在；EXPECTED_OUTPUT 声明的 workflow_validation.json/material_analysis.md 无生成器；6 类产物无 schema；workspace 机制此前缺失（本轮已补） |

核查为一致（不改）：LoRA/私有层询问时机、Drama 15s 容量语义、参考标签格式、AddGuide ≤3 单点权威（h3-multimodal-prompt §6.1）。

## 会话实测补充（生产运行发现）

| ID | 分类 | 问题 | 修复 | 状态 |
|---|---|---|---|---|
| I-9 | RUNNER_BUG | make_concat 用 concat demuxer 直拼混帧率段（首段 24fps vs 续接 15.5fps）→ merged DTS 非单调（1336>=1332 重复 142+ 次）→ 播放卡死 | 任务侧用 concat filter 逐段 fps=24 归一 + 重编码重合成（87.46s DTS 干净）| 已修任务产物；**Runner 的 make_concat 应加 fps 归一（建议 `-vf fps=24` 重编码或 concat filter），防再犯** |
| I-10 | ARTIFACT_CONTRACT | 续接段时长超请求（S03 请求 12.25s 实得 17.29s）：底稿帧数按 17.5Hz 换算、CreateVideo 以 15.5fps 落盘 | fps 归一 24 后总时长自然回落（87.46s）| 记录；短剧侧用 GetImageRange 截尾解决，舞蹈侧沿用底稿行为 |