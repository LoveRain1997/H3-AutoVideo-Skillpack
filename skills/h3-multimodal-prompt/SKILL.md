---
name: h3-multimodal-prompt
description: Write or compile H3 prompts from the complete dance, drama or motion-transfer design; choose the real Job mode and reference slots, preserve the director's intent, and verify the prompt deliverables.
---

# H3 多模态提示词

## 阶段执行卡

1. 已完成整片导演设计才进入本阶段；先核对母稿、当前 Job、参考权责、实际 H3 模式及时间轴。设计交付用 `python scripts/h3av.py check --project P --stage design`。缺失设计回上游，不在编译时另造情节、动作或机位。
2. 用 `reading plan --project P --stage prompts` 获得本阶段材料。**正文写作前取下表通用原文及本路线适用原文**；用 `reading page --project P --stage prompts --path PATH --outline` 定位小节，按 --start/--end 与 --cursor 续读。不要把执行卡或目录当完整专业规范。v2 登记阶段来源；v1 保留全部文件覆盖。实际取材范围与引用按现有知识协议登记，不另立台账。
3. 主窗口逐 Job 亲自整合写作，禁止子代理 fan-out 代写。舞蹈来自完整编舞、storyboard、音乐及参考；短剧忠实编译 drama-plan/v2 的 Job，运行 `tools/build_drama_job_context.py` 取得完整该 Job 上下文；动作迁移结合全部源视频的反推设计。创作时不以脚本 PASS 作为写作许可。
4. 输出当前模式的完整 H3 正文，保留实际版本、时长、参考和段间状态。**ENTRY/HERO/EXIT 等内部选帧、分镜预演、计划 ID 与评审信息不是 H3 官方字段**，不作为新增 H3 结构输出。分镜预演另走 IMAGE_GEN.md，草稿不自动升级首帧。
5. 写前 G1、每批独立 G2、全片 G3 按 `core/quality/prompt-self-audit.md`、`h3-prompt-integrity.md`、`director-sovereignty.md`；修复 BLOCK/FIX 后复核。完成 `check --project P --stage prompts`；格式通过不等于阶段通过或视觉验收，NOT_RUN 不算 PASS。独立艺术评审不靠关键词。

## 核心 H3 语法

由 Job 的 h3_mode（模型计划与硬需求共同决定）选择字段族，不按参考图数量猜模式。Ref2VA 六字段按顺序：

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

T2VA / I2VA / FL2VA / L2VA 三字段按顺序：

```text
integrated_multimodal_description:
overall_soundscape:
non_diegetic_music:
```

- 不混用字段族；准确使用 `<Picture 1>`、`<Video 1>`、`<Audio 1>`、`<Subject 1>`，只引用实际绑定槽位。Subject 一人一号，定义用冒号或 is / supplies，不用等号。参考权威以实际 reference-map 及解析为准，身份/服装/场景锁定不重描述、不擅自修改。
- 普通 Picture 是软参考，原生 first_frame/last_frame 按真实 frame_conditions；不要把普通图写成硬首帧。普通段间图像继承与真实连续生成链分开。
- [Shot 1] 不带切点时间；后续 [Shot N] 用 At MM:SS.mmm，严格递增且在本 Job 时长内。动作、人物站位、表情、摄影机使用同一条局部时间轴；开场与机位起点一致，结尾遵从 handoff。局部特写仍写可见动作过程。
- 音频只依据本段实际 audio_file。预切完整音乐用 fully_copy，不再切割、循环或写原曲偏移；无音频槽不虚构 Audio 标签。台词按计划的 speaker / vocal_mode 与逐字 <d> 语法，区分画内对白、旁白、设备声音、环境声与观众配乐。
- 正文默认英文，台词原文与语言标签按实际要求，详细例外见声音和短剧原文。禁止把规划术语、内部选帧类型或质量评价当成官方 H3 字段。

## 详细原文索引（按实际任务读取）

| 原章节 | 原文路径（相对本 Skill） | 何时读取 |
|---|---|---|
| 前置、六层设计、0、0.5 | [references/foundations.md](references/foundations.md) | 每条视频路线的写作准备 |
| 1–4：字段族、关键帧、标签、保留关系 | [references/modes-and-references.md](references/modes-and-references.md) | 每个模式实际写作和参考绑定 |
| 5：镜头与时间、表演、局部动作 | [references/timeline.md](references/timeline.md) | 每个 Job 的时序与构图 |
| 6：舞蹈动作、机位、段间规则 | [references/dance.md](references/dance.md) | 舞蹈；动作迁移涉及舞蹈时 |
| 7–8：声画、对白、语言 | [references/sound-and-language.md](references/sound-and-language.md) | 按实际声音、唱词、对白条件 |
| 9–10：短剧 Job、审核、说话人 | [references/drama.md](references/drama.md) | 短剧；动作迁移涉及短剧/台词时 |

当前阅读计划把适用原文列为 on_demand，阶段登记固定其身份而不自动注入正文；导演必须读取实际使用的条款，不能以核心卡或来源登记代替实际应用。

短剧由当前 AI 直接读取完整 Job 上下文及通用/短剧规则，亲自编译与语义审查；[短剧创作契约](../../references/drama-creative-contract.md) 的 `tools/drama_session.py` 只供明确授权的外部实验，不是正常工作流。已有宿主独立审查可增强，不寻找其他 AI/CLI；实际成片缺失记 NOT_RUN，不以草稿审核替代成片。

## DICI capability interface

| Item | Value |
|---|---|
| capabilities | `review.h3_prompt` |
| input_contract | `director_plan`, `reference_resolution`, `model_plan` |
| output_contract | `job_prompts`, `prompt_audit` |
| does_not_own | shot design, asset generation, engine switching, model routing |

Write prompts only after `capability-resolution.json` has no hard blocker. A `<Picture N>` slot means a soft reference; a native first frame appears in `frame_conditions`, not as another Picture. Do not turn a resolved soft reference into a claim that the first frame is locked.

## 情绪可读性

根据景别、光线、肤色和人物意图选择强度。以脸红为例，微弱暖色可能几乎不可见；自然可读时双颊局部轻微泛红，肤质与唇色稳定；过强时可能像浓腮红或改变妆造。除非有意夸张，先选能让观众读懂的自然强度。远景用姿态与动作承接，不靠夸大肤色弥补。

用诱因、身体反应与掩饰行动表达情绪。例如害羞可以先避开对视、下巴微收，再借整理衣袖掩饰，抬眼试探对方反应。按人物选用，动作可重叠或省略，避免所有人套同一套动作。成片核对表情是否可读、身份妆造是否漂移。
