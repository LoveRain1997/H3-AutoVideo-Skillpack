# 工作流验证（分析结果的质检）

分析产出的 `workflow-analysis.json` 在交付/执行前必须过以下检查。本包没有自动跑
这套检查的脚本（不存在 `runner/cf_client.py`，勿引用）：逐项核对，可由 workflow-adapter 交叉复核。

## 1. 格式与完整性
- 顶层是字典且每项有 `class_type`；否则是界面格式 → 先转换。
- 统计 node_count 并与源文件对照（防手改漏节点）。

## 2. 输出可用性（一票否决项）
- 存在输出类节点 → `available=true`。
- 只有 VAEDecode/VAEDecodeAudio/CreateVideo 终端 → `available=false` + 缺失原因 +
  修复建议。**输出不可用时禁止生成执行脚本**（`analysis_status=degraded`）。

## 3. 输入可达性
- 每个声明 `available=true` 的输入都有 `consumer_path` 证据链（BFS 到条件/采样/
  输出）；`available=false` 的必须写原因。抽查提示词节点是否真在 Ref2VA 的
  `prompt` 入口上（而不是一个没人消费的孤儿文本框）。

## 4. 动态参数完备性
- 任务需要的每个参数（prompt/image/audio/seconds/seed/…）都有映射或明确
  `available=false`；audio 缺失时该任务退化为"无音乐模式"（如实告知，
  non_diegetic_music 仍可写文本设计）。

## 5. 类可用性（联机时）
- `GET /object_info` 对图内全部 `class_type` 求差集；缺类 = 目标 CF 没装对应
  插件/节点——先装再跑（或换工作流）。类在册但模型文件名不在 combo 列表 = 模型
  未就位（同样先补）。
- combo 取值核对：动态参数要填的 combo 字段（aspect_ratio 等）必须用图内原值或
  object_info 列表中的措辞。

## 6. 幂等与断点设计核对（交给 python-script-generator 前）
- 每段 fingerprint 覆盖：工作流 sha + 输入文件 sha + prompt/seconds/seed/尺寸。
- 断点恢复语义：done→跳过；submitted→查 /history 权威源；未提交→提交。
- 产出目录、合并策略（concat）已声明。

## 常见假成功清单（教训内化）

| 假象 | 真相 |
|---|---|
| 提交返回 200 | 只是排队成功；参数错在 node_errors 里（400）或执行后 outputs 为空 |
| 执行 0.01s 完成 | 部分输出校验失败被 CF 忽略（"Output will be ignored"）——查 node_errors 和保存节点 |
| 历史里有节点执行记录 | 不代表产物落盘——outputs 键为空 = 没有文件 |
| 类名相同 | 不同插件包的同名类字段完全不同（Text/Float 撞名事故）——以图内字段为准 |
