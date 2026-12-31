# Tela 原生时间码关键帧实测证据

日期：2026-12-12（本机 Windows / RTX 5080 16GB / Tela 0.5.4）
目的：验证 Tela `--pins` 不是"提示词里写 native"，而是真把参考图钉在真实输出帧。

## 运行

- checkpoint：`minimax_h3_ref2va_pruned_int8_convrot.safetensors`
- 参考图：`shěn qīngluán`（<Picture 1>）、`xiāo jǐnghéng`（<Picture 2>）
- 参数：`--ref img1 --ref img2 --pins 0,32 --frames 33 --size 0.4mp --sampler lcm --steps 6`
- 输出：33 帧 / 24fps / 544x768 / H.264
- 输出 sha256：`82cf37e8531af837b07b0d53dd9f6a7381ee1b10370118847ac58d5eab05d8019`

## 视觉核对

- 第 0 帧与 <Picture 1> 的脸、发饰、红衣一致；第 16 帧仍是 <Picture 1> 的女性。
- 第 32 帧与 <Picture 2> 的脸、金冠、蓝衣一致。
- 两个端点都被钉住，说明 `--pins 0,32` 真的作用在输出时间轴上；不是普通参考图软排序。
- 中段没有出现两个人物同时存在；代价是转场偏晚、像在末帧附近才完成换人。这说明 pins 是"硬锚点"，不负责中段表演质量。

帧哈希：

- 第 0 帧 `eb581a6490c8fe9c77d13a0aeee0e10c0856f11126de25646f2f4a1a0b502267`
- 第 16 帧 `d7d0674c9efb5398f030bb33196af81942fe64169a35284a46c67858280c17c4`
- 末帧 `884ecb90e9b0e10a48bd895f95b89ef1632ef5f0928453ada90dbb8ccd4cafed`

## keyframe-until 实跑

- 同一命令加 `--keyframe-until 0.5`，输出 `pins_until_smoke.mp4`，19.6 秒完成。
- 输出 sha256：`151fe94032dc3ba7f9deb8b842f847037a749b1e7e7a6d5acc8ed9308f3327`
- 首帧 `5d3630cff00d8838c49610cf3468d0fa5ddd9624881a59fe1c09d460313e7c5d`
- 末帧 `b71c8cd1ddab6f1a4724bc0a817f0cdcc148aff463e613ef4a4302f78d832650`
- 末帧仍命中 <Picture 2>（蓝衣金冠）；说明本参数被 Tela 接受、参与了采样，但这次没有观察到明显的提前释放。`keyframe_until` 的真实释放时机仍需用不同阈值 + 中间帧对比单独验收，不能只凭一次出片认定。

## 边界

- 本次只验证 **Ref2VA 的两点钉帧**。多关键帧身体状态继承、每张参考图多帧、pins 与音频节拍对齐，仍需单独验收。
- FL2VA 模板在 Tela 0.6.1 起已带 `ref_image_0..7` 与 `pins` 槽：首尾帧走 `first_frame` / `last_frame`（不占 `<Picture K>` 编号），可与普通参考图及不冲突的 `pins` 组合；`pins` 帧号不得与首帧（0）或末帧（frames-1）碰撞，由预检拦截。旧版模板无参考槽的结论仅适用于旧引擎版本。
- `keyframe_until>0` 与 windowed render 会被 Tela 拒绝；长镜头仍走 `windowed_long_video`，关键帧只用于单窗内。
- 输入角色设定图顶部的排版条会被一起钉进画面；正式镜头必须用干净的首帧/参考图，不能拿带 UI 的设定图直接出片。
