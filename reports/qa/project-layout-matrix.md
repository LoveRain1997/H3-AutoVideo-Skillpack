# QA Project Layout Matrix（Phase B）

命名：`YYYYMMDD_<mode>_<slug>_vNN`（mode ∈ dance/drama/motion_transfer/galgame/image_only；slug 小写 ASCII；同名递增 vNN，不覆盖）。

## 目录骨架与模式裁剪

```
<PROJECT_ROOT>/
├── project.manifest.json     # 全模式必有
├── inputs/{images,audio,video,documents}/   # 用户输入只读快照/登记
├── reference/                # 已确认参考
├── task/                     # 机器可读分析/映射/计划
├── prompts/                  # dance/drama/motion_transfer 需要
├── reports/  assets/  segments/  output/  runs/
└── saves/                    # galgame 专属
```

| 模式 | 必有产物 | 不允许 |
|---|---|---|
| dance | task/reference-map.json、knowledge_trace.json、choreography.json、camera-plan.json、segment-plan.json、prompt_audit.json、prompts/ | 设计期建 Runner project.json |
| drama | 原文账本、task/director_plan.json、task/drama_score.json、prompts/ | 同上 |
| motion_transfer | task/video_forensics.json、choreography_breakdown.json、reference-map.json、segment_plan.json、prompts/ | 同上 |
| galgame | galgame.json、galgame_launcher.py、assets/、saves/、.galgame_assets_state.json | 视频 Runner project.json / run_all.py |
| image_only | 图片分析 + 可选 reference map | 视频 project.json / prompts 段 / galgame 文件 |

出片时（dance/drama/motion_transfer）按 PROJECT_SCAFFOLD §2 追加完整视频工程骨架（task/build.py、build-config.json、run_all.py、启动三件套等）。

## 沿用/导入判定

manifest 存在 → 读 project_id/mode/status/最近产物 → 沿用；无 manifest：
- project.json + run_all.py → 旧版视频工程（摘要后问导入/新建）
- galgame.json → Galgame 项目沿用
- 仅 prompts/ → 最小骨架（同上问）
mode 与内容冲突 → 阻断；同名目录 → 版本递增；路径不存在/不可写/指向文件 → 明确报错。

## 共享输入纪律

ComfyUI input/ 是运行时交接目录：仅执行期由 Runner 放置必须上传的文件；项目产物（prompts/reports/assets/segments/output）禁止写入任何共享输入目录；恢复只认 project.manifest.json + 固定目录。
