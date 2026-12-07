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

1. **工作流有没有接线**：`MiniMaxH3ReferenceToVideo` 的 `ref_videos.ref_video_0..2` 必须由 `VHS_LoadVideo` 之类的加载节点喂 IMAGE 帧序列；只写文件名不行。
2. **加载参数对齐**：`force_rate=24`、`custom_width/height`= 本段画布、`frame_load_cap`= 本段帧数（17k+5）、`skip_first_frames`= 段起点、`select_every_nth`= 降帧步长。这五项在 Tela 侧由 `prepare_guide` 预归一，CF 侧由节点自己读。
3. **音频槽**：guide 自带音轨 → 连到 `ref_video_audios.ref_video_audio_0`（或走独立音频节点）。
4. **上限差异**：CF 3 条、Tela 4 条（0.4.36+）。别按「Tela 能 4 条」去推断 CF 也能。
5. **能力清单**：`python run_all.py --check --engine comfyui`，看 `workflow-capability.md` 的「动作/舞蹈引导视频」是不是「已接 N / 3 条」。

## 5. 落地：把新版本写进工程

- `execution-policy.json`：`tela_bin` 指向新目录（旧目录保留，回滚只改这一行）。
- `project.tela.json`：`capabilities.guide_videos` 与模板槽数一致（本包模板 `ref_video_0..3` → 4）。
- 工程里的 `run_all.py` 是拷贝，改完 Runner 要同步一份，否则能力清单文案与行为还是旧的。
- 重新跑 `--check` 生成 `workflow-capability.md`；**两个引擎的视图会互相覆盖同一个文件名，最后跑哪个就是哪个**，交付前确认是目标引擎的视图。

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

## 7. 回滚

把 `execution-policy.json` 的 `tela_bin` 指回旧目录 → 重跑 `--check` → 重跑一次矩阵。旧目录与旧 `run_all.py` 都还在，不用动模型与权重。
