# 0.13.0 故事剧本交付测试计划

## 原则

- 合同测试只验文件、字段、路由与边界，不判断剧本好坏。
- 文学质量由 AI 编剧与独立评审判断，不由关键词、字数或场景数判分。
- 不启动模型、不连接 ComfyUI/Tela、不生成图片/视频。
- STORY-13–19 必须真实模型会话执行；未执行只能记 `NOT_RUN`。

## T0 快速自检（约 1 秒）

```powershell
python -m pytest -q tests\test_story_development_contract.py
```

覆盖：

- 故事开发文件齐全；
- 短剧完整交付九项、单集/多集分流；
- 大纲不能冒充剧本；
- 小说状态账本与章节完成门槛；
- STORY-01–19 用例齐全，且写明 `NOT_RUN` 规则。

## T1 影响面测试（约 1 分钟）

| 改动 | 必跑 |
|---|---|
| story-developer / 叙事文档 / 行为用例 | `tests\test_story_development_contract.py`、`tests\test_user_intent_contract.py` |
| 入口文档与知识源索引 | `tests\test_entry_consistency.py`、`tests\test_portable_core.py` |
| 版本 / manifest | `tests\test_portable_core.py`、`tests\test_compat.py` |

```powershell
python -m pytest -q tests\test_story_development_contract.py tests\test_user_intent_contract.py tests\test_entry_consistency.py
python -m pytest -q tests\test_portable_core.py
```

## T2 全量（约 4 分钟）

只在提交/推送/跨合同变更时跑：

```powershell
python -m pytest -q
```

本次版本/清单变化属于跨合同变更，T2 必须跑。

## 行为回归（本次不执行）

| 用例 | 要验证的成品能力 | 状态 |
|---|---|---|
| STORY-13 | 一句话直接交付完整单集短剧正文 | NOT_RUN |
| STORY-14 | 按 AI 判断自主完成，不反复追问 | NOT_RUN |
| STORY-15 | 爱情关系推进与情绪兑现 | NOT_RUN |
| STORY-16 | 悬疑公平线索与因果反转 | NOT_RUN |
| STORY-17 | 12 集连续剧主线与单集引擎 | NOT_RUN |
| STORY-18 | 喜剧来自人物与情境 | NOT_RUN |
| STORY-19 | 完整剧本交导演不重编 | NOT_RUN |

执行方法：

1. 用真实模型会话逐条输入 `story-regression-cases.md` 的 STORY-13–19；
2. 保存完整输出、模型版本、会话日期与所用 Skill 版本；
3. 由独立评审按案例的“必须/禁止”判断 PASS / NEEDS_REVISION；
4. 记录证据片段，不用关键词脚本自动判分；
5. 任何一项未跑，验收报告写 `NOT_RUN`。

## 验收口径

| 层 | 判定 |
|---|---|
| 文档/合同测试 | PASS 才能提交 |
| 全量 pytest | PASS 才能推送 |
| 真实模型 STORY-13–19 | NOT_RUN，不得写成 PASS |
| 文学质量 | 未验证，不得写成“成熟” |
