# AI-Driven Test Protocol（AI 驱动测试协议 · 固化）

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

> 本协议定义「AI 按 skill 流程走完测试」的标准做法。与 `tools/e2e_flow.py`（结构冒烟脚本）
> 互补：脚本验证结构契约，本协议验证 **AI 按 skill 文档驱动时每一步的真实决策与产物质量**。
> 每次执行产出 `reports/qa/ai-driven-<date>/`，含 RUN_LOG（逐步决策记录）与全部产物。

## 测试素材基准（synthetic_fixture=true，全部原创，可提交）

| 素材 | 规格 | 机检判据 |
|---|---|---|
| 测试音乐 | 24s、120BPM 节拍音（ffmpeg aevalsrc 生成，逗号须转义 `\,`） | `analyze_audio.py` 实测 BPM 与真值 120 误差 ≤3% |
| 测试歌词 | 5 句 ×4s（8 拍/句）SRT，与节拍对齐 | 切句边界落在气口 |
| 测试图片 | 角色参考（红调 320×568）+ 场景参考（蓝调 320×568） | reference-mapper 能区分 identity/environment |
| 动作迁移源 | 32s、每 8s 硬切色块（切点可机检：8/16/24） | 场景检测切点 = 预期值 |
| 测试故事（drama） | 原创微型故事，1 场 2 拍 2 镜 1 Job | final_format 格式检查 → 独立评审建议（不要求 approved） |
| 测试故事（galgame） | 原创微分支，7 节点 1 选择 2 结局 | launcher --check + --check-filled |

## AI 驱动流程（每路线）

1. **W0–W3**：按 `PROJECT_WORKSPACE.md` 建工作区、登记素材（SHA-256）、记录确认。
2. **P2 意图**：intent-router 判定，写 manifest.mode。
3. **P3/P4 按路线**：严格走该路线 SKILL 的阶段（dance G 流程 / drama SD / MT 取证与
   §5A 长视频切割 / galgame Canon→锚点→节点）。
4. **P5 提示词**：h3-multimodal-prompt 编译，H3 BODY 英文完整。
5. **P6 机检**：全部产物过格式检查；格式错按位置修，不把语义提醒当失败。
6. **P7**：产物清单 + 待裁决问题交用户（真实生成必须单独授权）。

## 机检判据汇总（格式错误必须为零；语义提醒如实记录）

| 校验 | 命令 | 判据 |
|---|---|---|
| BPM | analyze_audio.py | 与真值误差 ≤3% |
| MT 切点 | 场景检测 + 对照 | 合成源切点 = 预期位置 |
| MT 段长 | segment_plan.json | 不超过已锁定引擎上限（CF 15.05s；Tela single_pass 651 帧，更长按 window_plan） |
| Drama 计划 | `tools/final_format.py <项目根>` | 0 个格式错误；`N_*` 只记录 |
| MT/Dance 映射 | verify_workflow_inputs.py --map | 无孤儿/悬空/错位 |
| 提交前全量预检 | verify_workflow_inputs.py（可加 --ui/--server/--models-root） | 0 error（契约见 workflow-preflight-contract.md） |
| 发布门（不接受降级） | verify_workflow_inputs.py --require-live --require-models | 0 error；缺实例/模型目录时必须报 LIVE_REQUIRED / MODELS_REQUIRED 而非 note |
| PNG 工作流恢复 | read_comfy_png.py | 至少恢复一份可解析工作流 |
| 发布脱敏 | sanitize_workflow.py | needs_user_confirm 为空 |
| LoRA 元数据 | lora_metadata.py | status=ok，或如实 unknown（不编造强度） |
| LoRA 决策门 | lora_decision.py check | 0 problem（approved + 已确认 + 数字强度） |
| LoRA 写入 | add_lora.py --decision | 退出码 0，且回读与决策一致 |
| Galgame 结构 | galgame_launcher.py --check | 检查通过 |
| Galgame 填充 | --check --check-filled | 填充质量门通过 |

## 已知边界（诚实）

- 合成音乐/图片/视频不含真实人物与舞蹈 → 动作库定位、动作反推覆盖如实记 FIXTURE_GAP/PARTIAL。
- H3 出片长度不精确（用户确认的已知行为），产物长度不做机检。
- 真实 ComfyUI 生成属于生产授权阶段（参考：舞蹈 v4 六段生产运行为单独授权）。


