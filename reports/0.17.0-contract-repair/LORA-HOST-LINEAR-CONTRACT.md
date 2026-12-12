# LoRA Host Linear Capability Contract（0.17.0 专项设计）

- 适用基线：`story-development-rev1` / `372916c`
- 触发事故：Tela v0.5.4 下 Mystic LoRA 的音频目标层没有宿主 Linear，加载失败/被跳过
- 本文件只做设计，不修改仓库，不启动 J01，不生成剪枝文件
- 结论：**兼容性判定的第一对象不是 LoRA 文件名，也不是 checkpoint 结构，而是“当前引擎二进制是否注册并实现了每一个 LoRA 目标层”**

---

## 0. 裁决摘要

1. **根因成立。** Tela v0.5.4 的 `native/src/models/h3/dit.cpp` 的 `linears()` 只注册：
   - `diffusion_model.blocks.*`
   - `diffusion_model.token_refiner.blocks.*`
   - `diffusion_model.condition_proj`

   没有注册：
   - `diffusion_model.audio_patch_proj`
   - `diffusion_model.final_layer.audio_out`

   v0.5.4 的 `lora_policy.cpp` 能识别 `audio_patch_proj` 这类前缀，但“识别键名”不等于“注册宿主层”。这两个能力必须分开检查。

2. **v0.5.19 的边界成立。** v0.5.19 增加 `H3Linears` 分组，包含音频输入投影和音频输出头，并由 `has_audio` 控制注册；`dit_branch.cpp` 增加对应加载处理。v0.5.18 仍不应被推定具备该能力。

3. **剪枝方案是旧版引擎兼容适配，不是修复 checkpoint。** 删除的是 Mystic LoRA 对两个音频 Linear 的增量适配，不是 H3 主干的音频模块。checkpoint 保留音频模块，基础模型的音频输入/输出能力不因此关闭；Mystic 在这两个目标层上的特殊效果会缺失，必须由实际成片评估。

4. **原始文件必须保留，剪枝版是单独派生资产。** 派生记录必须绑定源/派生 SHA256、删除目标、张量数、兼容运行时与实际加载证据。

5. **自动加载判定升级为六段链：**

```text
LoRA 文件
  → 引擎版本 / 二进制身份
  → 引擎宿主层注册表（registered_host_linears）
  → 目标模块（LoRA 实际包含的键）
  → checkpoint / quant / load_mode
  → 实际加载结果
```

引擎版本不是日志字段，是兼容性判定的正式输入。

6. **J01 的两项决策必须分开记录：**
   - NVFP4 是 RTX 5080 16GB 档的硬件/显存选择；
   - Mystic 剪枝版是 Tela v0.5.4 的运行时兼容选择。

   不能把第二个问题的修复归功于第一个选择。

7. **没有 Render 成功记录之前，不得标 `VERIFIED`。** 静态注册表检查通过，不等于完整 Render 成功。

---

## 1. 三个层次，必须分开

| 层次 | 字段 | 回答的问题 | v0.5.4 例子 |
|---|---|---|---|
| 1 | `recognized_tensor_prefixes` | 引擎的解析/策略层认识哪些键名？ | 认识 `audio_patch_proj` 前缀 |
| 2 | `registered_host_linears` | 引擎实际注册了哪些可接收 LoRA 的 Linear 宿主层？ | **没有** `audio_patch_proj` / `final_layer.audio_out` |
| 3 | `implemented_load_handlers` | 引擎是否真的实现了把 LoRA 增量写进该层的处理？ | 没有对应 handler |

只有三层全部通过，才能认定某个目标层可用。

```text
recognized_tensor_prefixes  ──┐
registered_host_linears     ──┼──> target_usable = true
implemented_load_handlers   ──┘
```

### 1.1 为什么不能只看 `lora_policy.cpp`

`lora_policy.cpp` 的“识别”只说明：

- 解析器不会因为未知前缀直接报错；
- 策略层可以为该键名分类；
- 但它不创建 `Linear` 宿主，也不保证加载器有写入路径。

所以必须把“识别”和“注册/实现”拆开。事故中的误判正是把第一层当成了第二层。

### 1.2 不能只看版本号大小

- `0.5.19 > 0.5.4` 不代表所有 0.5.19 二进制都具备音频头；
- 本机可能是自定义构建、裁剪构建、不同 commit；
- 版本号相同但二进制 SHA256 不同，也必须重新验证。

因此兼容记录必须绑定精确运行时身份：

```text
tela_binary_sha256
+ tela_version
+ checkpoint_sha256
+ lora_sha256
+ quant
+ load_mode
+ host_linear_registry_sha256
```

---

## 2. 数据契约

### 2.1 Tela 宿主层注册表

建议放在 `templates/tela/profiles.json` 的顶层 `lora_host_linears`，保持“Tela 能力唯一来源是 profiles.json”的既有约束：

```json
{
  "lora_host_linears": {
    "schema": "tela-lora-host-linears/v1",
    "versions": {
      "0.5.4": {
        "recognized_tensor_prefixes": [
          "diffusion_model.blocks.",
          "diffusion_model.token_refiner.blocks.",
          "diffusion_model.condition_proj",
          "diffusion_model.audio_patch_proj",
          "diffusion_model.final_layer.audio_out"
        ],
        "registered_host_linears": [
          "diffusion_model.blocks.*",
          "diffusion_model.token_refiner.blocks.*",
          "diffusion_model.condition_proj"
        ],
        "implemented_load_handlers": [
          "diffusion_model.blocks.*",
          "diffusion_model.token_refiner.blocks.*",
          "diffusion_model.condition_proj"
        ],
        "evidence": {
          "source": "tela v0.5.4 native/src/models/h3/dit.cpp#L628-L636",
          "note": "lora_policy 识别 audio 前缀，但 linears() 未注册宿主层"
        },
        "tested_binary_sha256": []
      },
      "0.5.19": {
        "recognized_tensor_prefixes": [
          "diffusion_model.blocks.",
          "diffusion_model.token_refiner.blocks.",
          "diffusion_model.condition_proj",
          "diffusion_model.audio_patch_proj",
          "diffusion_model.final_layer.audio_out"
        ],
        "registered_host_linears": [
          "diffusion_model.blocks.*",
          "diffusion_model.token_refiner.blocks.*",
          "diffusion_model.condition_proj",
          "diffusion_model.audio_patch_proj",
          "diffusion_model.final_layer.audio_out"
        ],
        "implemented_load_handlers": [
          "diffusion_model.blocks.*",
          "diffusion_model.token_refiner.blocks.*",
          "diffusion_model.condition_proj",
          "diffusion_model.audio_patch_proj",
          "diffusion_model.final_layer.audio_out"
        ],
        "evidence": {
          "source": "tela v0.5.19 native/src/models/h3/dit.cpp#L733-L784; dit_branch.cpp",
          "note": "H3Linears 分组，has_audio 控制注册"
        },
        "tested_binary_sha256": []
      },
      "0.5.18": {
        "recognized_tensor_prefixes": [
          "diffusion_model.blocks.",
          "diffusion_model.token_refiner.blocks.",
          "diffusion_model.condition_proj",
          "diffusion_model.audio_patch_proj",
          "diffusion_model.final_layer.audio_out"
        ],
        "registered_host_linears": [
          "diffusion_model.blocks.*",
          "diffusion_model.token_refiner.blocks.*",
          "diffusion_model.condition_proj"
        ],
        "implemented_load_handlers": [
          "diffusion_model.blocks.*",
          "diffusion_model.token_refiner.blocks.*",
          "diffusion_model.condition_proj"
        ],
        "evidence": {
          "source": "按用户裁决：0.5.18 仍应拒绝音频目标层",
          "note": "需在拿到 0.5.18 二进制后用实测复核"
        },
        "tested_binary_sha256": []
      }
    }
  }
}
```

### 2.2 运行时兼容记录

```json
{
  "schema": "lora-runtime/v1",
  "lora": {
    "path": "ComfyUI/models/loras/MysticXXX_MMH3-V5-ref2va.safetensors",
    "sha256": "...",
    "tensor_count": 164,
    "target_prefixes": [
      "diffusion_model.audio_patch_proj",
      "diffusion_model.final_layer.audio_out",
      "diffusion_model.blocks.*",
      "diffusion_model.token_refiner.blocks.*"
    ]
  },
  "engine": {
    "name": "tela",
    "version": "0.5.4",
    "binary_path": "...",
    "binary_sha256": "...",
    "host_linear_registry_sha256": "..."
  },
  "checkpoint": {
    "path": "minimax-h3-ref2va-nvfp4.safetensors",
    "sha256": "..."
  },
  "quant": "dit=nvfp4a8,vae-video-dec=int8",
  "load_mode": "branch",
  "status": "UNSUPPORTED_TARGET",
  "unsupported_targets": [
    "diffusion_model.audio_patch_proj",
    "diffusion_model.final_layer.audio_out"
  ],
  "evidence": [],
  "checked_at": "2026-12-12T12:00:00+08:00"
}
```

### 2.3 派生记录

```json
{
  "schema": "lora-derivation/v1",
  "source": {
    "path": "MysticXXX_MMH3-V5-ref2va.safetensors",
    "sha256": "...",
    "tensor_count": 164
  },
  "derived": {
    "path": "MysticXXX_MMH3-V5-ref2va-tela504.safetensors",
    "sha256": "...",
    "tensor_count": 160
  },
  "removed_targets": [
    "diffusion_model.audio_patch_proj",
    "diffusion_model.final_layer.audio_out"
  ],
  "removed_tensor_count": 4,
  "retained_tensor_count": 160,
  "retained_tensor_integrity": "byte_identical",
  "compatible_runtime": [
    {
      "engine": "tela",
      "version": "0.5.4",
      "binary_sha256": "..."
    }
  ],
  "reason": "Tela 0.5.4 has no registered host Linear for audio_patch_proj / final_layer.audio_out; user approved dropping Mystic's increments on these two targets.",
  "user_confirmed": true,
  "created_at": "2026-12-12T12:00:00+08:00"
}
```

硬约束：

- 只允许重写 Safetensors header 和必要 offset；
- 160 个保留张量必须逐个核对 `dtype`、`shape`、原始字节；
- 不得重新编码、重排或量化保留张量；
- 不得删除未知张量；
- 只有被明确识别为“可选、且用户确认可舍弃”的模块，才允许进入 `removed_targets`；
- 原始文件永不覆盖。

---

## 3. 状态与自动选择

### 3.1 状态

| 状态 | 含义 | 自动加载 |
|---|---|---|
| `VERIFIED` | 精确引擎二进制 + 目标层 + checkpoint/quant/load_mode 全部验证，且有实际加载成功记录 | 允许 |
| `UNSUPPORTED_TARGET` | 当前引擎没有对应宿主层/加载处理 | 阻断 |
| `COMPATIBLE_PRUNED` | 使用经过记录的兼容剪枝版，且剪枝版静态检查通过 | 允许进入实际加载测试 |
| `UNVERIFIED_RUNTIME` | 引擎版本或二进制身份未知/未登记 | 阻断自动加载 |
| `LOAD_FAILED` | 实际加载失败 | 记录错误，不得伪报 `PASS` |

`COMPATIBLE_PRUNED` 不是 `VERIFIED`。它只表示“允许尝试”，不表示“已验证”。

### 3.2 自动选择规则

#### Tela v0.5.4

| LoRA | 判定 | 动作 |
|---|---|---|
| Mystic 原版（含音频目标层） | `UNSUPPORTED_TARGET` | 拒绝加载 |
| 经过核验的 160 键剪枝版 | `COMPATIBLE_PRUNED` | 允许进入实际加载测试 |
| 不含音频目标层的普通 LoRA | `VERIFIED` / `UNVERIFIED_RUNTIME` | 按运行时身份判定 |

#### Tela v0.5.19

| LoRA | 判定 | 动作 |
|---|---|---|
| Mystic 原版 | 优先 `VERIFIED`（需实际加载） | 优先测试全量版 |
| 剪枝版 | `COMPATIBLE_PRUNED` | 只作为用户明确选择的兼容变体，不自动替代原版 |

#### 其他版本 / 未知二进制

| 条件 | 判定 |
|---|---|
| 版本已登记但二进制 SHA256 未登记 | `UNVERIFIED_RUNTIME` |
| 版本未登记 | `UNVERIFIED_RUNTIME` |
| 只有版本号更大、没有宿主层证据 | 不得推定兼容 |
| 静态检查通过但未实际加载 | 不得标 `VERIFIED` |

### 3.3 判定顺序

```text
1. 读 LoRA Safetensors header，得到所有 tensor keys
2. 归一化目标前缀，找出 audio_patch_proj / final_layer.audio_out 等目标
3. 读 Tela binary --version + sha256
4. 查 profiles.lora_host_linears[version]
5. 校验 binary_sha256 是否在 tested_binary_sha256
6. 三层比对：recognized / registered / implemented
7. 读 checkpoint sha256 + quant + load_mode
8. 查 lora-runtime 缓存（精确六元组）
9. 无缓存 → 静态判定；有缓存 → 校验是否仍匹配
10. 只有实际 Render 成功 → 写 VERIFIED
```

---

## 4. 剪枝派生工具设计

新增 `tools/lora_prune.py`：

```text
python tools/lora_prune.py \
  --source <original.safetensors> \
  --out <derived.safetensors> \
  --remove-target diffusion_model.audio_patch_proj \
  --remove-target diffusion_model.final_layer.audio_out \
  --confirm-user-approved \
  --record task/lora-derivations/<name>.json
```

行为：

1. 只读源文件 header，列出所有 keys；
2. 只删除 `--remove-target` 精确匹配的 keys；
3. 对保留张量做 byte-identical 复制；
4. 重写 header 与 offset；
5. 重新打开派生文件，核对：
   - tensor count = 160；
   - 每个保留张量的 dtype/shape/bytes 与源一致；
   - 删除目标不再存在；
6. 写 `lora-derivation/v1` 记录；
7. 不覆盖源文件；输出路径必须是新文件。

禁止：

- `--force` 删除未知张量；
- 自动猜测“看起来像音频”的前缀；
- 为了让门禁通过而删除 `blocks.*`；
- 把剪枝版写回原文件名。

新增 `tools/lora_compat.py`：

```text
python tools/lora_compat.py check \
  --lora <path> \
  --engine tela \
  --tela-bin <path> \
  --checkpoint <path> \
  --quant "dit=nvfp4a8,vae-video-dec=int8" \
  --load-mode branch \
  --json
```

输出 `lora-runtime/v1`，并把结果写入 `task/lora_decision.json` 的 `runtime` 段或独立 `task/lora-runtime.json`。

---

## 5. 与现有 Skillpack 的接线

| 文件 | 改动 |
|---|---|
| `templates/tela/profiles.json` | 新增 `lora_host_linears`，按版本登记三层能力与证据 |
| `tools/lora_compat.py`（新） | 读取 LoRA header、Tela 版本/二进制 SHA、checkpoint/quant/load_mode，输出状态 |
| `tools/lora_prune.py`（新） | 受控派生兼容剪枝版，写派生记录 |
| `tools/lora_decision.py` | `schema_version` 升 3；新增 `runtime` 段；兼容读 v2 |
| `tools/add_lora.py` | 写工作流前调用 `lora_compat.check()`；`UNSUPPORTED_TARGET` / `UNVERIFIED_RUNTIME` 拒绝 |
| `runner/run_all.py` | 生成前复核 `lora-runtime`；实际 Render 后写 `LOAD_FAILED` / `VERIFIED` |
| `tools/decision_status.py`（0.17.0 新增） | 把 LoRA 状态投影到 `APPLIED/SKIPPED/DEFERRED`，并保留 `UNSUPPORTED_TARGET/COMPATIBLE_PRUNED/LOAD_FAILED` |
| `schemas/lora-runtime.schema.json`（新） | 运行时兼容记录 |
| `schemas/lora-derivation.schema.json`（新） | 剪枝派生记录 |
| `core/quality/lora-host-linear-contract.md`（新） | 规范解释、失败案例、审查边界 |
| `tests/test_lora_host_linears.py`（新） | 五组版本回归 |
| `tests/test_lora_prune_integrity.py`（新） | 保留张量 byte-identical、header 重写、未知张量拒绝 |

### 5.1 与 `creative_decisions.lora` 的关系

- `creative_decisions.lora[].decision` 仍回答“要不要用”；
- `creative_decisions.lora[].execution_status` 回答“执行到哪一步”；
- `lora_decision.json.runtime.status` 回答“当前运行时能不能承载”；
- 三者不能互相替代。

投影：

```text
creative_decisions.lora[].decision = use
  + lora_decision.candidates[].decision = enable
  + lora_decision.candidates[].user_confirmed = true
  + lora_runtime.status = VERIFIED
  → execution_status = APPLIED

lora_runtime.status = UNSUPPORTED_TARGET / UNVERIFIED_RUNTIME
  → execution_status = DEFERRED（不是 SKIPPED）

用户明确选择不用
  → execution_status = SKIPPED（必须有理由）
```

---

## 6. 版本回归矩阵

| # | Tela | LoRA | 预期静态判定 | 预期实际动作 |
|---|---|---|---|---|
| L1 | v0.5.4 | Mystic 原版 | `UNSUPPORTED_TARGET` | 拒绝加载 |
| L2 | v0.5.4 | Mystic 160 键剪枝版 | `COMPATIBLE_PRUNED` | 通过静态检查，进入实机加载 |
| L3 | v0.5.18 | Mystic 原版 | `UNSUPPORTED_TARGET` | 拒绝音频目标层 |
| L4 | v0.5.19 | Mystic 原版 | `VERIFIED`（静态候选） | 通过静态检查，进入实机加载；Render 成功后才写 `VERIFIED` |
| L5 | 未知二进制 | 任意 Mystic | `UNVERIFIED_RUNTIME` | 不得自动认定兼容 |

补充：

- L2 的剪枝版必须能通过 160 张量完整性与 `audio_patch_proj/final_layer.audio_out` 已移除的检查；
- L4 在未实际 Render 前只能记 `STATIC_PASS` / `PENDING_RENDER`，不得记 `VERIFIED`；
- 所有实际加载失败都写 `LOAD_FAILED`，并保留 Tela 原始错误。

---

## 7. J01 处理意见

### 7.1 当前配置

| 项 | 值 |
|---|---|
| Checkpoint | `minimax-h3-ref2va-nvfp4.safetensors` |
| Quant | `dit=nvfp4a8,vae-video-dec=int8` |
| Pika Flex | `1.0`，`:branch` |
| Mystic | `MysticXXX_MMH3-V5-ref2va-tela504.safetensors`，`1.0`，`:branch` |
| Engine | Tela CLI |

保留这份 NVFP4 配置是合理的，但要拆成两条独立决策记录：

1. `J01-NVFP4`：RTX 5080 16GB 档的硬件/显存选择；
2. `J01-MYSTIC-PRUNE`：Tela v0.5.4 的运行时兼容选择。

### 7.2 验收顺序

```text
构建配置正确
  → 实际 Tela 版本正确
  → 实际 LoRA 文件正确（SHA256 + 张量数）
  → 进入 Render
  → 成功产出视频
  → 检查音频表现
```

每一步的状态：

| 步骤 | 允许状态 |
|---|---|
| 构建配置 | `CONFIG_VALID` / `CONFIG_INVALID` |
| Tela 版本 | `RUNTIME_MATCH` / `UNVERIFIED_RUNTIME` |
| LoRA 文件 | `LORA_HASH_MATCH` / `LORA_MISSING` / `LORA_HASH_MISMATCH` |
| Render | `NOT_RUN` / `RUNNING` / `SUCCEEDED` / `FAILED` |
| 视频 | `MISSING` / `PRESENT` |
| 音频表现 | `NOT_REVIEWED` / `PASS` / `FAIL` |

**没有 Render 成功记录之前，整体状态不得标 `VERIFIED`。**

### 7.3 本轮不执行

- 不启动 J01；
- 不生成剪枝文件；
- 不修改 `task/lora_decision.json`；
- 不写 `task/lora-runtime.json`；
- 只交付设计与验收清单。

---

## 8. 与 0.17.0 五组补丁的关系

建议把本专项作为 **P0-B2：引擎运行时与 LoRA 宿主层能力**，放在 P0-B（引擎字段与锁定）之后、P0-C（锚链）之前。

理由：

- 它和引擎版本/二进制身份同属运行时能力，不是资产登记问题；
- 它决定 J01 能否安全进入 Render；
- 它不依赖锚链，也不依赖决策状态聚合；
- 越早把 `UNSUPPORTED_TARGET` 变成硬阻断，越不会再次把加载失败误判成 checkpoint 问题。

执行顺序调整为：

```text
P0-A 门禁与构建契约
  → P0-B 引擎字段与锁定
  → P0-B2 LoRA Host Linear Capability
  → P0-C 锚链
  → P1-A H3 语法
  → P1-B 决策与资产追踪
```

---

## 9. 验收清单

- [ ] `profiles.json` 有 `lora_host_linears`，且 0.5.4 / 0.5.18 / 0.5.19 三层能力分开登记
- [ ] `lora_compat check` 对 v0.5.4 + Mystic 原版返回 `UNSUPPORTED_TARGET`
- [ ] `lora_compat check` 对 v0.5.4 + 160 键剪枝版返回 `COMPATIBLE_PRUNED`
- [ ] `lora_compat check` 对 v0.5.18 + Mystic 原版返回 `UNSUPPORTED_TARGET`
- [ ] `lora_compat check` 对 v0.5.19 + Mystic 原版返回静态候选，未 Render 前不是 `VERIFIED`
- [ ] 未知 Tela 二进制返回 `UNVERIFIED_RUNTIME`
- [ ] 剪枝工具保留 160 张量 byte-identical
- [ ] 剪枝工具拒绝删除未知张量
- [ ] `add_lora.py` 在 `UNSUPPORTED_TARGET` / `UNVERIFIED_RUNTIME` 时拒绝写入
- [ ] `runner` 在实际加载失败时写 `LOAD_FAILED`
- [ ] `decision_status` 不把 `UNSUPPORTED_TARGET` 投影成 `SKIPPED` 或 `PASS`
- [ ] J01 的 NVFP4 与 Mystic 剪枝两条决策分开记录
- [ ] J01 未 Render 前，整体状态不是 `VERIFIED`
