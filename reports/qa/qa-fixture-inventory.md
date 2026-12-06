# QA Fixture Inventory（Phase A）

存在 69 / 缺失 5（缺失项见文末）。扫描日期 2026-12-06，HEAD d9f8922。

## 分级定义

REAL_REPO_ASSET = 仓库真实存在且工具可读的真实素材；STRUCTURAL_EXAMPLE = 结构/契约样例；PLACEHOLDER = 占位；SYNTHETIC_FIXTURE = 测试自造（须标 synthetic）；LIVE_ENVIRONMENT = 本机运行环境。

## 重点资源

| 路径 | 分级 | 大小 | SHA-256(前16) | 可用于 | 不得声称 |
|---|---|---|---|---|---|
| references/source-library/dance-motion-chain-h3-Rev1.14.md | REAL_REPO_ASSET | 642539B | 44b8c86e80d73432 | Dance 动作来源检索与条目溯源 | 摘要不得冒充已读完整条目 |
| tools/intro-video-vf/audio/music.wav | REAL_REPO_ASSET | 4125158B | e3233db5439a1a0d | 音频探测/切分回归 | 未听审不得称舞蹈歌曲评测素材 |
| tools/intro-video-vf/audio/vo.wav | REAL_REPO_ASSET | 4451564B | acbdc19ccc7215d7 | 音频探测 | 同上 |
| tools/intro-video-vf/audio/mix.wav | REAL_REPO_ASSET | 17959782B | 56c87ced87bdc666 | 混音时间线回归 | 同上 |
| tools/intro-video-vf/audio/vo_timeline.json | STRUCTURAL_EXAMPLE | 1941B | 8d10a2411d73a838 | 字幕同步回归 | 非真实歌词评测集 |
| docs/intro.mp4 | REAL_REPO_ASSET | 5310769B | c9449fc20547719c | 视频元数据/抽帧/MT 能力门控 | 未检查前不得称舞蹈/动作迁移基准 |
| docs/subs.srt | STRUCTURAL_EXAMPLE | 1221B | b834145898e6874c | 字幕时间轴 | 同上 |
| templates/dance-default-workflow/工作流-ui.json | STRUCTURAL_EXAMPLE | 118284B | ff3e5831323de5e2 | Dance UI→API 转换/解析测试 | UI 不可直接提交 /prompt |
| templates/drama-default-workflow/工作流-ui.json | STRUCTURAL_EXAMPLE | 103660B | 0f6ff2aeea91dd93 | Drama UI→API 转换 | 同上 |
| templates/qwen21-image/qwen21-图生图-ui.json | STRUCTURAL_EXAMPLE | 72776B | f80969d0fad6fe95 | 图片工作流转换 | 不证明本机模型/插件安装正确 |
| examples/drama/director-plan.example.json | STRUCTURAL_EXAMPLE | 19491B | 523322986a82f0c8 | Drama validator/评分回归 | 示例 ≠ 真实用户剧本结果 |
| examples/drama/project.example.json | STRUCTURAL_EXAMPLE | 6727B | 8bcc94e9f74e0c8（以实物为准） | Drama 构建回归 | 同上 |
| examples/drama/image.api.json | PLACEHOLDER | 251B | c4993c24263079c9 | 格式占位核查 | 不是可运行工作流 |
| examples/drama/video.api.json | PLACEHOLDER | 369B | e6f67e551b0ccb2a | 格式占位核查 | 不是可运行工作流 |
| examples/galgame/galgame.json | STRUCTURAL_EXAMPLE | 4903B | 0b0471d30511ae9f | Galgame schema/launcher 测试 | 含模板占位时不得称成品剧情 |
| examples/motion-transfer/project.template.json | PLACEHOLDER | 2741B | 0a36cafaf2135450 | MT 契约模板 | 无真实源视频，不证明反推质量 |
| PACKAGE_MANIFEST.json | STRUCTURAL_EXAMPLE | 24162B | 27fe5fde59901abb | 清单一致性校验 | 版本串陈旧（见 baseline F-A1） |

tools/intro-video-vf/qa/golden/：16 个文件（帧提取/golden frame 对比素材；不得未经检查称为角色参考集）。

## 缺失项（5）

| 路径 | 性质 |
|---|---|
| schemas/project-manifest.schema.json | Phase C 待建（workspace 机制交付物） |
| examples/workspace/project-manifest.example.json | Phase C 待建 |
| tools/project_workspace.py | Phase C 待建（优先复用现有功能） |
| tests/test_project_workspace.py | Phase C/T2 待建 |
| examples/dance/director-plan.example.json | 任务提示词假定存在；待核实是否有文档引用（无引用则记录为任务假设，不算断链） |

## 诚实范围声明

以上音视频素材来自项目介绍视频制作目录，可用于媒体探测、切分、时间轴与帧提取回归；不得宣称是舞蹈表演素材或动作迁移评测集。真实 ComfyUI 模型生成属 LIVE_ENVIRONMENT，未授权不执行。
