# Tela 兼容性实测矩阵（P0-0）

> **版本边界（2026-12-31）**：下文 A–C 是 `sfumato tela 0.5.4 (abi v4)` 的历史真跑结果，不是 0.6.1 的验证结论。本机现为 `tela 0.6.1 (abi v5)`；0.6.1 的 B 节结论已失效——官方 `i2v.md` 明确 `--first-frame/--last-frame` 可与 `--ref` 图片/视频、`--refmod` 及不冲突 `--pins` 组合（只有 pins 帧号与首帧 `0` 或末帧 `frames-1` 碰撞才快速失败），本包 `runner/run_all.py:tela_preflight` 已按此放开并补碰撞帧号校验，FL2VA/I2VA/L2VA 模板带 8 个 `ref_image_*` 槽。**参数出现在 help 不等于已可用、更不等于成片质量已验证**；0.6.1 的能力与采样配方以 Tela 官方 Skill 为权威，H3 只记录自己的模板与消费者状态。

实测对象（历史）：`sfumato tela 0.5.4 (abi v4)`，RTX 5080 16 GB（sm_120），Windows。
所有格子都是真跑得到的结论，不是照文档抄的。命令与原始日志在仓库外的本地实测目录（`results.jsonl`、`results_serve.jsonl`、`logs\serve.log.err`）。

---

## A. 同一工程里图片与视频怎么共存

**结论：一个 `tela serve` 进程按请求切模型，图片与视频共存可行。** 不需要按模型分工程，也不需要两条队列。

服务端启动时用视频主干，图片请求在 JSON 里带 `model` 切到 H3-Image 主干，视频请求再切回来，三次都成功：

| 步骤 | 请求 | 结果 | 耗时 |
|---|---|---|---|
| 启动 | `serve --checkpoint minimax_h3_hybrid_fl2va_ref2va_b25-49-int8` | `/health` status ok | — |
| 列模型 | `GET /v1/models` | 10 个已安装 checkpoint | — |
| 图片 | `POST /v1/images/generations`，`model=minimax_h3_image_pruned_bf16` | 200，b64 801,952 字符 | 14.4 s（端到端） |
| 视频 | `POST /v1/videos`，`model=minimax_h3_hybrid_fl2va_ref2va_b25-49-int8` | completed | 18.1 s（端到端） |
| 回收 | `POST /free` | vram_free 14,981 / 16,275 MB | — |

日志证明切换是真的发生了，不是被忽略字段后拿视频模型凑合：

```
model checkpoint=...\minimax_h3_image_pruned_bf16.safetensors [tela]     ← 图片请求
image_vae loaded MiniMaxH3ImageVAE file=minimax_h3_image_vae_fp16.safetensors
render · still at 0.38 MP · 3.7 s
model checkpoint=...\minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors [path]   ← 视频请求
decode video_vae: minimax_h3_video_vae_int8_convrot.safetensors
```

附带结论：**BF16 图片主干在这张 16 GB 卡上跑得动**（still 3.7 s / 0.38 MP），此前"BF16 必须补 INT8 才能用"的阻塞不成立，真实阻塞只是 Runner 没有 image 执行分支。

---

## B. 首尾帧能否与参考同用

**结论：0.5.4 上不能。这是引擎自身的硬约束，不是本地预检过严。** `run_all.py:2418-2420` 的禁止是正确的，且有上游出处。

固定参数：`frames=73`、`832x480`、`sampler lcm`、`cfg 1.0`、`shift 12/3`、`audio none`、`dit=int8`、`vae-video-dec=int8`；每组 2 轮，seed 分别 1、2。

| 组 | 组合 | r1 | r2 | 结论 |
|---|---|---|---|---|
| G1 | 仅 `--first-frame` + `--last-frame` | 0，534,482 B | 0，38.3 s | 可用 |
| G2 | 首尾帧 + `--ref` 图片 | 1，0.1 s | 1，0.1 s | 被拒 |
| G3 | 首尾帧 + `--ref` 视频 | 1，0.1 s | 1，0.1 s | 被拒 |
| G4 | 首尾帧 + `--ref` 图片 + `--pins 12` | 1，0.1 s | 1，4.1 s | 被拒 |
| G5 | `--ref` 图片 + `--pins 12`（无首尾帧） | 0，34.8 s | 0，34.7 s | 可用 |
| G6 | 仅 `--ref` 图片（无首尾帧、无 pins） | 0，33.6 s | 0，36 s | 可用 |

G2–G4 的报错逐字相同，来自 CLI 参数校验（0.1 s 即退出，没进模型）：

```
tela: --first-frame/--last-frame cannot be combined with --ref images or video
```

G5/G6 是对照组，用来排除"是不是 `--ref` 或 `--pins` 本身坏了"：两者各自都能跑通，失败只出现在**首尾帧与参考的组合**上。

注意版本差异：0.5.19+ 的文档与 0.6.0 官方 Skill `tasks/minimax-h3/i2v.md` 都写明 `--first-frame` 可与 `--ref` 图片/视频、`--refmod`、`--remake` 及不冲突的 `--pins` 组合；该规则在 0.5.4 真跑中不成立。因此 B 节 G2–G4 只能作为 0.5.4 历史证据，不能当作 0.6.1 的普遍禁止。**2026-12-31 更新**：H3 三个首尾帧模板已补 `ref_image_0..7` 与 `pins` 槽，`_tela_native_pins` 对四个 Tela 视频模式都编译 pins，构建期“原生开场首帧不能与普通参考图同用”的旧拦截已移除（runner 预检改为只拦碰撞帧号）。组合本身仍未在 0.6.1 真跑验证，未验证前不写成已出片。

---

## 由此确定的三件事

1. **双引擎收敛方向**：图片与视频共用一个 serve，靠 per-request `model` 切换。ComfyUI 不需要为"另一条图片链"继续留着。
2. ~~**首尾帧 + 参考** 只能靠分段 + 关键帧链接绕，不能靠放开预检~~ **（仅 0.5.4 结论，已被 0.6.1 官方规则取代）**：0.6.1 下模板、映射、预检已支持首尾帧与参考图/不冲突 pins 同用；仍待 0.6.1 真跑验证。
3. **`video.fl2va` 的登记**：0.5.4 真跑证明首尾帧模式本身可出片（G1 两轮出片）；0.6.1 旧“不能与 `--ref` 同用”限制移入 conflicts 历史说明，权重、配方、模板与 pins 编译均已对齐官方 i2v，状态仍为 `degraded`（缺 0.6.1 真跑证据）。

---

## C. Runner 端真跑图片链路（cli 通道）

矩阵 A 证明的是 serve 的 `/v1/images/generations` 能出图；这一节补的是**工程侧**：`build.py` 出 H3-Image 视图 → `run_all.py --only-assets` 真正把图落盘。

- 工程：仓库外的本地实测工程（目录名 `proj_image`）。`engine=tela`、`image_workflow` 指向 `tela` 单节点模板、`image_map={prompt,seed,image_output}`、assets 一条 `char_a`；`execution_policy.tela_transport=cli`、`tela_bin` 指向 0.5.4。
- build 产物：`project.json.tela_image_checkpoint=minimax_h3_image_pruned_bf16.safetensors`、`tela_image_quant=dit=bf16,vae-video-dec=int8`；模板节点 `TelaImage`、`frames=1`、`image_vae=auto`、无 `lora`。
- 运行命令：`python run_all.py --only-assets --silent`（引擎只认 `project.json.engine`）。
- 日志关键行：

```
weights    minimax_h3_image_pruned_bf16 | 38.8 GB streamed (12/50)
LoRAs      none
pdd active config: steps=6 sampler=lcm cfg=1.0 mp=16.00 audio=none image_vae=minimax_h3_image_vae_fp16.safetensors
image_vae loaded MiniMaxH3ImageVAE file=minimax_h3_image_vae_fp16.safetensors layers=24 dim=1024 heads=16
render · still at 1.00 MP · 66.0 s (DiT 46.7 · encode 14.3 · decode 0.1 · other 4.8)
asset:char_a 完成：...\proj_image\assets\character\char_a.png
```

- 产物：`assets/character/char_a.png`，1,016,541 B；运行清单 `runs/tela-683189f4/run.json`。

由此确定两件事：

1. **图片主干不需要蒸馏 LoRA**。视频那边「6 步 lcm 必须配 LoRA」的预检对图片不成立——`LoRAs none` 且 `steps=6 sampler=lcm` 正常出图。所以预检按节点类型分流：`TelaImage` 不做这条检查。
2. **图片与视频可以各用一份主干**。build 原先要求整个工程只有一份 checkpoint，把「图片 BF16 + 视频 INT8」误判成配置错误；现在按 `TelaVideo` / `TelaImage` 分组，组内唯一、组间允许不同。serve 靠 per-request `model` 切，cli 每任务独立进程，两条通道都成立。

代价要说清楚：16 GB 卡上 1.00 MP 用了 66.0 s（serve 那次 0.38 MP 只用 3.7 s，像素少一半多），切权重还要重载（`text_encoder` 被驱逐一次）。所以默认出图仍走 ComfyUI + Qwen2.1，Tela 出图用于「图与视频同源」的场合。
