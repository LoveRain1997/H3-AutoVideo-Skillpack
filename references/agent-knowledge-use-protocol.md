# Agent 知识使用协议（把资料变成可追溯决策）

适用对象：所有阅读本 Skillpack 的 AI Agent。目的：防止「文件存在 ≠ 读过、读过摘要 ≠ 理解、理解原则 ≠ 能应用」三层断裂。

**读本文件的时机**：只有**舞蹈 / 动作迁移 / 短剧**这三条需要引用知识原文的路线要读；`image_only`、Galgame 纯文本、只出提示词不出引用任务的任务不必读。

## 1. 三层证据模型

| 层 | 含义 | 允许做什么 | 禁止做什么 |
|---|---|---|---|
| L1 索引 | `KNOWLEDGE_SOURCE_INDEX.md`、目录、章节标题 | 决定下一步读哪个文件 | 据此声称"已参考该知识" |
| L2 摘要 | `dance-motion-system.md`、`references/*.md` 摘要 | 定位原文条目编号 | 据此直接写 H3 动作词 |
| L3 原文 | `source-library/dance-motion-chain-h3-Rev1.14.md` 里条目的完整「入态/分解/H3/来源」 | 引用、比较、改编 | 只看标题/编号就当读过 |

**只有 L3 才算"使用了知识"。** 最终稿里出现的每个动作链都必须有 L3 证据。

## 2. 决策链（在哪一步用）

舞蹈路线的七步决策链——读来源（L1 索引）→ 定位原文（编号与「来源」行）→ 比较候选（≥2 个真实条目）→ 选择方案（记录理由与适配度：BPM / 体态 / 服装 / 场地 / 镜头）→ 展开细节（按十要素）→ 通过质量门（G0–G8 + 10 项审核；失败退回指定阶段）→ 编译提示词（只在最后一步，由 h3-multimodal-prompt 执行）——的**阶段与产物**见 `AGENT_START_HERE.md §一`；短剧路线的对应链见 `skills/drama-director/SKILL.md` 的 SD1–SD6。

本文件只规定每一步的**证据要求**（§1）与**记录字段**（§3），不重复流程本身。

## 3. 知识溯源记录（task/knowledge_trace.json）

每引用一条知识必须记录：

```json
{
  "source_file": "references/source-library/dance-motion-chain-h3-Rev1.14.md",
  "locator": "### A13 展袖开臂链",
  "source_line": "《宅舞vs抖舞》左屏 10-12s",
  "read_status": "full_entry",
  "candidates_considered": ["A13", "A2"],
  "decision": "A13",
  "reason": "开场需从回眸姿态展开双臂，A13 入态=双臂体前交叉最接近首帧",
  "adaptation": "展袖幅度收小以保留矿洞空间锚定",
  "used_in": "SEG01 b0-b4"
}
```

`read_status` 只能是 `full_entry` / `summary_only` / `unavailable`。非 `full_entry` 的条目不得作为最终稿依据。

## 4. 降级规则（诚实优先）

| 情况 | 处理方式 |
|---|---|
| 原文库缺失 | 输出 `unverified_draft`，禁止标 final；在 trace 标 `unavailable` |
| 某舞种动作库未随包 | 明确降级为通用编舞，标 `downgrade`，不得假称来自 Rev.1.14 |
| 只有一个候选适用 | 写明为何其他条目不适用，允许单选 |
| 用户案例与原文冲突 | 以原文为准，在 trace 记录冲突与取舍 |

## 5. 常见自我发挥信号（出现即退回）

- H3 正文里出现无法定位到条目的动作词：`side-step groove` / `shoulder-shimmy` / `toe-tap` / `hand-frame` 等泛化描述。
- 说"已参考 Rev.1.14"但 trace 里没有条目编号与来源曲。
- 相机写多个行为堆叠（lateral slide + backward drift + close approach + arc）却无单一主路径与触发时间。
- 时间窗超过 8 拍还只写一条链。
- 两段用了同一条链（如 A6/A7 同时出现在 SEG01 与 SEG02）。
- 把案例里的 BPM、画幅、镜头、姿势、场景当成当前项目默认值。
