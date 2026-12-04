# AGENT START HERE —— 每次任务的首读入口（强制）

**本文件是整个 Skillpack 的唯一入口。任何舞蹈/短剧/动作迁移/Galgame 任务，AI 必须先读完本文件再动手。**

根 `SKILL.md` 的职责是能力总览；本文件负责规定「AI 如何读、如何引用、如何证明自己真的用了知识」。两者冲突时以本文件为准。

> **任务分流（强制，先于一切）**：读完本文件后**第一步调用 `skills/intent-router/SKILL.md` 判定任务类型**，再按下方「一、任务路线」进入对应路线。G0–G8 **只适用于舞蹈创作**（motion_transfer 的设计阶段部分借用），不是所有任务的通用流程。禁止把任意任务塞进 G0–G8。

> **排障手册（遇错先读）**：`TROUBLESHOOTING.md` 收录所有真实踩坑（HTTP 400 模型列表空、GBK 崩溃、PS 格式符、状态机卡死、目录硬编码等），按"现象/根因/对策"查，禁止翻历史会话找命令。
>
> **ComfyUI 服务（仅真正提交生成时）**：**只有用户要求实际提交图片/视频生成任务时**才检查/启动 ComfyUI。只要反推报告、H3 提示词、编舞/运镜设计、图片分析、Galgame 纯文本 → **一律不碰服务**。需要时按 `skills/python-script-generator/references/cf-server-bootstrap.md` 三段式处理——检查在线 → **扫描本机含 `main.py` 的目录**（`COMFYUI_DIR` → 各盘候选 → 有限递归，禁止硬编码路径）以纯 server 模式拉起 → 仍失败才提示手动启动。停止时 `POST /interrupt` + `POST /queue {"clear":true}`。

> **一段一 API（仅实际生成视频时）**：只有用户要求真正提交视频生成时才做工作流 API 分析；只做提示词/编舞/设计、只要反推报告的任务**跳过本项**。需要时：不同段可用不同 API（`scenes[].video_workflow`/`video_map`），按输入槽位数与特殊能力选择，并列出 bool 开关意图与 LoRA 分类（加速类保留、特效类问用户是否关闭）；规则见 `skills/python-script-generator/references/per-segment-api.md`。

> **固定执行流水线（仅视频执行任务）**：需要实际生成图片/视频时，按 `FIXED_PIPELINE.md` 的 P0–P7 推进——每阶段只做该阶段的事、只读列出的文件；不确定直接问用户，禁止翻历史会话找文件/命令、禁止扫描磁盘找素材、禁止自造启动脚本。P0 的工作流 API 是**条件门**：分析/只要提示词/视频反推设计阶段不索取。
>
> **目录与文件名固化（仅视频执行路线）**：**只有进入视频生成执行时**才按 `PROJECT_SCAFFOLD.md` 建任务目录树、`project.json`（`task/build.py` 产物，永不手编）、一键启动脚本；任何阶段不得发明新文件名/新目录/新日志名；不设单独停止脚本（服务生命周期绑定启动窗口）。`image_only` 只出分析报告、`galgame` 用 `galgame.json` + launcher、**均不建 project.json 目录树**；反推/只要提示词的任务只落任务内文档。

## 一、任务路线（先分流，再进对应路线）

```
AGENT_START_HERE → intent-router 判定任务类型
   ├─ dance          → G0–G8 舞蹈创作（下方总流程）
   ├─ motion_transfer→ video-reverse 取证 → 复述确认门 → 分段 → H3 →（出片时才需工作流）
   ├─ drama          → novel-to-assets → 角色/场景/道具 → 剧情节段 → H3
   ├─ image_only     → 图片视觉分析 → 按需调用 reference-mapper；不编舞、不出 H3、不生成
   └─ galgame        → GALGAME_MODE.md + galgame-director/runtime → galgame.json + launcher
                        （不写 project.json、不调 run_all.py、不进 G0–G8）
   ↓
共享交付层：工作流分析（按需）→ 服务启动（按需）→ Runner 执行（按需）→ 成片/交付
```

**每条路线有独立质量门**：dance 用质量门+合规审核；motion_transfer 用 §4 七铁律+复述确认门；drama 用资产契约；image_only 只做分析不审核编舞；galgame 用 GALGAME_MODE 的门禁。**禁止跨路线套用 G0–G8 产物清单**。

### 舞蹈路线总流程（不可跳过、不可乱序）

```
读取来源 → 定位原文 → 比较候选 → 选择方案 → 展开执行细节 → 通过质量门 → 编译最终提示词
```

舞蹈路线对应产物（全部落盘到 `task/`，缺一不可进入 H3 提示词）：

| 阶段 | 必读文件 | 必交产物 |
|---|---|---|
| G0 素材清点 | `USER_INPUT_GUIDE.md` §0.5 + §2 | 素材清单；**仅实际生成视频时**才含工作流 API 格式核验（只做提示词/设计的舞蹈任务跳过） |
| G1 知识索引 | `references/KNOWLEDGE_SOURCE_INDEX.md` | 已读文件列表（写入 knowledge_trace） |
| G2 引用权责 | `skills/reference-mapper/SKILL.md` | `task/reference-map.json` |
| G3 原文定位 | `references/source-library/dance-motion-chain-h3-Rev1.14.md` 等 | 条目编号 + 来源曲（写入 knowledge_trace） |
| G4 候选比较 | 动作库 / 运镜库 / 成品范本 | ≥2 个真实候选 + 选择理由（写入 knowledge_trace） |
| G5 结构展开 | `skills/dance-choreography/SKILL.md` 十要素 | `task/choreography.json`、`task/camera-plan.json`、`task/segment-plan.json` |
| G6 质量门 | `references/quality-gates.md` G0–G8 | 逐项 pass/fail，失败写明退回阶段 |
| G7 合规审核 | `DANCE_PROMPT_COMPLIANCE_AUDIT.md` 10 项 | `task/prompt_audit.json` |
| G8 编译 | `skills/h3-multimodal-prompt/SKILL.md` | H3 PROMPT（只在这最后一步产生） |

**禁止**：跳过 G1–G7 直接写 H3 PROMPT；用摘要冒充原文；声称"参考了动作库"却给不出条目编号。

## 二、知识使用的四条铁律

1. **按任务读取**：先读索引，再按舞种/片型/镜头需求定位原文条目，不要求一次读完所有大文件。
2. **完整条目**：不能只看目录、编号、摘要或搜索片段——必须读取该条目的「入态/分解/H3/来源」全文。
3. **候选比较**：至少比较两个真实候选；只有一个适用项时必须写明原因。
4. **知识溯源**：所有引用写入 `task/knowledge_trace.json`（模板见 `templates/knowledge-trace.template.json`）。

## 三、动作零重复 + 有据（2026-12-03 强化，用户实锤问题）

**问题背景**：用户指出已产出的琥珀矿洞提示词中，SEG01 与 SEG02 都用了 A7 侧平指顶胯、A6 V 字踮脚——"两段重复写动作"。这是只复述动作名、不做全局台账的必然后果。

**强制规则**：

1. **建立全局动作台账**：在 `task/choreography.json` 维护 `used_chains` 数组，逐段登记已用的 A/B/C 条目编号。下一段选链前先读它。
2. **动链层零重复**：同一作品的所有段之间，**动链条目不得复用**。持续层（A1 内八弹跳等待机律动）是贯穿全片的连续物理状态，单独声明为 `floor_layer`，不计入动链去重，但同一段内不得把 A1 当作一条"表演动作"重复描述。
3. **每条有据**：每个动链必须在 `knowledge_trace.json` 里记录：条目编号（如 `A13`）、原文「来源」行（如 `《宅舞vs抖舞》左屏 10-12s`）、`read_status=full_entry`、选择理由、改编内容。
4. **禁止自我发挥**：写不出来源的动作词（如自创的 "side-step groove"、"shoulder-shimmy"）不得进入 H3 正文。若某风格知识缺失，诚实降级为通用编舞并在 trace 里标 `downgrade`，不得假称来自动作库。
5. **段间动作与钩子**：上段结尾动作与下段开头必须构成身体/道具/局部细节的 hand-off，各自使用不同条目；运镜"1:1 同步"指相机响应**一个主体主峰**时共享时间码，不是逐动作触发相机。

## 四、缺知识即降级、门禁可退回

- 原文库不可访问 → 不得输出"已按 Rev.1.14 编舞"的最终稿，只能输出标注 `unverified_draft` 的草案。
- 质量门失败 → 必须指明段号、时间窗、失败项、退回阶段与修复方式；不许在最终稿里写"已检查"了事。

## 五、首读检查清单（回答前自检）

- [ ] 我读过本文件与 `references/agent-knowledge-use-protocol.md` 了吗？
- [ ] 我能列出本次用到的每一条动作链的编号与来源曲吗？
- [ ] 我的 `used_chains` 台账里有没有重复编号？
- [ ] 每段是否只有一个主运镜、且与动作主峰共享绝对时间码？
- [ ] 我的 H3 提示词里有没有来源不明的自创动作词？
