# evidence-index —— 证据索引与复现命令

**基线**：分支 main；HEAD `15e7ecf`（工作区本轮未提交改动）；版本 0.28.3→0.29.0；取证日期 2026-12-15。
**证据分级**：已确认（原件/代码）｜源码验证｜运行验证（测试）｜仅文档｜未验证。

## 本轮修改文件（git 工作区）

| 文件 | 修改内容 | 证据级别 |
|---|---|---|
| `VERSION.json` / `PACKAGE_MANIFEST.json` | 0.28.3→0.29.0 + notes；manifest 对齐 711 条 | 已确认 |
| `tools/sigma_schedule.py`（新增） | 结构发现 2 条 sigma 链、耦合检测、7 参数校验、ledger 生成 | 源码验证 + 25 测试 |
| `tests/test_sigma_schedule.py`（新增） | 25 用例：发现/展开/耦合拒绝/范围/3 变异/4 集成 | 运行验证 |
| `tools/parameter_catalog.py` | CF_NODE_PARAMS 增 ExtendIntermediateSigmas 4 字段 | 源码验证 |
| `tools/gen_build_config.py` | `apply_sigma_schedule` 接入 | 集成测试 |
| `schemas/build-config.schema.json` | `sampling` 块 | Schema 校验通过 |
| `schemas/parameter-ledger.schema.json` | `sigma_trace` 8 字段 | Schema 校验通过 |
| `core/abstraction/capability-catalog.json` | 注册 sampling.sigma_schedule（derived/needs_derivation）+ 实现 + skill 依赖 | `capability check --strict` 通过 |
| `references/creator-interview-protocol.md` | §2.1 Pressure | 文档（制度层） |
| `skills/intent-router/SKILL.md` | Pressure 路由行 | 文档 |
| `references/agent-knowledge-use-protocol.md` | §3.1 读取矩阵 | 文档 |
| `core/quality/route-reading-contract.json` | dance.files 19→20 | 测试同步（token ledger 断言改 20） |
| `skills/dance-choreography/SKILL.md` | 去硬编码行数 | 文档 |
| `skills/h3-multimodal-prompt/SKILL.md` | 修正 1 处失效引用 | 文档 + 扫描 0 失效 |
| `references/capability-abstraction/{skill-contract,director-interface,capability-audit}.md` | 功能说明要求 / sigma 边界 / 审计快照 | 文档 |
| `skills/python-script-generator/references/workflow-recipes.md` | Sigma 结构证据（非配方） | 文档 |
| `tests/test_token_ledger.py` | 断言随 dance.files 同步 | 运行验证 |

## 复现命令（均已实际执行）

```bash
cd D:/Users/Administrator/StudioProjects/H3-AutoVideo-Skillpack
python scripts/h3av.py test --fast          # 1373 passed / 54 skipped / 37 subtests
python -m pytest tests/test_sigma_schedule.py -q   # 25 passed
python scripts/h3av.py capability check --strict   # 43 caps / 47 impl / 20 skills
python scripts/h3av.py manifest --check            # 711 条，0 差异
python tools/doc_drift.py                          # DOC DRIFT OK
python scripts/h3av.py doctor                      # DOCTOR OK, 0 issues（1 WARN 安装记账，非源码问题）
python dance-quality-system/build_catalogs.py --check  # CATALOGS OK
python tools/sigma_schedule.py discover --workflow templates/dance-default-workflow/工作流-ui.json --json
python tools/sigma_schedule.py expand --workflow templates/dance-default-workflow/工作流-ui.json --profile extended --json
```

## 未验证 / 需用户决定（不可宣称完成）

1. 真机 Runner 出片 + 两套 sigma 对照生成：**未做**，能力保持 needs_derivation。
2. #161 控制变量解耦（模型/LoRA 与 Sigma 分离）：**未做**，需工作流原型 + 产品决策。
3. `config/project-defaults.json` 中 `tail_extend(simple/20)` 挂载 extend_steps/start_at_sigma 与真实拓扑（扩展属于 beta 路径）的漂移：**未改**，需确认是否影响现有工程。
4. T01–T12 端到端行为测试中的创作类（T01–T06、T10）与真机类（T09）：**未执行**；本轮完成的是 T07/T08/T11 对应的配置层与变异测试。
5. git 提交与远端推送：**本索引记录时未提交**；提交需用户确认（任务书 §14.4）。
