---
name: video-reverse
description: Reverse-engineer a reference video into faithful, timestamped H3 prompts for motion transfer (动作迁移/复刻/反推) — preserve the source choreography, timing, asymmetry and camera, while swapping character/environment from reference images. Use when the user supplies a video and asks 反推/迁移/复刻/换人/只换角色不改动作, or supplies a motion-transfer workflow with ref_videos slots. Never invent choreography or camera moves unsupported by the source.
---

# video-reverse —— 视频动作迁移反推（强制协议）

> 来源：吸收 `video-to-h3-prompt`（七铁律/五通道/能力门控/片型分流/事实三态/复述确认门）、
> `video-prompt-analyzer-agent`（6 维画面分析）、用户提供的
> `H3视频动作迁移SkillSKILL.md`（保真规则/双人映射/≤15s 分段）与
> `天下第一好动作迁移.md`（双人异步→同步的实操范本）。

## 1. 反推不是创作：七条铁律（每次先过）

1. **先判「连续运镜」还是「离散快切」**：转折段 4–8fps 密帧，别让稀疏采样跨过整个 burst；找「运动—完全静止」台阶。
2. **音频做时间轴对账**：切换/定格/冲击是否挂在 onset 上？是→编辑式卡点；否→才考虑自由运镜。
3. **有参考图就别写外貌**：图锁外观，文字只写相机/时间/状态机/环境道具。
4. **静态与爆发写成互斥状态**：静态段在时间轴、相机段、negative 三处写死「不许慢动作/漂移/继续运动」。
5. **横置先怀疑相机 Roll**：看地平线与身体关系，别轻易判人物躺/转。
6. **冲击要可数不可糊**：逐个可读（位移/前推/旋转），明确「不是连续震动」，只动相机不变形人物。
7. **画面事实三态 + 先复述后确认**：每条事实标 `observed / uncertain / user_requested`；动笔前中文复述 150–300 字并确认，沉默/超时不算答复。

## 2. 五通道取证（细颗粒度的来源）

1. **密度采样**：全片稀疏网格建骨架；转折/复杂动作 4–8fps 密帧；关键瞬间原分辨率单帧终核。
2. **音频取证**：频谱图判 BGM；0.5s RMS 找能量峰；onset 检测给精确时刻。每个峰必须在画面找到成因。
3. **因果链**：每状态变化答 `触发→发起→扩张→重音→回收`；罗列画面=摆拍，重建因果=可执行事件链。
4. **状态表**：逐帧记道具/身体状态（面罩、袖、头发、手是否在画内），翻转点即时间戳锚点。
5. **分层**：现场动作层 / 运镜层 / 后期剪辑特效层 / 声音层分离——定格、白闪、漫画线、RGB 故障绝不写成现场动作。

**交叉验证铁律**：断言至少两通道支持才写事实；单通道标「推测」；矛盾以物理证据为准并记录证伪。反推是一对多逆问题——稀疏采样后必须并列多个候选，用密帧裁决，不用最常见模板填满。

## 3. 工作流（按序，不可跳步）

| 步 | 动作 | 产物 |
|---|---|---|
| 1 建档与门控 | ffprobe 取时长/画幅/帧率/音轨；定 `BLOCKED/PARTIAL/COMPLETE` + `scope` | `task/video_forensics.json` |
| 2 稀疏采样 | 全片网格抽帧 + contact sheet；只建假设不下结论；五遍读（全局/边界/连续覆盖/局部加密/末三分之一倒查） | 帧序列 + 歧义点清单 |
| 3 音频取证 | wav→频谱→RMS→onset；判固定节拍/自由散板；每个 onset 对账画面 | onset 表 |
| 4 密帧判别 | 每个歧义点/能量峰 4–8fps 逐格读：发起物/受力/道具轨迹/入画手/身体关系 | 裁决记录 |
| 5 因果链 | 逐事件 `触发→发起→扩张→重音→回收`；主体/镜头/环境三轨分记 | `task/choreography_breakdown.json` |
| 5B 复述确认门 | 中文复述 150–300 字 + 1–2 个关键歧义提问；`WAITING_FOR_CONFIRMATION`，不得先出 Prompt | 用户确认记录 |
| 6 片型分流 | A 一镜到底 / B 编辑式快照（HARD LOCK↔INSTANT BURST）/ C 多镜头快剪（命名机位） | 状态机选择 |
| 7 剪辑特效层 | 定格四要素（入点/时长/叠加/回实拍）、白闪/漫画/RGB/变速，对齐 onset | 特效层清单 |
| 8 主体与映射 | 逐角色登记外貌/服装/道具；画外行动者；多 performers 独立记录；左右身份映射全片锁定 | `task/reference-map.json` |
| 9 选模式分段 | T2VA/I2VA/FL2VA/L2VA/Ref2VA；**>15s 必须分段**；每段时钟从 00:00、音乐 CONTINUES、段末 hand-off | `task/segment_plan.json` |
| 10 自检交付 | 事实三态核对、缺口表、五层自检（时间轴/动作/机位/转场/H3 语法） | 中文报告 + 每段英文 H3 |

## 4. 动作迁移保真规则（来自 H3视频动作迁移Skill）

- **源视频是权威**：动作顺序、时间、方向、身体朝向、footwork、手势路径、互动、队形、结尾全部保留；不简化成「挥挥手/转身/开心跳舞」。
- **不新增**：源里没有的跳跃、旋转、踢腿、道具、互动、表情、运镜一律不加。
- **异步不镜像**：源 performers 不同步就别强行镜像；保留延迟、反向、个体差异与不对称结尾。
- **参考权责分离**：`<Picture 1>` = 身份/服装（+场景，若用户指定）；`<Video 1>` = 动作/身体机制/轨迹/互动/时间/构图/运镜；`<Audio 1>` = 音频内容与时间权威。白模/灰背景只当动作参考，不继承外观。
- **身份映射锁定**：左白模→图1左角色、右白模→图1右角色；转身/交叉/换屏位也不换身份；「身份对应」≠「当前屏幕位置」。
- **NO DEGREE LAW**：不写角度数字，写物理机位/高度/距离/朝向/路径。
- **Q版改编**：保留意图/顺序/方向/节奏/空间关系，按目标体态自然适配肢体伸展与平衡，不产生断肢/畸形关节。

## 5. 分段规则（≤15s，硬约束）

- 每段 **≤15 秒**；超长按乐句/动作变化/气口切，不为方便等分；不强制固定段数。
- 每段**自包含**：重复参考层级、角色定义、外观/环境锁、相机规则；写明开场身体状态与朝向、第一个动作如何起、本段完整动作序列、结尾状态/hand-off。禁止只写「continues from previous」。
- 段间 continuity：记录 N 段末状态与 N+1 段初状态，用局部动作锚点（抬手/转肩/踏脚/袖摆）桥接；不硬造特写/切镜/新机位。
- 末段复现源片真实结尾，包括不对称差异，不替换成通用同步 pose。

## 6. H3 提示词结构（官方字段）

动作迁移（换角色/多人）用：
```text
subject_definitions:
<Subject 1>: [从 <Picture 1> 来的精确身份与外观]
<Subject 2>: [...]
integrated_multimodal_description:
REFERENCE AUTHORITY: [每个 Picture/Video/Audio 控什么]
CHARACTER MAPPING: [左右/姓名映射，身份永不交换]
APPEARANCE AND ENVIRONMENT LOCK: [从图锁什么、不从视频继承什么]
CHOREOGRAPHY — SOURCE TIMING [START–END]: [带时间戳、分 performer 的动作链+mechanics+duet 关系]
CAMERA: [只写源支持的]
SEGMENT ENDING / TRANSITION: [具体结束状态与 handoff]
```
- 中文分析 + 英文 H3；每段完整可独立粘贴；原生标签 `<Picture 1>` `<Video 1>` `<Audio 1>` `<Subject 1>`（带空格尖括号）。
- 时间码严格递增（Ref2VA 两位小数）；**多段生成时每段从 00:00 重新计时**。
- 三层声音：动作同期声内嵌动作句；环境/特效进 overall_soundscape；音乐只进 non_diegetic_music；无 BGM 写 explicit silence，禁止脑补。
- 不发明 `negative_prompt` 等非官方字段；K/D 编号只进中文拆解，不进 H3 正文。

## 7. 交付三件套

1. 中文反推报告（片型/场景/人物/因果动作链/机位分镜表/剪辑特效/节奏/声音/事实三态+缺口表/推测）。
2. 每段独立完整英文 H3 prompt（代码块）。
3. 换角色任务附「替换对照表」；≤15s 分段表（源时间范围 + 每段时长）。

默认直接打印英文块；只有明确要求落盘才存 `<video-stem>_h3_prompt.md`。
