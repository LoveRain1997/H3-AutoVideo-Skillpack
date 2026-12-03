# Rev0.2 Agent Guidance Patch｜本补丁的范围与限制

本补丁针对 Rev0.1 中“AI 拿到资料但没有真正理解和应用”的问题，强化 Skill 的执行语句、读取路径、方法论步骤、证据追溯和阶段门禁。

## 本补丁新增/替换

- 新增 `AGENT_START_HERE.md`：强制 Agent 启动与知识读取入口。
- 新增 `references/agent-knowledge-use-protocol.md`：资料定位、原文读取、比较、使用与溯源协议。
- 新增 `skills/dance-choreography/SKILL.md`：补齐 Rev0.1 引用但缺失的编舞 Skill。
- 重写 `skills/novel-to-assets/SKILL.md`：加强短剧 canon ledger、改编尺度、角色/场景/道具状态、对白和连续性。
- 重写 `references/quality-gates.md`：增加知识可用性与阶段放行门禁。

## 应如何使用

1. 将 `AGENT_START_HERE.md` 设为 Skillpack 的首读文件；如运行环境只能指定一个入口，把其内容并入根 `SKILL.md` 顶部。
2. 让 Agent 在任何创作输出前读取当前任务对应的主 Skill 与必读 reference。
3. Dance 必须读取 `skills/dance-choreography/SKILL.md`，然后检索权威 Rev.1.14 原始动作库相关条目。
4. 每个项目产出 `task/knowledge_trace.json`，证明动作/镜头/方法来自何处、如何被采用。
5. 所有中间结果先通过 G0–G8，再编译 H3 Prompt。

## 不会被本补丁掩盖的依赖/问题

- 完整的 `dance-motion-chain-h3.md` Rev.1.14 及 reports 仍须按 `KNOWLEDGE_SOURCE_INDEX.md` 的固定来源导入或由 Agent 具备网络权限读取。当前包内的摘要不等于完整动作库。
- 本补丁不重写 Runner，不解决 Rev0.1 其他文件中 `run_all.py` 与 `python-script-generator` 旧式 `run_cf.py/cf_client.py` 描述之间的架构矛盾。
- 本补丁不声称已经实测 ComfyUI 或完成真实视频生成。

## 版本标记

这是针对 Rev0.1 的 Agent 指导补丁，不是完整的产品 Rev0.2 发布。它解决知识使用方法与创作流程引导，但不替代动作库完整导入、Schema/Runner 对齐和端到端测试。

## 追加的路由与参考图方法

- 新增 `skills/reference-mapper/SKILL.md`：先确定每张参考图的授权范围，不允许身份参考自动覆盖环境。
- 重写 `skills/intent-router/SKILL.md`：区分舞蹈、短剧、混合、视频反推和纯资产任务。
- 新增 `templates/knowledge-trace.template.json`：为动作/镜头知识采用情况提供可检查的记录结构。


## Galgame 模式扩展（Rev0.2 增量）

本包新增第三条独立交付路径 `galgame`，不经过视频模式的 `run_all.py`：

- 新增 `skills/galgame-director/SKILL.md`：小说/剧本到 Canon Ledger、路线图、节点脚本、视觉资产计划和 `galgame.json`。
- 新增 `skills/galgame-runtime/SKILL.md` 与根目录 `galgame_launcher.py`：Python 标准库本地服务、浏览器原生 UI、下一步、选择分支、route flags、3 个手动存档槽和自动存档。
- 新增 Galgame Project Schema、CF 图片工作流映射 Schema、默认配置、示例项目和回归测试。
- 可选 ComfyUI 静默图片预生成：按当前节点和近期可达路线计划队列；用户选分支后重新规划。ComfyUI 负责执行，启动器只提交 HTTP API、轮询 history 和下载图片。
- 无 ComfyUI 时仍可运行文字/已有图片剧情；无第三方依赖的 UI 不需要 pip/npm。

### 验证范围

已执行 Python 语法/3.9 语法兼容、JSON 与 JSON Schema 校验、内嵌 JavaScript 语法检查、6 项 Galgame 单元/HTTP/分支/存档/后台队列测试，以及示例项目 `--check`。这些测试使用本地测试服务和 fake Comfy 客户端；**没有连接真实 ComfyUI 服务器进行端到端生图**，因此不宣称已验证真实自定义节点工作流兼容性。

本增量没有把 Galgame 扩展成战斗/养成游戏引擎，也没有将 ComfyUI 工作流解析或执行搬进启动器。
