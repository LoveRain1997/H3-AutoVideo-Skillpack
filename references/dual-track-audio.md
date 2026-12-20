# 双音轨：干声驱动与成片混音分离（ComfyUI H3）

## 适用条件
- 舞蹈/MV 在 ComfyUI H3 Ref2VA 工作流中使用唱歌口型，且要求口型尽量跟随干声、成片保留原混音。
- 只改提示词不能让 H3 获得逐音素锁定：H3 的 `ref_audio_0` 是全局音频条件，句内局部对齐仍依赖镜头切点、唱句窗口与必要的后期 lip-sync。

## 两路职责
| 通道 | 项目字段 | 工作流节点 | 职责 |
| --- | --- | --- | --- |
| 成片音轨 | `audio_file` | `video_map.audio_input` → `CreateVideo.audio` | 只负责最终视频封装的原混音，不再作为 H3 音频条件 |
| 驱动干声 | `audio_driver_file` | `video_map.audio_driver_input` → `H3.ref_audios.ref_audio_0` | 只驱动 H3 表演/口型，不进成片混音 |

- 工作流必须有两个独立 `LoadAudio` 节点；`audio_driver_input` 与 `audio_input` 不能指向同一节点字段。
- 严格双音轨还要求路径隔离：`audio_input`（交付混音）不得同时进入 H3 `ref_audios`，`audio_driver_input`（干声驱动）不得同时进入最终封装 `CreateVideo.audio` / `VHS_VideoCombine.audio`。通过混音节点或额外参考槽造成交叉污染时返回 `E_AUDIO_TRACK_CROSSTALK`；导演明确要求的混音/额外参考音频必须作为可见的 scoped 例外记录，不能默认放宽。
- 两个节点分别用不同文件名的切片，避免 ComfyUI `input` 目录互相覆盖。
- `audio_binding.resolve_audio_context()` 是 Discovery、Build 配置校验、编译后 `check_compiled`、`diagnose` 与 Runner preflight/runtime 的唯一音频事实入口；场景 `video_map` 先与顶层映射合并，再针对实际生效工作流判定。
- 引擎边界：ComfyUI 支持双 LoadAudio 双音轨；Tela 仅支持单音轨，双音轨会明确拒绝（`E_AUDIO_DUAL_TRACK_UNSUPPORTED`）。在 Tela 原生双音轨或“驱动参与生成 + 交付混音独立封装”流程实现并验证前，不得把 Tela 标记为支持双音轨。

## 音源与切段
1. 分离人声只用本地 Demucs（`htdemucs`），不调用云端分离。保留分离出的 `vocals` 与解码出的原混音，并统一到同一采样率（默认 48000 Hz）、双声道 PCM。
2. 将两路都对齐到同一全长采样网格（不足补零、超出裁剪），再按同一组采样索引 Slice：`start_sample = round(start * sr)`、`end_sample = round(end * sr)`。
3. 两路都输出 `pcm_s16le` WAV：`*_mix.wav` 与 `*_vocals.wav`。不要分别对 MP3 做独立时间裁切，编码器延迟会破坏口型与成片音轨的同步。
4. `cut_by_lyrics.py --driver-audio <vocals.wav>` 会一次生成两路同采样网格切片；已有清单可用同一 `start_sample/end_sample` 补切。

## cuts_manifest 必需字段
每个段声明：
- `audio_file` / `file`、`audio_sha256`
- `audio_driver_file`、`audio_driver_sha256`
- `sample_rate`、`start_sample`、`end_sample`、`samples`
- `audio_driver_start_sample`、`audio_driver_samples`

顶层 `meta` 记录 `driver_source`、`driver_sha256`、`sample_rate` 与 `track_format`。

## 校验链
- `tools/dance_singing.py::audio_errors()`：核对两路文件存在、哈希、段号、采样率、采样数、成片与干声采样数一致、段间 `start_sample` 与上一段 `end_sample` 连续；两路指向同一文件报错。
- Runner：提交前预检两路文件、映射与文件名冲突；两路分别复制到 CF `input` 目录并用 `/view` 可见性核对；场景指纹同时包含两路哈希；请求证据记录 `audio` / `audio_driver` 与 `audio_copy`。
- `h3av check --stage prompts`：口型策略与唱句窗口仍按 `storyboard.singing` / `singing_cues` 检查，不因双音轨跳过。

## 后期口型（selected/full）
- 对 `singing_cues` 命中的镜头准备专用 lip-sync 后处理（仅替换/回贴下半脸，保留 H3 的头部运动、眼神与身份）；在原分辨率/原帧率分段阶段处理，之后再超分/补帧。
- 没有可用 lip-sync 模型或依赖时，明确记录 `prepared_blocked` 与缺失项，不伪造已对齐；口型最终仍需人工听校。