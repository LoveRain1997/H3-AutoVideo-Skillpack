# 输出节点识别与产物下载

## 输出类节点（能落文件的才是输出）

| 类 | 产物键 | 文件类型 |
|---|---|---|
| SaveVideo | `videos` | .mp4 |
| VHS_VideoCombine | `gifs` | .mp4/.webm |
| SaveImage | `images` | .png/.jpg |
| SaveAnimatedWEBP / SaveAnimatedPNG | `images` | 动图 |
| SaveWEBM | `gifs` | .webm |
| SaveAUDIO | `audio` | 音频 |

`CreateVideo` 是**中间节点**（IMAGE+AUDIO → VIDEO），不是输出——它后面必须接
SaveVideo/VHS_VideoCombine 才有文件。

## 无输出节点的判定（真实案例：H3终章 api.json）

判定顺序：
1. 图里搜输出类 → 没有；
2. 终端节点（无消费者）里出现 VAEDecode / VAEDecodeAudio / CreateVideo →
   **视频输出不可用**。原因：解码结果没有落盘节点，提交执行只白算不产文件；
3. 报告：`outputs.video.available=false` + `missing_reason`（点名终端节点）+
   `fix_hint`。

修复路径（二选一）：
- **重导出**（首选）：在 ComfyUI 里补 `CreateVideo`(images←VAEDecode, audio←
  VAEDecodeAudio, fps=24) + `SaveVideo`(video←CreateVideo)，重新 Save (API Format)；
- **graph_patches**：在 workflow-analysis.json 声明补丁，runner 确定性执行：
  ```json
  [
    {"op": "add_node", "id": "900", "class_type": "CreateVideo",
     "inputs": {"images": ["122", 0], "audio": ["121", 0], "fps": 24,
                "bit_depth": "auto", "color_space": "sRGB",
                "chroma_subsampling": "auto", "codec": "none"}},
    {"op": "add_node", "id": "901", "class_type": "SaveVideo",
     "inputs": {"video": ["900", 0], "filename_prefix": "dance"}},
    {"op": "connect", "from": "901", "to": "901", "to_input": "__self_output__"}
  ]
  ```
  （connect 仅用于改接已有边；新增节点直接在 add_node 的 inputs 里写连线。）

## 产物获取（提交完成后）

1. `GET /history/{prompt_id}` → `status.completed=true` 后读 `outputs`；
2. `outputs` 是 `{节点id: {videos/gifs/images: [{filename, subfolder, type}]}}`；
3. `GET /view?filename=…&subfolder=…&type=…` 下载字节。
4. 多输出节点取第一个非空键；同节点多文件取第一个（VHS 可能出多段帧包）。
5. 无产物 = 诚实报错（禁止把"执行完成"当成功）。
