# 用户私有资料层（Private Layer）模板

用途：把你自己的 LoRA 触发器、特殊提示词写法、身份锚点图沉淀在**本地**，让 AI 在生成深层 H3 提示词之前先学一遍，但**这些资料绝不进入 skillpack 的公开 git 仓库**。

## 目录结构（复制到本地后使用）

```
<h3-private-root>/
├── manifest.json          # 索引（从 manifest.template.json 复制后填写）
├── lora-triggers/
│   └── dance-h3.md        # 每个 LoRA 一份：触发词 / 何时用 / 权重 / 搭配
├── prompt-styles/
│   └── dance-style.md     # 你的特殊提示词写法、句式、禁用词
└── identity/
    └── <角色>.md          # 私人角色锚点：图路径 + 外貌锚定写法
```

## 三步建立

1. **复制模板**：把本目录整个复制到本地私有位置（推荐仓库外，如 `C:\Users\<you>\.h3-private\` 或 `D:\H3-private\`；如果你放在仓库内，`.gitignore` 已排除 `private-layer/` 与 `.h3-private/`，不会被推送）。
2. **填 manifest.json**：按 dance / drama / galgame 三方向列出该方向要加载的文件；`enabled: false` 的方向不加载。
3. **设环境变量**：`H3_PRIVATE_ROOT=<你的私有目录绝对路径>`（用户级环境变量，不写进仓库）。

## AI 使用协议（见 PRIVATE_LAYER.md）

- **每次任务 P0 先问**"是否启用本地私有资料层"，你确认后才读。
- 按 intent-router 判定的方向，只加载该方向 `enabled` 的条目。
- 加载的资料作为"用户私有权威"，优先级高于 skillpack 公版规则，**但低于你当场指令**。
- 私有层里的 LoRA 触发词/图路径若与实际不符，以你当场说明为准，并提示你更新 manifest。

## 隐私红线

- 不要在这里放密钥、账号、真实姓名等无关隐私。
- 不要把本目录或其中文件 `git add`（即使 `.gitignore` 已排除，也请手动确认 `git status` 看不到）。
- skillpack 的 manifest 只登记本模板目录的结构，**不登记任何真实私有资料**。
