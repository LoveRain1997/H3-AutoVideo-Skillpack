# sigma-workflow-topology —— Sigma 工作流节点拓扑证据

**对象**：`templates/dance-default-workflow/工作流-ui.json`（与用户提供的 `H3-官方长视频 () (1) (2) (2) (1)22.json` 逐节点同构，后者 65 节点，多出的 2 个为 ModelPreviewOverrideKJ 预览节点，不参与生成）。
**签名**：`tools/sigma_schedule.py::graph_signature` = `a6cd6140b14cf283`（按类集合，不含节点号）。
**方法**：UI 原件逐节点 + 连线提取，非 MarkdownNote 推断。

## 逐节点表

| node_id | node_type | mode | input_slot / widget | connected_from | connected_to | widget_values | switch_state | controlled_by | semantic_role |
|---:|---|---:|---|---|---|---|---|---|---|
| 167 | BasicScheduler | 0 | SIGMAS out | — | #159 `on_false` | simple / 20 / 1.0 | — | #161（经 #159） | 主链·直连路径 |
| 200 | BasicScheduler | 0 | SIGMAS out | — | #201 `sigmas` | beta / 12 / 1.0 | — | #161（经 #159） | 主链·扩展上游 |
| 201 | ExtendIntermediateSigmas | 0 | SIGMAS out | #200 | #159 `on_true`; #202 展示 | 2 / 0.75 / 0 / linear | — | #161（经 #159） | 主链·扩展路径 |
| 159 | ComfySwitchNode | 0 | on_false / on_true / switch | #167 / #201 / #161 | #125 `sigmas` | [False]（未用） | 由 #161 决定：当前 True→on_true | #161 | **主链 Sigma 选择** |
| 125 | SamplerCustomAdvanced | 0 | sigmas | #159 | 输出路径 | — | — | — | 主采样器 |
| 177 | BasicScheduler | 4 | SIGMAS out | — | #175 `on_false` | simple / 20 / 1.0 | — | #161 | 续接·直连（bypass） |
| 203 | BasicScheduler | 4 | SIGMAS out | — | #204 `sigmas` | beta / 8 / 1.0 | — | #161 | 续接·扩展上游（bypass） |
| 204 | ExtendIntermediateSigmas | 4 | SIGMAS out | #203 | #175 `on_true`; #205 展示 | 2 / 0.75 / 0 / linear | — | #161 | 续接·扩展（bypass） |
| 175 | ComfySwitchNode | 4 | on_false / on_true / switch | #177 / #204 / #161 | #182 `sigmas` | [False]（未用） | 整链 bypass | #161 | **续接 Sigma 选择（未启用）** |
| 182 | SamplerCustomAdvanced | 4 | sigmas | #175 | — | — | bypass | — | 续接采样器 |
| 169 | LoraLoaderModelOnly | 0 | MODEL out | — | #160 `on_true` | turbo_4step / strength≈1.0 | — | #161 | 模型·Turbo LoRA |
| 170 | UNETLoader | 0 | MODEL out | — | #160 `on_false` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8 | — | #161 | 模型·基础主干 |
| 160 | ComfySwitchNode | 0 | on_false / on_true / switch | #170 / #169 / #161 | 采样模型输入 | [False]（未用） | 当前 True→on_true(Turbo LoRA) | #161 | **模型/LoRA 选择** |
| 161 | PrimitiveBoolean | 0 | BOOLEAN out | — | #159 / #160 / #175 `switch` | **True** | — | — | **共享控制变量（耦合根因）** |

## 结构裁决

1. **两个独立 Switch**（#159 主链、#175 续接链），不是“一个 Switch 的两个输入槽”；任务书 §6.2 问题 A 已核实。
2. #161 同时控制 #159 / #160 / #175 三个 Switch——**不是纯 Sigma 开关**。改它会连同模型/LoRA 路线一起切换。
3. 当前 #161=True → 主链实际生效的是 `beta/12 + Extend[2,0.75,0,linear]`（#200→#201→#159 on_true→#125），模型走 Turbo LoRA（#169→#160 on_true）。
4. 续接链整链 mode=4 bypass，不参与当前执行；其 `beta/8 + Extend` 组合是被旁路的支路。
5. 字段数 = BasicScheduler 3 + ExtendIntermediateSigmas 4 = **7 个参数字段** + 1 个控制变量；不是“5 个字段”。任务书 §6.2 问题 B 已核实。
6. `mode=4` 在本图中用于旁路续接链展示节点（#175/#177/#182/#203/#204）与若干参考/AddGuide 节点；其实际执行语义未在本轮真机验证。

## 与 API 图的关系

模板目录只提供 UI 图；API 图在实际工程中由 `cf-workflow-analyzer` / `tools/enable_continue_chain.py` 派生，节点号会变。因此 `tools/sigma_schedule.py` 不固定节点号，按“ComfySwitchNode + BasicScheduler/ExtendIntermediateSigmas 连线结构”发现角色，并记录 `graph_signature`；签名不匹配时拒绝套用旧映射。
