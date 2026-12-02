# 输入节点识别与连接验证

## 核心原则

**节点名相似 ≠ 真实生效。** 判定一个节点是"本任务可动态填充的输入"，必须同时满足：

1. 类匹配（见下表）；
2. **沿连线可达**条件/采样/保存节点（记录 `consumer_path` 作为证据）；
3. 当前值是**本任务会变化的量**（提示词/参考图/音频/时长/种子/尺寸）——固定值
   （模型名、sigmas、attention 后端）不算输入。

## 类识别表（启发起点，非白名单——以图实际为准）

| 意图 | 常见类 | 字段 | 说明 |
|---|---|---|---|
| 图片 | LoadImage | `image`（widget 文件名） | 输出 IMAGE → ref_images.ref_image_N / first_frame |
| 音频 | LoadAudio | `audio`（widget 文件名） | 输出 AUDIO → ref_audios.ref_audio_N |
| 提示词 | PrimitiveStringMultiline | `value` | H3 新版原语；旧图可能用 Text/CLIPTextEncode(`text`) |
| 种子 | RandomNoise | `noise_seed` | 控制噪声；"fixed"/"randomize" 是 UI 控制字段不入 API |
| 时长(秒) | PrimitiveFloat | `value` | 通常喂 ComfyMathExpression(17k+5) → length |
| 尺寸 | ResolutionSelector | `aspect_ratio`/`megapixels` | 输出 width/height |

## 连接验证（伪代码）

```
def probe(node, field):
    path = BFS(node → 消费者链 → 任一[保存节点 或 条件/采样核心])
    if path 存在: available=true, consumer_path=path
    else: available=false, 原因="输出未到达任何生成/保存节点"
```

BFS 记录完整路径。核心判定靶：SaveVideo/VHS_VideoCombine 等输出类；无输出类时
退化为 VAEDecode/CreateVideo/VAEDecodeAudio 终端。

## 常见陷阱

1. **bypass 节点**（UI mode=4）在 API 导出里已消失——别把"图里没有某输入"当成
   缺失，先对照 UI 版确认是否被 bypass。
2. **同名类不同包**：`Text`/`Float` 在不同 ComfyUI 装机里可能是完全不同的插件
   节点，字段名对不上（如 Comfyroll 的 `Float` 必填 `Number`）。以图内 inputs
   实际字段为准，不按类名猜。
3. **多 LoadImage**：每张图一个节点；Ref2VA 下按连接到 `ref_image_0..8` 的顺序
   对应 `<Picture 1..N>` 标签。顺序即语义（场景→人物→风格 的声明必须与之同源）。
4. **widget vs 连线**：字段值是 `[id, slot]` = 连线；是标量 = widget。动态填的
   目标必须是 widget 字段（连线字段要改就得改源节点）。
5. **一图多角色**：同一 LoadImage 可能喂多个槽；摘除/替换前先数引用。
