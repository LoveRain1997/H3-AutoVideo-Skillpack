# 双音轨：表演驱动与成片混音分离（ComfyUI H3）

## 先决定谁在发声

纯舞用 storyboard.singing=none。原唱作观众配乐，画面写合唇、呼吸、目光、动作重心与同伴反应。可在 `cut_by_lyrics.py` 原切片命令中提供 `--driver-audio 同步伴奏.wav --driver-role instrumental`，节奏导轨用 rhythm。保留原混音作 --audio，核对来自同一版本、同起点、同速度及相同前导静音。文件名或相同采样数不能证明已去人声或内容对齐。无可用导轨时保留风险提示，不擅自替换用户母带。

需要演唱时选择 selected 或 full，使用 --driver-role vocals，按真实唱句窗口写发声人和台词，留出可读口型与切镜交接。只有部分镜头演唱时可事先制作按同一母带时间轴编排的驱动轨，演唱区保留人声，纯舞区改为伴奏，检查过渡。角色声明只作依据，不检测实际声部。未声明 driver_role 的旧工程标未知。

当前双轨只支持已验接线的本机 ComfyUI。Tela 的单轨条件不能伪装成独立驱动；锁定 Tela 时保留既有模式或等待获准的合成方案。对比时先看用户反馈的原速原帧，再分开比较超分与插帧，避免把后期重建误归因于生成。

## 适用条件
- ComfyUI H3 Ref2VA 纯舞用同源伴奏或节奏轨，演唱用同步人声，成片保留原混音。
- 只改提示词不能让 H3 获得逐音素锁定：H3 的 `ref_audio_0` 是全局音频条件，句内局部对齐仍依赖镜头切点、唱句窗口与必要的后期 lip-sync。

## 两路职责
| 通道 | 项目字段 | 工作流节点 | 职责 |
| --- | --- | --- | --- |
| 成片音轨 | `audio_file` | `video_map.audio_input` → `CreateVideo.audio` | 只负责最终视频封装的原混音，不再作为 H3 音频条件 |
| 驱动轨 | `audio_driver_file` | `video_map.audio_driver_input` → `H3.ref_audios.ref_audio_0` | 只驱动 H3 节奏或演唱，不进成片混音 |

- 工作流必须有两个独立 `LoadAudio` 节点；`audio_driver_input` 与 `audio_input` 不能指向同一节点字段。
- 严格双音轨还要求路径隔离：`audio_input`（交付混音）不得同时进入 H3 `ref_audios`，`audio_driver_input`（独立驱动）不得同时进入最终封装 `CreateVideo.audio` / `VHS_VideoCombine.audio`。通过混音节点或额外参考槽造成交叉污染时返回 `E_AUDIO_TRACK_CROSSTALK`；导演明确要求的混音/额外参考音频必须作为可见的 scoped 例外记录，不能默认放宽。
- 两个节点分别用不同文件名的切片，避免 ComfyUI `input` 目录互相覆盖。
- `audio_binding.resolve_audio_context()` 是 Discovery、Build 配置校验、编译后 `check_compiled`、`diagnose` 与 Runner preflight/runtime 的唯一音频事实入口；场景 `video_map` 先与顶层映射合并，再针对实际生效工作流判定。
- 引擎边界：ComfyUI 支持双 LoadAudio 双音轨；Tela 仅支持单音轨，双音轨会明确拒绝（`E_AUDIO_DUAL_TRACK_UNSUPPORTED`）。在 Tela 原生双音轨或“驱动参与生成 + 交付混音独立封装”流程实现并验证前，不得把 Tela 标记为支持双音轨。

## 音源与切段
1. 分离人声只用本地 Demucs（`htdemucs`），不调用云端分离。保留分离出的 `vocals` 与解码出的原混音，并统一到同一采样率（默认 48000 Hz）、双声道 PCM。
2. 将两路都对齐到同一全长采样网格（不足补零、超出裁剪），再按同一组采样索引 Slice：`start_sample = round(start * sr)`、`end_sample = round(end * sr)`。
3. 两路都输出 `pcm_s16le` WAV：`*_mix.wav` 与按角色命名的 `*_instrumental.wav`、`*_rhythm.wav` 或 `*_vocals.wav` 之一。不要分别对 MP3 做独立时间裁切，编码器延迟会破坏口型与成片音轨的同步。
4. `cut_by_lyrics.py --driver-audio <vocals.wav> --driver-role vocals` 会一次生成两路同采样网格切片；已有清单可用同一 `start_sample/end_sample` 补切。

## cuts_manifest 必需字段
每个段声明：
- `audio_file` / `file`、`audio_sha256`
- `audio_driver_file`、`audio_driver_sha256`
- `sample_rate`、`start_sample`、`end_sample`、`samples`
- `audio_driver_start_sample`、`audio_driver_samples`

顶层 `meta` 记录 `source_sha256`、`driver_role`、`driver_source`、`driver_sha256`、`sample_rate` 与 `track_format`。

## 校验链
- `tools/dance_singing.py::audio_errors()`：核对两路文件存在、哈希、段号、采样率、采样数、成片与驱动轨采样数一致、段间 `start_sample` 与上一段 `end_sample` 连续；两路指向同一文件报错。
- Runner：提交前预检两路文件、映射与文件名冲突；两路分别复制到 CF `input` 目录并用 `/view` 可见性核对；场景指纹同时包含两路哈希；请求证据记录 `audio` / `audio_driver` 与 `audio_copy`。
- `h3av check --stage prompts`：口型策略与唱句窗口仍按 `storyboard.singing` / `singing_cues` 检查，不因双音轨跳过。

## 后期改台词 / 画外音（Tela 与 ComfyUI 共同适用）

- H3/Tela 原生音轨已带可接受的画外音或对白时，保留原生音轨；不要在原人声上仅压低音量（如 `volume=0.10`）后叠外部 TTS/VO——残留原声与新声形成双声叠音。确需换词或换语气时，先做干净剥离（本地 Demucs 分离人声，或对源语音区干净替换），只换人声轨，环境与音乐不叠第二层人声。
- 段尾需硬切或裁切截断音乐时，从前端提示词让非画外音音乐在切点前渐弱消失（写明起止秒与“hard cut 前已完全消失”），不要靠后期临时淡出掩盖声音涌入；后期只做与提示词一致的成片封装。

## 后期口型（selected/full）
- 对 `singing_cues` 命中的镜头准备专用 lip-sync 后处理（仅替换/回贴下半脸，保留 H3 的头部运动、眼神与身份）；在原分辨率/原帧率分段阶段处理，之后再超分/补帧。
- 没有可用 lip-sync 模型或依赖时，明确记录 `prepared_blocked` 与缺失项，不伪造已对齐；口型最终仍需人工听校。