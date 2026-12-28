# 任务路线与交付边界

用交付物选路线。表中每个业务入口指向对应的 Skill 主文件。专业模块提供知识，执行工具消费已有决定。当前工程按 `task next P --json --brief` 返回的阶段与来源推进。图片权限遵循 [根入口](SKILL.md#定位与权限)。

## 业务选择

| 要求 | 主责与终点 |
|---|---|
| 一句话、角色概念、世界观，或只交小说改编剧本 | story-developer。已有文本直接进入改编。交付故事包或剧本即停；用户还要视频时把已定事件交业务导演。 |
| 舞蹈、歌曲 MV | dance-director。按目标音乐重组参考与原创舞句走 [fusion](core/quality/mv-directing.md#1a-先定谁的时间轴再做素材驱动的创意强化)，优先于泛称翻拍。按整曲事件和人物魅力联动编舞、摄影与剪辑，创作源是 `task/dance-composition.json`。有真实音乐时查 music-analysis 实测证据，按动作需要查 dance-choreography 与动作库。 |
| 短剧视频 | drama-director。以原文事实、忠实度与节奏意图统筹改编、表演、机位和声音，维护 `task/drama/drama-plan.json`。已批准剧本按既定剧情拍摄。 |
| 动作迁移 / 参考视频翻拍 | video-reverse。原动作/分镜/剪辑不改、只换人换景→动作迁移（§6B 固定模板）；要改动作、表情、分镜或剪辑→翻拍（`h3-multimodal-prompt` 逐镜创作规范）。两者都先完成全部源视频取证。 |
| 互动叙事 | galgame-director。按 [Galgame](GALGAME_MODE.md) 输出 galgame.json 和 galgame_launcher.py，运行交 galgame-runtime。 |
| 独立音乐、作词、作曲、配乐或视频前置音乐 | music-director。独立音乐用 `reading plan --skill music-director`，无需建视频工程。配套音乐沿用作品节奏与用途，确认音乐版本后再绑定。 |
| 短剧对白、音效、环境声 | 按[声音导演](skills/drama-director/references/audio-direction.md)和[操作入口](USAGE.md#短剧声音)沿用同一场景时钟，核对角色音色、音源、对白与母带。 |
| 单独图片或预演 | 独立角色、场景、道具或状态设计查 asset-art-director，已有明确单图意图直接走 [执行入口](IMAGE_GEN.md)。仅授权分析时只交分析。 |
| 统一专业分镜线稿 | 原创与翻拍共用 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)：原创依导演镜头计划绘制，翻拍以真实视频抽帧转线稿，默认 960×540；正式线稿默认按 Shot 登记为 H3 `camera_composition` 资产角色，但提示词固定写作 `storyboard and body-pose reference only` 分镜与静态姿势软参考。 |
| 多业务关联 | creative-orchestrator 组织上下游交付，各作品仍由所属导演决定。 |

小说事实、资产提取、用户指定图库选角按需查 novel-to-assets。已有素材按 [参考权责](core/quality/reference-authority.md) 继承。只有缺少必要视觉资产或需要新状态才进入美术设计。摄影、表演、编舞、特效和剪辑随镜头问题调用，在业务母稿解决，避免串行重写。

## 视频阶段与交付边界

创作与恢复统一按 [SKILL.md](SKILL.md#阶段恢复与执行) 的 `task advance` 主入口推进，路线内艺术判断与产物由各业务 Skill 负责。审核按 [审核政策](REVIEW_POLICY.md) 与 [艺术评审标准](core/quality/art-director-review.md)；工程准备、恢复与检查沿用 `project prepare` / `reconcile` / `run --preflight-only` / `check --stage final`，操作细节见 [使用教程](USAGE.md#批量设计与阶段推进)。阶段报告区分计划、编译、真实执行、机器检查与成片验收。

### 执行范围与图片预演边界

| 执行范围 | 真实生图预演 | 引擎调用 |
|---|---|---|
| `design_only` / `prompts` | 不强制 | 不启动引擎；用户明确请求图片预览时按授权范围执行图片流程，需已有当前 `project.json`，不得把图片授权升格为视频生成授权 |
| `build` | 仅交付 build 时不强制；工程声明 `delivery_scope=generate` 时，短剧与舞蹈/MV 在 build 合同阶段即检查预演回执 | 构建脚本不自动启动引擎 |
| `generate` 短剧与舞蹈/MV | 构建后、视频生成前由 AI 自动按 `IMAGE_GEN.md` 完成全部计划镜头/动作时刻的真实视觉分镜、纯图拼版、机器检查与 `task/storyboard-preview.json` 自动登记（不设固定镜数；无强制弹窗、无 `AWAIT_USER_REVIEW`、无人工确认等待门禁） | 经图片能力注册/适配层调用已选图片引擎 |
| Galgame | 依场景、立绘需求按需执行 | 仅按用户授权执行 |
| 动作迁移 | 依当前交付与首帧设计 | 仅按用户授权执行 |

普通预演静帧与正式条件分离。动作时刻、运行时参考及局部恢复详见 [分镜执行](IMAGE_GEN.md)。图片授权不扩展至视频。分镜机器检查通过即自动登记有效资产与参考绑定；用户可随时打开只读画布查看，自主决定是否对某个镜头提出修改意见，查看与否都不影响任务继续推进；用户提出修改时只返修受影响镜头。

**分镜三层边界**：专业分镜线稿是普通分镜审阅的默认必需产物，规格、生成、登记、预演、`camera_composition` 参考绑定及 H3 的 `storyboard and body-pose reference only` 固定提示词写法统一见 [storyboard-lineart](skills/storyboard-lineart/SKILL.md)；真实画面锚点（抽帧、身份/场景参考、首尾帧、动作时刻与关键帧）按需使用，不得以线稿冒充身份权威或首尾帧；H3 输入槽位以参考映射与构建结果为准。

## 工作流与窗口选择

外部 ComfyUI 工作流接入按 [使用教程](USAGE.md#接入外部-comfyui-视频工作流)。写词前运行 `capability render-plan --project P` 核对 `output_contract`，再依据导演镜头边界决定保留分段、合并同镜头或跨 Job 延续；窗口、Extend/AddGuide 与真实设备接线证据见 [generation-continuity-policy.md](references/generation-continuity-policy.md)，不得以草案或插件目录充当运行证明。详见 [写词前决策](references/generation-strategy-guide.md#写词前决策)。
