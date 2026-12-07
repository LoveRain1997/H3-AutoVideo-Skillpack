# LoRA 写入夹具说明

这些 JSON 是按 LoraManager 公开的节点/字段结构**手工构造**的 API 格式夹具，用于在没有本地
ComfyUI 实例时回归 `tools/add_lora.py` 的适配器逻辑。

- `loramanager-loader.api.json`：Loader 的 `loras` 为 JSON 字符串，条目带 `lbw`/`curve` 等
  未知字段，用来验证"追加时保留原配置"。
- `loramanager-stacker.api.json`：Stacker → Loader 的 `lora_stack` 连接，用来验证下游唯一性检查。
- `wanvideo-select.api.json`：WanVideo 选择节点，用来验证"不支持独立 CLIP 强度"。

**未验证项**：真实插件导出的字段名与序列化形式可能随版本变化（`strength` vs `strength_model`、
字符串 vs 数组）。写入器对这两种形式都做了探测，但在拿到真实导出样本前，这些夹具不能作为
"已在真实实例通过"的证据；对应要求见 `LORA_DECISION.md` 与 `references/workflow-preflight-contract.md`。
