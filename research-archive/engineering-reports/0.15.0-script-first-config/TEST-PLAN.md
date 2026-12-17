# 0.15.0 Script-first 工程配置测试计划

## 原则

- 离线测试只证明「配置从事实生成、缺失会报错、构建能消费」；不证明真实出片质量。
- 不启动模型，不连接 ComfyUI/Tela 服务，不生成图片或视频。
- 生成器测试允许写临时工程；测试夹具与正常创作目录隔离。

## T0 生成器与门禁（约 2 秒）

```powershell
python -m pytest -q tests\test_gen_build_config.py
```

覆盖：

- 四段 Tela 工程 check 不写、write 写入 4 段与 source trace；
- `--check` / `--write` / `--preflight` 与从其他 cwd 无 `PYTHONPATH` 运行；
- 缺提示词、空 H3 BODY、缺音频、缺参考图、ComfyUI 缺映射、engine_lock 不一致全部报错；
- `cuts_manifest.file` 生成 `audio_file` 与 `copy`；
- Tela 能力值只有 `profiles.json` 一处来源；
- `segment-plan` 的 `ref_files` / `audio_file` 进入 `scenes.overrides`；
- Tela `output.align=32`。

```powershell
python -m pytest -q tests\test_delivery_and_gate.py tests\test_h3av_gate_unpack.py
```

覆盖：

- 缺 `## H3 BODY` / 空正文在 prompts 阶段阻断；
- `_gate_run_tool(capture=False)` 返回三元组；
- `check` 在 `-I` 隔离模式、无 `PYTHONPATH` 下不出现 ImportError。

```powershell
python -m pytest -q tests\test_describe_generation.py
```

覆盖：4 段、4 组参考图/音频/视频不被 `[:3]` 截断，长 LoRA 描述不被 `[:300]` 截断，输出全部 `segment_ids`。

## T1 影响面（约 20 秒）

| 改动 | 必跑 |
|---|---|
| 配置生成 / project create | `tests\test_gen_build_config.py`、`tests\test_project_create.py` |
| 模板与 Tela 夹具 | `tests\test_build_template.py`、`tests\test_runner_tela.py` |
| prompts 门禁 / h3av | `tests\test_delivery_and_gate.py`、`tests\test_h3av_gate_unpack.py` |
| 摘要输出 | `tests\test_describe_generation.py` |
| 版本 / manifest | `tests\test_portable_core.py` |

```powershell
python -m pytest -q tests\test_gen_build_config.py tests\test_project_create.py tests\test_build_template.py tests\test_runner_tela.py
python -m pytest -q tests\test_delivery_and_gate.py tests\test_h3av_gate_unpack.py tests\test_describe_generation.py tests\test_portable_core.py
```

## T2 全量（约 4 分钟）

```powershell
python -m pytest -q
```

本版跨配置生成、构建、门禁与文档，T2 必须跑。

## E2E 全新工程（离线，不生成）

在临时目录创建 Tela 舞蹈工程，只验证脚本链路：

```powershell
$env:H3AV_DISABLE_TELA_PROBE='1'
python scripts\h3av.py project create <临时工程> --engine tela --template dance --force --no-register
# 写 task/segment-plan.json（4 段）、prompts/segNN.md、music/、reference/、reference-map.json
python scripts\h3av.py config generate <临时工程> --write --preflight --json
python task\build.py --dry-run
python task\build.py
python tools\describe_generation.py <临时工程>
```

验收：

- `config generate` 返回 0，生成 `build-config.json` 与 `build-config.source.json`；
- `--preflight` 返回 `code: 0`；
- `build.py --dry-run` 输出 `DRY-RUN OK`；
- 正式 `build.py` 输出 `BUILD OK`；
- `project.json` 四段均带 `ref_files` 与 `audio_file`；
- 摘要显示 4 段与 S01–S04，参考图/音频全量列出。

本机实测：工程 `h3-e2e-0150`，4 段 × 8s；全部通过。`h3av check --stage prompts` 因缺少
`creative_context`、`art-direction`、`dance-composition`、`storyboard`、`creative_decisions`、
`knowledge_trace`、`master-prompt` 返回 `BLOCKED`，属于设计前置未写，不是配置生成失败。

## 真实生成（本次不执行）

| 项目 | 状态 |
|---|---|
| 真实模型加载 | NOT_RUN |
| 真实图片/视频 | NOT_RUN |
| 画质、运动、音画同步 | NOT_RUN |
| Tela 651 帧 / 窗口化实测 | NOT_RUN |

未跑只能记 `NOT_RUN`，不能用离线合同测试或 `BUILD OK` 冒充真实出片。

## 验收口径

| 层 | 判定 |
|---|---|
| 生成器与 bug 回归 | PASS 才能提交 |
| 全量 pytest | PASS 才能推送 |
| 全新工程 E2E | 配置、preflight、build、摘要均通过 |
| prompts 设计门禁 | 缺设计产物时 BLOCKED，不伪造通过 |
| 真实模型出片 | NOT_RUN，不得写成已验证 |
