# 任务路线与交付边界

用交付物选路线。表中每个业务入口指向对应的 Skill 主文件。专业模块提供知识，执行工具消费已有决定。当前工程按 `task advance P --json` 推进，`task next P --json --brief` 只做只读查询。图片权限遵循 [根入口](SKILL.md#定位与权限)。自然语言先按 [用户意图 → 导演意图](references/user-intent-to-director.md) 转译为创作问题与七层需求，再选路线与能力；所有新创作/重大方向调整按 [创作访谈协议](references/creator-interview-protocol.md) §2A.1 Reframe 与 §2A 启发式创作执行（条文只在协议维护，本文不复述）；全部原生提示词完成后按 §2A.2 执行创作闭环自检。

## 业务选择

| 要求 | 主责与终点 |
|---|---|
| 自然语言创意、文案、素材、已有 H3 提示词或完整方案（无论是否已有工程） | 先走 [intent-router 单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口)：识别输入成熟度与主路线，给出创作命题与结构、隐含的音乐/资产/分镜需求、H3 模式建议和待授权项；方向明确且已授权时直接进入对应导演设计（用户只要求提案或提示词时默认停在提案或提示词稿），不建无授权工程、不启动引擎，不强制所有输入走故事开发，也不要求逐项确认 AI 自决的创作参数；真实提交生成按 `USER_INPUT_GUIDE.md` §8 取得一次明确的生成执行授权（素材路径未明确先问；提示词摘要默认与完整配置摘要合并展示、用户一次回复确认后生成）。 |
| 一句话故事创意、叙事角色概念、世界观，或只交小说改编剧本 | story-developer。已有文本直接进入改编。交付故事包或剧本即停；用户还要视频时把已定事件交业务导演。 |
| 舞蹈、歌曲 MV | dance-director。按目标音乐重组参考与原创舞句走 [fusion](core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化)，优先于泛称翻拍。按整曲事件和人物魅力联动编舞、摄影与剪辑，创作源是 `task/dance-composition.json`。有真实音乐时查 music-analysis 实测证据，按动作需要查 dance-choreography 与动作库。 |
| 短剧视频 | drama-director。以原文事实、忠实度与节奏意图统筹改编、表演、机位和声音，维护 `task/drama/drama-plan.json`。已批准剧本按既定剧情拍摄。 |
| 动作迁移 / 参考视频翻拍 | video-reverse。原动作/分镜/剪辑不改、只换人换景→动作迁移（§6B 固定模板）；要改动作、表情、分镜或剪辑→翻拍（`h3-multimodal-prompt` 逐镜创作规范）。两者都先完成全部源视频取证。 |
| 互动叙事 | galgame-director。按 [Galgame](GALGAME_MODE.md) 输出 `task/galgame/assets.json` 与 Ren'Py 原生工程 `game/*.rpy`（默认交付标准即 Ren'Py），运行交 galgame-runtime。 |
| 独立音乐、作词、作曲、配乐或视频前置音乐 | music-director。独立音乐用 `reading plan --skill music-director`，无需建视频工程。配套音乐沿用作品节奏与用途，确认音乐版本后再绑定。 |
| 短剧对白、音效、环境声 | 按[声音导演](skills/drama-director/references/audio-direction.md)和[操作入口](USAGE.md#短剧声音)沿用同一场景时钟，核对角色音色、音源、对白与母带。 |
| 单独图片或正式视觉资产 | 独立角色、场景、道具、关键帧、多格分镜或动作分解宫格查询对应设计 Skill 与 [图片生产](IMAGE_GEN.md)，统一走 `assets needs → produce → fulfill`。仅授权分析时只交分析。 |
| 按需多格专业导演分镜 | 默认不生图；线稿是稀缺的复杂调度工具，只在文字/现有参考难以表达复杂多人/双人站位变化、交错换位、复杂遮挡/打斗/群体调度、长镜头/追逐运镜、镜头切换或极端机位透视，且确能改善 H3 遵循度时，由导演在 `lineart_keyframes` 显式选多格序列（`id`/锚点 `shot_id`/`purpose`/`why_text_insufficient`/`subject`/`scene`/同一 Job 至少 2 个有序 `panels[]`，逐格含 Shot、时间起止、景别、机位、运镜、人物、调度、动作与承接），按 [storyboard-lineart](skills/storyboard-lineart/SKILL.md) 由通用图片能力生成 Cinematic Storyboard 多格专业导演分镜并登记 `storyboard_lineart`。多格分镜就是最终视觉规划资产，不二次拼版或生成展示产物；不设每镜/每段数量或覆盖率，普通单人动作/运镜/对白不生成。只有显式写入 `reference-map.json` 的 `camera_composition` 才作软参考，固定声明 `cinematic multi-panel storyboard and camera-blocking reference only`；分镜不是首帧，与 Opening Hero、动作分解宫格互不替代。 |
| 多业务关联 | creative-orchestrator 组织上下游交付，各作品仍由所属导演决定。 |

小说事实、资产提取、用户指定图库选角按需查 novel-to-assets。已有素材按 [参考权责](core/quality/reference-authority.md) 继承。只有缺少必要视觉资产或需要新状态才进入美术设计。摄影、表演、编舞、特效和剪辑随镜头问题调用，在业务母稿解决，避免串行重写。

## 视频阶段与交付边界

创作与恢复统一按 [SKILL.md](SKILL.md#阶段恢复与执行) 的 `task advance` 主入口推进，路线内艺术判断与产物由各业务 Skill 负责。日常提示词质量由导演创作闭环自检负责（见 `core/quality/prompt-self-audit.md`）；独立提示词/艺术审核按需执行（仅用户明确要求或明确开启时），审核口径按 [审核政策](REVIEW_POLICY.md) 与 [艺术评审标准](core/quality/art-director-review.md)。工程准备、恢复与检查日常由 `task advance` 自动推进，单独诊断用 `project prepare` / `reconcile` / `run --preflight-only` / `check --stage final`，操作细节见 [使用教程](USAGE.md#批量设计与阶段推进)。阶段报告区分 Prompts PASS、Build PASS、Capability satisfied、Render success、Review completed 与用户验收，互不替代。

### 执行范围与图片生产边界

| 执行范围 | 正式图片资产 | 引擎调用 |
|---|---|---|
| `design_only` / `prompts` | 普通镜头与纯文字设计不需要图片；导演按控制问题声明正式视觉资产（首尾帧/中间关键帧/Opening Hero/多格分镜/动作分解宫格）时，经通用 `assets` 命令生产与登记，不强制为交付提示词而生图 | 不启动视频引擎；用户明确要求本地生图或资产缺口需要补齐时按授权范围执行，需已有当前 `project.json`，不得把图片生产升格为视频生成授权 |
| `build` / 正式编译 | 直接消费 `reference-map` 的正式资产；显式声明的 `lineart_keyframes` / 关键帧请求 / `action_previsualization.required` 由通用资产登记与绑定闭合；不存在预览回执或预览门禁 | 构建脚本不自动启动引擎 |
| `generate` 短剧与舞蹈/MV | 正式构建与生成前按需补齐导演声明的视觉资产：`assets needs` 推导缺口，`assets produce` 用通用图片能力生成，AI 选图后 `assets fulfill` 登记并绑定，随后构建绑定到 H3 原生输入槽并直接生成；普通镜头不生成任何图片。多格分镜与动作分解宫格不做二次拼版 | 经本地图片/视频引擎适配层调用已选引擎；禁止云端/远程/子代理绕过 |
| Galgame | 依场景、立绘需求按需执行 | 仅按用户授权执行 |
| 动作迁移 | 依当前交付与首帧设计 | 仅按用户授权执行 |

**唯一生产路线**：AI 完整导演设计 → 主动决定需要的视觉控制资产 → 通用图片生成 → 正式资产登记与参考绑定 → H3 直接生成。没有预览阶段、拼版阶段、画布阶段或用户确认阶段；用户不查看任何图片不影响生产推进，删除全部预览目录不影响构建与生成。

**分镜按需边界**：图片只用于确有必要的视觉控制。普通镜头由文字导演设计与 H3 提示词完成，不生成线稿、静帧或动作宫格；`lineart_keyframes` 多格分镜、`action_previsualization.status=required` 动作分解宫格、通用请求车道的时间关键帧/Opening Hero 四类机制保持独立，不默认互相替代或叠加。真实首尾帧由导演联合设计，生图登记后直接绑定 `first_frame`/`last_frame` 或 timed pins；Opening Hero 经 `opening_hero_keyframe` + `keyframe_control=native_keyframe` 自动接首帧；I2VA/L2VA 分别直接生成真实首帧/尾帧；动作分解宫格仅作 `action_storyboard` 软参考，不冒充首帧、身份权威或硬时间轴。分镜不自动进入 H3，只有显式绑定 `reference-map.json` 才按 `cinematic multi-panel storyboard and camera-blocking reference only` 作软参考；实际时间轴、镜头边界、运镜与承接复用导演 `panels[]` 与 Shot 时间轴编译进 H3 正式提示词，不另写冲突设计，不宣称按宫格精确切镜。

## 工作流与窗口选择

外部 ComfyUI 工作流接入按 [使用教程](USAGE.md#接入外部-comfyui-视频工作流)。写词前运行 `capability render-plan --project P` 核对 `output_contract`，再依据导演镜头边界决定保留分段、合并同镜头或跨 Job 延续；窗口、Extend/AddGuide 与真实设备接线证据见 [generation-continuity-policy.md](references/generation-continuity-policy.md)，不得以草案或插件目录充当运行证明。详见 [写词前决策](references/generation-strategy-guide.md#写词前决策)。
