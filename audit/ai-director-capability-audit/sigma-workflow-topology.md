# sigma-workflow-topology —— Sigma 工作流节点拓扑证据

**对象**：`templates/dance-default-workflow/工作流-ui.json`（与用户提供的 `H3-官方长视频 () (1) (2) (2) (1)22.json` 逐节点同构，后者 65 节点，多出的 2 个为 ModelPreviewOverrideKJ 预览节点，不参与生成）。
**签名**：`tools/sigma_schedule.py::graph_signature` = `d1d6b4109e2d921c`（规范化拓扑签名：节点类 + 连线 + 同类实例结构序号 + sigma 分支事实，不含节点号；P1 碰撞修复后取值）。旧签名 `a6cd6140b14cf283`（只哈希类名）、`8f3e9e14884ebfd8`（不含同类实例序号、会漏检同类节点互换）均已废弃。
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

## 运行时语义（S1：ComfyUI 0.47.3 /object_info 实测）

- `ComfySwitchNode`（`comfy_extras.nodes_logic`，display "If/Else Switch"，experimental）：必填 `switch: BOOLEAN`；`on_false` / `on_true` 均为 `COMFY_MATCHTYPE_V3` 且 **`lazy: true`** → 运行时只求值被选中分支，未选中分支（含被 bypass 的续接链）不参与生成。证据来源：本机 ComfyUI 0.47.3 的 `/object_info` 接口返回的节点定义（含 python_module 与 lazy 标志），**不是**打开的源码文件——全盘搜索未在本机找到该节点的源码；证据级别为"运行时接口定义"，非"源码逐行核对"。
- `PrimitiveBoolean.value: BOOLEAN`（必填）——是被模板用来驱动 #159/#160/#175 的控制变量。
- `BasicScheduler`：11 项 scheduler 枚举、steps 1–10000、denoise 0–1；`ExtendIntermediateSigmas`：steps 1–100、start_at_sigma -1..20000、end_at_sigma 0..20000、spacing linear/cosine/sine。**节点定义没有 start≥end 约束**；模板观测值不属于合法域定义。
- `mode=4` 的 bypass 行为在 UI 图中可见（续接链整链 mode=4），但其真实执行语义仍需真机运行日志确认；本轮不把"bypass 节点绝对不执行"写成已验证事实。

## 与 API 图的关系

模板目录只提供 UI 图；API 图在实际工程中由 `cf-workflow-analyzer` / `tools/enable_continue_chain.py` 派生，节点号会变。因此 `tools/sigma_schedule.py` 不固定节点号，按“ComfySwitchNode + BasicScheduler/ExtendIntermediateSigmas 连线结构”发现角色，并记录 `graph_signature`；签名不匹配时拒绝套用旧映射。
