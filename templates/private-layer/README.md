# 私人创作资料库模板

普通用户不需要复制本模板。AI 首次执行 `python scripts/h3av.py init` 或旧用户补建 `python scripts/h3av.py private init` 即可。默认 `ComfyUI/models/loras/.h3-private`，无 CF 则使用 `H3AV_HOME/private`，明确指定的 `H3_PRIVATE_ROOT` 与已登记旧库继续有效。

```text
<private-root>/
├── manifest.json
├── experiences/       # 经用户确认的精炼经验（private save）
├── lora-triggers/     # 旧版私人触发词知识（不覆盖同名元数据）
├── prompt-styles/
└── identity/
```

查看路径及授权：`python scripts/h3av.py private status`。对话中可直接说“把这次经验记下来”；AI 经同意后保存，后续按授权检索相关经验。无需手工填写 manifest。高级用户仍可按旧模板登记已有 md/图，保留原文件。所有资料均在公开 Skillpack 之外；不得提交 Git。完整流程见 `PRIVATE_LAYER.md`。
