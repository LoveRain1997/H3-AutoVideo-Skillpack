# Progressive Agent Architecture — 重构计划与进度

> **归档状态：历史设计/规划记录，不参与现行创作或运行时合同；现行权威以根 `SKILL.md` 与 `core/quality/` 等运行文档为准。**

状态：R1–R5 已分批接入，R6 计分器自检通过，f9392b7 提交说明报告全套 CPU 1902 passed / 0 failed / 54 skipped，尚未独立核验该日志；真实宿主对照未执行。2026-12-16。
分支：refactor/progressive-agent-context。基线 main：2568662c9436bd4aad766374ee661a1e40c185e7。
本文件是重构进度权威，不是普通创作任务的必读文件。R0–R7 是本次重构编号，不替代原有 P0–P7 创作阶段或 DICI P0–P5。

## 1. 目标与不变量

降低每个任务阶段的活跃上下文、首次使用难度和遗漏必要能力概率；不以仓库总文件数或强制关键词作为质量指标。保留唯一根 Skillpack、CLI 无 GUI、现有业务路线、H3 语法、素材权责、引擎锁定、LoRA 授权、DICI 组合解析及执行回执。纯设计/提示词不得强制安装模型或探测运行环境。Galgame 保留独立 launcher；故事预路由不强行建视频工程。图像预演仍可选且不自动升格首帧。脚本只判定事实，AI 创作与独立语义评审、人类取舍的边界保持不变。不得通过删除真实失败测试、放宽硬合同或伪造阅读/评审/出片证据达到目标。

## 2. R0 可复核基线

Git tracked blobs 760；Manifest 759（自身除外）。根 SKILL.md 29,631 bytes；AGENT_START_HERE.md 45,583；FIXED_PIPELINE.md 22,236；intent-router/SKILL.md 23,021；h3-multimodal-prompt/SKILL.md 56,497。
route-reading-contract.json 当前必读集合（Git blob bytes，未计算 tokenizer）：

| 路线 | 文件数 | 正文 bytes |
|---|---:|---:|
| dance | 20 | 1125004 |
| drama | 12 | 395429 |
| motion_transfer | 11 | 323110 |

舞蹈原始动作库 645164 bytes；短剧拉片原始技巧总纲 379074 bytes。三条视频路线均含 Tela 技术参考 58869 bytes。reading open --content 将整个路线集合返回为 JSON；不带 --content 仍登记全文覆盖。回执只证明脚本读取和文件身份，不证明宿主实际传递、AI 理解或应用。现有 _gate_reading_check 在 check/build/run 等入口使用，迁移必须同步消费者、兼容旧工程且明确重新检查策略。
现有可复用：scripts/h3av.py inspect/check/reading/knowledge/capability；tools/reading_receipt.py、creative_context_resolver.py、task_control.py、token_ledger.py；core/quality/route-reading-contract.json；动作目录和导演知识单元。先盘点现有实现，禁止平行建立第二套项目状态机或注册表。
基线 CI： https://github.com/LoveRain1997/H3-AutoVideo-Skillpack/actions/runs/49610884365 已完成且 failure。尚未取得完整失败列表或完整仓库本地测试；不可声称基线绿色。后续区分基线失败与重构回归，记录同环境比较。

## 3. 分阶段实施

| 阶段 | 工作包 | 交付及退出条件 | 状态 |
|---|---|---|---|
| R0 | 基线、消费者图、功能保护清单 | 固定 SHA、阅读量、CI 状态；完整失败清单另补 | 静态及历史 CI 已检查，局部复现失败 |
| R1 | 渐进式阅读合同与入口 | 先实现阶段读取、只读预览与范围证据；再精简根入口和兼容入口；不提前删除旧合同 | 入口已迁移，宿主实测待办 |
| R2 | 任务阶段编排 | 复用 inspect 与现有项目状态；提供 next-action 视图，按交付目标裁剪必要阶段；不新增人工填写台账 | 视频工程只读恢复已接入，其他业务待验 |
| R3 | 专业 Skill 拆分 | 先 dance，再 drama/motion_transfer，再 story/image/galgame/creative_os；核心执行卡+按需详细引用；逐条规则迁移对账 | 九份执行卡与分页目录已接入，规则对账待补 |
| R4 | 知识检索 | 复用动作目录/索引及现有 knowledge 接口；原文分块和来源；查询、扩展、未命中处理 | 动作目录已接入，其他目录待补 |
| R5 | 能力选择上下文 | 按 Job 需求、锁定引擎和平台筛选投影候选；保留所有硬依赖和真实决策覆盖 | Job 投影与快照校验已接入，真实平台未测 |
| R6 | 多宿主 Agent 行为评测 | 固定输入对照旧/新；实际工具调用、产物证据、Token 与任务结果，不以阅读签名代替行为 | 评测器自检已通过，真实对照待办 |
| R7 | 收口与迁移 | 删除已无消费者的重复文档和无效检查；全部功能回归、兼容/迁移说明、人工合入审核 | 待实施 |

### R1 细分（下一工作包）
1. 枚举 route-reading-contract、reading_receipt、prompt ledger、whole-work-first、知识引用规则的所有消费者及测试，确认哪些是执行事实、哪些只是阅读覆盖代理。记录基线失败。
2. 在现有 reading CLI 下提供按阶段计划/内容读取，兼容现有全量 open，不先解除现有门禁。设计、提示词、能力决策、构建、执行前分别有明确的必要上下文。条件来源包括路线、交付范围、已锁引擎、实际能力需求；未知条件不默认跳过。内容过大须返回可继续读取的范围、文件身份和剩余项，不把截断标成完整。
3. 将读取证据与创作应用、产物检查分开。阶段完整性由真实输入/产物和现有合同判定；旧 receipt 不自动升格为新证据。旧工程迁移必须显式且可回退。覆盖缺失、过期、截断、错误路线、错误引擎、条件未知、仅设计等案例。
4. 双路兼容验证后精简根 SKILL.md、AGENTS.md、AGENT_START_HERE.md；每条旧硬约束映射到唯一权威文件或实际校验。避免入口递归全文加载。根入口目标 100–150 行、约 1500–2500 tokens（软目标，实测 tokenizer 后调整）。
5. 逐路线验证并更新安装/宿主适配说明；不擅自更改所有宿主的加载行为。保留旧入口兼容链接直到 R7。

### R2–R5 关键要求
- 阶段视图来自现有工程事实和用户交付目标，不信任 AI 自填 done。状态未知时说明缺口，不能编造阶段通过。只读查询不写回执、生成文件或扫描私人目录。
- 全片创作整体性保留：先完整理解作品/音乐/源视频、形成统一导演设计，再逐 Job 编译；按阶段加载知识不等于逐段割裂设计。
- 专业技能精简以语义等价为目标，不能用通用概要替代真实动作链或专业摄影知识。原始知识归档保持可追溯；检索返回原文上下文、来源和 ID，并支持追加检索。
- DICI 既有硬约束、模型/LoRA/Sigma 耦合、候选比较、平台未知状态、逐 Job 绑定与 Runner 复核不降级；不把默认参数包装成最优方案，不重新自动切引擎。

## 4. 验收与测量

固定任务集：单/双人舞蹈、无音频舞蹈、短剧对白与多人空间、动作迁移多源、故事种子、纯生图、Galgame、仅查看与恢复旧项目。各包含明确目标/缺输入/仅提示词/真实生成授权差异，涉及引擎的用 CF/Tela 区分。
对比同一任务与模型/宿主版本：记录初次及每阶段输入 bytes、实际 tokenizer 或宿主 token 统计（无数据标未知）、重复加载量、工具调用、用户追问、必要步骤遗漏、产物质量、执行失败、恢复成功与总耗时。对同一输入做配对多次试验；不得将不同任务或模型的数字直接比较。独立评审实际产物，脚本不按固定审美词评分。
建议软目标：根入口下降至少 70% bytes；普通阶段正文加载较基线明显减少（初始目标 70%），默认不读原始大型知识库全文；典型单阶段活跃上下文约 10–20k tokens，复杂任务可扩展并记录原因。硬验收：不漏必要阶段/能力、授权和引擎锁不绕过、无新增真实回归、全部必需业务路线验证。未运行的 CI/GPU/Agent 评测保持 NOT_RUN，不宣称最终通过。

## 5. 提交、进度和回滚

每个工作包独立 commit，先验证候选差异和 Manifest，使用非强制 ref 更新并读回分支。记录实际测试命令、结果、未运行项与阻塞。任何大规模删除必须有消费者扫描和功能迁移证据。基线有失败时先定位，不以计划文件替代测试。CI 当前只保证 main push/PR/手动触发配置，分支验收需显式触发或开 PR 后核实真实结果；不自动合入 main。
回滚以单个工作包 revert 或切回基线分支实现，禁止强推 main。旧工程不在重构过程中被自动覆盖。
进度记录：

- R0-01：创建独立分支；记录上述实际文件规模、阅读合同与 CI failure；本次只提交计划和 Manifest，运行代码不改。完整仓库测试、失败明细及行为评测尚未执行。
- R1-01 消费者盘点。scripts/h3av.py 的 check/build/run 和 tools/run_behavior_cases.py 消费阅读回执，tools/prompt_audit_ledger.py 核对必读项，tools/token_ledger.py 统计原文，whole-work-first 和各路线 Skill 规定应用方式。creative_context_resolver.py 负责来源与产物。迁移时须保留上述职责。
- R1-02 从 b115c6c 开始。修改 scripts/h3av.py、tools/reading_receipt.py、tests/test_reading_receipt.py、本报告和 PACKAGE_MANIFEST.json。用 `python scripts/h3av.py reading plan --project P --stage design` 获取清单，`reading page --project P --stage design --path 相对路径 --start 1 --end 80 --max-lines 20 --max-bytes 4096` 获取原文。续读用同一路线、阶段、文件和返回的 `--cursor`，省略起止行。预算针对归一化后的 UTF-8 正文，文件变更后需重新读取。两命令均不写回执。未确认或冲突的引擎保留双平台资料。open/verify 仍按旧合同。
- 验证 `python -m pytest tests/test_reading_receipt.py tests/test_prompt_audit_ledger.py tests/test_token_ledger.py tests/test_h3av_run_contract.py tests/test_capability_decision.py --tb=short`，55 passed，3 subtests passed。初次联测有两处能力门禁提前返回遮蔽缺失回执，已同时报告两项错误。完整 CI、实际宿主及 GPU 未验证。下一步 R1-03 迁移阶段证据与消费者。每个工作包的 SHA 由下一次提交回填，本次可用 git log -- reports/progressive-agent-refactor-plan.md 查询。
- R1-02 GitHub 已核对 79df3d4a2d8fe3aca25b919e925bc5222f696425。
- R1-03 在 core/quality/route-reading-contract.json 集中阶段与平台映射。scripts/h3av.py、tools/reading_receipt.py 和 tools/prompt_audit_ledger.py 沿用原 CLI、回执路径和审计表。阶段记录只固定来源，不证明模型理解。累计检查缺阶段、来源变化与引擎变化。实际设计、提示词集合摘要、独立审计和执行验证仍由原合同负责。同步 whole-work-first.md、agent-knowledge-use-protocol.md、prompt-audit.template.md、两份测试与 Manifest。旧 v1 合同哈希变化会提示重新获取；`reading open --stage intake --migrate` 开始 v2，`reading open --migrate` 回退并重新获取 v1。分页不登记。旧工程未自动改写。
- R1-03 验证 `python -m pytest tests/test_reading_receipt.py tests/test_prompt_audit_ledger.py tests/test_token_ledger.py tests/test_h3av_run_contract.py tests/test_capability_decision.py tests/test_prompt_audit_contract.py tests/test_behavior_probes.py --tb=short`，87 passed，3 subtests passed。未进行 GPU、多宿主或完整 CI 验收。下一项 R1-04 迁移入口与重复规范；R1-05 验证安装、宿主和逐路线应用。
- R1-03 已核对 194c816c05e52eed06db1dbdaf1c0c3a64278ad8。
- R1-04/05 根 SKILL.md 归一化正文 8286 bytes（基线 29631，减少 72.0%），AGENT_START_HERE.md 698 bytes。AGENTS.md 与 tools/project_workspace.py 指向同一入口。原始业务条件、分路线流程、授权与规则对照迁入 AGENT_ROUTE_GUIDE.md（v1 仍登记），安装、参数、工作流、引擎与用户确认移入 SKILL_OPERATIONS.md。根入口保留 DICI P0、逐 Job 绑定、模型与 Sigma、LoRA、生成权限及停止要求。core/quality/route-reading-contract.json、tools/reading_receipt.py 排除阶段模式的旧指南，references/HOST_ADAPTERS.md 说明分批接收。阶段合同更新后须按当前版本重新登记。
- 验证 `python -m pytest tests/test_reading_receipt.py tests/test_prompt_audit_ledger.py tests/test_token_ledger.py tests/test_h3av_run_contract.py tests/test_capability_decision.py tests/test_prompt_audit_contract.py tests/test_behavior_probes.py tests/test_skill_source_hardening.py tests/test_project_workspace.py tests/test_project_create.py tests/test_doc_drift.py --tb=short`，134 passed，3 subtests passed。tests/test_reading_receipt.py 覆盖三路线六阶段和旧版指南。doc_drift 初查通过。未安装到外部宿主，未测真实 Token、GPU 或 CI。下一步 R2 用现有工程检查推导恢复位置。
- R1-04/05 已核对 976b983d8a97ebd16655a271b981d5b65f5a5c11。
- R2-01 tools/project_cli.py 增加 `task next P --scope prompts --json`，根据旧/新来源、只读 check、DICI 决策和执行回执计算视频路线首个缺口，未知目标停下声明范围。不会运行 Runner。SKILL.md、tools/project_workspace.py 提供入口，tests/test_reading_receipt.py 验证虚假 completed 状态、缺产物、范围裁剪、无写入。同步 Manifest。验证 `python -m pytest tests/test_reading_receipt.py tests/test_prompt_audit_ledger.py tests/test_token_ledger.py tests/test_h3av_run_contract.py tests/test_capability_decision.py tests/test_prompt_audit_contract.py tests/test_behavior_probes.py tests/test_skill_source_hardening.py tests/test_project_workspace.py tests/test_project_create.py tests/test_doc_drift.py tests/test_task_control.py tests/test_gate_next_action.py tests/test_project_cli.py --tb=short`，173 passed，3 subtests passed。未验证多宿主或真实生成，非视频路线仍由意图路由接手。下一步 R3 专业模块按原文小节读取。
- R2-01 已推送 239bb10407434a6caf4fe0ea0d3caf947043a10e。R1-02 复核修复 tools/reading_receipt.py 对 BOM、损坏上下文和显式未锁定的处理，补 tests/test_reading_receipt.py 及 Manifest。首次误用不存在的 test_engine_lock.py，无测试执行。实际运行 python -m pytest tests/test_reading_receipt.py tests/test_engine_policy_safety.py tests/test_engine_route.py tests/test_engine_preconfirm.py --tb=short，94 passed。未运行引擎。下一步按节读取专业原文。
- 引擎边界修复 45815a9a8d5c308768b85d688607839ef564ea20。R3-01 在 scripts/h3av.py、tools/reading_receipt.py 增加 reading page --outline，SKILL.md 与 skills/{dance-director,dance-choreography,drama-director,video-reverse,h3-multimodal-prompt}/SKILL.md 接入原文行范围及执行卡，保留详细原文。tests/test_reading_receipt.py 验证真实五卡、围栏和分页隔离。同步 Manifest。python -m pytest tests/test_reading_receipt.py tests/test_prompt_audit_ledger.py tests/test_token_ledger.py tests/test_h3av_run_contract.py tests/test_capability_decision.py tests/test_prompt_audit_contract.py tests/test_behavior_probes.py tests/test_skill_source_hardening.py tests/test_project_workspace.py tests/test_project_create.py tests/test_doc_drift.py tests/test_task_control.py tests/test_gate_next_action.py tests/test_project_cli.py --tb=short，183 passed，3 subtests passed。其他业务及逐条规则对账未完成，下一步接入原动作目录。
- R3-01 已推送 e1d440ff1be0465d73d6ff3bcc93b132be7a3c1f。R4-01 scripts/h3av.py knowledge search --motion 复用两个目录的 436 个编号与原文，支持同章相邻扩展、未命中和分页回查。更新 skills/dance-choreography/SKILL.md、tests/test_reading_receipt.py 和 Manifest。python -m pytest tests/test_reading_receipt.py tests/test_skill_source_hardening.py tests/test_doc_drift.py --tb=short，49 passed。未覆盖摄影等其他目录，下一步 Job 能力投影。
- R4-01 已推送 6fe0f7deb7f2f3b39453569d7c5c38b0a94968c8。R5-01 tools/capability_engine.py、SKILL.md 追加 capability context --project P --job ID [--platform-report 文件]。完整解析后按 Job 显示依赖、有效参数和必要比较；不写入决策，不签发授权。tests/test_dici_pipeline.py 及 tests/fixtures/dici-drama/job01–03.md 修复三条旧模拟工程缺回执、交付物和 H3 语法失败，保留负例。同步 Manifest。python -m pytest tests/test_capability_decision.py tests/test_capability_engine.py tests/test_generation_strategy.py tests/test_generation_strategy_schema.py tests/test_platform_readiness.py tests/test_dici_pipeline.py tests/test_doc_drift.py --tb=short，最初 3 failed，修复后 95 passed，24 subtests passed。仅模拟 Tela，测试审计样本不作独立评审证据。下一步 R6 评测证据检查。
- R5-01 已推送 02983561c9431aa6acb34654bef5b852f5f22e6e。R6-01 tools/run_behavior_cases.py、tests/test_behavior_probes.py、Manifest：按评测要求核对阶段，空响应不能证明运行，JSONL 截断计 INVALID。python tools/run_behavior_cases.py selftest 30 checks OK。python -m pytest tests/test_reading_receipt.py tests/test_prompt_audit_ledger.py tests/test_token_ledger.py tests/test_h3av_run_contract.py tests/test_capability_decision.py tests/test_prompt_audit_contract.py tests/test_behavior_probes.py tests/test_skill_source_hardening.py tests/test_project_workspace.py tests/test_project_create.py tests/test_doc_drift.py tests/test_task_control.py tests/test_gate_next_action.py tests/test_project_cli.py tests/test_film_directing_schema.py tests/test_schema_error_paths.py tests/test_capability_engine.py tests/test_generation_strategy.py tests/test_generation_strategy_schema.py tests/test_platform_readiness.py tests/test_dici_pipeline.py --tb=short，263 passed，24 subtests passed。仅验证计分器和本地 CPU 合同。未取得独立宿主会话成绩、真实 Token 对照或艺术质量结论。下一步 CPU 全套检查与真实宿主对照；暂不退役 v1。
- R6-01 已推送 7e1c409a5345d283e7c8283362177f6b70edb0b9。基线 Actions 49610884365 的 Windows、Ubuntu 两个作业均失败。该提交本地缺 pytest-xdist，-n 2 未运行。改为 python -m pytest -ra --tb=short --junitxml=临时目录/h3-refactor-7e1c409.xml，1811 passed，6 failed，39 skipped，41 subtests passed。用 b115c6c 源码归档定向复现 image_only 授权、Runner 引擎冲突文案、Sigma 两项 UI 工作流输入、Tela 超分菜单共五项。旧版模板识别在全套失败但单独通过。未因测试修改用户授权、模型、工作流或默认参数。
- R3-02 scripts/h3av.py reading page --skill 独立取材，skills/{story-developer,asset-art-director,galgame-director,creative-orchestrator}/SKILL.md、SKILL.md、tests/test_reading_receipt.py、Manifest。未指定项目时可按四个名称读取，拒绝混用工程路线参数。隔离副本首测继承外部 H3_SKILLPACK_ROOT 导致 4 项失败，绑定副本后通过 53 项。实际工作树 python -m pytest tests/test_reading_receipt.py tests/test_skill_source_hardening.py tests/test_doc_drift.py tests/test_manifest_coverage.py tests/test_verify_task_scaffold.py --tb=short，59 passed。根 SKILL.md 8817 bytes，较基线减少 70.2%。未测实际 token。下一步复核全套失败和宿主对照。
- R1-06/R2-02：以 f9392b7 为父提交，统一 project.manifest.json 与 task/creative_context.json（含 task.delivery_scope）声明；task next 先检查范围，未知/冲突/扩大时返回 DECLARE_SCOPE，无写入；reading plan/page 不得扩大已声明范围。未知范围的只读预览仍可指定临时范围，不授予执行权限。修正旧指南、动作库导入、提示词审核及知识协议中的 v1/v2 口径。原 v1 合同、DICI 与 GPU 授权不变。局部提取的 delivery_scope/query_scope 函数 22 项 CPU 测试通过（16 种范围组合、未知、冲突、无效声明）；新增仓库级 tests/test_reading_receipt.py 回归未执行，当前容器 DNS 无法克隆完整仓库。需在完整分支复跑。来源文件变更导致旧阶段登记需重新获取；未自动改写任何工程。专业 Skill 的物理拆分、审计应用证据完整性与宿主对照仍待办；不合入 main。
- R1-06/R2-02 提交 85bac3bd0e048dfde9bffa4c21a5e16ddbcb9bbe 已推送。复查旧用例 test_ambiguous_context_never_hides_platforms 后修正兼容边界：损坏或冲突声明时，无显式范围的 plan 可用于诊断（unknown + scope_reasons，不裁掉材料）；显式范围查询、阶段登记及 task next 推进拒绝冲突。补测试，同时根入口明确现有 manifest.delivery_scope 字段。完整仓库集成测试仍待执行。

- R3-03（H3 提示词）：将原 56777 bytes 的专业 SKILL.md 拆为 5742 bytes 核心入口与六份原章参考。原前置、§1–10、DICI 正文按切分边界可无损拼回旧文件（引用文档只补导航并修正移动后的相对链接）；不删除原有语义规则。复用 route-reading-contract.progressive.detail_sources 按路线列出原文，阶段回执固定适用原文哈希，不把原文全文塞入 open --content；v1 合同仍完整登记六份。短剧 drama_session 使用同一清单装配核心与通用/短剧原文，不装配舞蹈专属章节，保持独立写作/审核的 context 相同。新增三路线来源登记、分页可达、过期回执与短剧上下文回归用例。已静态检查切分往返、路径、字节及清单；当前容器无法直接克隆 GitHub（DNS），未运行新增 Python 测试或真实宿主。完整回归、旧文档跨章节迁移及其他专业 Skill 物理拆分仍待验。不得合入 main。

- R3-04：批量物理拆分舞蹈导演、短剧导演、参考映射、舞蹈摄影、意图路由、综合编舞六个入口。dance-director 34737→4767 bytes；drama-director 38175→4842 bytes；reference-mapper 34153→4268 bytes；h3-camera-director 18899→3330 bytes；intent-router 23021→3795 bytes；dance-choreography 19445→3354 bytes。按原章节切分可拼回原文，迁移仅补导航、相对路径和现行 v1/v2 / 可选图像预演边界，原 DICI 段保留。现有 progressive.detail_sources 作为唯一明细索引，v2 按阶段列适用章节并绑定哈希、v1 保留全文登记。GitHub 默认分支代码搜索只发现合同/能力目录/Manifest 对六入口的直接结构引用；此非完整分支消费者证明。未改运行代码或测试文件；按用户要求先推进功能，后续统一修订旧测试和复跑。仍需核对所有安装器是否携带 references、外部章节链接、意图路由及 v1 兼容、真实 Agent 上下文和创作质量。未验收，不合入 main。

- R3-05：批量拆分 video-reverse、galgame-director、story-developer、python-script-generator、music-analysis、creative-orchestrator。video-reverse 29699→3336 bytes；galgame-director 27747→3783 bytes；story-developer 20587→2985 bytes；python-script-generator 13323→4486 bytes；music-analysis 10811→2605 bytes；creative-orchestrator 10572→2402 bytes。原文按章节无损迁移，补导航与现行权限说明；现有 detail_sources 索引同时服务视频阶段与独立专业。新增 reading plan --skill 和 reading page --skill --path，保留旧 --skill 单独读取核心的行为；独立读取只允许指定专业核心及登记原文，不创建工程或写回执。保留各自故事/图片/Galgame/Creative OS 独立入口，不强行走视频 Runner。未修改测试文件、未运行完整回归或真实 Agent；安装与所有外部章节链接待统一核对，main 不合入。下一步 R4：减少仍过大的阶段公共指南并扩展现有按需检索，避免全库重新注入。

- R4-02：移除 intake 对完整用户指南和 whole-work-first 的默认正文注入（whole-work-first 在 design 仍为核心）；drama schema、构建字段手册改为阶段绑定的按需权威参考，完整 schema/编译检查不变。扩展既有 knowledge search --library camera/performance/drama/dance/continuity，注册 18 份现有专业来源；复用 _outline、归一化哈希、reading page，按当前阶段/路线提供可回查的范围。检索仅词面定位，非语义评分或已理解证明，保留 --motion 与用户知识搜索旧行为。不新增知识原文副本、向量数据库、门禁或测试文件。更新核心导演入口、用户指南及知识协议，实际调用/回归/Agent Token 与检索命中质量留待集中验收。main 不合入。

- R5-02：复用 capability context，省略 --job 返回完整 Job 索引、必要比较及全工程硬阻塞/待授权；指定 Job 保留原有完整当前候选与实际图、增加其他模式/拒绝模型摘要及请求真实作用域。全工程 resolve 后投影，不用单 Job 解析替代组合依赖；平台快照仍要求当前 discovery/引擎/全部 Job/实际需求匹配，不宣称实时。task next 输出按需参考清单与能力阶段实际入口。DICI 详细合同、模型、连续性、LoRA、锁定平台技术参考改为按需且阶段绑定哈希；生成策略指南仍默认加载，设计及提示词阶段提前提供 LoRA/连续性参考。根入口与 DICI 文档消除全文 discovery 要求；不修改 resolver、比较覆盖、编译回执、引擎锁或授权门禁。无新增文件及测试修改；静态路径/Manifest 核对，完整 CLI 和多宿主行为回归延期。真实性能和视觉未验收。main 不合入。

- R7-01：Windows/Shell DSH 安装统一到现有 h3av install-dsh，发现所有子 Skill，复制核心及本地 references，根和子 Skill 均记录同一权威源仓库；全批预检冲突，保留用户文件并非零退出，不把旧版未更新当安装成功。来源诊断优先识别真正根入口（包括源仓库目录不同名）。README、USAGE、SKILL_OPERATIONS、FIXED_PIPELINE、HOST_ADAPTERS 修复旧全文启动、失效章节、固定提问和 DICI 硬需求降级等冲突。没有删除旧版兼容合同，不引入 GUI 或新的项目状态机。安装只在明确调用时写入用户 DSH 目录。旧副本与用户修改不可区分时须用户备份后重装；未运行真实 Windows/Shell 安装或完整回归，测试文件按用户要求延期。下一步：继续清理审计代理与历史引用、安装源一致性、最终进度清单；main 不合入。

- R7-02：撤销 v2 强制步骤台账和任意单文件 DONE 代理条件；保留累计 prompts 来源验证、实际产物检查、完整提示词集合 SHA256、G1/G2/G3 及明确 NOT_YET_RUN 与 PASS 冲突拦截。已有审核正文记录真实批次覆盖、应用依据、修复与独立复核，不另加台账或固定词判定。旧 v1 严格/非严格台账逻辑原样保留，require_prompt_ledger 仅为 v1 兼容。模板、项目脚手架提示和公共规范同步。不能由脚本证明 AI 真正完成了语义审核；仍需实际独立调用及 R6 行为评估。未修改测试文件或运行完整回归。main 不合入。

- R7-03/04：修复公共操作指南中 intent-router、reference-mapper、dance-director、H3 prompt、Galgame 已迁移章节的引用；更新 reading help、缺失/合同过期恢复提示。verify_stages 在一次累计校验内对同一实际来源文件只计算一次规范化哈希及行数，不持久化、不跨命令、不改变回执字段或比较规则。task next 的 design/prompts/build/preflight 复用 check 内的阅读验证，不先再执行一次相同校验；intake/capability 保留直接验证，读取失败仍返回 READ 和真实问题。独立 check、build、run 与低层交付合同仍各自验证，未撤掉独立入口防护。未测性能、未完成全仓历史链接扫描及完整回归；测试文件延期，main 不合入。下一步 R7-05/06：复核核心能力和实际入口、迁移与恢复边界。

- R7-05（能力发现第一批）：补现有 capability list --id（可重复）/--category，只读返回既有能力定义、实现、owner skill 和直接依赖定义；无工程/草案也可先定位真实 ID，未知 ID 拒绝，保持原 list/--json 行为。不是联合解析或实时平台认证。音频和连续性部分仍以八轴与真实图/Job 检查，不发明目录能力 ID。根入口补设计需求→目录→实际 Job 的衔接；workflow-adapter 修复旧单 Shot 限制与直接手写工程指引，明确音频直驱、Sigma 耦合、原生/软关键帧、真实续接的调用边界。连续性规范恢复非硬切默认状态关键帧承接，允许明确导演取舍；不改变模型默认、实际图、Runner 或授权。尚未证明所有能力均有完整独立目录 ID 或实际可运行；CLI/真实平台/行为测试延期。下一步检查音频及连续性执行证据、工程创建与迁移易用性。main 不合入。

- R7-05 第二批：原 DICI 将首帧、时间码、I2VA/L2VA/FL2VA 均映射到宽泛 image_keyframe，存在假阳性。保留旧 continuity-capability/v1 供其他消费者；实际 Job discovery 提供 distinct condition_bindings，解析及编译图复核共同消费。Tela 查模板槽和映射，CF 查选定输出的采样上游、实际 H3 条件与文件输入映射；未知自定义图和 CF 时间码路径标 unknown，不将 mux 当模型条件。新增 last_frame/audio_reference 两项，实际 audio_file 为音频请求必要条件。历史宽泛事实不满足精确请求，需重新发现解析。未修改 Runner 或默认图；AddGuide、窗口化、LoRA 仍走原专项合同，独立请求与 Job 绑定后续核查。不声称实际运行或视觉通过；测试延期，main 不合入。

- R7-05 第三批：注册真实 CF AddGuide 与 Tela 同 Job windowed_long_video 请求，按现有 build.assemble_scenes、addguide_policy_errors、addguide_wiring_errors、apply_window_plans、tela_window_plan.validate_plan 及有效图、选定输出、前序视频映射生成逐 Job execution_conditions。未装配场景保持 unknown，错误不冒充可用。解析及编译复核共同消费，已选条件变化阻断；不宣称跨 Job AV latent。逐 Job lora_review 提前展示实际启用 loader 和现有确认匹配（不扫描/哈希权重），正式构建仍使用原文件校验；真实启用的 LoRA/连续性不能填 not_applicable。未新增通用 LoRA 能力 ID：任意 loader 存在不足以证明指定效果或授权。未修改 Runner、默认模板或测试文件；静态代码与登记核对不等于运行验收，历史工程须重新 discovery/resolve，实际宿主/CLI/完整回归待执行。main 不合入。

- R7-06（用户明确不考虑旧项目）：当前视频工程唯一阶段来源合同，删除 v1 全文回执生成/验收、旧步骤台账实现与 51 条只用于旧全文的路线登记；原文仍在现有 detail_sources、知识库与参考文档中。reading open 必须明确 --stage，当前合同变更用 intake --reset；不继承旧回执、不改设计产物。project create --scope 默认 prompts（范围不是授权），新建直接写 manifest，纯设计/提示词不探测运行环境，显式引擎只作静态选择，实际构建/生成继续走锁及原合同。video workspace init 委托同一 scaffold；Galgame/image_only 保持独立。已有工程不经 create 覆写。新工程 NEXT_STEPS 统一 task next . --json，不再列固定重复步骤。删除 prompt_audit_ledger.py，直接交付检查保留累计来源、当前提示词哈希、G1/G2/G3。未修改测试文件；未运行完整 CLI/真实宿主回归。其他历史迁移工具与旧引擎兼容尚未全仓清理，不宣称最终验收。main 不合入。
- R7-06 收尾：移除 SKILL_OPERATIONS 中残留的 v1 全文指令；task next 返回 next_query 时保留本次有效 scope，临时缩小交付范围不会在下一次推荐命令中自动扩大。未修改测试文件。

- R7-07：按新项目唯一流程撤销旧 creative_context/music/review 合同迁移命令与脚本、旧导演计划迁移脚本及专用 contract-migration schema；保留当前 plan/creative_context/music/review 校验及研究原文。删除 h3av build/run/project run 的 --allow-legacy-engine 和 engine_retire_gate.enforce 的绕行分支，converge/retired 仍严格执行，parallel 仍支持两端且独立核对引擎锁。删除公开 project engine switch 及 engine_views 的底层 switch 函数/CLI，保留只读 inspect/validate、派生对照图和确认未锁定引擎的正常入口。tela_migrate.py 是新图也可用的只读分类器，保留。未修改测试或完整回归；旧测试和历史报告可能仍引用退役接口，其余旧 schema、engine-lock 兼容分支待按当前消费者核查，不把退役工具误当新工程依赖。main 不合入。

- R7-08（新工程执行衔接）：已有 R7-06/07 退役内容不重复。project engine confirm 支持未选择的新工程首次显式 --engine，拒绝声明冲突与任何改选，已存在执行证据的无引擎工程不得当新骨架；refresh 不再允许对已声明但 PROVISIONAL 的引擎重新推荐/改选。task next 在进入能力阶段前明确提示引擎确认，返回绝对源入口与实际阶段命令、保留查询范围，活动/异常任务记录先查 status，不自动重启或删除。NOT_RUN 保留依赖诊断，静态 preflight 不冒充真实预检与授权。create --force 不覆盖预留工程文件，先查模板和冲突。未修改测试文件，未真机执行/完整回归；不声称所有旧接口已经清除。main 不合入。

- R7-09：统一实际视频执行的 delivery_scope 前置检查（reading_receipt.require_scope / execution_scope），前台、后台启动、build/run 及项目内直接脚本均不能绕过当前声明。build-only/试构建要求 build；生成与执行预检要求 generate。重跑在移走旧产物前核对范围、引擎许可、已有编译前置条件；dry-run 只预览，独立 reset 不改职责。当前视频构建/Runner 不再因缺少 managed 标记绕开 DICI；直接 Runner 额外复核当前引擎锁、preflight 阶段来源与现有执行回执。静态预检不冒充实时平台检查。范围不是授权，仍需原用户确认。没有实现全事务重跑（后续实际构建失败仍需从归档恢复）；未修改测试文件，未运行完整 CLI/真机回归。main 不合入。

- R7-10：修复 creative-context 仍限定 v1 锁、project.schema 强制锁内 engine 而写入函数删除 engine 的真实合同冲突。统一现有 v2 锁结构至 build-config/project/creative-context 三份 Schema（内嵌以兼容现有本地 schema 校验方式）；现行确认函数保留 engine，编译器仅复制已确认的同引擎锁，不再制造锁。can_run 与实际执行核对 schema/policy/status/locked/protected/authority/engine；取消 Runner --confirm-engine、--allow-provisional 及缺锁放行。去掉旧锁生成与实际迁移逻辑，暂保留 migrate_lock 名称给现有调用方作当前锁规范化，未全仓证明无消费者前不继续删除名称。纯设计仍允许不声明 execution。未修改测试文件或执行完整回归；旧示例、历史文档、其他调用者可能残留 v1，下一轮继续收口。main 不合入。

- R7-11（引擎判断收口）：复用 engine_lock.inspect_sources 作为阅读阶段与原 validate_sources 的单次声明读取实现，区分缺少可选 context 与存在但损坏的文件，核对顶层与锁内 engine，拒绝非法结构、缺锁、显式未锁定；can_run 补引擎枚举及 selected_by 检查。confirm 不再因单份有效锁而报告全工程成功；锁写入 helper 不再重标不同引擎。退役策略不再凭历史默认 ComfyUI 判断未知工程，converge/retired 的未知引擎拒绝；parallel 仍独立于实际执行锁。Runner 策略检查优先使用同一源仓库路径，修正过期默认引擎说明。保留现有公开调用名及仍可能有消费者的兼容常量，不做未经证明的全仓删除。不改变默认模型、工作流或用户授权。仅静态核对，未修改测试、未运行 CLI 或真实生成；main 不合入。

- R6/R7 测试减负（用户允许简化删除）：旧测试并未随所有重构同步，按当前新工程流程撤销历史 pytest 套件、fixture、pytest 配置、test_impact 和 dev 专用依赖；删除 177 个仓库文件（原登记约 3.49 MB）。保留 tests/cases.json 与可选独立行为评估工具，不列为自动通过证据；既有生产 schema、格式/时间/引用、引擎锁、DICI、工作流、运行与审核合同及工具不删。现有 h3av test 改为单一离线冒烟（清单、语法、能力目录、隔离新工程、intake 来源、禁止提示词工程执行预检），CI 两宿主共用，无 pytest、xdist、测试媒体安装与用例数量指标；Windows baseline 委托同一入口。已删除的详细回归覆盖不再声称通过，历史证据仅供追溯；不为旧断言恢复退役接口。真实平台、独立 Agent 行为及视觉验收仍未完成；新增冒烟尚需实际 CI 结果，main 不合入。
- 冒烟首次 CI（600a887 / run 49755754927）两端失败，Windows 为 .bat.template 未纳入文本换行规范化，Linux 为 H3 contracts.py 使用 Python 3.11 不支持的 f-string 内正则反斜杠；修实际指纹算法及语法，不跳过检查。后续 CI 结果另行核实。

- R7-12：核查21个专业入口（20个 skills/ 子 Skill 与独立音频切割 Skill）及8份公共指南中的旧全文回执、过时命令、审核台账、退役测试引用。根入口 13634 → 9644 bytes，保留完整任务路由、全片导演主权、真实知识定位、八轴与候选比较、状态关键帧、LoRA授权、阶段及实际执行合同；具体能力ID/实现与参数细节回归现有 DICI 和策略原文。修复6个专业入口的旧全文合同表述、音频切割的安装指引及两份公共指南的无效规则引用。只做当前入口收口，不声称全仓所有历史案例或真实 Agent 行为已验证。未增加架构层或测试。此前 9b24b16 的 GitHub Actions 49756050407 Windows/Linux 冒烟均通过；本提交需要重新确认 CI。main 不合入。

- R7-13：版本候选 0.30.0，VERSION.json 与 Manifest 同步，README/USAGE/操作指南/宿主指引/CLI 版本提示统一。升级先备份、核对宿主冲突、保留原引擎及创作产物、按当前阶段登记重新发现/解析/编译；旧全文回执、旧引擎锁和已删除测试不能冒充当前证据。清理审计规范残留的旧台账示例及破损代码块。保留历史版本说明，不修改 Runner 或默认模型。R7-12/13 的主要入口与发布收口已实施；R6 真实独立 Agent 行为、完整实际业务和 CF/Tela 生成未验收。0.30.0 为分支发布候选，main 未合入；本次提交仍须 CI 确认。

- R6 收尾前置（15a1d4f 0.30.0 的 Windows/Linux 冒烟已通过，Actions 49759223951）：撤销旧合成四路线 e2e_flow.py 和 run_behavior_cases selftest（仍调用退役全文回执），不再以合成母稿或命令/mtime 代理证明业务通过。真实行为案例保留，receipt_valid 调当前公开 reading verify，NOT_RUN/无法核证记 UNVERIFIED，命令及顺序证据转独立审阅；未取得独立评审时整体不记 PASS。现有唯一离线冒烟扩到三个视频路线创建、intake 来源、执行范围拒绝及真实定向能力查询；无新测试文件或框架。更新 AI 驱动验收协议，真实舞蹈、短剧、动作迁移、能力编译与实际平台仍需独立会话及实际输入，未完成 R6 真业务验收。不修改默认模型、Runner 或发布版本；main 不合入。当前提交需重新确认 CI。

- R6 最终静态执行链核查：b2432a5 的三路线离线冒烟在 Windows/Linux 均通过（Actions 49767015862）。发现 LoRA 发现阶段捕获未知路径后只返回空 active，review_errors 未阻断；现在明确 E_LORA_PATH_UNVERIFIED，缺映射输出、未定位唯一输出、未解析分支及非法 loader 强度不能冒充已确认无 LoRA，构建仍走既有完整权重/授权复核。普通 Tela Ref2VA 模板实际存在 pins 槽，但 gen_build_config.tela_video_map 未登记，导致非原生模式派生路径缺默认映射；从实际模板 facts 补映射，不增加新控制或默认启用关键帧。仅两处有源码证据的实现修复；未调整工作流/模型/Runner 或增加测试，不声称独立 Agent/完整业务/实际生成验收。0.30.0 仍为发布候选，main 不合入，当前提交 CI 另核实。

- R6 定向回归（051aa95 基线）：本地 Linux Python 3.12 离线冒烟通过。修复能力发现把未知节点的布尔输入当输出的问题，仅解析 PrimitiveBoolean 的 0 号输出 value 或直接布尔开关。舞蹈和短剧自带工作流 161 → 160 双向选择正常，替换成未知控制器后 LoRA 审核返回 unknown。Tela 的 false、0、空对象不再被归为空列表，空值、空列表和 none 兼容，模板 pins 映射实查通过。未核实 Windows CI、独立 Agent 或真实渲染。

- Tela 0.5.22 适配（a8f7713 基线）。Windows 官方包 SHA256 为 d1a76a8dd03153e77204ad98838e58db03e4f537abde2073e8d00485f54ab1d5，二进制 --version 返回 0.5.22 / ABI v5。tools/{compat,tela_env,platform_readiness,setup_tela}.py、runner/run_all.py、templates/tela/profiles.json、TELA_SETUP_GUIDE.md、skills/python-script-generator/references/tela-engine.md 和 Manifest 同步。仅在显式选择 FP16 视频解码时检查新版与对应权重，保留既有量化和采样默认值。python tools/tela_env.py drift --json 识别 91 个参数，15 个登记单元中 0 个漂移，37 个参数未登记。python scripts/h3av.py test 离线通过。另以临时模拟 doctor 和 HTTP 版本验证旧版本、缺权重、混合 Job、CLI/HTTP 请求传递及安装计划。未启动服务或模型推理，远端权重、实际出片、质量对比待验证。

- Tela 默认采样回归（f957d85 基线）。0.5.22 后传 steps 会清除显式 knots。runner/run_all.py 在预检和组装 CLI/HTTP 请求时统一核对曲线区间，显式曲线只发 knots，保留原模板。scripts/h3av.py 新增离线检查，修复前复现 Ref2VA 覆盖，修复后验证双通道、步数冲突及无曲线 FL2VA。同步 references/generation-strategy-guide.md、skills/python-script-generator/references/tela-engine.md、tools/gen_build_config.py 注释和 Manifest。Windows 离线 python scripts/h3av.py test 通过，另以 10 秒、9:16、1.0 MP 验证请求 736×1344，预检拒绝步数冲突、重复节点、NaN 和非法数字。未替换已有工程 Runner，未启动推理。待授权后用相同输入和种子对比原始片段与合并输出。

- Tela 合并质量（b5d3ca9 基线）。runner/run_all.py 对兼容 MP4 直接复制视频流，核对帧数、起点、时长和编码参数，混合轨道回退 CRF 16。修复缺 FFmpeg 时误报合并完成。scripts/h3av.py 增加兼容性判断和可选 FFmpeg 集成检查。同步 USAGE.md、references/generation-strategy-guide.md、skills/python-script-generator/references/tela-engine.md 和 Manifest。Windows 使用仓库现有 MP4 核对单段 1403、双段 2806 个视频包 SHA256，含音轨及纯静音双段通过。首次双段发现 AAC 导致起始偏移约 10 ms，保留时间戳后起点归零。另验证混合音轨回退、无 FFmpeg 跳过、分辨率冲突阻断。未执行模型推理，原生分辨率、FP16 和 Spark 对照仍待实际授权。

- 移除 ComfyUI 蒸馏插件路线（b26acca 基线）。删除对应 CF 工作流候选和策略关联，四个模型在 CF 标为 unavailable，发现阶段过滤不可用项，旧计划即使允许试验也不能绕过。保留 Tela 原生实现和历史报告。scripts/h3av.py test 增加模型隔离回归。未卸载本机软件，未变更独立仓库。 首次 Schema 检查发现两条旧版 Tela 记录的 runtime_verified 未列入枚举，已按现有 Python 校验器补齐，六份模型配置纳入离线检查。

- 安装易用性（898b369 基线）。tools/setup_comfyui.py 支持已有 ComfyUI 的 plugins 预览和多工作流筛选，检查便携版路径、插件入口文件与依赖清单。tools/platform_readiness.py 给缺失节点补充来源和修复提示，tools/capability_decision.py 同步依赖。更新安装指南、使用入口和 scripts/h3av.py 离线测试。Windows 临时目录验证 UI 子图、API、空插件目录、未登记节点、安装路径冲突、覆盖保护和无确认拒绝。模拟 clone 重试仅调用一次，未下载或运行引擎。本机只读扫描发现四个插件入口，按插件元数据将 Easy-Use 来源修正到 yolain 仓库，四个 Git 地址均能读取 HEAD。未验证插件实际加载或安装。

- Tela 画质探测。quality-probe 只规划与复查本机已有片段，新增实际种子、提示词、参考、日志、流规格核验与 1 秒盲比。真实四份 56 帧样片的 seed 各异，当前工程提示词和参考绑定也不同，返回 UNVERIFIED。Chrome 禁用 GPU 后验证本地循环、定位和 200% 查看。未执行推理、长段验收或视觉排名。

- 外部 ComfyUI 视频工作流接入。h3av workflow 复用 analyze_workflow、UI 转换器、活动分支解析与现有 Schema。按类名增补四个可选插件，保留四个默认插件。识别原生 LoraLoaderBypassModelOnly 并核对实际强度。默认图、模拟多输出与 T8 路径加入离线回归。本机外部 68 节点 UI 转换为 59 节点 API，验证静态图、三图按文件名绑定及 12 个 LoRA 加载点。仍缺素材、权重和授权，未提交推理。工作流与样片原件不随包。

- 取消数字人接入。撤回该图专用依赖登记和识别，保留通用 CF 静态分析。外部提示词改写插件不进入安装、工作流导入和能力编译流程。

- Windows H3 Studio 0.1 只读原型（68ecf70 基线）。apps/studio 使用 Rust、Slint 软件渲染和 windows-rs 原生目录对话框，按需查询 project list、inspect 和 params show。tools/describe_generation.py 复用 Runner 估算预览尺寸，scripts/h3av.py 将 Rust 源码和锁文件纳入文本指纹规范化。USAGE.md 记录构建和使用。Windows x64 运行 apps/studio/build.ps1，Rust 三项测试通过。150% 缩放下用本机五段工程验证分段、提示词、改画幅与像素预算、还原及取消文件夹选择，前后 project.json SHA256 一致。一次本地测量从启动进程到主窗口句柄约 79 ms，载入后静置工作集约 30.9 MiB、专用内存约 13.2 MiB，不含短时 Python 子进程。未测启动峰值、显存或大工程性能。程序依赖本地 Skillpack 和 Python，无写回、生成和常驻服务，未启动模型。Git 仅提交源码与锁文件。

- H3 Studio 0.2（b84b3fb 基线）。apps/studio、tools/project_cli.py 和 USAGE.md 增加当前段的参数与提示词源文件编辑。project edit 复用参数目录、config set 校验、构建器分段顺序与 H3 BODY 解析。保存前校验版本，当前弹窗支持一次撤销。按需解码本地参考图缩略图，按需读取工程任务快照。
  - Windows x64 运行 apps/studio/build.ps1，4 项 Release 测试通过。覆盖中文路径、段级写入、越界与冲突拒绝、BOM 与 CRLF 恢复、导演计划定位。五段 Tela 工程副本实测 LoRA 强度写回与恢复。150% 缩放下用 EXE 选择 S01 Spark off、校验、保存、等待参数刷新后撤销，build-config.json 的 SHA256 与原件一致。启动后静置一次测得进程工作集 31.0 MiB，专用内存 13.0 MiB，不含短时 Python 子进程，不代表峰值。
  - 未启动模型或生成，未验证真实运行效果。画幅和像素预算仍只预览，素材和任务为只读。下一步优先核对执行前检查反馈和任务控制边界。

- H3 Studio 0.3（6c59286 基线）。apps/studio 新增「检查与任务」，复用 doctor --strict、inspect 与 build / run --preflight-only。tools/project_cli.py 和 tools/task_control.py 增加按 ID 的 --monitor 与 --expect，限制日志读取量，在确认时核对状态与控制请求。桌面操作只发请求，实际状态由 Runner 更新。使用入口见 USAGE.md。
  - Windows x64 运行 apps/studio/build.ps1，6 项 Release 测试通过。临时工程覆盖预检阻断、日志截取、模拟暂停/继续/停止请求、过期快照与跨工程拒绝。桌面实测模拟暂停确认及请求回显。五段工程副本的构建与执行预检均返回 BLOCKED，显示过期能力决策和阶段来源问题，未编译或生成。未操作真实任务，未验证在线服务、实时进度或 GPU。
