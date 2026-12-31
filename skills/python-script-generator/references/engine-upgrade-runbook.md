# 引擎升级与能力回归流程

换 Tela 版本、改模板、改 Runner 之后照这套走。目标是**别让能力悄悄缩水**：老版本能做的事，新版本不能假装还能做，也不能假装不能做。

## 0. 一句话流程

```
下载新版 → 校验哈希 → 解压到新目录 → --version → 起 serve 看 /health
→ 静态审计槽位 → 最小质量矩阵真跑 → 双引擎预检 → 改 execution-policy 的 tela_bin
→ 失败就回退到旧目录（旧版不删）
```

## 1. 升级 Tela

官方发版很密（0.4.x 一天几版），版本号写在 `/health` 的 `version` 里，Runner 靠它决定走哪条路径。

```powershell
# 1) 取最新版与资产
curl.exe -L https://api.github.com/repos/sfumato-ai/tela/releases/latest
#    关注 tag_name 与 tela-windows-x86_64.zip / SHA256SUMS.txt

# 2) 下载 + 校验（哈希必须与 SHA256SUMS 一致）
curl.exe -L -o build\tela-windows-x86_64-<ver>.zip <zip 链接>
curl.exe -L -o build\SHA256SUMS-<ver>.txt <sums 链接>
Get-FileHash build\tela-windows-x86_64-<ver>.zip -Algorithm SHA256

# 3) 解压到独立目录（不要覆盖旧版，回滚靠它）
Expand-Archive -LiteralPath <zip> -DestinationPath build\tela-v<ver>

# 4) 确认
build\tela-v<ver>\bin\tela.exe --version
```

判据：`--version` 输出 `sfumato tela <ver> (abi vN)`；`serve` 起服后 `/health` 返回 `ok:true, ready:true, version:<ver>`。

## 2. 静态审计（不联网，几秒）

```powershell
python tools/engine_smoke_matrix.py --project <工程目录>                 # Tela 视图
python tools/engine_smoke_matrix.py --project <工程目录> --engine comfyui # CF 视图
```

输出：图片 / 视频 / 音频槽数、视频加载节点、以及「CF 有没有接 ref_videos」。
**注意**：CF 的 `ref_videos` 是 autogrow，没连线的槽根本不出现在 `inputs` 里——数出来的是「已接几条」，不是上限 3 条。所以 CF 显示 0 槽 ≠ 工作流不支持，而是没接线。

## 3. 最小质量矩阵（真跑）

```powershell
python tools/engine_smoke_matrix.py --project <工程目录> --run
```

- 固定 `0.1 MP / 1 秒 / 22 帧 / 2 步`，整轮约 1.5–2 分钟；服务没起会自动按 `execution-policy.json` 的 `tela_bin` / `checkpoint` / `quant` 起一个，跑完自己收掉。
- 覆盖：文生图、单图改、双图改；单图视频、双图视频、1/2/3 条 guide、2 guide + 独立音频、续接末帧、guide + `generate` 音轨。
- 产物核验：画布必须等于输出配置推导值（本包矩阵是 224×416），视频帧数必须等于 `22`，该带音轨的段必须有 audio stream。
- 报告：`<工程目录>/.engine-smoke/<时间戳>/report.md`，scratch 工程也留在同目录，可删。

## 4. CF 侧检查清单

CF 没有「一条命令跑矩阵」的等价物，按静态项核对：

1. **工作流有没有接线**：`MiniMaxH3ReferenceToVideo` 的 `ref_videos.ref_video_0..2` 必须由 `VHS_LoadVideo` 之类的加载节点喂 IMAGE 帧序列；只写文件名不行。`ref_videos` 是 autogrow，接线才会出现在 `inputs` 里。
2. **加载参数对齐**：`force_rate=24`、`custom_width/height`= 本段画布、`frame_load_cap`= 本段帧数（17k+5）、`skip_first_frames`= 段起点、`select_every_nth`= 降帧步长。Runner 的 `video_input_slots` 支持 `rate_field / width_field / height_field / cap_field` 自动写这五项，不必手改每个工作流。
3. **空槽必须摘链**：`ref_videos` 一旦接线，节点就会被执行；`video=""` 会直接报 `input could not be loaded with cv`。`guide_link: {node, field: "ref_videos.ref_video_{i}"}` 让 Runner 只接本段真有的 guide，没素材的槽自动 `pop`。构建期 `prepare_workflows` 只在工程/段声明了 `source_video` / `video_ref` / `video_refs` / `guide_video` 时才自动补参考视频槽；仅有 `source_start/end` 的纯参考图翻拍不会补空槽。预检遇到空 `VHS_LoadVideo → ref_videos` 接线且没有可注入视频源时直接报 `E_EMPTY_VIDEO_SLOT`。
4. **两张图不能按顺序灌**：段的 `ref_files` 顺序会变，多图用 `image_input_slots: [{node, field, match}]`，`match` 写**完整文件名**（`C01_anchor.png`）——子串匹配会把 `SC01_anchor.png` 错认成 `C01_anchor.png`。
5. **续接要分工作流**：CF 的续接是 `VHS_LoadVideo → GetImageRangeFromBatch(-1,N) → ImageAddNoise → MiniMaxH3AddGuide.image`，再让 `BasicGuider.conditioning ← AddGuide`。带 AddGuide 的 `workflow_cont.api.json` 必须单独存在，段级 `video_workflow` 指过去，`video_map` 里写 `video_input` 指向 `VHS_LoadVideo` 的视频输入。
6. **音频槽**：guide 自带音轨 → 连到 `ref_video_audios.ref_video_audio_0`（VHS 的 AUDIO 输出，索引 2）；独立音频 → `LoadAudio` → `ref_audios.ref_audio_0`。两条都按「本段真有音频才接线」处理（`audio_input_slots` + `audio_link` + `guide_audio_link`），空 `LoadAudio` / 空音轨一接就报错。注意 `TrimAudioDuration` 的 `start_index` 不能大于音频时长——0.9 秒的测试段会被 1 秒起点直接判错，属于参数问题不是接线问题。
7. **单条 10 秒上限**：`guide_frames()` 把参考截到 5+17k 网格的 226 帧（约 9.42 s）；单条参考视频硬上限 10 秒（翻拍直传与动作迁移统一）。CF 侧不再原样复制，统一走 `prepare_guide`（24fps / 本段画布 / 帧数），多段先拼一条。
8. **默认单 guide**：`guide_mode` 缺省 `single`：配了多个 `video_refs` 直接报错（不拼接、不静默丢弃）；`concat` 是显式选项，合计 ≤10 s 才允许拼；`slots` 才分槽，超过 1 条直接报错（多条 guide 各自进 conditioning + VAE，会爆显存）。

真跑最小验证（中性素材，别拿业务工程试）：
- 单段无引导 → 双图/三图段 → 2 条 guide → 续接段，各 0.1 MP / 17k+5 帧 / 2 步。
- 提交后从 `/history/<prompt_id>` 读实际 prompt：确认 `LoadImage.image` 是期望的角色图、`VHS_LoadVideo.video` 是期望的 guide、`ref_videos` 只挂了有素材的槽。
- 产物用 `ffprobe` 核 `width/height/nb_frames`（CF 的 ResolutionSelector 会按 `multiple` 取整，0.1 MP 9:16 实测 256×416）。

## 5. 落地：把新版本写进工程

- `execution-policy.json`：`tela_bin` 指向新目录（旧目录保留，回滚只改这一行）。
- `project.tela.json`：`capabilities.guide_videos` 与模板槽数一致（本包模板 `ref_video_0..3` → 4）。
- 工程里的 `run_all.py` 是拷贝，改完 Runner 要同步一份，否则能力清单文案与行为还是旧的。
- 重新跑 `--check` 核对终端打印的输出配置摘要（不写 `workflow-capability.md`）；完整能力事实走 `h3av capability context --project P`。

## 6. 经验（都是踩过的）

1. **能力按版本号判定，别写死**。0.4.31 的 `request accepts at most one guide video` 到 0.4.36 就没了；写死「Tela 只能 1 条」会白丢能力。
2. **autogrow 槽位没连线就不在 `inputs` 里**。判断 CF 能不能做动作迁移，要数「已接几条」，不能按「有没有 `ref_videos` 这个键」。
3. **多 guide + `audio=forced` 必须另给独立音频**（0.5.4 服务端会拒：`forced audio with multiple guide videos requires an explicit standalone audio file`）。Runner 现在提交前就拦。
4. **归一只能对最终结果裁帧**。逐段 `-frames:v` 会让每段都留满帧，拼起来翻倍（实测 72 → 146 帧）。
5. **Tela 没有 `image` 子命令**（0.5.x 只剩 `render/refmod/serve/doctor/quantize`）；出图是 `render -o x.png`，走 HTTP 时仍是 `/v1/images/generations` 与 `/v1/images/edits`。
6. **`--quant` 必须拆成多个参数**，逗号串会被拒；`nvfp4*` 只给 sm_120/121。
7. **不要整文件重排 JSON schema**。一次 `json.dump(indent=2)` 就能把 1000+ 行 diff 弄脏，回滚重做的最小改法才留得下。
8. **仓库里有别人在途未提交的改动**。全量测试失败先看归属，不要顺手回滚别人的文件。
9. **预检与真跑是两件事**。预检只证明参数合法，矩阵才证明端侧真能出片；两者都要。
10. **旧版本目录别删**。回滚就是改 `tela_bin` 一行，比重新下载 600 MB 快得多。
11. **CF 的 autogrow 槽：接了就得能跑**。三个 `VHS_LoadVideo` 全接死，没 guide 的段会拿空路径去解码，报 `could not be loaded with cv`——必须按本段素材数动态接/摘链。
12. **图槽按文件名精确比**。`SC01_anchor.png` 里含 `C01_anchor.png`，子串匹配会把人物锚点灌进场景槽，出片直接串脸。
13. **CF 的模型路径和 Tela 不共享**。`extra_model_paths.yaml` 只指了 `D:/ComfyExe/workbench/models` 时，Tela 用的 `E:/.../ComfyUI/models` 权重对 CF 不可见，`/prompt` 会报 `value_not_in_list`；加一段 `base_path` 再重启即可。
14. **动作迁移只有一个 guide 槽在跑**。只有显式 `guide_mode=concat`（合计 ≤10 s）才会把多段拼成一条接第 1 个 `ref_video_0`；默认多条直接报错；`guide_link` 会把 2/3 槽摘掉。判断有没有动作参考，看第 1 槽的 `VHS_LoadVideo.video`，不要看 `video_refs` 的长度。
15. **参考视频超过 10 秒直接拒绝**。10 s@24 fps = 240 帧；Runner 按 5+17k 网格上限封顶 226 帧（约 9.42 s），不做自动截断（被截掉的动作不会生效，用户却以为迁移成功），预检和 `prepare_guide` 都会报错要求先剪；翻拍直传与动作迁移同一条上限，切片按动作/剪辑点、每 Job ≤10 秒。
16. **`video_input` 分两种语义**：普通动作迁移用 `video_input` 把整段视频给 VHS/Ref2VA；段间真正连续长镜头必须显式 `addguide: true` + `video_input` 把前一段视频送进 AddGuide 链。
17. **工程里的 `run_all.py` 是副本**：与仓库源不一致时启动会打 WARN（源路径可用 `H3_RUNNER_SOURCE` 覆盖）。旧副本会让预检规则、能力口径全是旧的——本轮就出现过「旧副本把两条参考悄悄拼成一条、测试误判通过」。改完 Runner 必须重新同步各工程副本。
18. **矩阵工具带反例才算过**：`tools/engine_smoke_matrix.py --run` 除主矩阵外还跑 N1（多条参考默认被拦）、N2（参考 >10 s 被拦）；反例的判定是「非 0 退出 + 命中预期报错」，主矩阵全绿不代表规则还在。
19. **`mode=motion_transfer` 不是必须绑视频，翻拍也不是只能离线**：纯分析/无直传授权的镜头可以把源视频当离线证据，`source_start/source_end` 只是时间映射；需要直接参考的翻拍/融合和动作迁移，按 Job 填写 `video_ref` 指向工程内 ≤10 秒独立切片（融合先写 `reference_inputs[].clips` 授权）。构建器只在声明外部视频时补 `VHS_LoadVideo` 槽，预检用 `E_EMPTY_VIDEO_SLOT` 阻断空槽接线。任何手改 workflow / 参考图 / 配置后，用 `h3av capability sync --project P --generate-config` 刷新发现和回执再预检，不手改 `project.json`、`capability-execution-receipt.json` 或补哈希绕过过期。

## 7. 双引擎能力对齐表（判断「是否对齐」用这张表）

对齐分两种：**语义对齐**（都能做，实现不同）和**数值对齐**（连槽数/上限都一样）。别把前者当后者。

| 能力 | ComfyUI | Tela 0.5.4 | 是否对齐 |
|---|---|---|---|
| 参考图 | 母板 `ref_images` 9 槽（节点上限） | 模板 `ref_image_0..7` 8 槽 | 语义对齐，数量差 1 |
| 动作/舞蹈引导视频 | 3 槽（`VHS_LoadVideo` → `ref_videos`，Runner 自动接/摘链） | 4 槽（0.4.36+ 单请求多条） | 语义对齐，数量不同 |
| 引导视频加载参数 | 节点参数（`force_rate` / `custom_*` / `frame_load_cap` / `skip_first_frames` / `select_every_nth`），`video_input_slots` 可代写 | Runner `prepare_guide` 预归一 | 对齐（同帧数/画布/帧率） |
| 续接 | `MiniMaxH3AddGuide`（VHS 视频 → 抽帧 → AddGuide，必须真实接通） | 不支持 AddGuide；普通段用前部最多 2 张普通参考图；单一任务长镜头用 `windowed_long_video` | 能力不同：Tela 不做跨 Job 音画 latent 延续 |
| 音频 | `LoadAudio` → `ref_audios.ref_audio_0`；guide 音轨 → `ref_video_audios.ref_video_audio_0`（Runner 按本段有无音频动态接/摘） | 1 个独立音频槽 + `forced/generate/none` | 对齐（2026-12 实测独立音频与 guide 音轨都出片带 aac） |
| 画幅 / 清晰度 / FPS / 时长 | 节点参数决定；24 fps；17k+5；≤15 s | 模板参数；同样的网格与 24 fps；普通短片段 124 帧以内才用 single_pass，超过即统一窗口化连续生成（651 帧为引擎单次采样边界） | 网格对齐，上限不同 |
| 种子 | 有 | 有 | 对齐 |
| LoRA | 任意串联节点链 | 模板里 1 个分支 | **不对齐，CF 强** |
| 插帧 / 超分 / 控姿 | 有现成节点 | 无（Hybrid 只有判定，没执行器） | **不对齐，CF 强** |
| 字幕 | 无 | 无 | 对齐（都别承诺） |
| 图片生成 | 可换任意图工作流（如 Qwen 21） | 固定 `TelaImage`（H3 image VAE，4 图槽） | 部分对齐 |
| 失败/续跑语义 | 同一套 Runner 状态机 | 同一套 Runner 状态机 | 完全对齐（胶水层在管） |

## 8. 胶水层：哪些还必需，哪些退成回退

「胶水层」= 两引擎共用一套计划/状态机/映射词汇，只换客户端与模板。Tela 0.4.36 放开多 guide 之后，它没有被削弱，反而是**分层变得清晰**：

- **仍然必需（别动）**
  - `ComfyClient` / `TelaClient` / `TelaCliClient` 同一方法面：`run_one` 不需要知道引擎，指纹、状态、续跑、合并全共用。
  - 映射词汇 `image_input` / `video_input` / `addguide`：CF 与 Tela 用同一份 `project.json` 语义，换引擎只换 `video_workflow`。
  - `prepare_guide` 的**归一**部分：Tela 没有 `VHS_LoadVideo` 的加载参数，画布 / fps / 裁帧 / `skip_s` / `nth` 只能在这里补——每条 guide 都要过，不能省。
  - 能力清单 + 预检：把「模板槽数」「服务端版本」「CF 接线数」变成用户可见的一行。
- **退成回退（0.4.36+ 默认不走）**
  - 多 guide **拼接**：先进版本默认分槽直送，拼接只在旧版本或超槽时才有意义（超槽现在改成直接报错，不拼）。
  - `<Video 2..N>` 归一成语义同一的 `<Video 1>`：只服务拼接回退路径。
- **新增职责**
  - 版本能力协商：`/health` 的 `version` 决定走「分槽直送」还是「拼一条」，这是胶水层现在最值钱的一处判断。

## 9. 回滚

把 `execution-policy.json` 的 `tela_bin` 指回旧目录 → 重跑 `--check` → 重跑一次矩阵。旧目录与旧 `run_all.py` 都还在，不用动模型与权重。
