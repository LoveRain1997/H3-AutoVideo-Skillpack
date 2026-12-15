# P5 能力系统端到端验收清单

状态：P5 验收进行中。P0–P4 已提交不等于已验收。本次加入仓库级持续测试和受管工程编译回执回归测试；未在本文件预填 CI 或 GPU 通过状态。

## 验收分层

| 层 | 证据来源 | 通过条件 |
|---|---|---|
| 能力目录与组合解析 | tests/test_capability_engine.py、test_capability_combinations.py、test_capability_business_discovery.py | 合法组合可回溯，跨 Job 依赖不混用，未知不冒充可用 |
| 平台与策略 | tests/test_platform_readiness.py、test_generation_strategy.py | 实际候选身份与参数匹配，未实测视觉效果仍未知 |
| 逐 Job 编译 | tests/test_effective_job.py、test_build_model_plan.py、test_parameter_ledger.py | 真实工作流与模型绑定，不跨 Job 污染 |
| 决策到执行 | tests/test_dici_pipeline.py、test_capability_decision.py、test_capability_receipt_media.py、test_h3av_run_contract.py | 三个视频业务线用真实包内模板、模拟主机走 discover→resolve→review→build→receipt；漏决策、旧脚本、素材修改阻断 |
| 四路线结构及其他业务 | tests/test_e2e_flow.py、test_capability_business_discovery.py、各业务专项测试 | 结构与执行边界正确；Galgame 不套视频 Runner，image_only/story/creative_os 各走相应入口 |
| 跨系统 | GitHub Actions CPU acceptance | Ubuntu/Windows 两个 job 均真实执行完毕，失败为 0；逐项解释跳过及收集失败 |
| 真机与作品 | 用户实际 CF/Tela 环境，真实工程与视频/音频、独立 AI 评审 | 真实成功生成、逐 Job 参数生效、参考/音频/连续性与导演需求一致 |

## 复现

在完整仓库根目录（不是工程目录）：

```bash
python -m pip install -r requirements-dev.txt
python scripts/h3av.py test
python -m pytest tests/test_dici_pipeline.py -v
```

需系统可用的 FFmpeg/FFprobe；Windows 测试按用例要求使用 PowerShell。CI 使用正式测试入口的底层 pytest 并包含 slow 用例，保存 JUnit XML，不安装视频模型或真实引擎。CPU fixture 使用合成素材与假 Tela，不代表 GPU 成片。CI 不自动发版、不自动修复、不改动用户工程。

## 本轮静态复查修复

1. 正式运行门禁现在绑定实际工程内 task/build.py 与 run_all.py，缺失/陈旧脚本不签发回执；不会自动覆盖用户文件。
2. Tela 合法空 LoRA 标记 none 和零强度不再误判为未授权效果；非有限强度和未知模式仍拒绝。
3. 受管 CF 构建不再顺带生成未经决策的 Tela 工程视图；历史非受管导出保持兼容。
4. 修复 run 合同测试 mock 未接收 runtime 关键字的接口漂移；新增真实无回执阻断用例。

## 验收记账

每次记录 commit SHA、操作系统、Python 版本、完整收集数、pass/fail/skip、失败测试名称与日志路径。不能把不同提交、局部函数测试、排队中任务或已创建 CI 文件合并成全量通过。运行失败应先定位产品缺陷、测试夹具漂移、环境缺失三类，再修复并复跑；不得删除合法失败用例来制造绿色状态。

真实 GPU 与视觉验收另行记录：CF Direct/Extended 整体组合对照、Tela Ref2VA/FL2VA/pi-H3、舞蹈音频/短剧首尾帧/动作迁移源视频、相同条件的配对 seed。没有样片时保持未验证，不提高目录证据等级。

参考：[GitHub Actions Python CI](https://docs.github.com/en/actions/tutorials/build-and-test-code/python)、[workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)。
