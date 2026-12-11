# 0.16.0 TEST PLAN

## 自动化

- `tests/test_keyframe_binding.py` 6 项：
  - 三张关键帧编译为一个 `keyframe_groups`，同一 Subject / instance，提示词注入时间绑定段；
  - 同一角色两个 Subject 直接失败；
  - 两个 `primary` 实例直接失败；
  - 显式 `reflection` 第二实例允许，并保留 `primary_instance`；
  - 缺 `shot_id` 直接失败；
  - `native_keyframe` 不被静默降级为软约束。
- `tests/test_reference_resolution.py` 14 项：确认既有继承、槽位、注入、一镜到底逻辑未回退。
- `tests/test_portable_core.py`：清单逐条哈希与磁盘一致。

## 全量

`python -m pytest -q`

## 真实模型

`NOT_RUN`。结构测试不能替代同人/分身/残影的真视觉评估。
