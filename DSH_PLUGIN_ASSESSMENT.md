# DSH（DeepSeek Harness）插件化改造评估

日期：2026-12-03。目标：评估把本 Skillpack 改造成 DSH 插件的可行路径。

## 来源分级（先读官方，别信 SEO 站）

| 标记 | 来源 | 可信度 |
|---|---|---|
| 🟢 官方 | `github.com/deepseek-ai/deepseek-harness` 与文档站 `deepseek-harness.github.io/deepseek-harness/` | 权威 |
| 🟡 社区 | `dsh-plugin-dev` 等社区 skill（自称实测，非官方） | 参考，不照抄 |

⚠️ 搜索时遇到多个相似域名（`deepseek-plugin.org` / `deepseekharnessplugins.com` / `deepseekharness.io` / `deepseek-harness-plugin.com` / `dshplugin.app`），Node 版本说法互相矛盾（18+ vs 22.19+），**不是官方**，未作为依据。

## DSH 插件形态（🟢 官方）

1. 插件 = 导出 `apply(ctx)` 的 TypeScript 模块（函数/对象/类三形态）；`inject` 声明依赖服务，`ctx` 注册能力，卸载自动清理。
2. 模型工具：`ctx.tools.register(defineTool({name, description, parameters, output:{schema,render}, execute}))`。
3. Skill 是**独立的一等概念**：`ctx.skills` 是 provider registry，skill 本体就是 `SKILL.md`（YAML frontmatter + Markdown 正文）。
4. Skill 发现：全局 `~/.dsh/skills/<name>/SKILL.md`、项目 `\.dsh\skills\`，**文件系统自动发现，不需要 TS 插件、npm 包或 cordis patch**。
5. 组合包（bundle）另有 `package.json` 的 `dsh.bundle.patch` + `cordis.patch.yml`，用于分发**配置层**，不是 skill 的必需条件。
6. Python SDK（`deepseek-harness-sdk`）用于**从 Python 程序调用 dsh**，不是用 Python 写插件；插件本身仍是 TS/Node。
7. 官方明确警告：开发者预览期，「未来将出现破坏兼容性的变更」；插件是宿主可信代码，运行在 Agent 沙箱之外。

## 本包现状对照

| 维度 | 本包 | DSH 要求 | 结论 |
|---|---|---|---|
| 根 SKILL.md | 有 frontmatter（name + description） | SKILL.md 格式 | ✅ 天然兼容 |
| 11 个子 skill | 改造前 7 个缺 frontmatter，**现已全部补齐** | name + description（含 Use when… 触发条件） | ✅ 已修复 |
| 执行引擎 | 纯 Python 标准库 `run_all.py` | 插件需 TS/Node | ⚠️ 不能写成插件，但 skill 正文可引用 Python 脚本 |
| 产物契约 | JSON/MD 文件 | 文件契约无冲突 | ✅ 兼容 |
| 编排链 | 8 个 skill 顺序编排 + 审核门 + 断点续跑 | 单个 Tool 是一次调用 | ⚠️ 塞进一个 Tool 会丢失编排/续跑能力 |
| 分发 | GitHub 仓库 | skill 目录复制；bundle 需 manifest | ✅ 用安装脚本分发即可 |

## 结论与推荐路径

**不做**：把整个创作链包装成 `ctx.tools.register` 的 Tool 插件。
理由：创作链依赖 8 个 skill 的分层编排、强制审核门、长时 Python 子进程与文件契约；Tool 化会破坏这些能力，且官方处于破坏性变更期，迁移成本大于收益。

**做（已实施）**：轻量 Skill 兼容——
1. 给全部 11 个子 skill 补齐 `name` / `description`（含 `Use when…` 触发条件），与 WorkBuddy skill 格式双重兼容。
2. 新增 `install_dsh_skill.bat` / `install_dsh_skill.sh`：把根 SKILL.md 与 11 个子 skill 复制进 `~/.dsh/skills/<name>/SKILL.md`。DSH 启动自动发现，无需 TS/Node。
3. 不新增 `package.json` / `cordis.patch.yml`：skill 资源目录不是 bundle，加 manifest 反而引入无谓的 TS 依赖与四层 patch 复杂度。

**未来可选（若要模型直接触发生成）**：另建**薄 Tool 插件**，仅做一件事——`spawn` 本仓库的 `python run_all.py --silent` 并把状态/产物路径回给模型。创作知识仍在 skill 层，Tool 只做启动器，符合 DSH「能力三层拆分」思想。

## 落地验证清单（装到 DSH 后）

- [ ] 运行安装脚本后，`~/.dsh/skills/` 下有 12 个目录（根 + 11 子 skill），每个含 `SKILL.md`。
- [ ] 重启 DSH，在 skill 列表能看到 `h3-autovideo-skillpack` 与子 skill。
- [ ] 对 DSH 说「用 h3-autovideo 生成舞蹈」，确认它读取到 SKILL.md 的强制规则（工作流 API 前置、审核门、静默 Runner）。
- [ ] Python runner 与 tools 仍在仓库原路径，skill 正文中的相对引用在 DSH 环境下需改为绝对路径或仓库路径提示。
