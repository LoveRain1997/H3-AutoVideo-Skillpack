# 动态参数描述 · 模型清单 · 工程与配置 CLI

规格：《H3 生成工程系统改造方案》P1「动态参数描述、模型清单、LoRA 清单及兼容性检查」
与第八条原则「CLI 唯一执行入口：界面只管理项目、配置和产物，通过 CLI 执行」。

这份文档说明三件事：**参数描述从哪来**、**模型清单怎么盘**、**命令行怎么改工程**。

---

## 一、三份产物

构建（`task/build.py`）会在工程目录里多写三个文件：

| 文件 | 是什么 | 谁看 |
|---|---|---|
| `parameter-catalog.json` | 动态参数描述：这个引擎**真实存在**的每个参数长什么样 | 界面 / CLI |
| `model-catalog.json` | 模型与 LoRA 清单：本机装了什么、登记了什么 | 界面 / CLI |
| `parameter-snapshot.json` | 本次生效参数的值与来源（P0 已有） | 排错 / 复现 |

`project.json` 里对应两段引用：

```json
"parameter_catalog": {"file": "parameter-catalog.json", "engine": "comfyui",
                       "parameters": 15, "loras": 38},
"model_catalog": {"file": "model-catalog.json", "engine": "comfyui"}
```

---

## 二、参数描述从哪来（一处都不猜）

**Tela**：包内单节点模板的真实输入槽（`templates/tela/tela-video-ref2va.json` 的
`1.inputs`）+ 本机模型清单 + `skills/python-script-generator/references/tela-engine.md §9`。
映射就是 `{"node": "1", "field": "<槽位名>"}`。

**ComfyUI**：真实 API 工作流里的 Loader / 采样节点。映射就是 `{"node": "<节点号>",
"field": "<输入名>"}`——节点号与字段名都来自工作流本身，不编号、不猜字段。

拿不到证据的取值域**不猜**：目录里 `enum` 留空，`compatibility.notes` 写明
「取值域以官方 CLI 为准」。例如 Tela 的 `sampler` / `spark` / `pix_fmt` 就是这样。

每个参数条目：

| 字段 | 含义 |
|---|---|
| `parameter_id` | 参数标识，与参数账本同源（Tela 用 `model.checkpoint` / `sampler.cfg`；CF 用 `cf.node.167.steps`） |
| `label` | 显示名 |
| `role` | 角色：model / lora / sampler / audio / video / prompt / reference |
| `type` / `value` / `default` / `source` | 类型、当前值、引擎默认值、继承来源（engine_default / project / target / job / run） |
| `options` / `enum` | 允许的取值（选项来自本机已装清单；枚举来自已核对的文档） |
| `mapping` | 落到引擎的哪个输入（节点号 + 字段名） |
| `scope` | 允许在哪些层被覆盖 |
| `addressable` | 能不能用参数账本覆盖；`false` 表示只能改工程里的原始来源 |
| `requires_rebuild` / `requires_model_reload` / `requires_regenerate` | 改了要重建工作流 / 重载权重 / 重出片 |
| `compatibility` | 兼容性状态与说明（`ok` / `deprecated` / `unverified`） |
| `verification` | 验证状态与依据（来自哪个真实模板槽位或真实工作流节点） |

`loras` 段是候选池：本机已装 / 权重清单已登记的 LoRA，逐个带强度、模式、是否启用。
`model` 段是主干（含量化配对）、文本编码器、VAE；另有两个由 model-plan 解析层写入的键：

- `model.dwd_adapter`：DWD Adapter 文件。它不是普通 LoRA，不能塞进 `loras`；Tela 模板用独立
  `dwd_adapter` 槽，Runner 发 `--dwd-adapter`。
- `sampler.steps`：采样步数，按 Job 覆盖；pi-H3 1.5 用 4，官方 Ref2VA 用 6。

`compatibility_rules` 段是兼容性规则及其出处。模型路线的能力、证据等级与适用边界不在本文件，
见 `references/model-selection-policy.md` 与 `references/model-profiles/catalog.json`；本文件只回答
“这个参数在本机落到哪个节点/槽位、值是否已装”。

---

## 三、模型清单怎么盘

- **Tela**：`tela doctor --json` 的实际扫描（模型根、各子目录真实文件）
  + `templates/tela/profiles.json` 的权重登记（格式、量化、能力、能否自动选）。
  每一项都标明**装没装**、**登记没登记**、LoRA 要哪种模式。
- **ComfyUI**：本机模型目录里的真实文件。来源优先级：
  命令行 `--models-root` > 环境变量（`COMFYUI_MODELS_DIR` / `COMFYUI_MODELS` /
  `H3_CF_MODELS` / `COMFYUI_ROOT`）> 工程里的 `extra_model_paths.yaml`。
  `extra_model_paths.yaml` 按 ComfyUI 原生格式读：**每个模型类型各写一个路径**
  （相对 `base_path`），不按「一个根目录」的假设去猜。
- 只有权重扩展名（`.safetensors` / `.ckpt` / `.pt` / `.bin`）算模型资产；
  `.metadata.json`、预览图、说明文件都不算。

---

## 四、兼容性检查（出处只有仓内权威文档）

| 规则 | 级别 | 出处 |
|---|---|---|
| 预量化主干（INT8 / INT4 / NVFP4 / W6A8）上的 LoRA 必须带 branch 或 ref | error | `tela-engine.md §9` |
| lcm 采样必须配 LoRA | error | `tela-engine.md §9` |
| 量化串必须与主干成对，不能只改其中一个 | error | `tela-engine.md §8` |
| 主干 / LoRA 权重必须已安装在本机模型目录 | error | `tela doctor` 实际扫描 |

上游主分支的兼容性表与本包的受控实现不一致时，**以仓内文档为准**。

---

## 五、命令行：工程与配置管理

CLI 是唯一执行入口：界面（Qt）只管理项目、配置与产物，真正的构建与生成仍然走 CLI。
所有命令都**非交互**、都有 `--json`。

```bash
python scripts/h3av.py project list                       # 已登记的工程
python scripts/h3av.py project add E:/work/proj           # 登记（只写用户数据目录）
python scripts/h3av.py project show E:/work/proj          # 引擎 / 段 / 产物 / 参数快照

python scripts/h3av.py config layers E:/work/proj         # 四层原始声明
python scripts/h3av.py config show E:/work/proj           # 生效参数（值 + 来源）
python scripts/h3av.py config show E:/work/proj --job S09 # 按段看
python scripts/h3av.py config get E:/work/proj sampler.steps
python scripts/h3av.py config set E:/work/proj sampler.steps 18 --layer project
python scripts/h3av.py config set E:/work/proj sampler.steps 10 --layer job --job S09
python scripts/h3av.py config unset E:/work/proj sampler.steps --layer project

python scripts/h3av.py models list --engine tela          # 模型 / LoRA 清单
python scripts/h3av.py params list --project E:/work/proj # 参数描述目录
python scripts/h3av.py params check --project E:/work/proj # 账本 × 目录 兼容性检查
```

要点：

- **只写该写的地方**：`config set` 只动工程 `task/build-config.json` 的 `parameters`
  段，其它键原样保留；写文件是原子的（先写临时文件再替换）。
- **目录里没有的参数 id 会被拒绝**（退出码 2），避免写一个不生效的键；确实要写就加
  `--force`。
- **LoRA 的强度 / 模式**写到该层的 `loras` 列表（`file` / `strength` / `mode`），
  引擎槽 `lora` 拿到的是这一份，不会出现「界面改了、引擎没变」。
- **工程登记**写在用户数据目录（`~/.h3-autovideo/projects/registry.json`，
  `H3AV_HOME` 可改），不写进工程目录，也不碰 git。

### 四层覆盖

`Run > Job > Target > 项目默认 > 引擎默认`。

| 层 | 写在 build-config 的哪 | 什么时候用 |
|---|---|---|
| project | `parameters.project` | 这个工程的默认 |
| target | `parameters.targets.<engine>` | 这个引擎自己的模型 / LoRA / 工作流 |
| job | `parameters.jobs.<段 id>` | 某一段单独换参数 |
| run | `parameters.runs.<run id>` | 本次试片的一次性改动 |

### LoRA 的合并规则（写清楚，不含糊）

- 引擎默认（模板 `lora` 槽）里的预置 LoRA 是基础集合；
- 某一层写了 `loras` 列表 → **该层替换**它下面的集合（同一 stem 的字段仍按层合并，
  没写的字段沿用下层）；
- 显式空列表 `loras: []` = 清空（连预置一起清）；
- 没有任何层写 `loras` → 预置原样保留（**加一个 `parameters` 段不会把预置 LoRA 抹掉**）；
- `enabled: false` → 这个 LoRA 不下发到引擎；
- 层里也可以平铺写 `lora.<文件 stem>.strength` / `.mode`，效果与改 `loras` 列表一致，
  引擎槽里的强度会跟着变。

### 工程策略控制项（不是引擎参数）

参数目录里另有一组 `project_controls`：它们由 `build-config.json` 的顶层块承载，**不进工作流节点**，
所以不伪装成「某节点某字段」：

| 控制项 | 默认 | 可改层 | 写在配置的哪 | 可见引擎 |
|---|---|---|---|---|
| `reference_assist.enabled` | `false` | project | `reference_assist.enabled` | ComfyUI / Tela |
| `shot_execution.mode` | `normal` | project / job | 工程默认写 `shot_execution.mode`；Job 级写 `scenes.overrides.<段 id>.shot_execution` | 仅 ComfyUI |

- 改它们走同一套 `config set`，目录里认识的键不需要 `--force`；
- 值域在保存前校验（布尔只收 true / false，枚举只收 normal / single_take）；
- Tela 工程的目录里**没有** `shot_execution.mode`，写它会直接拒绝——Tela 只保留关键帧参考；
- 目录里给出的是当前生效值 + 来源层（`job` / `project` / `default`）。

---

## 六、构建期怎么用目录校验账本

构建时会拿账本里的每个参数去目录里核对：

| 情况 | 结果 |
|---|---|
| 参数不在目录里 | 警告（`PARAM_NOT_IN_CATALOG`）：目录来自真实模板 / 工作流，未登记的参数不会在界面上出现 |
| 值不在推荐/已装模型清单里，但显式指定且本机文件真实存在 | 放行（警告 `PARAM_VALUE_LOCAL_PATH_UNREGISTERED`）：模型列表只作推荐，用户自己的模型可直接选用 |
| 值不在推荐/已装模型清单里，且本机找不到对应文件 | **构建失败**（`PARAM_VALUE_NOT_INSTALLED`）：换一个已装的值、把自定义模型放入模型目录，或给出存在的本机路径 |
| 值不在已核对枚举里 | **构建失败**（`PARAM_VALUE_NOT_ALLOWED`） |

值能按 **id** 或按 **引擎映射**（节点号 + 字段）匹配上就算认识，所以账本里用
`model.checkpoint` 这类中性 id 也认得（目录条目会带上 `ledger_id`）。

---

## 七、相关文件

| 文件 | 作用 |
|---|---|
| `tools/model_catalog.py` | 模型 / LoRA 清单（`model-catalog/v1`） |
| `tools/parameter_catalog.py` | 动态参数描述（`parameter-catalog/v1`） |
| `tools/project_cli.py` | 工程与配置管理 CLI（被 `scripts/h3av.py` 派发） |
| `schemas/model-catalog.schema.json` | 清单结构 |
| `schemas/parameter-catalog.schema.json` | 目录结构 |
| `references/engine-capability-contract.md` | P0：连续性能力合同与四层参数账本 |
