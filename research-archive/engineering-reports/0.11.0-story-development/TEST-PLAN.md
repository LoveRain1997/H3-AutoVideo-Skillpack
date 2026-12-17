# 0.11.0 故事开发测试计划

## 原则

- 不启动模型，不连 ComfyUI/Tela，不做真实生成。
- 脚本只验合同与文档边界，不判断故事是否好看。
- 分层执行，避免每次都跑全量。

## T0 静态检查（每次改文档后，秒级）

```powershell
python -m pytest tests/test_story_development_contract.py -q
```

覆盖：

- 新增文件存在；
- `story_seed` 是预路由而非 mode；
- `creative-context/v2` 的 route 枚举仍只有四条执行路线；
- 入口、用户向导、下游 Skill 的边界文案；
- 固定字数/每章钩子等冲突项没有回流；
- STORY-01–12 案例齐全；
- 故事开发没有偷渡脚本门禁。

## T1 定向合同（改路由/入口后）

```powershell
python -m pytest tests/test_story_development_contract.py tests/test_user_intent_contract.py -q
```

预期：22 passed。

## T2 全量（推送/发版/跨合同变更前）

```powershell
python -m pytest -q
```

只在这一步跑全量；T2 通过后才提交推送。若失败，先判断是本次改动、环境依赖还是既有跳过项，不把 skip 当 pass。

## 手工行为评估（模型可用时，不在本次执行）

按 `references/narrative/story-regression-cases.md` 的 12 个案例逐条看行为：

- 是否先理解/复述；
- 是否给 2–3 个方向；
- 是否只问一个关键问题；
- 是否区分事实/推断/提案/授权；
- 是否越级写镜头/提示词/引擎。

记录格式在案例文档末尾。结论只能是 PASS / NEEDS_REVISION，不能把“没跑”写成 PASS。

## 本次验收口径

| 层 | 状态 |
|---|---|
| T0 故事合同 | PASS（17 项） |
| T1 定向 | PASS（22 项） |
| T2 全量 | 见验收结果 |
| 模型行为 | NOT_RUN（用户明确不启动模型） |
| ComfyUI / Tela | NOT_CONNECTED |
