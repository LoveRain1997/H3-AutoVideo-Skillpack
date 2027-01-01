# motion_transfer（动作迁移）样例说明

本目录演示「参考视频 → 反推 → 按已锁定引擎上限分段定制 H3 → 启动生成」的交付形态。

## 关于「H3动作迁移2.0」工作流：只学提示词

用户提供的 `H3动作迁移2.0！进阶版，史诗强化！.json` **只是提示词学习素材**——
它的 Text 节点（ID 263）给出了「三主体定义 / 时间窗口声明 / 摘要行 / 画面噪声擦除」的写法，
已提炼进 `skills/video-reverse/SKILL.md §4B / §6B`。

**不要把它当执行工作流去修、去转换、去展开虚拟链路。** 该 JSON 含 28 个 GetNode/SetNode 全局虚拟节点
（`231 GetNode` 被 H3 的 `ref_videos.ref_video_0` 引用），UI→API 转换后断链、不可提交。
这是「学提示词」的样例，不是运行模板；真正进入执行的是用户另外提供的**不含虚拟节点的干净 API 工作流**。

> 通用规则仍在：任何真的要执行的 UI→API 工作流，转换后都必须过 `/object_info` COMBO 校验 +
> `[VIRTUAL NODE]/[BROKEN REF]` 检查，有警告就阻断、不静默交付。只是别拿「2.0 学习素材」去套这条。

## 交付形态（无虚拟节点的工作流才能进入）

| 文件 | 内容 |
|---|---|
| `reverse-engineering/<source_id>.json` | 每个参考来源一份结构化证据：建档、因果链、机位、剪辑特效、事实三态、缺口表、推测（source-evidence/v1）；模板见 `source-evidence.template.json` |
| `task/reference-map.json` | 目标人物映射：左/右 performer → 参考图角色，全片锁定 |
| `master/motion-sequence.json` | 动作序列唯一源（动作与时间关系） |
| `master/transfer-plan.json` | 分段执行计划（本示例采用 Ref2VA 绑定人物图与动作参考视频，非所有镜头强制统一 Ref2VA；每段源时间范围、开场/结尾状态） |
| `prompts/segNN.md` | 每段独立完整英文 H3（段长按已锁定引擎、段内时钟 00:00、reference authority 三件套），模板见 `prompts.template.md` |
| `project.template.json` | motion_transfer 配置：源视频、参考图、ref_videos 槽映射 |
| `start.bat` | 启动入口（沿用老样式：前台进度窗口、`%*` 透传、python/py 双探测、pause）。AI 静默调用 `start.bat --silent` |

不另写 `task/video_forensics.json`、`task/choreography_breakdown.json`、`task/segment_plan.json`、`task/transfer-master.md`、`reverse-engineering/*.md`：内容分别以 `reverse-engineering/<source_id>.json`、`master/motion-sequence.json`、`master/transfer-plan.json` 为唯一权威；自检结论进结构化回执与评审记录，需要人类可读汇总时再按需派生。

## 工作流关键槽位（干净导出后核对）

H3 节点（`MiniMaxH3ReferenceToVideo`）：
- `ref_videos.ref_video_0` ← 动作参考视频（`VHS_LoadVideo` 的输出 IMAGE）
- `ref_images.ref_image_0..5` ← 角色/场景参考图（按 reference-map 分配）
- `ref_audios.ref_audio_0..2` ← 音频（若工作流用注入音频）
- `prompt` ← 每段定制 H3 提示词
- 输出：`VHS_VideoCombine`（注意本工作流有两个输出分支，需确认用哪个）

Runner 复用 `runner/run_all.py` 的状态机 / 服务发现 / WS 真实进度 / 断线恢复 / 静默模式 /
文件续传 / ffmpeg 合成；动作迁移的 project.json 在 `video_map` 里增加 `video_input` 映射
（字段值=上传到 CF 的视频文件名）。**映射的 node 必须指向工作流里真实的 `VHS_LoadVideo`
加载节点，不能指向 H3 的 `ref_videos.ref_video_0` 消费槽**；示例模板故意不写死这个节点号，
先定位再补，补完用引擎能力快照复检为 `available` 才可执行。
