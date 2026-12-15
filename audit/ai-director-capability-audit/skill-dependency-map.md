# skill-dependency-map —— Skill 依赖地图

**方法**：机械扫描 20 个 `skills/*/SKILL.md` 正文引用，路径先按 skill 目录相对解析、再按仓库根解析；只登记真实存在的文件，排除“延伸阅读/可选”语境。扫描为一次性取证，**不落常驻工具**（与既有 reading-receipt 避免重复架构）。

## 规模

- SKILL.md：20 个
- 解析后的必读文件引用：95 条（含重复引用同一文件，按 skill 去重统计）
- 失效引用：0（本轮修正 1 处：`skills/h3-multimodal-prompt/SKILL.md` 缺 `skills/` 前缀的 short-drama-directing 引用）

## 各类别必读依赖（摘录，完整以 SKILL.md 原文 + route-reading-contract.json 为准）

| Skill | 入口 | 典型必读依赖 |
|---|---|---|
| intent-router | `skills/intent-router/SKILL.md` | creator-interview-protocol、user-intent-to-director、model-selection-policy、model-profiles/catalog.json |
| dance-director | 同目录 SKILL.md | core/quality/*（director-sovereignty、h3-prompt-integrity、prompt-self-audit…）、film-directing-knowledge/DIRECTING / OPENING-HERO-KEYFRAME |
| dance-choreography | 同目录 SKILL.md | whole-work-first、**dance-motion-chain-h3-Rev1.14.md**、DANCE-SPACE、human-performance-expression-library |
| h3-camera-director | 同目录 SKILL.md | physical-camera-and-movement、contradiction-audit、CAMERA-EDIT-SOUND |
| h3-multimodal-prompt | 同目录 SKILL.md | h3-prompt-integrity、generation-continuity-policy、python-script-generator/references/build-config.md |
| reference-mapper | 同目录 SKILL.md | reference-authority、ASSET-STATES、OPENING-HERO-KEYFRAME |
| python-script-generator | 同目录 SKILL.md | build-config、tela-engine、cf-server-bootstrap、per-segment-api、model-selection-policy、**workflow-recipes**（本轮补结构证据节） |
| cf-workflow-analyzer | 同目录 SKILL.md | api-execution-protocol、input-node-identification、parameter-mapping、workflow-graph-analysis、workflow-validation |
| workflow-adapter | 同目录 SKILL.md | workflow-to-api、workflow-preflight-contract、python-script-generator/references/build-config.md |

## 递归解析规则（已写入协议，不新建解析器）

`agent-knowledge-use-protocol.md` 规定：完整读目标 Skill → 解析必读依赖 → 递归追踪引用 → 确认全部读取 → 可选按任务决定 → 知识索引继续定位原文 → 记录每份状态。大文件分批读取并记录范围；`Full Corpus` 需目录级覆盖清单。

## 路线级机器回执

`core/quality/route-reading-contract.json` 定义 dance / drama / motion_transfer 三条路线的必读文件（dance 20 项，本轮加入 `dance-quality-system/README.md`）；`h3av reading open --route <route>` 生成 `task/reading-receipt.json`，记录 sha256 / total_lines / 全文覆盖；门禁重算哈希，过期或缺失即 `E_READING_RECEIPT_STALE` 阻断。
