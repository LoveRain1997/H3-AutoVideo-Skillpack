# AI-Driven 测试运行日志（ai-driven-20261206）

执行者：lead agent（AI）· 素材：全部合成 fixture（synthetic_fixture=true，见 tests/fixtures/ai-driven/）
原则：每一步标注「依据哪份 skill 的哪条规则」+「机器校验结果」。真实 ComfyUI 生成不在本运行内。

## Dance 路线（G 流程）

| 步 | 依据 | AI 决策 | 产物/校验 |
|---|---|---|---|
| G0 | USER_INPUT_GUIDE §0.5 | 测试素材：music_120bpm.wav + lyrics_test.srt + char_ref_red.png + scene_ref_blue.png；目标=出提示词（不出片） | 素材清点 ✓ |
| G1 | KNOWLEDGE_SOURCE_INDEX | 查动作库索引：合成节拍音无曲风条目 → **诚实降级**为 generic chains，标记 synthetic | knowledge_trace 记录降级原因 |
| G2 | reference-mapper §4 | char_ref_red.png → Subject 1 identity authority；scene_ref_blue.png → environment | reference-map.json |
| G3/G4 | Rev1.14 | 合成素材无法匹配真实条目 → 跳过条目定位，**记录 FIXTURE_GAP**（不得假装定位） | trace 记录缺口 |
| G5 | dance-choreography + video-segment-planner | 分段依据歌词 SRT（每句 4s=8 拍）：S01=0–14s（14s≤15 ✓），S02=14–24s（10s ✓）；BPM 实测 121.50（真值 120，机检 ±3% PASS） | segment-plan.json |
| G6 | quality-gates A–G | 逐门检查：参考标签格式 ✓、<Audio 1> 绑定 ✓、时间窗 ✓ | 门禁结论 |
| G7 | AUDIT 10 项 | 两段提示词逐项审核 | prompt_audit.json |
| G8 | h3-multimodal-prompt | 组装 seg01/seg02（H3 BODY 英文） | prompts/ |

## Motion Transfer 路线（§5A 固化流程首跑）

| 步 | 依据 | AI 决策 | 校验 |
|---|---|---|---|
| MT-2 | video-reverse §5A(1) | mt_source_4cuts.mp4（32s，8s 色块硬切）场景检测 → 候选切点 8/16/24（合成内容的确定性切点） | 机检：切点位置 = 预期值 |
| MT-2 | §5A(2) | 切成 4 段 ×8s（全部 ≤15 ✓）；每段切片登记 SHA | segment_plan.json |
| MT-3 | §3 步5B | QA dry-run：复述占位（真实任务由用户签收；本运行确认=false 如实标注） | confirmation_record |
| MT-5 | §5A(4) | 逐段提示词：**诚实描述合成内容**（全屏色块切换，无人形动作）→ 反推覆盖标 PARTIAL，不编造舞者动作 | prompts/MT01–04 |

## Drama 路线（SD 压缩演练）

原创微型故事（三场，自写无版权问题）→ SD1 资产（2 角色 1 场景）→ SD4 单镜一 Job →
director_plan → `validate_drama_plan.py check` 机检 → 逐 Job 提示词。

## Galgame 路线（GA-0/1/4）

三节点微分支（1 选择 2 结局）→ galgame.json → `--check` 机检。
