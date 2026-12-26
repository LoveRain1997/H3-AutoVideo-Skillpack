# 视频反推与动作迁移 — segmentation-and-prompts

> 原章节保留，跨章节查 [核心入口](../SKILL.md)。原文中未加链接的相对路径按原 SKILL.md 目录或 Skillpack 根解释。仅设计/反推不探测引擎；实际执行按锁定引擎与真实能力选择模式，旧统一 Ref2VA 示例不替代当前 Job 模式。

## 5. 分段规则（按自然边界设计，执行层自动选窗/拼接）

- **导演/反推设计层不设固定秒数上限**：段长可按乐句、动作变化、剪辑点与气口设计，1 秒、3 秒、30 秒、60 秒或更长均可；不按引擎秒数机械截断。执行层按锁定引擎自动选择：ComfyUI 单窗 15 秒，更长由同 Shot 多 Job + 真实接通 AddGuide 链或多 Job 拼接；Tela `single_pass` 651 帧（约 27.1 秒），更长自动 `windowed_long_video`（构建期生成窗口计划与逐窗提示词，工程防呆上限 600 秒）。单条参考视频输入 ≤12 秒是输入槽能力限制，不是设计时长上限；更长源窗由执行层切片/拼接并保留源时间映射。超长按自然边界拆，不为方便等分；不强制固定段数。
- 每段**自包含**：重复参考层级、角色定义、外观/环境锁、相机规则；禁止只写「continues from previous」。
  - **动作迁移**：写明本段沿用 `<Video 1>` 的源时间窗、角色映射、环境来源与结尾 hand-off；普通迁移不强制复述完整动作序列或逐拍时间轴。仅复杂多人映射、特殊动作纠偏、段间承接或实际失败返修时展开 `CHOREOGRAPHY — SOURCE TIMING`。
  - **翻拍**：按 `h3-multimodal-prompt` 逐镜创作规范写清每镜时间码、目标动作、表情、机位、切镜与修改；逐镜详细程度是翻拍的控制核心，不压缩为「沿用源视频」。
- 段间 continuity：记录 N 段末状态与 N+1 段初状态，用局部动作锚点（抬手/转肩/踏脚/袖摆）桥接。动作迁移（有 `<Video 1>`）的桥接只使用源片已有的机位与切镜；原创编舞分段生成的入段模式与转场运镜见 `h3-multimodal-prompt` §6.1（单一权威，此处不重复）。
- 末段复现源片真实结尾，包括不对称差异，不替换成通用同步 pose。

## 5A. 长视频动作迁移：反推定切割点 → 分段切片 → 逐段提示词 → 批量迁移（固化流程，2026-12-06）

适用：源视频超过已锁定引擎的单窗上限，且用户要求整段迁移/复刻。流程按序，不可跳步：

1. **反推定切割点**（工具辅助 + 人工裁决）：
   - 场景变化检测：`ffmpeg -i <src> -vf "select='gt(scene,0.30)',metadata=print" -an -f null -`
     解析 `pts_time` 得候选切点；
   - 动作事件对齐优先于纯场景分数：切点落在**动作间隙/转场/气口**，禁止切断连续动作
     （对照 onset/取证通道的动作相位）；
   - 硬约束只针对输入/执行窗口，不是导演设计时长：ComfyUI 单窗 15 秒；Tela `single_pass` 651 帧（约 27.125 秒），更长时按 `windowed_long_video` 的 `17j+5` 窗口网格由构建层自动分窗，不按 15 秒硬切；参考视频单条 ≤12 秒时按该输入能力切片。切点优先最后一个落在安全区内的动作/场景候选点；导演可以先设计任意长度，再由执行层派生窗口/拼接。
   - 降级诚实标注：候选点不足时等分硬切，交付物必须记录 `method=fixed-cap(无场景点，降级硬切)`。
2. **分段切片**：按切点物理切片（`ffmpeg -ss <start> -to <end> -i`），每段切片可作为该段的
   `<Video 1>`（动作参考）；登记每段的源时间窗口与 SHA-256。若项目目标是翻拍（要改动作、表情、分镜或剪辑），转到 `h3-multimodal-prompt` 逐镜创作规范，不按本 5A 动作迁移流程；源切片只作回查证据或个别镜头参考，不默认全程绑定 `<Video 1>`，独立生成的镜头仍需覆盖同一源时间窗与段间交接（见 `source-evidence.md`「翻拍与动作迁移」）。
3. **分段反推**：整片一次五通道取证 + 事实三态；**逐段细化**动作因果链与末态/初态；
   段内时钟从 00:00 重算，引用源时间窗口必须与切点对应。
4. **逐段生成提示词**：动作迁移沿用 §6B 已调试结构块与 §4B 权责措辞；`<Video 1>` = 该段源切片；普通迁移不要求重写完整动作时间轴，仅按 §5 的触发条件展开 `CHOREOGRAPHY`；段间 hand-off 按 §5 continuity 规则记录（局部动作锚点桥接，只用源片已有机位与切镜）。若目标是翻拍（改动作、分镜或剪辑），不沿用此动作迁移模板，改走 `h3-multimodal-prompt` 逐镜规范。
5. **批量迁移映射**：build-config 场景从切割清单生成；每段 `video_input` 映射到工作流的
   ref_video 加载节点（如 `VHS_LoadVideo`），`video_ref` = 该段源切片路径；Runner 逐段
   提交构成视频流批量迁移。
6. **验收**：每段产物 ffprobe 校验 video(+audio) 可解码；段边界动作衔接人工复核；
   任何一段失败不得静默丢弃——记录后重跑该段。

## 6. H3 提示词结构（官方字段）

本节与 §6B 是**严格动作迁移**（原动作/镜头/剪辑不改，只换人物、背景或风格）的 H3 结构；翻拍使用 `h3-multimodal-prompt` 逐镜创作规范，不套 §6B 的“100% 复现、禁止增删”语义。

动作迁移（换角色/多人、保留原动作）走 **Ref2VA**，用六段字段族（h3-multimodal-prompt §2）：
```text
subject_definitions:
<Subject 1>: [由 <Picture 1> 锚定的身份与外观；脸部只引用 <Picture 1> 不作任何五官描写；必要时只补图中可见的非五官特征短正向锚点（发型发色/发饰/服装/配饰/体型轮廓/道具），不重设计]
<Subject 2>: [由 <Picture 2> 锚定的身份与外观；脸部只引用 <Picture 2>，不作五官描写；单人任务删掉本行]
summary: [这段迁移要完成什么，一句话]
retention_analysis:
<Picture 1> — fully_preserved: [身份/服装/脸（由参考图承担，正文不描写五官）]
<Video 1> — transferred: [只取动作、时间与镜头行为，不继承原人外观与背景]
<Audio 1> — fully_copy / partially_copy: [音频关系]
detailed_description:
[Shot 1]
REFERENCE AUTHORITY: [每个 Picture/Video/Audio 控什么]
CHARACTER MAPPING: [左右/姓名映射，身份永不交换]
APPEARANCE AND ENVIRONMENT LOCK: [从图锁什么、不从视频继承什么；脸部只引用目标参考图、零五官/面部描写；高风险镜头可补目标图可见的非五官特征短正向锚点]
CHOREOGRAPHY — SOURCE TIMING [START–END]: [按需：普通迁移写沿用 <Video 1> 对应时间窗的动作/节奏；仅复杂多人、动作纠偏、段间承接或返修时展开逐拍动作链+mechanics]
CAMERA: [只写源支持的]
SEGMENT ENDING / TRANSITION: [具体结束状态与 handoff]
overall_soundscape: [...]
non_diegetic_music: [...]
```
- 中文分析 + 英文 H3；每段完整可独立粘贴；原生标签 `<Picture 1>` `<Video 1>` `<Audio 1>` `<Subject 1>`（带空格尖括号）。
- 时间码严格递增（Ref2VA 两位小数）；**多段生成时每段从 00:00 重新计时**。
- 三层声音：动作同期声内嵌动作句；环境/特效进 overall_soundscape；音乐只进 non_diegetic_music；无 BGM 写 explicit silence，禁止脑补。
- 不发明 `negative_prompt` 等非官方字段；K/D 编号只进中文拆解，不进 H3 正文。
- 单图身份参考与源视频内容相近时可简洁声明权责；当 `<Video 1>` 含不同人物或出现特写/鱼眼/剪影/黑底等高竞争镜头时，允许在 `subject_definitions` 或对应 Shot/段尾写基于目标图已可见的**非五官特征**（发型发色/发饰/服装/配饰/体型轮廓/道具）的短正向身份锚点，并按需局部强化高风险镜头；脸部一律零文字描写、只引用目标参考图；不强制每段重述，也不靠无限堆词解决持续漂移——先改参考或镜头策略。

## 6B. 严格动作迁移 H3 结构块（把 §4B 三要点落到官方字段）

适用范围：只用于**严格动作迁移**（原动作/镜头/剪辑不改，只换人物、背景或风格）。保留以下已调试模板与权责措辞；翻拍（要改动作、表情、分镜或剪辑）不套用 §6B，使用 `h3-multimodal-prompt` 逐镜创作规范。`CHOREOGRAPHY — SOURCE TIMING` 普通迁移按需简写/引用源时间窗，仅在复杂多人映射、特殊动作纠偏、段间承接或失败返修时展开逐拍链；其余字段保持模板原意。

在 §6 模板基础上，动作迁移任务把 REFERENCE AUTHORITY 与外观锁写成下面这样（环境来源二选一，删掉不用的那条）。外观默认简洁绑定；脸部只引用目标参考图、零文字描写；存在强竞争或高风险镜头时，按目标参考图已可见的非五官特征补短正向身份锚点，不把下面的示例扩成固定模板：

```text
subject_definitions:
<Subject 1>: [参考图 1 锁定的目标角色身份（脸部只引用参考图 1，不写五官）/服装/体态；参考图仅身份锚点，不作视频首帧]
<Subject 2>: [第二角色；单人任务删除]

summary:
[动作迁移 + 参考生成] map <Video 1>'s first-N-seconds motion onto <Subject 1>, unify style per STYLE; 100% reproduce all source motion and camera, no additions/deletions/advances/delays.

retention_analysis:
<Picture 1> — fully_preserved: identity, face, hairstyle, costume, body proportions; identity anchor only, NOT the video's first frame.
<Video 1> — transferred: posture, footwork, body turns, rhythm, pauses, camera moves, cuts, zoom and composition only; source performers, costume and original set are not inherited.
<Audio 1> — partially_preserved: audio content and timing [when supplied；无音频删掉本行]

detailed_description:
[Shot 1]

REFERENCE AUTHORITY:
<Picture 1> controls character identity, appearance and clothing ONLY (identity anchor, NOT the video's first frame).
<Video 1> is the SOLE authority for motion in the first N seconds ONLY: posture, footwork, body turns, rhythm, pauses, camera moves, cuts, zoom and composition. No motion may be added, removed, advanced or delayed.
<Audio 1> controls audio content and timing [when supplied].

ENVIRONMENT SOURCE (choose ONE, delete the other):
  [A] Keep source environment: inherit <Video 1>'s interior space, warm ambient light, color tone and depth of field; inherit background and lighting ONLY, never the source characters.
  [B] Replace with reference world: build the environment from <Picture 1>; inherit NO environment from <Video 1>.

STYLE: [画面风格，如 2D Unity-style render，单独声明]

CHARACTER MAPPING: [源 performer → Subject 映射，转身/交叉/换屏位身份不交换]

CHOREOGRAPHY — SOURCE TIMING [START–END]: [按需：普通迁移写沿用 <Video 1> 对应时间窗与节奏；仅复杂多人、动作纠偏、段间承接或返修时展开带时间戳、分 performer 的动作链 + mechanics]

CAMERA / CUTS: [仅写源支持的机位、镜头运动、切镜、变焦、构图；物理关系优先，数字仅作辅助锚点]

CLEAN FRAME (画面噪声擦除):
No subtitles, titles, captions, logos, watermarks, UI, progress bars, side buttons, readable or pseudo text anywhere in frame. Any player UI / platform logo / watermark from <Video 1> is visual noise: erase it and repaint the background; never reproduce or preserve it. Output is a clean animation render with no screen-recording look. If any text/watermark/UI is detected, repaint that region with matching background material, leaving no trace.

SEGMENT ENDING / TRANSITION: [具体结束状态与 handoff]

overall_soundscape: [环境声/脚步/衣料/呼吸；标明哪些来自 <Audio 1>]

non_diegetic_music: [配乐或 explicit silence]
```

## 7. 交付物

1. 结构化反推证据 `reverse-engineering/<source_id>.json`（`source-evidence/v1`）与设计 JSON；不再默认写中文反推报告或迁移母稿。
2. 每段独立完整英文 H3 提示词落盘 `prompts/segNN.md`（工程执行按产物合同与 runner 读取）；纯分析/咨询可在回复直接打印英文块，不另建 `<video-stem>_h3_prompt.md`。
3. 换角色任务可在回复附「替换对照表」；分段表由 `master/transfer-plan.json` 的 `segments` 承载，不另立平行文件。

