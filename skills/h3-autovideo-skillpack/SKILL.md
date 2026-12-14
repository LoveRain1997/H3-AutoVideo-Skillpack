---
name: h3-autovideo-skillpack
description: 统一创作 Skillpack（舞蹈 MV + 短剧视频 + Galgame 视觉小说，AI 自动判断意图）。视频模式由用户提供素材与自带 ComfyUI API 工作流，AI 分析/设计/映射，Runner 调用 HTTP API 产成分段与合成视频；Galgame 使用独立零依赖 Python 标准库启动器 + 浏览器原生 UI。不出图像分镜、不实现执行引擎、不硬编码节点 ID。
---

# H3 AutoVideo（入口）

这是路由文件，只做指路，不存事实。事实在仓库；两者冲突时以仓库为准。

## 1. 先读

必读 `ROOT/AGENT_START_HERE.md`。没读它就直接写提示词或跑生成，本次任务不合格。

ROOT 解析：读本目录 `SKILLPACK_ROOT`（一行绝对路径）。失效就告知“知识库不可达，请重装或提供仓库路径”，不得凭记忆补写知识。

## 2. 按任务查

| 我要… | 去哪 |
| --- | --- |
| 判断意图（dance / drama / motion_transfer / galgame） | `skills/intent-router/SKILL.md` |
| 定模型路线（Ref2VA / FL2VA / pi-H3） | `references/model-selection-policy.md` → 写 `task/model-plan.json` → `python ROOT/tools/model_plan.py check --plan task/model-plan.json --engine <引擎>` |
| 声明“这段要什么能力”、查缺口 | `references/capability-abstraction/`；`h3av capability`、`task/capability-requests.json` |
| 分析用户的工作流 API、写节点映射 | `skills/workflow-adapter` + `skills/python-script-generator/references/` |
| 写提示词（参考权责、口型、参考槽） | 本目录 `references/prompt-contract.md` |
| 写运镜 | `skills/h3-camera-director/SKILL.md` |
| 编舞与舞蹈结构 | `skills/dance-choreography` + `skills/dance-director` |
| 短剧镜头与剪辑规划 | `skills/drama-director` |
| Galgame | `skills/galgame-director` + `skills/galgame-runtime` |
| 引擎本机事实（直驱节点、Tela 参数、pi-H3 缺件） | 本目录 `references/engine-notes.md` |
| 交付契约与目录结构 | `EXPECTED_OUTPUT.md` |
| 定稿前审核 | `DANCE_PROMPT_COMPLIANCE_AUDIT.md` / `REVIEW_POLICY.md` |
| 报错排查 | `TROUBLESHOOTING.md` |

## 3. 生成前必跑

```
python <skill>/contract_lint.py --project <工程根>
python <skill>/contract_lint.py --sync
python <skill>/inject_audio_drive.py --project <工程根>   # 模板缺直驱节点时，幂等
```

lint 只做确定性检查，每条 ERROR 都点名修复动作；`--self-test` 必须保持绿。自测失败说明门禁本身坏了，先修门禁。

## 4. 三条行为红线（都有人执行）

- **素材路径不许猜**：用户没给具体文件就问，并在提交前复述“图 1 / 音轨 = 哪个文件”。见 `USER_INPUT_GUIDE.md`。
- **生成前停一次**：提交任何脚本或 ComfyUI 任务前，输出本次 API 文件名、模型文件、参考图、音轨、分段计划，等用户确认；用户没要求就不跑。
- **不手改生成物**：`task/build.py` 从模板原样复制、`project.json` 由构建生成；要改就改 `task/model-plan.json` / `task/build-config.json`。见 `EXPECTED_OUTPUT.md`。

## 5. 规则表

| 规则 | 执行者 |
| --- | --- |
| 图是默认风格基线；脸与服装身份锁定 | `check_face_lock` |
| 授权模式单点：`style-locked` / `style-guided` / `free`（用户放权则门禁退场） | `task/style-contract.json` + `check_invention` |
| 正文不许改写身份（换装/改发型/遮脸）；图外道具人群特效按模式判 | `check_invention` |
| 严格模式下外观委托或 `must_keep` 全点名 | `check_appearance` |
| 严格模式下段落声明画面不变量 | `check_ban_block` |
| 音轨直驱三处同源 | `inject_audio_drive.py` + `check_audio_graph` |
| 口型策略二选一（直驱 / `MOUTH LOCK`） | `check_lip_sync` |
| `<Picture N>` 数量 = 参考槽位数 | `check_picture_slots` |
| 正文只由人写进 `prompts/segNN.md`，不列道具/服装名词清单 | 人工写法 + `check_invention` |
| 提示词落地只有一条路：`prompts/` → `task/sync_prompts.py` → `project.json` | `sync_prompts.py` |
| digest 与审计回执一致 | `check_digest` |
| 每段 `inherit_from` 显式 | `check_ref_map` |
| 首帧画幅差 ≤3% | `check_first_frame` |
| 动作链不跨段重复 | `check_chains` |
| 声明的模型路线必须与工作流图对得上 | `check_model_plan_graph` |
| 安装态 skill 必须等于仓库同名文件 | `check_install_sync`（`--sync`） |

没有执行者的规则不进这张表；进表就必须有脚本拦得住。