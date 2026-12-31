# 工作流提交前校验合同（workflow-preflight/v1）

> 口径：本文件中的“未验证”只表示缺少在线工作流/模型目录等静态事实，用于提示检查深度；不表示第三方 Provider 能力不可用，不作为能力锁。

> 适用：任何要交给 Runner / ComfyUI 执行的工作流，在写进 `project.json` 之前过一遍。
> 实现：`tools/verify_workflow_inputs.py`（唯一落点）。`tools/analyze_workflow.py` 保持"分析草稿"职责，**不承担校验与退出码**。
> 分支：`feat/workflow-preflight`。本合同只做**发现与建议**，任何字段值都不静默改写。

## 1. 边界

| 做 | 不做 |
|---|---|
| 读编译后的执行图，判可达性与输入消费 | 不替用户重画工作流 |
| 比对外部事实源（实例 / 模型库 / 映射） | 不修改工作流 JSON |
| 输出带错误码的 ISSUES 与退出码 | 不把 warning 升级为阻断（除 `--strict`） |
| 报告离线降级造成的"未验证" | 不用经验推断冒充"已验证" |

**为什么不在校验器里改值**：`COMBO` 不总是枚举，模型名选择项一旦被模糊匹配替换，就是把用户指定的模型悄悄换成另一个模型。校验器只给候选，修改是独立、可审计的操作（`add_lora.py`、`sanitize_workflow.py` 各管一件）。

## 2. 事实源分工

| 信息 | 权威来源 | 拿不到时 |
|---|---|---|
| 当前工作流实际执行哪些节点 | 编译后执行图 + 输出节点反向可达 | 无法降级：执行图是入参，缺失即阻断（退出码 2） |
| bypass / mute 状态 | 原始界面格式图（`--ui`） | 降级为 ACTIVE / UNREACHABLE 二分类，并在 `notes` 记一条覆盖率说明 |
| 节点是否注册 | 实例 `/object_info`（`--server`） | 记 `notes`；仅 `ResolutionSelector.aspect_ratio` 有离线表 |
| 节点输入类型与合法 COMBO | 实例 `/object_info` | `notes` 记未验证字段清单；离线表命中的照常校验 |
| 模型文件是否存在 | 本地模型目录（`--models-root` / `--extra-model-paths`） | `notes` 记未验证，**不报缺失** |
| 节点由哪个插件提供 | 无法从工作流推出 | 只报节点类名，不猜插件名 |
| 输入槽是否真的被成片消费 | 执行图可达性 + `consumer_path` | 无 |

> `/object_info` 是**当前实例节点注册与输入 schema 的权威源**，不是模型文件存在性或插件归属的权威源。
>
> **issue 与 note 分开**：只有"发现了具体问题"才进 `issues`（影响退出码）；"没有事实源、这一项没验"进 `notes`，在结果后以 `NOTE:` 行输出，不算 problem。否则每次离线跑都永远不 CLEAN，警告会被习惯性忽略。

## 3. 活跃状态分类（两个维度，不合并）

模型依赖与节点注册检查都按活跃度分级，避免把旁路节点当必需依赖。但"节点启没启用"和"节点在不在输出链上"是两个问题，合成一个字段会在子图展平后被迫说谎，所以分开记：

| 维度 | 取值 | 来源 |
|---|---|---|
| 启用状态 `activation` | `ACTIVE` / `BYPASSED` / `MUTED` / `UNKNOWN` | `--ui` 的 mode=4/2；拿不到就是 UNKNOWN |
| 输出可达性 `reachability` | `REACHABLE` / `UNREACHABLE` / `UNKNOWN` | 执行图输出节点反向可达 |
| 判断来源 `source` | `ui` / `api_graph` / `unknown` | 这个结论从哪来 |

缺失类问题的严重度只看 `activation`：

| activation | 缺失/未注册时 |
|---|---|
| `ACTIVE` | **error** |
| `BYPASSED` / `MUTED` | warning（潜在依赖） |
| `UNREACHABLE` | warning（潜在依赖） |
| `UNKNOWN` | warning（潜在依赖） |

**子图边界**：`ui_to_api.py` 展平子图后，内部节点 id 变成 `<实例id>_<内部id>`，与界面图顶层 id 对不上。这时可达性照常能算（执行图里有连线），但**无法确认它在界面里是否被 bypass/mute**——本工具给 `activation=UNKNOWN`、`source=unknown`，并在结果后打一条 `NOTE:`，不冒充"已识别"。反过来，没给 `--ui` 时也不假装知道 bypass 状态，按可达性二分，且孤儿 Load\* 按最坏情况判 error。

`--json` 的 `states` 字段逐节点给出这三个维度，便于以后补子图映射时复用同一套数据结构，而不是重做模型依赖检查器。

## 4. 错误码表

### 4.1 结构类（error）

| code | 检查对象 | 触发 |
|---|---|---|
| `NOT_API_GRAPH` | 入参文件 | 不是 API 格式（顶层不是 `{id:{class_type}}`） |
| `NO_OUTPUT` | 执行图 | 无 `SaveVideo` / `SaveImage` / `VHS_VideoCombine` / `CreateVideo` |
| `VIRTUAL_NODE` | 执行图 | 残留 `Note` / `MarkdownNote` / `Reroute` / `PrimitiveNode` / `GetNode` / `SetNode` |
| `DANGLING_REF` | 每个 `inputs` 连线 | 指向不存在的节点 id |

### 4.2 输入消费类

| code | 严重度 | 触发 |
|---|---|---|
| `ORPHAN_INPUT` | ACTIVE 时 error；BYPASSED/MUTED 时 warning | `LoadImage` / `LoadAudio` / `VHS_LoadVideo` 不在输出可达集 |
| `MAP_NODE_MISSING` | error | `project.json` 映射指向的节点不存在 |
| `MAP_TYPE_MISMATCH` | error | 映射节点类型与 `audio_input` / `video_input` / `image_input` 期望不符 |
| `MAP_UNREACHABLE` | error | 映射节点不在输出链上 |

### 4.3 兼容性类

| code | 严重度 | 触发 |
|---|---|---|
| `COMBO_INVALID` | error | 值不在选项内且无任何候选 |
| `COMBO_AMBIGUOUS` | warning | 存在多个候选，需人工判断 |
| `COMBO_SUGGESTION` | warning | 存在唯一候选，给出建议值，**不改原值** |
| `COMBO_UNVERIFIED` | `notes`（非 issue） | 无 `/object_info` 且离线表未覆盖该字段 |
| `CONTROL_WORD_RESIDUE` | error | 数值/枚举字段残留 `fixed` / `increment` / `decrement` / `randomize` |
| `NODE_NOT_REGISTERED` | ACTIVE 时 error，否则 warning | `class_type` 不在 `/object_info` |
| `NODE_UNVERIFIED` | `notes`（非 issue） | 未连实例，注册性未验证 |
| `SERVER_UNREACHABLE` | warning（`--require-live` 时 error） | 给了 `--server` 但拉取失败，已降级离线 |
| `LIVE_REQUIRED` | error（仅 `--require-live`） | 要求在线校验却没给 `--server` |
| `PRODUCT_OUTPUT_UNCONNECTED` | error | 有产物节点但没有任何可解析的上游连接（孤立 Save 不算产物） |
| `ACTIVITY_UNVERIFIED` | `notes`（非 issue） | 无 `--ui`，bypass/mute 无法判别 |

**归一化命中不算问题**：大小写 / 空白 / 括号差异属"通过"，只以 `info` 级记录（打印但 `--strict` 也不计），避免把无害差异做成阻断。

**哪些字段不进 COMBO 校验**：`LoadImage.image`、`LoadAudio.audio`、`VHS_LoadVideo.video` 属于本机素材；`UNETLoader.unet_name` 等 `MODEL_SLOTS` 字段属于模型库。这两类交给素材/模型检查，用实例 input 目录清单去比对会误报，也会让模糊匹配有换掉用户模型的机会。

### 4.4 模型类

| code | 严重度 | 触发 |
|---|---|---|
| `MODEL_MISSING` | ACTIVE 时 error | 模型文件在本地库中无匹配 |
| `MODEL_AMBIGUOUS` | warning | 模糊匹配命中多个候选 |
| `MODEL_SUGGESTION` | warning | 命中唯一候选（改名/换目录），给出建议值 |
| `MODEL_POTENTIAL_MISSING` | warning | 非活跃节点引用的模型缺失 |
| `MODEL_UNVERIFIED` | `notes`（非 issue） | 未提供模型目录，存在性未验证 |
| `MODEL_INDEX_UNAVAILABLE` | warning（`--require-models` 时 error） | `extra_model_paths.yaml` 不可解析（缺 PyYAML 等） |
| `MODELS_REQUIRED` | error（仅 `--require-models`） | 没给模型目录、或给了但索引为空 |

### 4.5 COMBO 分层匹配

| 匹配结果 | 行为 |
|---|---|
| 完全一致 | 通过 |
| 归一化后一致（大小写 / 空白 / 全半角括号 / 分隔符） | 通过，记 `COMBO_SUGGESTION` 级信息（仅记录，不改值） |
| 唯一可信候选（归一化包含匹配且唯一） | `COMBO_SUGGESTION`，输出建议值 |
| 多个候选 | `COMBO_AMBIGUOUS` |
| 无候选 | `COMBO_INVALID` |

模型文件名的匹配阶梯与 COMBO 同构：精确 → 规范化路径 → 去扩展名 → basename → basename 去扩展名 → 包含式（长度 ≥3），唯一命中才算建议，多命中一律歧义。

## 5. 检查顺序

1. 读入与格式判定（非 API → `NOT_API_GRAPH`，退出码 2：属于输入故障）
2. 结构：虚拟节点、输出节点、悬空引用
3. 活动状态分类
4. 输入消费：孤儿输入、映射一致性
5. 兼容性：节点注册、COMBO、控制字残留
6. 模型依赖：清单 → 本地库匹配 → 按活跃度定级

## 6. 退出码

| 码 | 含义 |
|---|---|
| 0 | 通过：0 error（warning 不影响） |
| 1 | 不通过：≥1 error |
| 2 | 工具/输入故障：文件不可读、非 PNG、`--strict` 下把 warning 计为失败以外的环境问题 |

`--strict`：warning 也计为不通过（退出码 1），用于分发前自检。

`--require-live` / `--require-models`：发布门开关。缺事实源时不再"降级成 note/warning"，而是直接 error（退出码 1）；两者都不改变已有检查逻辑，只调整"未验证"的严重度。`--require-live` 要求 `--server` 且 `/object_info` 拉取成功；`--require-models` 要求模型目录可读且索引非空。

**执行入口**：这两个开关要求"本机有跑的 ComfyUI 实例 + 真实模型库"，只能在**发布机**上执行，不能挂在无人值守的 CI runner 上（那里永远没有实例，会稳定报 `LIVE_REQUIRED`）。仓库目前没有 CI 配置，所以发布门的强制力来自发布流程里的这一步命令，而不是流水线；这一点不要误写成"已自动强制执行"。`--ui` 同样不属于这两个开关的范围：它们不提供 bypass/mute 判断，需要界面图时单独显式传。

配套的包完整性门：`python scripts/h3av.py doctor --strict`（文件指纹不符即失败）与 `python scripts/h3av.py manifest`（按工作树重算清单指纹，跨平台按规范化换行计算，Windows 的 CRLF 不会造成假漂移）。

## 7. 命令行

```bash
python tools/verify_workflow_inputs.py task/workflow.api.json \
    --map task/project.json \
    --ui templates/dance-default-workflow/工作流-ui.json \
    --server http://127.0.0.1:8188 \
    --models-root D:/ComfyUI/models \
    --extra-model-paths D:/ComfyUI/extra_model_paths.yaml \
    [--json] [--strict] [--require-live] [--require-models]
```

`--json` 输出 `{"status": "pass|fail", "strict": bool, "require_live": bool, "require_models": bool, "summary": {"error","warning","info"}, "notes": [...], "issues": [...]}`，便于被脚本消费；默认输出保持既有 `ISSUES (n):` / `CLEAN:` 文本格式，覆盖率说明跟在后面以 `NOTE:` 开头。

## 8. 与既有机制的关系

- `analyze_workflow.py`：分析草稿，回答"这工作流大概在干什么"；不报错、不阻断。
- `verify_workflow_inputs.py`：本合同的唯一实现，回答"能不能提交，缺什么"。
- `workflow-adapter` / `cf-workflow-analyzer`：产物 `workflow-analysis.json` 的字段由分析侧写；本合同只读执行图，不依赖该 JSON 也能跑。
- Runner：`--check` 是构建期预检（工程合同），本合同是**工作流图**预检；两者互补，互不替代。
- `sanitize_workflow.py`：分发前脱敏，只改可自动判定的部分，其余列"需用户确认"。

## 9. 配套工具（同分支）

### 9.1 `tools/read_comfy_png.py` — PNG 内嵌工作流恢复

只读 PNG 的 `tEXt` / `zTXt` / `iTXt` 文本块，**不是图片反推**：不调用视觉模型、不猜画面。

```bash
python tools/read_comfy_png.py shot.png --out-dir task/     # → shot.api.json / shot.ui.json
python tools/read_comfy_png.py shot.png --json              # 机器可读，默认不带 raw
```

纪律：`prompt` 块期望 API 结构、`workflow` 块期望界面结构，**块名与结构冲突时以结构为准并告警**，两者不合并；记录来源块与编码方式；JSON 损坏只报"解析失败+原因"，不补全、不伪造；输出文件已存在时不覆盖（需 `--force`）；结果标记 `trust: untrusted_input`，只作待审查输入，绝不自动执行。

退出码：0 至少恢复一份可解析工作流 / 1 无元数据或全部损坏 / 2 不是 PNG 或读不了。

### 9.2 `tools/sanitize_workflow.py` — 发布前脱敏

```bash
python tools/sanitize_workflow.py 工作流.json --out 公开发布.json \
    --private-lora 私有模型v3.safetensors --report 脱敏报告.json [--reset-media]
```

自动处理（逐条进 `auto_changed`）：Windows 盘符 / UNC / Linux-macOS 路径 → 只留文件名；rgthree 多槽里命中私有名单的槽位删除；`--reset-media` 时把本地素材引用改成 `example.*`。

只报告、不擅改（进 `needs_user_confirm`，退出码 1）：原生 `LoraLoader*` 的私有 LoRA、未重置的本地素材、控姿/Depth/骨骼类开关处于开启、LoraManager 文本清单里的私有 LoRA。提示词正文豁免路径擦除（避免把画面描述改坏）。禁止 `--out` 与输入同路径。

### 9.3 `tools/add_lora.py` — 决策授权 + 写入闭环

正式路径只认决策文件，不再由工作流阶段临时挑选：

```bash
python tools/add_lora.py workflow.api.json \
    --decision task/lora_decision.json \
    --loras-dir D:/ComfyUI/models/loras \
    --node 56 --out workflow.lora.json [--dry-run] [--json]
```

- `--decision` 与 `--lora` 互斥：授权来源必须唯一；手动 `--lora` 必须加 `--manual` 显式承认绕过授权门（调试专用）。
- 目标适配：rgthree 多槽 / `LoraLoaderModelOnly` / LoraManager `Loader`、`Stacker`、`WanVideo Select`。Text Loader 与 Pool/Randomizer/Cycler 只识别不写（P1/P2）。
- LoraManager 字段与序列化按插件 0.8.30 真机源码校准（`py/nodes/lora_loader.py`、`lora_stacker.py`、`wanvideo_lora_select.py`、`py/nodes/utils.py::get_loras_list`）：`loras` 接受数组 / JSON 字符串 / `{"__value__": [...]}` 并原形态写回；条目字段 `name`/`strength`/`active`/`expanded`/`clipStrength`/`selected`/`locked`，`active` 缺省为 False（不加载）；名字不带扩展名，判重按扩展名无关。
- 结构前置：目标必须在输出链上（`Save Image (LoraManager)` 与 `SaveVideo`/`SaveImage`/`VHS_VideoCombine`/`CreateVideo` 同为输出口）；Stacker 必须恰有一个下游且下游是 LoraManager Loader；同名不同路径 → 歧义停止；同一文件已在 Stack/Loader 另一处 → 重复停止。
- 写入只动目标节点的目标字段，已有条目的未知字段（`lbw`/`curve`/私有键）原样保留，但不复制给新行；`text` 仅在纯 `<lora:...>` 语法时同步强度，混入提示词则不动只报告。
- `loras` 为空但其它字段藏着 LoRA 列表（老工作流 widget 映射错位）→ `TARGET_SCHEMA_AMBIGUOUS` 停止，避免覆盖原列表；不猜、不迁移。
- 落盘后重新解析，按统一状态逐项比对（名称/启用/模型强度/CLIP 强度），并检查没有新增悬空引用；不一致即失败。
- 触发词只核对不注入：报"已在提示词中 / 未出现"，由提示词阶段处理。
- 不支持独立 CLIP 强度的节点（`LoraLoaderModelOnly`、WanVideo Select）遇到 clip≠model 直接拒绝，不假装已应用。
