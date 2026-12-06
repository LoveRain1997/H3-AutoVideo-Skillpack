# QA Repo Baseline（Phase A）

- 日期：2026-12-06（Asia/Shanghai）
- HEAD：`d9f8922241c71cdeb27ef8b7c9dc145b7eda1bf0`（`d9f8922` enable_continue_chain: SaveVideo contract fix; bases drop preview node）
- 工作树：干净（main 与 origin/main 一致后切出审计分支）
- 审计分支：`qa/workspace-e2e-20261206`
- PACKAGE_MANIFEST.json：版本标记 `Rev0.4-p0.3`，文件数 262

## 基线发现

| ID | 发现 | 严重度 | 归类 |
|---|---|---|---|
| F-A1 | PACKAGE_MANIFEST 版本标记 `Rev0.4-p0.3`，而 KNOWLEDGE_CHANGELOG 已到 p0.12——字节同步时未更新版本串 | P2 | ARTIFACT_CONTRACT |
| F-A2 | 测试基线 104 个用例，3 个既有失败（build template ×2 + dance-gate ×1），属此前已提交代码，与本轮改动无关 | 记录 | TEST_INFRASTRUCTURE（既有） |

## 本会话实测证据（供 Phase E 修复参考，均为真实运行结论）

1. `ref_video_audios.*` 是 Ref2VA 的第三族参考槽（视频+音频成对）；只摘 `ref_videos`/`ref_audios` 两族会留下悬空引用（ComfyUI KeyError '154'，HTTP 400）。
2. 摘除 ref 输入后必须检查节点本体是否成为孤儿（LoadVideo/LoadAudio 仍会执行并因文件缺失炸段）。
3. `comfy_input_dir` 是运行实例属性：comfycache 实例的 input 目录 ≠ Comfy-Desktop 共享输入目录；照抄旧任务值会导致 Runner 暂存后 ComfyUI 读不到。
4. Runner 自建 .venv 后 re-exec 在后台 pwsh 环境下必崩（现象：日志止于「切换到项目 .venv 解释器」）；用 `.venv\Scripts\python.exe` 直启可规避。
5. `enable_continue_chain` 的 SaveVideo 契约修复（叶子优先级/reach 感知 disable/format=None）已在双底稿实测验证；VHS→CreateVideo+SaveVideo 图内替换后舞蹈/短剧续接变体均合规。
6. 两张底稿的 ModelPreviewOverrideKJ 移除后 model 链直连验证通过（BasicGuider.model ← Sage patch）。
