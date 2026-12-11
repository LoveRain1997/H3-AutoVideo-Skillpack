# Tela 兼容性实测矩阵（P0-0）

实测对象：`sfumato tela 0.5.4 (abi v4)`，RTX 5080 16 GB（sm_120），Windows。
所有格子都是真跑得到的结论，不是照文档抄的。命令与原始日志在
`D:\Users\Administrator\StudioProjects\tela-matrix-run\`（`results.jsonl`、`results_serve.jsonl`、`logs\serve.log.err`）。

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

注意版本差异：0.5.19 的文档写着 `--first-frame` "combines with `--ref` images/videos, `--remake`, and non-colliding `--pins`"。这条**在 0.5.4 上不成立**。本地预检按 0.5.4 行为写是对的，等基线升到 0.5.19+ 再放开。

---

## 由此确定的三件事

1. **双引擎收敛方向**：图片与视频共用一个 serve，靠 per-request `model` 切换。ComfyUI 不需要为"另一条图片链"继续留着。
2. **首尾帧 + 参考** 只能靠分段 + 关键帧链接绕，不能靠放开预检。想在同一镜里既要首尾帧又要角色参考，只能拆成两段各带一种条件。
3. **`video.fl2va` 的登记可以从 `unverified` 改为可用**：首尾帧模式本身跑通了（G1 两轮出片），限制只有"不能与 `--ref` 同用"，这条应写进 conflicts 而不是 blocked_by。
