# 最终交付：三种问题分开，不再有三把锁

> 2026-12-09 收敛。旧版“合同通过 + 评审批准 + 用户验收”三把锁已退役：它把格式、创作满意度和执行条件混成了一个门。

## 交付时只看三件事

| 检查 | 谁做 | 结论 |
|---|---|---|
| **格式 + 产物合同** | 统一入口 `python scripts/h3av.py check`（内部调度 `final_format.py` + `check_deliverables.py`） | `CONTRACT_PASS` / `CONTRACT_BLOCKED`；格式 PASS 不等于阶段 PASS，BLOCKED 按每条 ERROR 的 Path/Reason/Action 修 |
| **执行条件** | `runner/run_all.py --check` | `EXEC_READY` / `EXEC_BLOCKED`；缺工作流、文件、模型或硬件时如实报告 |
| **用户是否接受** | 用户 | 采纳评审建议、修改或按现状交付，由用户决定 |

## 明确退役

- `CONTRACT_PASS` / `REVIEW_APPROVED` 不再是交付前置；某份旧工程里仍有这些字段，只当历史记录。
- 80 分交付线、`quality-bar.json` 的 critical 阻断、`REVIEW_WAIVED` / `FINAL_ACCEPTED` 状态机都不再参与流程。
- 评审只跑一轮建议；没有“评审通过”这一状态。

## 成片证据的边界

`film-review.json` 只记录实际视频的技术事实与 `video_sha256`，默认 `visual_verification=not_run`。视频字节改变时旧回执不再适用于当前成片；旧回执缺哈希不能当作当前成片已验证。接缝观察回执另绑定实际源/目标、导演计划和参考清单哈希。技术检查通过、截图绑定成功和用户接受是不同结论。普通生成不需要视觉观察，用户明确提出的确认条件仍须遵守；不得以技术事实代签用户验收。

## 不要混淆

- 格式不合法 ≠ 作品不好：前者修文件，后者由用户判断是否采纳建议。
- 执行条件不足 ≠ 导演创作错误：前者补环境或换条件，不改分镜与台词。
- 创作不满意 ≠ 格式错误：前者回评审建议或重写，不由脚本拦。
