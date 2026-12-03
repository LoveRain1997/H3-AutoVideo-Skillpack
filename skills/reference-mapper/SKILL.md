---
name: reference-mapper
description: Assign an explicit authority scope to every user-supplied reference image before any prompt is written (identity / world / environment / pose / camera / style / prop / previous-frame). Use when the user provides multiple images for a dance or short-drama video; prevents an identity-only image from silently taking over the world or an environment reference being reduced to costume only.
---

# reference-mapper —— 参考图权责映射（强制，先于编舞/提示词）

用户上传的每张图片必须先确定「它能证明什么、不能证明什么」，再写进 `task/reference-map.json`。禁止把所有图片默认当成同一种参考。

## 1. 角色枚举（对齐 schemas/reference-map.schema.json）

| 用户可见说法 | 内部角色 | 能约束 | 不能越权 |
|---|---|---|---|
| 人物身份/服装参考 | `identity_costume` | 脸、发型、服装、体态比例 | 不接管环境、灯光、姿势 |
| 完整场景主参考（人物+环境） | `world_master` | WHO + WHERE + 世界整体锚点 | — |
| 只参考环境 | `environment` | 空间、背景、光线关系 | 不改人物身份 |
| 姿势/身体结构参考 | `pose_structure` | 姿态、身体结构 | 不替换人物身份 |
| 镜头构图参考 | `camera_composition` | 画面构图、机位关系 | 不改世界内容 |
| 画风参考 | `style` | 视觉风格 | 不挪用角色或环境内容 |
| 道具参考 | `prop` | 指定道具外观与持物关系 | — |
| 上一段结尾帧 | `previous_segment_frame` | 段间承接 | 不覆盖本段主参考 |

## 2. 强制流程

1. **清点**：列出每张图的尺寸、构图、是否含完整环境、人物姿势（站/蹲/回眸/局部）。
2. **建议**：为每张图给出角色建议 + 依据（图上可见证据）。
3. **确认**：有歧义时问用户；用户明确说"图1是最终画面"时，图1 = `world_master`。
4. **落盘**：写入 `task/reference-map.json`，每条含 `file`、`role`、`can_constrain`、`must_not_override`、`reason`。
5. **逐段分配**：每段声明使用哪些图，各图的槽位顺序（`<Picture 1>`、`<Picture 2>`…）。

## 3. 硬规则

- 只有一张人物图且不含环境时：**不得**在提示词里用文字反复描述环境并声称"图片锁定"——这是文字重建，必须在 trace 里标 `environment_reconstructed_by_text: true`。
- 多图时：主参考图放 `<Picture 1>`，辅助图放 `<Picture 2>`；辅助图若只给比例，必须显式写"不得覆盖主参考的世界"。
- 同一段内不得让两张图同时声称 `world_master`。
- 段间 hand-off 用 `previous_segment_frame` 或局部细节钩子，不用"站好重新跳"。

## 4. 交付

`task/reference-map.json`：

```json
{
  "images": [
    {"file": "回眸照.png", "role": "world_master", "reason": "含完整矿洞+人物回眸姿势", "used_in": ["SEG01"]},
    {"file": "正面照.png", "role": "identity_costume", "reason": "全身正面但无完整环境", "used_in": ["SEG01", "SEG02"], "note": "SEG01 仅提供身体比例，不覆盖回眸照世界"}
  ],
  "per_segment": {
    "SEG01": ["<Picture 1>=回眸照", "<Picture 2>=正面照(比例only)"],
    "SEG02": ["<Picture 1>=正面照(唯一参考)"]
  },
  "warnings": ["SEG02 正面照不含矿洞环境：矿洞空间由文字延续，非图片锁定"]
}
```
