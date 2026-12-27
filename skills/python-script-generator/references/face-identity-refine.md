# 小脸身份漂移：CF 修脸备用路线（comfyui-h3-facerefine）

> 状态：备用手段，流程已登记，**未在本包做真实出片验证（UNVERIFIED）**。默认路线不因身份漂移自动切换到本路线；须由用户授权后，对已生成的具体片段做脸部局部返修。本路线仍是 ComfyUI 节点链路，不改变工程引擎锁。

## 何时使用

只处理 **ComfyUI 已生成片段的脸部局部返修**：全身/远景参考图里脸占比很小，源片段在中近景出现脸被重绘、脸型/眼窝/鼻梁/发型漂移，且以下低成本修正已经做完仍不达标：

1. 只把身份图放进单个参考槽，线稿/分镜预览/其他图不混进 `ref_images`；
2. 提示词脸部零文字描写，只引用身份参考图；人物锚点只写图中可见的非五官特征（发型发色、发饰、服装、配饰、体型）；
3. 参考图没有被 `match` 之类的策略缩小，实际传给模型的参考图与用户确认的原图哈希一致；
4. 确认不是参考图传错、槽位串图、提示词竞争描述或多人未指定主体。

不适用：参考图本身错误；整段画面风格/动作/镜头需要重做；脸和发型、服装、身体一起被重绘到超出脸区返修范围；Tela 工程（本节点仅支持 ComfyUI）。修脸不能替代源生成端的参考绑定和提示词修复，也不能把错误人物改成正确人物——它仍以正确的身份参考图为准。

## 前置条件

### 插件 / 自定义节点（缺哪个补哪个，装完重启 ComfyUI）

推荐用 ComfyUI Manager 搜索安装；手动安装进 `ComfyUI/custom_nodes/`，`git clone` 对应地址后重启。

| 插件 / 节点包 | 提供的能力 | 下载地址 |
|---|---|---|
| `comfyui-h3-facerefine`（必需） | 修脸核心节点：`H3 Load Video + Face Select` / `H3 Face Track + Crop` / `H3 Face Stitch Back` / `H3 Inject Video Latent (img2img)` / `H3 Per-Frame Denoise` | https://github.com/Carasibana/ComfyUI-H3-FaceRefine |
| `ComfyUI-VideoHelperSuite`（模板依赖） | `VHS_LoadVideoPath` / `VHS_VideoCombine` | https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite |
| `ComfyUI-Impact-Pack`（模板依赖） | 注册 `ultralytics_bbox` / `ultralytics` 模型目录；可选提供 `SAMLoader` | https://github.com/ltdrdata/ComfyUI-Impact-Pack |
| `MiniMaxH3NativeAudioLock`（模板 lipsync 依赖） | 位于仓库内 `custom_nodes/ComfyUI-H3-NativeAudioLock`，复制到本机 `custom_nodes/`；缺失时模板不能直接运行，需安装或改用经适配验证的等价音频锁节点 | https://github.com/Shrek3OnVH5/MiniMax-H3-NativeAudio-MusicVideo-Workflow |
| `ComfyUI-GGUF`（可选） | 仅模板 GGUF 加载分支启用时需要 | https://github.com/city96/ComfyUI-GGUF |

### 模型 / 检测器（缺哪个补哪个）

**国内加速**：把 `huggingface.co` 换成 `hf-mirror.com`；大文件用支持断点续传的下载工具。

| 模型 | 放到哪个目录 | 下载地址 |
|---|---|---|
| 人脸检测 `face_yolov8m.pt`（必需） | `models/ultralytics/bbox/` | https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov8m.pt |
| 人物分割 `person_yolov8m-seg.pt`（可选，作 `fallback_detector`） | `models/ultralytics/segm/` | https://huggingface.co/Bingsu/adetailer/resolve/main/person_yolov8m-seg.pt |
| anime face 检测模型（可选，插画/半二次元参考换用） | `models/ultralytics/bbox/` | https://huggingface.co/deepghs/anime_face_detection/tree/main |
| SAM `sam_vit_b_01ec64.pth`（可选；模板中相关节点默认 muted） | `models/sams/` | https://github.com/facebookresearch/segment-anything#model-checkpoints |

- 缺失检测模型时节点无法运行；缺失插件时先按上表补链接给用户确认，再本地安装，不自动下载/安装，不引入在线服务。
- 模型与源片段保持一致：H3 主模型、VAE、text encoder、Turbo LoRA 与步数匹配。模板里的模型名只是示例，打开后按本机实际文件重新选择，不换另一套模型。
- 输入：待返修的单段/单镜头片段（建议 15 秒内，按源段裁出）、与源片段相同的身份参考图、源片段使用的提示词（若原提示词有脸部文字描写，先在源项目修复）。

## 执行流程

1. **先排低成本问题**：核对源工程参考图哈希、参考槽位、提示词和预检证据，确认不是传错图/线稿混入/脸部文字描写后再进入修脸；不得用修脸掩盖输入错误。
2. **选模板**：节点包自带两个 UI 模板，优先从 ComfyUI Workflow → Browse Templates 打开，或读包内 `example_workflows/`：
   - `H3 Face Refine Manual Select`：手动选脸模板，适合舞蹈、转身、多人或有硬切的片段；先用 `Pick faces` 逐镜头选正确人物，主体不在该镜头时选 `not in this shot`。
   - `H3 Face Refine Auto Select`：按规则选脸（模板默认 `largest_face`），适合单人、主体稳定的片段；有硬切时设 `cut_detection = auto (pyscenedetect)`。
3. **填输入**：Ref 1 填源片段的身份参考图（不是线稿、不是分镜图）；可选 Ref 2 只在确有第二套服装/外观参考时使用；Prompt 填源片段提示词；视频指向待返修片段。保持源片段音轨作为输出音轨，若使用独立人声轨做 lipsync，交付音轨仍用原音频。
4. **参数起点**（模板已有值优先，按实际片段微调）：
   - `crop_factor` 2.5（2.0–3.0），`canvas_mode` `auto_capped_768` 或手动 768×768；不要为了贴回原片而擅自缩小源身份参考图；
   - `denoise` 模板起点 0.40；`H3 Per-Frame Denoise` 的 `denoise_multiplier_small_face` 1.0、`denoise_multiplier_large_face` 0.35；强改脸型/五官时不要只猛加 denoise，先看跟踪与贴合；
   - `H3 Face Stitch Back` 默认 `paste_region=face_only`、`feather≈24`（启用 SAM 时改 4–8）；不要用 `full_crop` 把头发、肩和背景整块贴回；
   - 有硬切时两处相关节点都开 `cut_detection = auto (pyscenedetect)`，核对检测出的镜头数是否合理；没有硬切时不强行开启。
5. **先看跟踪，再跑采样**：先只输出 `preview` / `report`（或降低负载试跑），检查报告里的 `lost:`、`dropout runs` 与 `magnification < 1.0x`；红框/丢脸帧应保持原像素淡出，不应把别人的脸当主体。确认跟踪后再跑完整采样。
6. **单段试点**：先用一个 5–8 秒或单个源段的小片段验证，不直接全片。验收看：脸部框不跳人，脸型/五官回到参考图，接缝无矩形补丁或明显颜色差，发饰/发型/服装/背景保持原片段，音画同步，帧数与时长一致。失败时先检查选脸、检测模型、参考图和 `crop_factor`/`denoise`，不要用无限堆参数硬修。
7. **回填与记录**：修好的片段先写入独立候选路径（放在项目已有 `runs/` 下或源段旁边并保留原片段），不覆盖源文件；经用户确认后，按项目现有合并/后处理入口替换目标段并重跑合并，再按原流程做后续升清/补帧。不要把修脸图写回 `project.json` 的源生成 `video_workflow` 或改动引擎锁，不新建平行工程或第二套配置。在现有 `creative_decisions` 或运行日志中记录：输入片段哈希、参考图哈希、模板名、关键参数、输出文件与哈希、验收结论。

## 边界

- 本路线是**后期局部返修**，执行时只使用本机 ComfyUI 与本地文件；模型/插件下载仅作为前置准备链接，由用户确认后本地安装；不包含上传素材、在线生图或在线 API 环节，不换引擎，不自动批量套用。
- 只贴回脸区；如果发型、服装、身体动作或背景也漂移，回到源生成端的参考图、提示词和镜头设计修复。
- 修脸完成后再做 Topaz Starlight 等超分/补帧；不要反过来对超分后的成片再修脸。
- 脚本不自动检测该不该用修脸，也不自动执行修脸；是否进入此备用路线由主窗口在用户授权范围内判断。