# DANCE_PROMPT_COMPLIANCE_AUDIT —— 舞蹈提示词定稿前审核（v2）

> 定位：格式审计 的审核层，检查「storyboard → H3 提示词」这一步有没有把设计原样带进正文。**脚本只核对可枚举的事实，是否好看、是否忠实由独立评审判断。**
> 强制：dance 模式（含 drama+music_sync）的提示词在标为「最终版」或写入 `scenes[].prompt` 前，必须通过下面的合同 5 项；评审 5 项由评审会话给出结论，不由脚本代签。

## 知识前提

| 资料 | 用途 | 缺失时 |
|---|---|---|
| `references/source-library/dance-motion-chain-h3-Rev1.14.md` | 主链原文、入态、分解、H3 写法 | 只写能检索到的条目编号，禁止假称完整引用 |
| 摄影机知识库（E 章运镜 / I 章机位物理化） | 机位高度、光轴、距离、释放拍起脚 | 同上，不编造“已按摄影机库设计” |
| `task/storyboard.json` | 提示词的唯一上游：19 镜、`motion_refs`、`visible_action_focus`、机位 | 缺 storyboard 不得写提示词 |
| `task/dance-composition.json` | 动作身体机制与音乐对位 | 与 storyboard 冲突时先修上游，不在提示词里和稀泥 |

**知识优先级**：本地 Rev.1.14 原文是权威来源，外部 `h3-prompt-journal` 只用于版本核对。

## A. 合同 5 项（脚本核对，可定位、可反证）

| # | 检查项 | 通过标准 | 越过合同的表现 |
|---|---|---|---|
| 1 | **一镜对得上 storyboard** | 每条提示词声明它对应的 `shot.id`，`motion_refs` 全部可解析到 composition 里存在的 motion，时间码与 shot 的 `[start,end]` 一致 | 提示词写了一个 storyboard 里没有的镜头 |
| 2 | **机位不另起一套** | 景别、机位高度/距离、`movement`、焦点变化与 `storyboard.camera` 一致；固定机位就写全程不动 | storyboard 是 `movement: None`，提示词却写 `extremely slow push-in` |
| 3 | **参考图与工作流字段一致** | 模式（T2VA/I2VA/FL2VA/Ref2VA）、参考图槽位数、`LoadImage`/`LoadAudio` 节点与 `reference-map.json` 和工作流实际字段一致 | 用参考图数量猜模式，槽位对不上 |
| 4 | **时间与音乐诚实** | 拍点按实测 BPM 网格（注明首拍相位）；时长、H3 原生帧数（17k+5）、实际视频时长三者差异如实标注；不裁音频凑帧 | 写 “exact 14.719-second” 却注入 362 帧@24fps（=15.083s） |
| 5 | **编号与切片干净** | `C1`、`seg07`、`SHOT-*` 等工程编号不进 H3 正文；`<Audio N>` 与 `audio/segments/cuts_manifest.json` 的段序一致 | 正文出现“参考 C10 的动作” |

## B. 评审 5 项（独立评审判断，必须带证据与定位）

| # | 评什么 | 要回答的问题 | 常见误判 |
|---|---|---|---|
| 1 | **焦点落在身体上** | 每镜 `visible_action_focus` 描述的那件事，在提示词里真的能被看见吗？还是写成了运镜或情绪词 | “镜头缓缓推进，情绪渐起”被当成动作焦点 |
| 2 | **动作与运镜同拍** | 身体峰值与相机构图峰值是否落在同一时间戳，还是各写各的 | 相机段落与动作段落互不相干却都写了“同步” |
| 3 | **提示词忠实导演意图** | 提示词是执行指令，还是形容词堆叠？删掉形容词后动作还成立吗 | 用 “graceful / ethereal / cinematic” 代替身体描述 |
| 4 | **静止与重复有理由** | 每处静止、重复、空镜是否说得清为什么停、为什么重复 | 用“密度不够”要求加动作，或反过来用“丰富”扣分 |
| 5 | **段间钩子成立** | 上一段结尾的身体/视线/方向，是否真的能接上下一段起幅 | 每段都从“正面站好直接跳”开场 |

**评审禁令**：不得用字数、动作条数、形容词数量、景别变化次数判断好坏；不得因为固定机位、慢节奏、长时间静止就判低分——要判的是它是否服务这支舞。

## 审核产物

`task/prompt_audit.json`，合同与评审分开记：

```json
{
  "segment": "SEG01",
  "contract": {"state": "PASS", "checks": {"storyboard_link": true, "camera_match": true, "reference_slots": true, "time_honesty": true, "ids_clean": true}, "errors": []},
  "review": {"state": "REVIEW_APPROVED", "findings": [], "reviewer_type": "independent_agent", "review_session": {"reviewer_session": "..."}},
  "chains_used": ["C10"],
  "audited_at": "..."
}
```

合同任一项 false → `state=BLOCKED`，该提示词不得标为最终版；合同 PASS 但评审 `REVIEW_REPAIR` → 可以继续改，不得交付；评审 `UNSCORED` → 视为未评审，不是通过。

## 与 Skill 创作链的接入点

- `skills/dance-director/SKILL.md`：产出逐段提示词后必须调用本审核；未过合同 5 项不得写入 `scenes[].prompt`。
- `skills/h3-multimodal-prompt/SKILL.md`：按 storyboard 的机位与时间码组装正文，不得自行降级为泛化动作。
- 根 `SKILL.md`：本文件列入共享骨架强制环节。

## 降级诚实规则

环境缺动作库/摄影机库/成品范例时，不得假装审核通过：在 `task/prompt_audit.json` 写 `downgrade: "action_library_unavailable"`，提示词只写通用但结构完整的舞句（身体机制仍须写清），同时告知用户「未做动作库级编舞」。这比假称“从 Rev.1.14 挑选”诚实。
