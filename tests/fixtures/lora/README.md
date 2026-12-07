# LoRA 写入夹具说明

这些 API 格式夹具的**节点类型、字段名与序列化形态来自真实插件**，不再是按公开文档猜的：

- 依据版本：`comfyui-lora-manager` 0.8.30（`E:\comfycache\ComfyUI\ComfyUI\custom_nodes\comfyui-lora-manager`）
- 节点 `INPUT_TYPES`：`py/nodes/lora_loader.py`、`lora_stacker.py`、`wanvideo_lora_select.py`
- `loras` 运行时形态：`py/nodes/utils.py::get_loras_list`（数组 / `{"__value__": [...]}`）
- 条目字段与默认值：同上 + `example_workflows/Lora_Manager_Basic.json`、`wanvideo_1_3B_control_lora_example_01.json`
- 输出节点：`py/nodes/save_image.py`（`OUTPUT_NODE = True`，`NAME = "Save Image (LoraManager)"`）

文件用途：

- `loramanager-loader.api.json`：Loader 数组形态；两条真实条目（一条启用、一条禁用），禁用行带
  `lbw`/`curve` 行级配置，用来验证"追加时保留原配置、且不把行级配置复制给新行"；`text` 是
  真实 LoRA 语法。
- `loramanager-loader-v3.api.json`：Loader 的 `{"__value__": [...]}` 新形态，验证写回保持外层对象。
- `loramanager-stacker.api.json`：Stacker → Loader 的 `lora_stack` 连接，验证下游唯一性。
- `wanvideo-select.api.json`：WanVideo 选择节点（含 `low_mem_load` / `merge_loras`），验证
  "不支持独立 CLIP 强度"。
- `loramanager-save-image.api.json`：Checkpoint → Lora Loader → CLIPTextEncode → KSampler →
  VAEDecode → `Save Image (LoraManager)`，验证输出节点识别与可达性判定。
- `DANCE-minimax-h3.metadata.json`：符合 `docs/metadata-json-schema.md` 的真实 schema
  （`usage_tips` 是 JSON 字符串、触发词在 `civitai.trainedWords`）。

已真机核对的是**结构**（源码 + 官方示例工作流）；未在每个 ComfyUI 版本上跑过完整的
`POST /prompt`，因此这里仍不声称"执行成功已验证"。
