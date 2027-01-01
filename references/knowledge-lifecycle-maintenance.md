# 语义知识库与 HNSW 索引维护规范

本文是知识原文治理、索引生命周期维护、检索融合与渐进加载的唯一维护规范。日常创作读取规则见[知识使用协议](agent-knowledge-use-protocol.md)，知识与章节导航见[知识总索引](KNOWLEDGE_INDEX.md)。日常创作 AI 只需关心 Markdown 原文与语义意图，索引维护由 CLI 在检索或刷新命令中自动完成。

## 1. 唯一知识事实源与职责分工

Markdown 知识文档是唯一权威语料。向量、HNSW 图、单元定位元数据与向量缓存都是可重建的派生数据，不承担独立知识事实；索引不存完整正文副本，`units.json` 只保存定位元数据与短摘要，正文始终从 Markdown 实时读取。

AI 直接用标准文件编辑工具新增、修改、移动、重命名或删除 Markdown 文件，CLI 按语料差异自动维护索引，不建立文件系统之外的第二套知识录入/删除管理接口。

| 知识操作 | AI 负责 | CLI 自动负责 |
|---|---|---|
| 新增知识 | 判断长期价值、选择已有权威文件与章节或新建合适文件、撰写正文、声明知识域映射 | 发现新单元、语义切片、向量编码、更新 HNSW 索引 |
| 修改知识 | 修订原文、核对是否替代旧结论与语义冲突 | 按文件指纹与内容哈希识别变化单元、只编码变化文本、重建干净索引 |
| 删除知识 | 判断过时性，确认有价值经验已合并到保留文档 | 从当前有效单元集合排除已删内容，删除后向量缓存同步清理 |
| 移动 / 重命名知识 | 调整文件归属并核对合同 `paths` 与链接引用 | 更新来源 `path` 与元数据；正文与面包屑未变时直接命中向量缓存不重复编码 |
| 合并知识 | 消除重复、保留有效机制并维护唯一原文位置 | 删除旧单元、按合并后内容编码并重建索引 |
| 更新模型能力事实 | 修订能力边界与适用条件；技术事实同步权威配置/Schema | 更新相关 Markdown 知识索引；模型支持状态仍以 `capability list --id` 为准 |
| 更换 Embedding 模型或模板 | 评估召回收益并决定是否迁移 | 识别 `incompatible`，按新命名空间完整重编码并重建索引，旧向量不被复用 |
| 索引损坏 | 直接重新执行 CLI 恢复命令 | 自检发现损坏，从权威 Markdown 重新构建并原子替换 |

## 2. 增量编码 + 完整重建 HNSW 图机制

在当前千级到数千级知识单元规模下，采用**内容哈希向量复用 + 每次按当前有效单元完整重建 HNSW 图 + 原子换入**，不做原地增删或逻辑删除标记：图结构每次干净一致，删除的知识自然不再出现在图里，验证成本低。参数实测与切换依据以 `knowledge index --benchmark` 对照结果为准。

一次标准构建按以下顺序执行（由 `tools/knowledge_semantic.py` 的 `build_index` 实现）：

1. **获取跨进程互斥锁**：对同一缓存索引目录加排他文件锁（Windows 用 `msvcrt.locking`，POSIX 用 `fcntl.flock`），并发刷新排队执行。
2. **语料差异检测**：按规范化 LF 文本计算各语料文件 SHA256、知识单元 `unit_id`（由相对路径、起始行、标题 `locator` 与块序号派生）与 `_embed_text` 内容哈希。
3. **增量向量编码**：向量缓存键为 `namespace + 文本哈希`（`namespace` 含模型仓库、版本、模型和分词器的本地文件标识、大小、修改时间、运行库版本、处理器、截断长度、维度、`embed_version` 模板版本与池化方式）。未变化文本命中缓存直接复用；只把新增或修改的文本交给编码器批量编码。构建完成后缓存裁剪为当前有效键集合，已删知识的向量一并清除。
4. **完整重建 HNSW 图**：以当前全部有效单元向量构建干净图；过滤条件不写入图，查询时按项目四态与 `--domain` 动态过滤。
5. **构建期指纹复核与原子替换**：抽取前后、建图前后分别重算全语料指纹。任一次不一致说明构建期间其他 Agent 改动了知识，本轮不发布并自动重试（默认最多 3 次）；仍不稳定则报错退出，绝不把旧内容贴新指纹后声明 `ready`。一致时先把 `graph.npz`、`graph.json`、`units.json`、`manifest.json` 全部写入独立暂存目录并自检通过，再在锁内原子换入正式索引目录。

## 3. 索引状态与自动新鲜度保障

`knowledge index`（或 `knowledge index --status`）返回以下状态：

| 状态 | 判定条件 | 自动维护行为（`auto_refresh=True`，语义检索默认开启） |
|---|---|---|
| `ready` | 四个索引文件齐全且自检一致、`index_compat` 与当前合同一致、`fingerprint` 与当前语料一致 | 直接检索，不重编码、不建图 |
| `stale` | 索引结构完好但语料新增、修改、移动或删除导致指纹变化 | 自动增量编码变化文本并重建图 |
| `not_built` | 尚未生成完整索引文件（语义等价于尚未建立索引） | 自动初始化构建（自动下载缺失本地模型） |
| `incompatible` | `index_compat` 与当前合同不同（Embedding 模型/版本/文件/维度、`embed_version`、池化方式、距离度量、切片参数、`hnsw.M` 或索引 schema 变化） | 自动完整重编码全部单元并重建图（不复用旧向量） |
| `corrupt` | JSON/npz 解析失败、manifest schema 不符、单元数与向量数或图邻接数不一致 | 自动完整重编码重建一次并复核 |

**自动维护时机**：`knowledge search --semantic` 在执行检索前检查并确保索引与当前语料及 Embedding 配置兼容；多个 Agent 并发触发刷新时，进入锁内会二次检查状态（第一个完成后其余直接复用 `ready` 结果）。索引读取也在同一把锁内完成快照读取，避免读到换入半途的文件。也可在知识维护完成或 Skill 升级后主动执行一次 `knowledge index --build` 预热。系统不运行后台常驻文件监控，不在每个视频生成 Job 中扫描全知识库（单库语料哈希核验只在语义检索或索引命令触发时执行）。

**失败诚实降级**：若自动刷新或自恢复失败（例如依赖缺失、离线且本地无模型文件、构建期间语料持续变动），检索返回非 OK 状态（`INDEX_UNAVAILABLE` 或显式关闭自动刷新时的 `INDEX_NOT_BUILT` / `INDEX_STALE` / `INDEX_INCOMPATIBLE` / `INDEX_CORRUPT`），进程退出码为 2，并附带 `fallback` 原文导航建议（`knowledge browse`、`knowledge chapter`、已知精确术语的词面定位）。不得把过期索引冒充新索引，也不把词面匹配结果冒充语义召回结果。

## 4. CLI 命令接口（统一复用 `knowledge` 体系）

| 命令 | 职责与返回约定 |
|---|---|
| `python scripts/h3av.py knowledge index` 或 `--status` | 只读查询索引状态与指纹，返回 JSON `status`（`ready` / `stale` / `not_built` / `incompatible` / `corrupt`），退出码 0 |
| `python scripts/h3av.py knowledge index --build` | 增量刷新：幂等检查、下载缺失模型、复用未变向量、重建图、原子替换；成功输出 `status: ready` 与 `reencoded` / `cache_hits` / `pruned_vectors` 统计，退出码 0。可与 `--force` 同用强制重排建图但继续复用向量缓存 |
| `python scripts/h3av.py knowledge index --rebuild` | 强制全量重编码并重建索引（仅模型迁移或向量损坏修复使用） |
| `python scripts/h3av.py knowledge index --benchmark [--sample-size N]` | 在索引向量上对比 HNSW 与精确余弦搜索的 `Recall@K` 与平均/P95 延迟（stdout JSON 报告，不写工程产物） |
| `python scripts/h3av.py knowledge search --semantic "<意图1>" "<意图2>" [--domain 知识域ID或中文名] [--route R] [--project P] [--limit K] [--detail l1\|l2\|l3] [--mmr] [--exact \| --hnsw] [--no-auto-refresh]` | 多意图批量编码、召回融合与渐进返回；自动维护索引新鲜度。`--no-auto-refresh` 用于只读诊断（索引未就绪时直接返回 `INDEX_*` 非 OK 状态） |
| `python scripts/h3av.py knowledge check --repo` | 检查合同、文件存在性、知识域映射完整性与配置合法性（含 `retrieval` 参数校验），并在返回 JSON 的 `index` 字段附带本地索引只读状态；本地尚未建索引不影响仓库静态检查 PASS |
| `python scripts/h3av.py knowledge check --index` | 维护者在索引刷新后核验本地派生索引确为 `ready`，非 `ready` 报 `E_KNOWLEDGE_INDEX_NOT_READY` 并返回 `status: BLOCKED` |

HNSW 参数（`M=16`、`ef_construction=200`、`ef_search=64`、`top_k=8`、cosine）、切片参数、模型配置与融合参数（`retrieval.rrf_k=60`、`retrieval.mmr_lambda=0.7`）统一维护在 `core/quality/route-reading-contract.json` 的 `progressive.knowledge_architecture.semantic`；其它文档只引用该配置，不另建参数表副本。

## 5. 模型与索引版本兼容性

Embedding 模型（`repo`/`revision`/`model_file`）、向量维度 `dimension`、向量输入模板版本 `embed_version`、池化与归一化方式、距离度量、切片参数 `unitization`、图结构参数 `M` 与索引格式 schema 共同构成 `index_compat`。任一变化即判为 `incompatible`，必须完整重编码并重建索引；普通语料文本修改不改变 `index_compat`，走增量编码。

本地模型权重、向量缓存和 HNSW 索引全部放在用户缓存目录（默认 `~/.cache/h3av/knowledge/`，可用环境变量 `H3AV_KNOWLEDGE_CACHE` / `H3AV_KNOWLEDGE_MODEL_DIR` 覆盖），只服务本机，不提交 Git 仓库。模型下载显式绕过系统 HTTP 代理并默认走镜像端点（可用 `H3AV_HF_ENDPOINT` 覆盖）。

## 6. AI 知识治理与语义质量责任

索引机制只能保证“检索到现有原文”，知识库长期信噪比取决于入库前的治理。新增、修改、删除或合并前，AI 按以下问题逐项自检：

| 维护动作 | AI 入库前必须判断的问题 |
|---|---|
| 新增 | 是否已有同一结论的权威段落可直接修订？这条知识是否超越单次项目，具有长期复用价值？适用对象、专业术语与失效边界是否写清（避免只有“动作要有制动”这类无上下文短句）？ |
| 修改 | 新结论是替代旧结论还是限定其条件？是否造成同一机制在两处说法冲突？多域归属是否已在合同 `domain_assignments` 声明？ |
| 删除 | 失效原因是什么？其中是否还有可复用的失败教训需要先合并进保留文档？合同 `knowledge_entries` / `paths` 与链接是否同步清理？ |
| 合并 | 能否用一份机制说明覆盖多处重复，同时保留各自适用条件与反例？ |
| 上游 / 模型升级 | 哪些旧参数、旧帧数或旧能力限制已被新事实取代？取代后旧段落是直接修订还是标记失效范围？ |
| 测试与渲染经验 | 是否已经验证、判效条件是否明确？只把可复用的**机制、输入条件、有效写法与失败边界**提炼进专业小节；临时运行过程、单次报错堆栈和重复试片流水保留在对应实验记录或工程交付里，不在通用知识文档末尾无限追加日志 |

知识允许跨域多标签关联，但同一知识正文只保留一份。沉淀单条有效提示词经验时沿用[知识使用协议](agent-knowledge-use-protocol.md)中的最短原句、来源与认可范围写法，并优先并入已有对应技法小节。

## 7. 检索质量、上下文增强与渐进加载

1. **Contextual Retrieval（上下文增强向量输入）**：索引构建时 CLI 从标题结构与合同域标签确定性生成 `_embed_text`，格式为 `知识域：<域名列表>`、`章节：<标题面包屑>`、空行加正文。同一“停顿/收势”在舞蹈动作、摄影机制动、剪辑节奏中的语义由此区分，不依赖关键词字典，也不额外调用 LLM 生成摘要。
2. **Qwen3 查询格式核实**：查询侧用模型推荐的 `Instruct: {query_instruction}\nQuery:{query}` 包装（`query_instruction` 在合同 `embedding.query_instruction` 统一配置），文档侧不加 instruction；池化为 `attention_mask` 最后一个非 pad token（last-token pooling），再做 L2 归一化；当前使用的 Qwen3-embedding ONNX int8 导出模型图内含按整批张量取激活最大值的 `DynamicQuantizeLinear` 节点，对该模型（及经一致性测试证实有同类漂移的配置）采用精确 token 长度零填充逐序列编码再 L2 归一化：跨文本填充或批邻居会改变量化缩放系数使同段文本向量漂移，逐条无填充编码保证缓存向量与实时向量一致、查询与文档处于同一量化尺度，且实测吞吐更高。该结论仅限当前模型导出与配置，**不推广为所有 Embedding 模型都禁止批处理的全局规则**；更换模型或导出格式时须先重测批量编码与逐条编码的一致性，再决定采用批量或逐条编码。`semantic_search` 在单次模型会话内完成全部查询编码。
3. **AI Query Rewriting（多意图拆解）**：AI 先按 Reframe 把用户生活化描述拆成不同专业视角的完整问题（例如把“丝滑、突然停住又弹出去”拆成动作动力学阻尼与回弹、节奏停顿与重音、摄影惯性跟拍与急推、姿态控制与状态转换等独立意图），作为多个位置参数传给一次 `knowledge search --semantic`。不要把所有视角压成一句话单向量，也不需要为检索启动额外 AI 子代理。
4. **RRF 融合与同节折叠**：每个独立问题先保留排名第一的章节（去重，容量不足时按输入顺序并列出 `queries_without_top_hit`），CLI 余位用倒数排名融合 `RRF(d) = Σ 1/(rrf_k + r_i(d))`（`rrf_k` 默认 60）合并排名，同时保留每条意图的原始 `score` 与 `rank` 于 `matched_queries`；同一小节拆出的多个相邻文本块折叠为一个候选（保留最高排名块并给 `parent_locator`/`chapter_command`），避免长节相邻片段霸占 Top K。可选 `--mmr` 在 RRF 相关性基础上用向量相似度惩罚重复方向，兼顾多样性。RRF 与 MMR 都是通用数学检索算法，不参与创作意图理解。
5. **父子检索与三级渐进加载（Parent-Child Retrieval）**：每个单元带有 `parent_locator`/`parent_title`（最近一级父标题；顶层标题则为自身）。AI 先用 L1 快速筛选，再按需展开原文：

| 参数 | 返回内容 | 适用时机 |
|---|---|---|
| `--detail l1`（默认） | 标题、定位面包屑、`path`/`locator`/`parent_locator`、200 字内定位摘要 `excerpt`、`related` 摘要与 `chapter_command` | 批量浏览候选、控制上下文成本，快速判断相关性 |
| `--detail l2` | 在 L1 基础上实时读取并返回命中单元行范围（`start_line`–`end_line`）的完整原文正文与哈希 | 命中机制明确，直接支撑当前镜头决策 |
| `--detail l3` | 父节在 `retrieval.parent_max_chars` 以内且不含已淘汰章节时读完整原文。否则只读命中块并标 `parent_skipped`，重复正文由 `text_ref` 引用同批 `unit_id` | 需要结合原理、适用范围、实例与反模式深入理解时；配合 `--limit 2` 等小 K 值控制体量 |

`--limit` 由 AI 按问题复杂度决定（1–50，默认取合同 `top_k`）；索引不做 20 篇全文默认倾倒。

章节下第一段允许用 `> 适用问题：` 写真实的使用条件、因果和取舍。该段同时为后续切片提供上下文。混合知识文件可在标题下用独立的 `> 知识性质：` 行标明“原理 / 实测案例 / 候选 / 失败观察 / 已淘汰”之一。子节继承最近的显式标注，未标注沿用文件属性。已淘汰段仅留作历史查阅，不参加语义推荐。标注不改变风格隔离、用户权限或模型支持状态。不要批量铺设关键词、为测试题补别名或复制另一个权威章节。

6. **HNSW 与精确搜索基准**：默认实现由 `retrieval.backend` 选择。当前语料用精确余弦矩阵搜索，`--hnsw` 可显式调用同一向量集上的近似检索。`knowledge index --benchmark` 与 `knowledge search --semantic ... --exact` 提供精确余弦基线，HNSW 参数调优以实测 Recall 与延迟数据为依据（`ef_search` 只逼近向量近邻，不能弥补语料或查询语义表达不足）。

### 三层准确率与实验参考指标（不作脚本门禁）

必须分开评估三个层次：**HNSW 近邻准确率（对精确向量搜索的 Recall@K）≠ 知识语义相关率（召回内容是否真正回答创作问题）≠ AI 导演决策正确率（最终设计是否选对并用好知识）**。HNSW 近邻指标高不能推出创作能力同比例提升；AI 导演决策质量由独立创作评审结合作品判断，不由向量分数或 Python 门禁打分。

下列数值仅作检索实验的对照参考目标，不是自动放行条件：HNSW 相对精确搜索 Recall@10 ≥ 0.98、人工标注问题集 Recall@10 ≥ 0.90、跨域召回成功率 ≥ 0.90、重复小节返回率 ≤ 0.05、无变化语料重复编码数为 0、已删除知识残留为 0。模型升级方面，当前以 Qwen3-Embedding-0.6B CPU ONNX 为轻量基线，避免与视频生成争抢显存；优先验证切片、上下文增强、查询重构与 RRF 融合收益，确有证据后再评估更大 Embedding 或独立 Reranker，迁移通过 `incompatible` 与 `--rebuild` 机制安全切换。

## 8. 发布、维护流程与自动化测试对应

Git `main` 分支的 Markdown 原文、`route-reading-contract.json` 与维护规范是正式发布基准；本地模型与派生索引由安装环境按当前合同自动维护，不进 Git。语料自动发现与分类规则（全部按路径结构，不按正文关键词）：合同 `semantic.corpus` 中的 `knowledge_entries` 路径、`extra_paths` 与 `include_dirs` 目录自动发现的 `.md` 文件共同构成语料（`exclude_names` 默认排除各目录 `README.md` 导航页）。域标签来自合同 `domain_assignments`：有精确 `path` 规则的文件采用其 `path` 规则域；没有精确 `path` 规则的新文件自动继承匹配 `prefix` 目录规则的域（`prefix` 域由维护者显式声明，不由 Python 猜词）。因此**把新 Markdown 放进已声明的 `include_dirs` 目录即可零 JSON 修改入库并继承目录默认域**；只有该文件需要区别于目录默认值的专属域标签时才补一条精确 `path` 规则。`knowledge check --repo` 会核对每个语料文件都落在精确 `path` 或合法 `prefix` 规则覆盖内。

知识维护完成后的标准动作（若新文件放进已自动发现的目录且沿用目录默认域，第一步无需改合同 JSON）：

1. 用标准文件编辑工具修订 Markdown 并同步合同中的 `paths` / `domain_assignments`（如属新增文件或路径调整）。
2. 运行 `python scripts/h3av.py knowledge index --build` 增量刷新（日常检索前也会自动完成）。
3. 运行 `python scripts/h3av.py knowledge check --repo` 与 `python scripts/h3av.py knowledge check --index`。
4. 分别用针对新增知识、修改后结论和已删除内容的独立语义意图调用 `knowledge search --semantic`（默认自动刷新）验证：新增可检索、修改已反映新正文、删除不再召回；并核对 `knowledge chapter` 能按命中 `locator` 读到原文。

自动化生命周期与检索测试集中在 `tests/test_knowledge_lifecycle.py`：

| 编号 | 测试场景 | 核心断言 |
|---|---|---|
| K01 | 新增 Markdown 知识 | 下一次检索自动纳入新单元并召回 |
| K02 | 修改单个知识章节 | 只重新编码发生变化的文本块（`reencoded` 等于改动文本去重数） |
| K03 | 删除知识文件 | 旧知识不再召回，向量缓存同步清理对应键 |
| K04 | 重命名或移动文件 | 来源 `path` 更新、结果不重复登记，未变正文不重复编码（缓存命中） |
| K05 | 合并重复知识 | 旧位置单元不再残留于索引与召回 |
| K06 | 两个 Agent 并发刷新 | 互斥与原子换入生效，最终索引自检 `ready` 且无临时目录残留 |
| K07 | 构建过程中语料持续变化 | 不发布错误索引、不声明 `ready` |
| K08 | 更换 Embedding 模型或模板版本 | 判为 `incompatible` 完整重编码，旧命名空间向量不被复用 |
| K09 | 索引文件损坏或元数据不一致 | 状态判为 `corrupt`，检索自动恢复成功；恢复失败明确降级不伪造结果 |
| K10 | 无语料变化重复刷新 | 不重新编码也不重建图（`rebuilt=False`） |
| K11 | 删除后重新添加相同知识 | 正确恢复召回且无重复单元 |
| K12 | 升级 main（语料与配置前进）后首次检索 | 无需手工命令即自动使用新版本知识完成检索 |
