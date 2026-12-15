# dance-library-inventory —— 舞蹈知识库盘点

**canonical 原文**：`references/source-library/dance-motion-chain-h3-Rev1.14.md`（5609 行 / 650,773 字节，版本固定 Rev.1.14）。
**生成目录**：`dance-quality-system/build_catalogs.py` 从原文派生，`--check` 本轮输出 `CATALOGS OK (motion=112, motion=324, hero=33, camera=73, shot=19, transition=23, routine=98)`。禁止手改生成目录；`provenance.json` 由生成器维护。

## 目录职责

| 目录 | 数量 | 职责 |
|---|---:|---|
| motion-catalog.md | 112 | A–D 基础动作链 |
| motion-catalog.k.md | 324 | K 章扩展链（Rev1.12 已封账） |
| hero-catalog.md | 33 | Hero 动作与组合 |
| camera-catalog.md | 73 | 摄影机位与运镜 |
| shot-catalog.md | 19 | 景别与构图 |
| transition-catalog.md | 23 | 切点、转场与剪辑 |
| routine-catalog.md | 98 | 完整舞蹈组合、范本与档案索引 |

合计 682 个目录编号（第二份核对文档记录为 680：原编号 558 + 索引别名 122；本轮 `--check` 实测 hero 从 31 变为 33，说明目录随原文/生成器版本变化，**以 `--check` 输出为准，不手改文档数字**）。

## 知识单元原则（任务书 §4）

- 完整动作链是知识单元（准备→发起→展开→重音→恢复→过渡），不得拆断；来源与 provenance 是证据单元；编舞方法是规则单元；索引只定位。
- 来源状态须区分 `verified / derived / unverified`；AI 可原创组合，但不得把新创作标成原始库条目。
- 章节引用继续遵循 chain / source / heading_line / entry_quote 四要素，行号来自原文。

## 迁移计划（本轮仅计划，不执行）

若未来必须物理分片：
1. 备份原文 + 哈希；2. 盘点全部动作 ID 与完整链；3. 建立原始记录清单；4. 识别重复/冲突/孤立/缺失引用；5. 按知识单元建立拆分映射；6. 迁内容保留原 ID；7. 建索引与来源记录；8. 逐条核对迁移前后内容与引用；9. 用真实 Dance Director 任务测试检索；10. 回归通过后才切换默认入口。
禁止：删无法分类记录、改原始 ID、混链、补造出处、只迁索引不迁内容；无法归类进 `unclassified` 保留。

验收：旧 ID 总数对应、内容无丢失、链入口/出口保留、来源可定位、内部链接有效、索引能找到真实文件、AI 能按任务读完整链、Full Corpus 可统计全部记录。

## 使用命令

`python dance-quality-system/build_catalogs.py --check`、`check_composition.py catalogs/find`、`selfcheck.py --quick` / 全量。
