# 0.14.0 角色连续性测试计划

## 原则

- 只跑离线结构/合同测试；不启动模型、不连接 ComfyUI/Tela、不生成图片/视频。
- 结构测试证明“字段存在、绑定可核对、缺失会报错”，不证明脸/服装/声线在真实生成中稳定。
- 真实视觉身份、声线听辨、跨 Job 漂移由独立评审对真实产物判断。

## T0 快速自检（约 1 秒）

```powershell
python -m pytest -q tests\test_character_continuity_contract.py
```

覆盖：

- 一角色一语言一 base；variant 必须带 `variant_of + scope`；
- 台词缺少/未知/角色不匹配的 voice_profile 被报错；
- `description_hash` 与描述不一致被报错；
- Job Context 不再漏掉实际发声角色的 profile；
- speaker binding 按本 Job 发声顺序；
- 外观状态资产存在/owner/active/approval；
- 相邻 Job 换装必须有 transition；
- 旧 drama-plan / reference-map 示例仍通过 Schema。

## T1 影响面测试（约 1 分钟）

| 改动 | 必跑 |
|---|---|
| drama-plan / voice / appearance | `tests\test_character_continuity_contract.py`、`tests\test_drama_timeline_audio.py` |
| 参考权限 / 资产状态 | `tests\test_character_continuity_contract.py`、`tests\test_reference_scope.py`、`tests\test_reference_crop_real.py`、`tests\test_reference_resolution.py` |
| H3 提示词 / 审计 | `tests\test_h3_prompt_craft_audit.py`、`tests\test_h3_contracts_audit.py` |
| 版本 / manifest | `tests\test_portable_core.py` |

```powershell
python -m pytest -q tests\test_character_continuity_contract.py tests\test_drama_timeline_audio.py
python -m pytest -q tests\test_reference_crop_real.py tests\test_reference_resolution.py
```

## T2 全量（约 4–5 分钟）

只在本版本提交/推送时跑：

```powershell
python -m pytest -q
```

本版为跨合同变更，T2 必须跑。

## 真实行为回归（本次不执行）

| 回归 | 要验证的成品能力 | 状态 |
|---|---|---|
| CHAR-B01 | 同一角色三个 Job 同脸、同发型、同体型 | NOT_RUN |
| CHAR-B02 | 同一套服装跨 Job 保持，换装点有过程 | NOT_RUN |
| CHAR-B03 | 妆发/伤势/年龄状态按 scope 变化，不泄漏到下一场 | NOT_RUN |
| CHAR-B04 | 双胞胎/镜像/身体互换不融合，身份与声音归属可读 | NOT_RUN |
| VOICE-B01 | 同一角色跨 Job 固定声线描述，听感同一个人 | NOT_RUN |
| VOICE-B02 | 情绪变化只改 delivery，不改基础音色 | NOT_RUN |
| VOICE-B03 | `<Audio N>` 音色参考不复制原台词/原信号 | NOT_RUN |
| VOICE-B04 | 同一 Job 内同一人物 `(Sx)` 不串给听者 | NOT_RUN |

执行方法：

1. 用真实模型会话逐条生成，保存完整提示词、参考图/音频、模型与引擎版本；
2. 视觉由独立评审按脸/发型/体型/服装/妆发/伤势/年龄逐项对照参考图；
3. 声音由独立听辨 + 提示词对照，判断是否同一角色、是否只变 delivery；
4. 任何一项未跑只能记 `NOT_RUN`，不能把结构测试写成 PASS。

## 验收口径

| 层 | 判定 |
|---|---|
| 合同/结构测试 | PASS 才能提交 |
| 全量 pytest | PASS 才能推送 |
| 真实视觉/声线 | NOT_RUN，不得写成已解决 |
| 角色一致性能力 | 未验证，不得写成“已实现稳定同一张脸/同一个声音” |
