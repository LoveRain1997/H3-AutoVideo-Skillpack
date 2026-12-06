# QA Doc Conflict Matrix（Phase A）

HEAD d9f8922 · 两条独立审计线合并（舞蹈/短剧线 D-×，MT/Galgame/共享线 M-×），已去重。严重度：P1 会误导执行；P2 文档治理；P3 排版。

| ID | 文件A（短句） | 文件B（短句） | 冲突点 | 权威建议 | 级 |
|---|---|---|---|---|---|
| D-1 | dance-director §2：prompt → AUDIT（组装后审核） | AUDIT 文件：未过审核不得写入 scenes[].prompt；AGENT_START_HERE G7→G8 | 审核与组装先后相反 | AGENT_START_HERE + AUDIT 文件 | P1 |
| D-2 | PROJECT_SCAFFOLD §2 目录树（reference/prompts/task/启动脚本） | EXPECTED_OUTPUT「最终目录」（assets/output/workflow-capability.md） | 两套「最终目录」样板 | FIXED_PIPELINE 已声明 PROJECT_SCAFFOLD 唯一；EXPECTED_OUTPUT 标注旧包遗留或改写 | P1 |
| D-3 | EXPECTED_OUTPUT：task/segment_plan.json（下划线） | video-segment-planner/dance-director：segment-plan.json（连字符）；scaffold 树未列 | 同产物双名 | segment-plan.json（schema 名），补进 scaffold | P1 |
| D-4 | scaffold §3：段 ID 固定 S01 | reference-mapper §4、AUDIT、AGENT_START_HERE 示例用 SEG01 | 段 ID 风格冲突（示例违反固化规则） | scaffold S01；示例统一改写 | P2 |
| D-5 | music-analysis §7：manifest 喂 runner 用 duration | video-segment-planner/scaffold：必填 seconds | 时长字段名不一致 | Runner 契约 seconds | P1 |
| D-6 | dance-director §4：交付 workflow-analysis.json | scaffold §2：task/api-analysis.md（P2） | 同阶段产物双名双格式 | scaffold api-analysis.md | P2 |
| M-1 | GALGAME_MODE §5：随包自带工作流，无需用户导出 | galgame-runtime SKILL:35：工作流必须由用户提供 API JSON | Galgame 生图来源相反 | GALGAME_MODE §5 + galgame-director §0A；runtime 需修订 | P1 |
| M-2 | GALGAME_MODE §5：引用 qwen21-图生图-api.json | workflow-to-api §7：禁止维护 API 副本；仓库只有 UI 版 | 幽灵 API 副本引用 | workflow-to-api §7；改为现场转换 | P1 |
| M-3 | EXPECTED_OUTPUT:62：intent→unknown 禁止盲目重投 | run_all.py:1089-1093：无 prompt_id 的遗留 intent 自动重试；TROUBLESHOOTING #7 同源码 | intent 后续行为不一致 | run_all.py 源码 | P2 |
| M-4 | python-script-generator SKILL:60：failed 默认不自动重投 | run_all.py:1070-1085：pre_submit 失败与传输断连自动重试 | 重试策略描述过时 | run_all.py 源码 | P2 |
| M-5 | EXPECTED_OUTPUT:22：续传判据 >1KB | run_all.py:1061：512B | 阈值不一致 | run_all.py 源码 | P2 |
| M-6 | EXPECTED_OUTPUT:66：服务发现优先级缺 project.server | run_all.py:793：CLI>env>project.server>policy>探测>交互 | 优先级链缺一级 | run_all.py 源码 | P2 |
| M-7 | EXPECTED_OUTPUT 最终目录（无 reference/prompts/task） | PROJECT_SCAFFOLD §2 固定树 | 同 D-2 的 MT/Galgame 侧印证 | PROJECT_SCAFFOLD | P1 |
| M-8 | reference-strategy §七：refs/chars/…、keyframes/… | scaffold §3：图槽=reference/ 原文件名，禁止发明新目录 | 参考路径体系两套 | PROJECT_SCAFFOLD；reference-strategy 声明 drama 长篇适用边界 | P1 |
| M-9 | GALGAME_MODE 章节序号乱（§5→§7→§10→§8→§11→§9→§12） | — | 「见 §X」引用易错位 | 重排章节号 | P3 |
| M-10 | cf-workflow-analyzer SKILL:46：用 runner/cf_client.py 核对 | python-script-generator SKILL:11：不存在 runner/cf_client.py | 一个命令用、一个明文否认；仓库无该文件 | python-script-generator；analyzer 删该步 | P1 |
| M-11 | 各文档：段上限 15s（一致） | run_all.py:1218：上限 15 一致，但下限 0.4s 任何文档未记载 | 下限缺载 | run_all.py；补文档 | P3 |
| M-12 | AGENT_START_HERE:15：随包工作流仅舞蹈/短剧两模板 | workflow-to-api §7 + IMAGE_GEN：qwen21 图片底料同链 | 随包工作流清单缺 qwen21 | IMAGE_GEN + workflow-to-api §7 | P3 |
| D-7 | h3-multimodal-prompt §6.1：AddGuide ≤3 连续（唯一权威） | 全包其余文档未规定数值 | 单点规则（非数值冲突） | 维持 §6.1 唯一权威 | 记录 |
| D-8 | LoRA 时机：前置门（段计划前/SD1 前）+ 写前复查 | h3-multimodal-prompt §0 | 核查结论：双层设计，非矛盾 | 维持现状 | 记录 |
| D-9 | Drama 15s = 生成容量/硬上限（drama-director 含固定工作流例外条款） | 各文档语义一致 | 核查结论：无冲突 | 维持 drama-director 权威 | 记录 |
| D-10 | 参考标签 <Picture 1> 等格式 | 三处一致；reference-mapper §2 列表编号排版错误（两个 1.） | 格式一致；编号排版 | 修 reference-mapper 编号 | P3 |

## 核查为「一致、无冲突」的项

LoRA/私有层询问时机（AGENT_START_HERE、FIXED_PIPELINE P0/P1、workflow-to-api 一致）；Drama 15s 容量语义；参考标签格式；AddGuide ≤3 单点权威。
