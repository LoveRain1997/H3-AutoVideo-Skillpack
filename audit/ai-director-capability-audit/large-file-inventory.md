# large-file-inventory —— 大文件盘点

**口径**：仓库内非 git、非 node_modules/.venv/__pycache__ 文件，按字节倒序。大文件不等于应拆分——只有**知识/规范文本**才进入拆分评估；二进制产物（wav/mp4/exe/png/log）不是知识库。

## TOP 文件（>1MB，节选）

| 大小 | 文件 | 类型 | 是否知识源 |
|---:|---|---|---|
| 17.5 MB | `tools/intro-video-vf/audio/mix.wav` | 音频产物 | 否 |
| 8.2 MB | `dist/H3AutoVideo.exe` | 打包产物 | 否 |
| 7.8 MB | `dist/build/H3AutoVideo/H3AutoVideo.pkg` | 打包产物 | 否 |
| 5.2 MB | `tools/intro-video-vf/out/final.mp4` | 视频产物 | 否 |
| 4.3/4.0 MB | `tools/intro-video-vf/audio/vo.wav` / `music.wav` | 音频产物 | 否 |
| 2.8/1.8 MB | `.tela-work/out/*.png` | 临时渲染 | 否 |
| 2.1 MB | `tests/fixtures/ai-driven/music_120bpm.wav` | 测试夹具 | 否 |
| 1.7 MB | `runner/run.log` | 运行日志 | 否 |
| 636 KB | `references/source-library/dance-motion-chain-h3-Rev1.14.md` | **知识源（动作库）** | **是** |
| 126 KB | `PACKAGE_MANIFEST.json` | 包清单（生成物） | 否 |

## 拆分评估

- 唯一需要评估的“过大知识源”是 Rev.1.14 动作库（5609 行 / 650,773 字节）。
- 按第二份核对文档与本轮裁决：**不物理拆分**。`dance-quality-system/build_catalogs.py` 已从原文生成 7 个可检索目录（motion 112 / k 324 / hero 33 / camera 73 / shot 19 / transition 23 / routine 98），原文保持 canonical，行号/引句溯源与 reading-receipt 依赖当前文件形态。拆分的代价（破坏溯源合同）大于收益（上下文占用），除非后续实测证明上下文成为瓶颈。
- 临时产物（`.tela-work`、`dist`、`runner/run.log`、intro-video-vf）不属于 Skill 知识，升级不应触碰。
- Skill 正文中的旧硬编码大小/行数已删（dance-choreography/SKILL.md），改为以 `reading-receipt.json` 的动态事实为准。
