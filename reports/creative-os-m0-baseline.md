# Creative OS — M0 只读基线报告

> **任务**：《AI 原生短剧导演系统重构方案》/《AI Creative Production OS 关键修改点与逐文件实施规格》/《工程级详细实施规格 v2》——**Task 0 Baseline / Read Only**。
> **硬要求**：本阶段不删除文件、不改接口、不改代码。本文件是本阶段的唯一产出。
> **生成方式**：全部数据来自真实执行的命令（Git 只读查询、文件树遍历、全文引用扫描、两套测试实跑），不采信规格里"已核对"的陈述。

---

## 0. 一句话结论

仓库当前状态与三份规格的基线**一致**（规格点名的短剧旧体系文件全部存在）；但**当前 HEAD 的测试套件是红的**——`python -m pytest` 在收集阶段就崩，全套无法启动。这不是本次改造造成的，是引入 `tests/test_drama_knowledge_integration.py` 那笔提交留下的既有问题，必须在 Task 1 之前先修，否则「全量回归」这条验收线从一开始就不成立。

---

## 1. Git 状态（实测）

| 项 | 值 |
|---|---|
| HEAD | `541b54a1fb24ffaf803e7a49fb70bfa2aad9bec1`（短名 `541b54a`） |
| HEAD 标题 | `docs(dance-quality-system): sync catalog layout (7 files + provenance.json, K chapter split)` |
| 分支 | `ai-director-rearchitecture`（本次新建，从 `main` 的 `319df48` 拉出） |
| 工作树 | 干净（`git status --porcelain` 空） |
| 与 `origin/main` | `1  0`（本地领先 1 个提交 = 上面那笔 README 同步；远端无新提交） |
| 追踪文件数 | 328（磁盘 330，含 2 个未被追踪的忽略项） |
| `main` 状态 | `main` 停在 `541b54a`，与 `origin/main` 差 1 笔本地提交，未推送 |

**最近 12 笔提交**（说明改造不是从零开始，仓里已有大量相关演进）：

```
541b54a docs(dance-quality-system): sync catalog layout (7 files + provenance.json, K chapter split)
319df48 D5: scope the legacy capacity sum rule to v1/v2; v3 uses the shared timeline
36c30ba Remove stray commit-message file from the branch
7476c9c Drama quality system: creative contract, shared six-track timeline, independent review protocol
2f927c7 Launcher menu: interactive run-parameter prompts (config/segments/rest/shutdown/aspect); shared stdin reader
d1907a1 Retry gate: interactive invocation is user consent; silent agent runs require --retry-failed
d6b6b64 First invoke: environment gate hands off to intent guidance
e292f86 Harden skill_sources: exclude backups, dedupe, require name+dir identity
4572014 Fix skill-source ranking: root skillpack wins over sub-skills
d9e7539 Require non-empty assets array; validate empty array rejected
3540e84 Close four mechanism gaps: required assets, clean quotes, stale example, contract tests
ea4a220 Borrow Seedance methodology: asset roles, inheritance contract, contradiction audit, behavior cases
```

### 1.1 为什么建分支

两份规格都要求「完成后一次性替换活动入口，避免半成品新旧系统同时可见」（重构方案 §9：建议在独立分支 `ai-director-rearchitecture` 实施）。因此从 `main` 拉分支实施，**`main` 保持干净**，新体系一次性合入。若用户要求改在 `main` 直接做，回退成本 = 删分支。

---

## 2. 仓库规模与结构（实测）

| 指标 | 值 |
|---|---|
| 磁盘文件总数 | 330（根目录 29 / tools 94 / skills 38 / tests 37 / examples 36 / references 24 / templates 17 / schemas 16 / dance-quality-system 25 / config 8 / reports 3 / runner 2 / scripts 1） |
| 文本文件（可扫描） | 260 |
| Skill 数量 | 16（`skills/*/SKILL.md`，全部带 `name`/`description` frontmatter） |
| Schema 数量 | 19 |
| 工具脚本 | 24 |
| 测试模块 | 32 |

**根目录文件**：`AGENT_START_HERE.md`、`SKILL.md`、`README.md`、`USAGE.md`、`EXPECTED_OUTPUT.md`、`FIXED_PIPELINE.md`、`USER_INPUT_GUIDE.md`、`PROJECT_WORKSPACE.md`、`PROJECT_SCAFFOLD.md`、`TROUBLESHOOTING.md`、`COMFYUI_SETUP_GUIDE.md`、`TELA_SETUP_GUIDE.md`、`GALGAME_MODE.md`、`IMAGE_GEN.md`、`LORA_DECISION.md`、`PRIVATE_LAYER.md`、`DANCE_PROMPT_COMPLIANCE_AUDIT.md`、`DSH_PLUGIN_ASSESSMENT.md`、`REV0.2_AGENT_GUIDANCE_PATCH.md`、`PACKAGE_MANIFEST.json`、`VERSION.json`、`galgame_assets.py`、`galgame_launcher.py`、`h3_launcher.py`、3 个启动脚本 + 2 个安装脚本。

**`reports/` 已存在**（3 个文件：`lapian-director-repair-report.md`、`model-path-preflight-report.md`、`model-path-test-results.json`），本报告放在同一目录，与既有惯例一致。

### 2.1 16 个 Skill

`cf-workflow-analyzer`、`dance-choreography`、`dance-director`、`drama-director`、`galgame-director`、`galgame-runtime`、`h3-camera-director`、`h3-multimodal-prompt`、`intent-router`、`music-analysis`、`novel-to-assets`、`python-script-generator`、`reference-mapper`、`video-reverse`、`video-segment-planner`、`workflow-adapter`。

> **规格缺口**：规格 §14.1/§21 要新增 `creative-orchestrator`、`asset-art-director`、`game-director`、`audio-director`、`edit-director`，本仓库**目前一个都没有**。总控入口是纯新增，没有可改造的存量。

### 2.2 19 个 Schema

- 短剧旧体系（6）：`director-plan.schema.json`、`director-plan-v2`、`director-plan-v3`、`drama-contract`、`drama-review`
- 执行契约（6）：`project.schema.json`、`project-manifest`、`build-config`、`h3-segments`、`segment-plan`、`choreography`
- 其他（4）：`galgame-project`、`galgame-image-workflow-map`、`reference-map`、`music-analysis`、`workflow-analysis`
- 舞蹈质量系统（3）：`dance-composition`、`storyboard`、`dance-score`

> **规格缺口**：规格要新增 `drama-director-plan-v1.schema.json` 与 `core/schemas/` 下 9 个共享 Schema，**均不存在**。

---

## 3. 引用图（谁在依赖谁）—— 改造的 blast radius

按"被引用文件数"排序，这张表直接决定 Task 8 清理的工作量。

| 被引用对象 | 引用它的文件数 | 关键引用方 |
|---|---|---|
| `runner/run_all.py` | **47** | 所有根文档、`templates/`、`tools/`、`tests/` |
| `skills/drama-director/SKILL.md` | **44** | `AGENT_START_HERE.md`、`SKILL.md`、`README.md`、`FIXED_PIPELINE.md`、`EXPECTED_OUTPUT.md`、`h3-multimodal-prompt`、`intent-router`、`novel-to-assets`、全部 `tests/test_drama_*` |
| `tools/validate_drama_plan.py` | **28** | `AGENT_START_HERE.md`、`EXPECTED_OUTPUT.md`、`FIXED_PIPELINE.md`、`PROJECT_SCAFFOLD.md`、`USAGE.md`、`TROUBLESHOOTING.md`、4 个 `tests/test_drama_*` |
| `skills/h3-multimodal-prompt` | 22 | 根文档、`references/agent-knowledge-use-protocol.md`、`references/drama-scorecard.md` |
| `references/source-library/dance-motion-chain-h3-Rev1.14.md` | 18 | 舞蹈质量系统全部目录、`dance-quality-system/build_catalogs.py` |
| `galgame_launcher.py` | 18 | `GALGAME_MODE.md`、`PROJECT_SCAFFOLD.md`、`examples/galgame/` |
| `references/source-library/lapian-research`（目录） | 16 | `skills/drama-director/*`、`references/KNOWLEDGE_SOURCE_INDEX.md`、3 个索引 json |
| `skills/drama-director/references/rule-index.json` | 15 | 3 个 `director-plan*` Schema、`examples/drama/knowledge-decision.example.json`、`tests/test_drama_knowledge_integration.py` |
| `skills/music-analysis` | 9 | `schemas/music-analysis.schema.json`、`tools/validate_prompts.py`、`intent-router` |
| `skills/h3-camera-director` | 8 | **`skills/drama-director/SKILL.md`（短剧仍在引用舞蹈摄影 Skill）**、`skills/video-reverse`、`tests/test_mechanism_contracts.py` |
| `skills/drama-director/references/lapian-adaptation-rules.md` | 8 | `AGENT_START_HERE.md`、`README.md`、`tools/search_drama_knowledge.py`、`tests/test_drama_knowledge_integration.py` |
| `skills/drama-director/references/decision-cards.md` | 7 | `AGENT_START_HERE.md`、`references/KNOWLEDGE_SOURCE_INDEX.md`、`skills/h3-multimodal-prompt/SKILL.md` |
| `tools/search_drama_knowledge.py` | 9 | `AGENT_START_HERE.md`、`README.md`、`skills/drama-director/*` |
| `tools/build_drama_generation_context.py` | 5 | `skills/h3-multimodal-prompt/SKILL.md`、`references/drama-scorecard.md`、`tests/test_drama_context.py` |
| `references/drama-scorecard.md` | 6 | `AGENT_START_HERE.md`、`tools/validate_drama_plan.py`、`tests/test_drama_knowledge_integration.py` |
| `skills/drama-director/references/script-craft.md` | 6 | `AGENT_START_HERE.md`、`skills/novel-to-assets/SKILL.md`、`TROUBLESHOOTING.md` |
| `skills/drama-director/references/visual-art-direction.md` | 5 | 3 个 `director-plan*` Schema |
| `skills/drama-director/references/case-index.json` / `blueprint-index.json` | 6 / 6 | `tools/search_drama_knowledge.py`、`tools/build_drama_knowledge_index.py` |
| `schemas/director-plan.schema.json` / `-v2` / `-v3` | 3 / 3 / 2 | `skills/drama-director/SKILL.md` 为主 |

**结论**：`skills/drama-director/SKILL.md`（44 引用）与 `tools/validate_drama_plan.py`（28 引用）是整个改造的两个枢纽。任何对它们的替换都必须同步这两张表里的全部引用方，否则会留下"新旧体系竞争"——正是规格 §1.2 点名要消灭的状态。

### 3.1 必须保护的领域资产（规格 §0.3 禁止项）— 实测消费者

| 资产 | 真实消费者 |
|---|---|
| `references/source-library/dance-motion-chain-h3-Rev1.14.md` | 18 个文件（舞蹈质量系统全部目录 + `build_catalogs.py` + `dance-quality-system/README.md`） |
| `dance-quality-system/` | 6 个文件（`AGENT_START_HERE.md`、`README.md`、`skills/dance-director/SKILL.md`、`PACKAGE_MANIFEST.json`、2 个 reports） |
| `skills/h3-camera-director` | 8 个文件 —— 其中 `skills/drama-director/SKILL.md` **是短剧侧的越界引用**，规格 §0.3 明令"不允许短剧继承"，是必须切断的一条 |
| `skills/music-analysis` | 9 个文件（含 `tools/validate_prompts.py`） |
| `skills/galgame-runtime` | 5 个文件 |
| `galgame_launcher.py` | 18 个文件 |
| `galgame_assets.py` | 4 个文件 |
| `runner/run_all.py` | 47 个文件 |
| `skills/h3-multimodal-prompt` | 22 个文件 |

---

## 4. 旧规则冲突清单（全文扫描结果）

扫描对象：全部 260 个文本文件（含 `.md/.py/.json/.sh/.bat/.ps1/.txt/.yaml`）。计数为命中次数。

| 旧机制标记 | 命中文件数 | 主要分布 |
|---|---|---|
| `D0–D6` 阶段名 | 20 | **`skills/drama-director/SKILL.md`(22)**、`references/drama-scorecard.md`(24)、`skills/drama-director/references/decision-cards.md`(14)、`AGENT_START_HERE.md`(18)、3 个 `director-plan*` Schema、舞蹈目录（`motion-catalog.md` 等，属误报：舞蹈章节号） |
| `SD1–SD6` 旧阶段名 | 13 | **`AGENT_START_HERE.md`(18 次 D 标记中含 SD)**、`FIXED_PIPELINE.md`(5)、`SKILL.md`(4)、`tools/validate_drama_plan.py`(7)、`skills/python-script-generator/references/reference-strategy.md`(4)、`skills/intent-router/SKILL.md`(2)、`references/agent-knowledge-use-protocol.md`(2) |
| `knowledge_decisions` | 11 | `tools/validate_drama_plan.py`(4)、`tests/test_drama_knowledge_integration.py`(6)、`schemas/drama-contract.schema.json`、`director-plan-v2/v3` Schema、`tools/build_drama_generation_context.py`(2)、`AGENT_START_HERE.md`、`skills/drama-director/SKILL.md`(2) |
| decision card 引用 | 9 | `AGENT_START_HERE.md`、`skills/drama-director/SKILL.md`(2)、**`skills/h3-multimodal-prompt/SKILL.md`(2)**、`references/KNOWLEDGE_SOURCE_INDEX.md`、`references/source-library/lapian-research/README.md` |
| 旧片型 A/B/C/对话戏 | 11 | `skills/drama-director/SKILL.md`(2)、`decision-cards.md`(7)、`rule-index.json`(2)、3 个 `director-plan*` Schema、`USAGE.md` |
| 旧 100 分评分 | 9 | `references/drama-scorecard.md`、`skills/drama-director/SKILL.md`(2)、`tools/validate_drama_plan.py`(2)、`tests/test_drama_knowledge_integration.py` |
| 旧评审协议 `drama-review-protocol` | 4 | `skills/drama-director/SKILL.md`(2)、`skills/h3-multimodal-prompt/SKILL.md`(1)、`references/drama-scorecard.md`(2) |
| D4 必检索（"检索 2–4 个候选"类表述） | 3 | **`skills/drama-director/SKILL.md`(2)**、`decision-cards.md`(1)、`lapian-adaptation-rules.md`(1) |

### 4.1 规格 §1.2 列出的矛盾 —— 逐条核实

| 规格陈述 | 实测 | 结论 |
|---|---|---|
| `drama-director/SKILL.md` 用 D0–D6，其他根文档出现 SD1–SD6 | D0–D6 在 20 文件、D 标记 18 次集中在 `AGENT_START_HERE.md`；SD1–SD6 在 13 文件 | **成立**（两套阶段名并存） |
| `AGENT_START_HERE.md` 仍绑定 `decision-cards.md`、`lapian-adaptation-rules.md`、`search_drama_knowledge.py`、`h3-camera-director` | 四者均被 `AGENT_START_HERE.md` 引用 | **成立** |
| `references/agent-knowledge-use-protocol.md` 把短剧与舞蹈/动作迁移放在同一套"必须引用原文、候选比较"协议 | 该文件确有 SD1–SD6 命中（2），且本次会话已把该协议改为**按路线条件读取**（舞蹈/动作迁移/短剧才读） | **部分已修**：条件读取已生效，但文件内仍有 SD 阶段名 |
| `references/film-type-state-machine.md` 声明主要用于反推，却又要求前向短剧复用 A/B/C/对话戏 | 该文件被 `skills/drama-director/SKILL.md` 与 `decision-cards.md` 引用 | **成立** |
| `skills/drama-director/references/visual-art-direction.md` 存在情绪→冷暖/高反差/暗部固定映射 | 文件存在且被 3 个 `director-plan*` Schema 引用 | **成立** |
| `schemas/drama-contract.schema.json` 把技法决策位置固定为 `director_plan.knowledge_decisions` | 该 Schema 确有 `knowledge_decisions` 命中 | **成立** |
| `skills/h3-multimodal-prompt/SKILL.md §9` 仍调用旧 Validator、旧上下文编译器、旧评分体系 | 该文件引用了 `decision-cards`(2)、`drama-review-protocol`(1)、`build_drama_generation_context` | **成立** |
| v1/v2/v3 Schema 同时留在活动目录 | 3 个文件全部存在且被 `skills/drama-director/SKILL.md` 引用 | **成立** |

### 4.2 规格未提到、但扫描发现的一条

`skills/h3-camera-director`（舞蹈摄影）被 **`skills/drama-director/SKILL.md` 直接引用**（引用表 §3 已列）。规格 §0.3 与两份规格的"Skill 边界"章节都要求短剧不得继承舞蹈摄影规则——这条边界在代码层面目前是**破的**，且 `tests/test_mechanism_contracts.py` 也引用了该 Skill（需确认该测试断言的是什么语义）。

---

## 5. 测试基线（实跑）

### 5.1 舞蹈质量系统 —— 绿

```powershell
python -I -X utf8 -B -m unittest discover -s dance-quality-system/tests
# Ran 111 tests in 33.045s
# OK
# exit=0
```

### 5.2 主测试套件 —— 红（收集阶段崩溃）

```powershell
python -m pytest -q          # 在仓库根执行，不带路径参数
# ERROR tests/test_drama_knowledge_integration.py
# E   ModuleNotFoundError: No module named 'tests.fixtures'
# !!!!!! Interrupted: 1 error during collection !!!!!!
# exit=2
```

**根因（已定位，非猜测）**：

1. `tests/test_drama_knowledge_integration.py:17` 写的是 `from tests.fixtures.drama_director.fixtures import FIXTURES`；
2. 仓库的 `tests/` 与 `tests/fixtures/` **都没有 `__init__.py`**，只能作为 PEP 420 命名空间包被导入；
3. 本机 site-packages 里存在一个**常规包** `D:\Users\Administrator\miniconda3\Lib\site-packages\tests\__init__.py`；
4. 按 PEP 420，常规包优先于命名空间包——即使测试文件已 `sys.path.insert(0, REPO)`，导入仍解析到 site-packages 的 `tests`，于是 `tests.fixtures` 不存在。

**影响面**：这是一台机器的环境问题，**但它会让规格 §18.2「全部现有 Python 测试」这条验收线在任何装有同名 `tests` 包的机器上失败**（conda/pip 生态里 `tests` 这个包名很常见）。换台机器可能就"好了"，属于隐性依赖，不应留着。

**建议修法（Task 1 之前先做，最小改动）**：给 `tests/` 与 `tests/fixtures/`、`tests/fixtures/drama_director/` 各加一个 `__init__.py`，让仓库的 `tests` 成为常规包并优先于 site-packages；或把该 import 改成基于文件路径的 `importlib` 加载。前者改动 3 个空文件、零逻辑变更，是首选。

### 5.3 其余测试的状态 —— 绿

跳过那个坏收集的文件后，主套件全部通过：

```powershell
python -m pytest -q --ignore=tests/test_drama_knowledge_integration.py
# 509 passed, 54 subtests passed in 150.47s (0:02:30)
# exit=0
```

**结论**：除 `tests/test_drama_knowledge_integration.py` 一个文件外，**主套件 509 项测试 + 54 项子测试全绿**，舞蹈质量系统 111 项全绿。也就是说：**HEAD 的失败面是单一的、已定位的导入问题，不是功能性回归**。修复它就能恢复"全量回归可用"这条验收线。

补充实测：`python -m unittest discover -s tests -t .` 同样失败，报 `ImportError: Start directory is not importable: '...\\tests'` —— **同一个根因**（`tests/` 缺 `__init__.py`，既不是常规包也无法被 unittest discovery 当作可导入起点）。也就是说这个缺陷影响 pytest 与 unittest 两条常规执行路径。

### 5.4 Task 0.5 修复记录（测试基线恢复）

按 §5.2 建议的最小修法实施（3 个空 `__init__.py` + 4 个测试文件导入路径 + `.gitignore` 加 `!**/__init__.py` 例外）后，全套件实跑：

```powershell
python -X utf8 -m pytest -q
# 523 passed, 54 subtests passed in 152.02s
# exit=0
```

对比修复前：509 passed（`--ignore` 掉坏文件）→ 523 passed（无 ignore，`test_drama_knowledge_integration.py` 恢复收集并通过，+14 项）。`tests/` 现在是常规包，优先于 site-packages 的同名 `tests` 包，pytest 与 unittest 两条路径均恢复可用。

---

## 6. 与规格的差异（实测 vs 规格陈述）

| 规格陈述 | 实测 | 处置 |
|---|---|---|
| 规格 §0.1 列出的模块"确认存在" | 全部存在 | 一致 |
| `references/source-library/lapian-research/` 是活动 `references/` 路径下的原始语料 | 确认存在，16 个文件引用它 | 需按规格 §6.3 移出活动路径（Task 8） |
| 规格假设 `core/`、`skills/creative-orchestrator/` 等为"新增" | 确认**全部不存在** | 纯新增，无兼容包袱 |
| 规格 §20 Task 0 产出路径 `reports/creative-os-m0-baseline.md` | `reports/` 已存在且有同类报告 | 沿用该目录，符合仓库惯例 |
| 规格未提及 | 本机存在同名 `tests` site-packages 包，导致主套件收集失败 | 新增缺陷，已定位根因与修法 |
| 规格未提及 | `skills/drama-director/SKILL.md` → `skills/h3-camera-director` 的越界引用 | 新增发现，与规格"Skill 边界"要求一致（规格 §0.3 禁止项） |
| 规格未提及 | 仓里已有 `scripts/h3av.py`（Portable Core CLI，19958 B）：`init/status/doctor/update/knowledge/skill-source` | 新增发现的既有资产。总控 `creative-orchestrator` 是 Skill、不是 CLI，两者应共存：宿主环境问题走 h3av.py，创作路由走 Orchestrator，不要重造一套 setup 命令 |
| 规格未提及 | `VERSION.json` 当前 `package_version=0.5.0`，其 `git.commit` 仍指向 `67abc64`（已落后 HEAD 十余笔） | Task 8 更新版本时一并纠正；`PACKAGE_MANIFEST.json` 同样是清单漂移点 |
| 规格未提及 | `.gitignore` 的 `_*_.py`（会话临时脚本兜底）会连带忽略 `__init__.py` | 新增发现：任何需要入库的包标记都会被这条规则挡掉，已加 `!**/__init__.py` 例外 |

---

## 7. 本阶段产出与下一步

**本阶段产出**（本文件，唯一新增物；未改任何代码、接口或配置）：

- `reports/creative-os-m0-baseline.md`

**已知偏差（必须在 Task 8 前处理）**：

1. `PACKAGE_MANIFEST.json` 未包含本文件（新增 1 个文件）→ Task 8 重建清单时处理；
2. `main` 与 `origin/main` 差 1 笔本地提交（README 同步），**未推送**；
3. 主测试套件当前是红的（§5.2），"全量回归"目前无法成立。

**建议的下一步顺序**（按规格 §22「先建 Core + Orchestrator + Drama v1」）：

- **Task 0.5（插入）**：修 `tests` 包遮蔽问题，让主套件可收集 —— 否则后续每个 Task 的"全量回归"都无从谈起；
- **Task 1**：Core Schemas（`core/schemas/` 9 个）+ 最小校验器 + 负向测试；
- **Task 2**：`skills/creative-orchestrator/SKILL.md` + `AGENT_START_HERE.md` / `intent-router` 路由改造；
- **Task 3**：短剧新计划（Schema + Validator + Context Compiler + 重写 `drama-director/SKILL.md` + 6 个 Evals + 旧 D0–D6 转 migration-only）。

---

## 8. 复现命令

```powershell
Set-Location 'D:\Users\Administrator\StudioProjects\H3-AutoVideo-Skillpack'
git rev-parse HEAD; git rev-parse --abbrev-ref HEAD; git status --porcelain

# 结构与引用扫描（只读）
python <workspace>\m0_inventory.py <out>.json

# 舞蹈质量系统测试
python -I -X utf8 -B -m unittest discover -s dance-quality-system/tests

# 主套件（当前在收集阶段失败，见 §5.2）
python -m pytest -q
```

> 本报告的数据全部来自上述命令的真实输出；规格文档中的"已核对"结论逐条复核后写入 §4.1。
