# 参考工作流库（自动提取）

> 来源：`D:\Users\Administrator\StudioProjects\neko-workbench\workflows`，共 30 份。只读提取，不改参考库。
> 重跑：`python tools/absorb_reference_workflows.py --root <目录> --out ... --md ...`

| 工作流 | 族 | 底模 | 采样 | 画幅 / 帧数 | 视频加载 | 迁移建议 |
|---|---|---|---|---|---|---|
| `01_MOSS_8G_口碑提速版\01_MOSS_8G_高清画质+高速.json` | moss | moss_image_sft_int8_convrot.safetensors | 4步 | 2.0 MP | — | cf_only |
| `01_MOSS_8G_口碑提速版\02_MOSS_8G_极致画质+低速.json` | moss | moss_image_sft_int8_convrot.safetensors | 40步 | 2.0 MP | — | cf_only |
| `02_MOSS_6G_极限降压救砖版\01_MOSS_UltraLow_6G_救砖版.json` | moss | moss_image_sft_int8_convrot.safetensors | 4步 | 1.0 MP | — | cf_only |
| `05_MiniMaxH3_8G_双图编辑极速版\01_H3双图编辑_全自动看图版.json` | h3 | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 | 1024×1024 / 5f | — | direct |
| `05_MiniMaxH3_8G_双图编辑极速版\02_H3双图编辑_极简手写词版.json` | h3 | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 | 1024×1024 / 5f | — | direct |
| `06_MiniMaxH3_8G_视频稳跑与联动版\01_MiniMaxH3_8G_视频稳跑救砖版.json` | h3 | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 / shift 12.0 | 832×480 / 73f | — | hybrid |
| `06_MiniMaxH3_8G_视频稳跑与联动版\02_MOSS首帧联动H3_完全体.json` | mixed | moss_image_sft_int8_convrot.safetensors、minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 / shift 12.0 | 832×480 / 73f | — | cf_only |
| `06_MiniMaxH3_8G_视频稳跑与联动版\03_MiniMaxH3_8G_首尾帧导入图生视频.json` | h3 | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 / shift 12.0 | 832×480 / 73f | — | hybrid |
| `07_Krea2_8G_概念原画与BA画风极速版\01_Krea2_Turbo_8G_纯原画极速版.json` | krea | krea2_turbo_int8_convrot.safetensors | 8步 | — | — | cf_only |
| `07_Krea2_8G_概念原画与BA画风极速版\02_Krea2_Turbo_8G_BA二次元画风版.json` | krea | krea2_turbo_int8_convrot.safetensors | 8步 | — | — | cf_only |
| `07_Krea2_8G_概念原画与BA画风极速版\03_Krea2_Turbo_8G_万能参考图吸画风版.json` | krea | krea2_turbo_int8_convrot.safetensors | 8步 | — | — | cf_only |
| `08_Krea2_MOSS_8G_像素域接力真4K\01_Krea2_MOSS_8G_一键真4K完全体.json` | krea | krea2_turbo_int8_convrot.safetensors、MiaoMiao Harem _MOSS_1.1_INT8.safetensors | 8步 | — | — | cf_only |
| `08_Krea2_MOSS_8G_像素域接力真4K\02_本地图片导入_MOSS_8G_87秒万能真4K精修版.json` | moss | MiaoMiao Harem _MOSS_1.1_INT8.safetensors | None步 | — | — | cf_only |
| `08_Krea2_MOSS_8G_像素域接力真4K\03_本地图片导入_SeedVR2_7B_8G纯像素真4K超分版.json` | other | — | None步 | — | — | cf_only |
| `09_MiniMaxH3_8G_视频换人与换背景\01_MiniMaxH3_8G_参考图视频换人与换背景.json` | h3 | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 / shift 12.0 | 672×384 / 73f | 73f / skip 0 / 每 1 取 1 | direct |
| `09_MiniMaxH3_8G_视频换人与换背景\02_MiniMaxH3_8G_纯文字视频换人与换背景.json` | h3 | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | 8步 / shift 12.0 | 672×384 / 73f | 73f / skip 0 / 每 1 取 1 | direct |
| `10_Krea2_原生SeedVR2_8G百秒真4K\01_Krea2_原生SeedVR2_8G百秒真4K一键直出.json` | krea | krea2_turbo_int8_convrot.safetensors、seedvr2_7b_int8_convrot.safetensors | 1步 | 2.0 MP | — | cf_only |
| `10_Krea2_原生SeedVR2_8G百秒真4K\02_本地图片导入_原生SeedVR2_7B_8G极速真4K超分.json` | upscale | seedvr2_7b_int8_convrot.safetensors | 1步 | — | — | cf_only |
| `10_Krea2_原生SeedVR2_8G百秒真4K\03_Krea2吸画风_联动原生SeedVR2_8G真4K完全体.json` | krea | krea2_turbo_int8_convrot.safetensors、seedvr2_7b_int8_convrot.safetensors | 1步 | 1.5 MP | — | cf_only |
| `11_Krea2_原生双阶段精修_3D手办与光影真4K\01_Krea2_原生双阶段精修_PVC手办与3D质感_真4K直出.json` | krea | krea2_turbo_int8_convrot.safetensors、seedvr2_7b_int8_convrot.safetensors | 3步 | 1.0 MP | — | cf_only |
| `11_Krea2_原生双阶段精修_3D手办与光影真4K\02_Krea2_原生双阶段精修_2.5D逆光树影与光影质感_真4K直出.json` | krea | krea2_turbo_int8_convrot.safetensors、seedvr2_7b_int8_convrot.safetensors | 3步 | 1.0 MP | — | cf_only |
| `13_Krea2_8G_3D人偶与深度控姿_真4K全能版\01_Krea2_8G_参考图深度控姿_DepthControlNet_原生SeedVR2超分版.json` | krea | krea2_turbo_int8_convrot.safetensors、seedvr2_7b_int8_convrot.safetensors | 1步 | 1.0 MP | — | cf_only |
| `13_Krea2_8G_3D人偶与深度控姿_真4K全能版\02_Krea2_8G_3D人偶手调动作_Jakkanna联动Depth控姿版.json` | krea | krea2_turbo_int8_convrot.safetensors | 8步 | 1.0 MP | — | cf_only |
| `13_Krea2_8G_3D人偶与深度控姿_真4K全能版\03_Krea2_8G_自然语言文生DWPose标准骨架图.json` | krea | krea2_turbo_int8_convrot.safetensors | 8步 | 1.0 MP | — | cf_only |
| `13_Krea2_8G_3D人偶与深度控姿_真4K全能版\可选实验分包_Pose骨架控制_OstrisEdit\04_实验分支_Krea2_Pose骨架控姿_OstrisEdit_低权调优版.json` | krea | krea2_turbo_int8_convrot.safetensors | 10步 | — | — | cf_only |
| `额外01_MOSS_8G_特调模型与8步LoRA专版\01_MOSS_特调底模+8步DMD2极速版.json` | moss | Dirty-MossV2.safetensors | 8步 | 2.0 MP | — | cf_only |
| `额外01_MOSS_8G_特调模型与8步LoRA专版\02_MOSS_官方INT8底模+8步特调LoRA版.json` | moss | moss_image_sft_int8_convrot.safetensors | 8步 | 2.0 MP | — | cf_only |
| `额外02_MOSS_8G_MiaoMiao双特调底模专版\01_MiaoMiao_Harem_1.1_二次元特调_4步与32步.json` | moss | MiaoMiao Harem _MOSS_1.1_INT8.safetensors | 4步 | 2.0 MP | — | cf_only |
| `额外02_MOSS_8G_MiaoMiao双特调底模专版\02_MiaoMiao_RealSkin_1.0_写实肤质_4步与32步.json` | moss | MiaoMiao RealSkin MOSS SFT 1.0 INT8.safetensors | 4步 | 2.0 MP | — | cf_only |
| `额外02_MOSS_8G_MiaoMiao双特调底模专版\03_MiaoMiao_双底模_40步Spectrum极致画质.json` | moss | MiaoMiao RealSkin MOSS SFT 1.0 INT8.safetensors | 40步 | 2.0 MP | — | cf_only |

## H3 一族的逐条取值（动作迁移/参考视频的关键参数）

| 工作流 | 底模 | LoRA | 步数 / shift | 画幅 / 帧 | 参考槽（图/视频/音） | 视频加载 | 迁移 |
|---|---|---|---|---|---|---|---|
| `01_H3双图编辑_全自动看图版.json` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 | 1024×1024 / 5f | 4 / 2 / 3 | — | direct |
| `02_H3双图编辑_极简手写词版.json` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 | 1024×1024 / 5f | 4 / 2 / 3 | — | direct |
| `01_MiniMaxH3_8G_视频稳跑救砖版.json` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 / 12.0 | 832×480 / 73f | 0 / 0 / 0 | — | hybrid |
| `02_MOSS首帧联动H3_完全体.json` | moss_image_sft_int8_convrot.safetensors、minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | moss_image_sft_4_steps_lora_v2_600_avg_rank_72_bf16.safetensors@1.0、pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 / 12.0 | 832×480 / 73f | 0 / 0 / 0 | — | cf_only |
| `03_MiniMaxH3_8G_首尾帧导入图生视频.json` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 / 12.0 | 832×480 / 73f | 0 / 0 / 0 | — | hybrid |
| `01_MiniMaxH3_8G_参考图视频换人与换背景.json` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 / 12.0 | 672×384 / 73f | 2 / 1 / 0 | 73f / skip 0 / 每 1 取 1 / 24fps | direct |
| `02_MiniMaxH3_8G_纯文字视频换人与换背景.json` | minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors | pika_h3_flex_turbo_8step_hd_ref2va.safetensors@1.0 | 8步 / 12.0 | 672×384 / 73f | 2 / 1 / 0 | 73f / skip 0 / 每 1 取 1 / 24fps | direct |

## 关键要点

- **视频加载参数是动作迁移的唯一事实来源**：`force_rate=24`、`custom_width/height`、`frame_load_cap`（帧数=秒数×24）、`skip_first_frames`、`select_every_nth`。ComfyUI 靠 `VHS_LoadVideo` 在加载阶段就归一；Tela 没有这些参数，必须由 Runner 用 ffmpeg 先做同样的归一。
- **H3 一族的迁移建议**：只有 Ref2VA 一条链 → `direct`（可直接换 Tela 模板）；后面挂插帧/超分/控姿 → `hybrid`（需要 Hybrid 执行器）。
- **非 H3 一族**（MOSS / Krea 生图、SeedVR2 超分）→ `cf_only`，Tela 没有对应能力。
- **参考视频策略（两引擎一致）**：默认只允许 1 条，单条 ≤10 s（翻拍直传与动作迁移统一，独立切片、24 fps）；多条直接报错（选一条或拆段），显式 `guide_mode=concat` 且合计 ≤10 s 才拼成一条；`slots` 才分槽（吃显存，需显式开）。超 10 s 不自动截断。
- **音频**：`audio_input_slots` + `audio_link` 接独立音频，`guide_audio_link` 接引导视频自带音轨；没音频时对应链必须摘掉，不能留空槽。
