# 业务路线与阶段边界

先由 [意图路由](skills/intent-router/SKILL.md) 识别输入成熟度、业务与当前阶段；单输入按 [单输入创作升级入口](skills/intent-router/SKILL.md#单输入创作升级入口) 先给方案。路线表只帮助选择起点，不是能力上限或固定流程：AI 按用户目标、素材与问题主动判断还需要哪些专业能力和知识，不因表里没有单列就忽略，也不强制每项都调用。所有路线默认停在提案或提示词稿，只有用户明确要求生成/继续时才推进到生成。

## 路线表

括号内为联合试排的 `--route`。独立专业任务直接按[阶段执行卡](skills/intent-router/SKILL.md#阶段执行卡)选入口，不创建虚拟视频路线。

| 路线 | 适用与主入口 | 默认交付 | 主来源 |
| --- | --- | --- | --- |
| 舞蹈 MV（`dance`） | 单/多人舞蹈、直播/舞台、非叙事节奏片 → `skills/dance-director/SKILL.md` | 设计稿或 H3 提示词；默认 `prompts` 范围 | 用户参考/BGM/编舞；`dance-choreography`、`h3-camera-director`、`h3-multimodal-prompt` |
| 短剧（`drama`） | 叙事片、开放短片、无对白单镜头与原创对打 → `skills/drama-director/SKILL.md` | 短剧方案或分镜/提示词；不默认配乐 | 用户剧本/角色/场次；`h3-camera-director`、`h3-multimodal-prompt` |
| 动作迁移与翻拍（`motion_transfer`） | 以参考视频为动作/镜头依据的重拍 → `skills/video-reverse/SKILL.md` 与 `intent-router` 的 `motion_transfer` | 反推方案或分段提示词 | 参考片、音乐、角色/场景参考 |
| 音乐创作（`music`） | 歌曲、器乐、歌词、翻唱、改词 → `skills/music-director/SKILL.md` | 歌曲方案、歌词、Style/Audio 或音频 | 用户主题/歌词/参考曲/样音 |
| 视觉资产/定妆 | 角色、场景、道具、风格设定 → `skills/asset-art-director/SKILL.md` | 设定方案或图像提示词；不因导航自动扩图 | 用户角色/风格/参考图 |
| 分镜线稿 | 分镜网格、动作分解图、情节板 → `skills/storyboard-lineart/SKILL.md` | 线稿分镜方案或提示词 | 分镜/剧本/locator 设定 |
| Galgame/视觉小说（`galgame`） | 分支叙事、角色对话、场景与配图 → `skills/galgame-director/SKILL.md` | 故事/分支/对白/视觉方案 | 设定集、大纲、分支需求 |
| 动作/打斗/VFX 专项 | AI 按[阶段执行卡](skills/intent-router/SKILL.md#阶段执行卡)判断谁主导时间轴 | 动作和视效设计 | 武打、视效分别选读 |
| 配音与音效 | 所属路线导演 → [声音设计](skills/drama-director/references/audio-direction.md) | 声音方案，按授权生产 | 原声、台词、环境及事件 |
| 技术专项 | 自带 ComfyUI 工作流分析与适配、已有分镜分段 → [阶段执行卡](skills/intent-router/SKILL.md#阶段执行卡) | 接口事实、映射或分段 | 实际工作流、镜头表与引擎约束 |
| 成片审查与修复 | [审核政策](REVIEW_POLICY.md)与原路线导演 | 问题定位，按委托返修 | 成片、交付约束及原稿 |
| 通用 H3 提示词 | 已有明确镜头/参考/声音后写原生提示词 → `skills/h3-multimodal-prompt/SKILL.md` | 原生 H3 提示词 | 导演母稿、参考图/视频、Audio |
| 学习与反推 | 从参考视频/优秀片段提取方法 → `skills/video-reverse/SKILL.md` | 反推报告或方法笔记 | 实际参考视频与抽帧证据 |

## 阶段与退出边界

1. **发现/定方向**：读用户材料与现有工程，识别实际需求、输入缺口与可延展方向；不因缺工程停在空白追问。可提出创意机会，但不擅自生成或扩图。
2. **设计与分镜**：导演用自然语言确定整片结构、镜头职责、动作/摄影/声音取舍；按当前阶段读对应 business Skill 与按需知识，不跨路线加载无关长文。
3. **提示词**：把导演决定写成 H3 可执行的原生提示词；结构与参考绑定按提示词 Skill；不以模板句替代导演判断。
4. **工程准备/生成**：需要真实生成时，由公共 CLI 做确定性准备：`capability render-plan --project P`、`project.manifest` 与 `task` 流程；外部 ComfyUI/Tela 接入按 [使用教程](USAGE.md) 与对应配置文档。
5. **验收**：按 [审核政策](REVIEW_POLICY.md) 做实际成片审查；未观看/未听取的部分标注未验证，不能把提案、提示词或工程 PASS 当成片验收。

## 工具与知识入口

- 阅读路径以 [阅读合同](core/quality/route-reading-contract.json) 为准：`task next P --json --section sources` 给出当前阶段来源；长文按需读取。
- 创意问题先 `knowledge search --semantic "<完整问题>"` 或按 `knowledge browse` 查找；精确术语用 `knowledge search`；能力事实用 `capability list`。
- [知识使用协议](references/agent-knowledge-use-protocol.md) 说明四态、L1/L2/L3 与按需读取；[导演主权](core/quality/director-sovereignty.md) 说明导演与工程的权限边界。
- 配置、安装、排障：`SKILL_OPERATIONS.md`、`USAGE.md`、`TELA_SETUP_GUIDE.md`、`COMFYUI_SETUP_GUIDE.md`、`TROUBLESHOOTING.md`。这些是操作参考，不被默认加载进创作上下文。
