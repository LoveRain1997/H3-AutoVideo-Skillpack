---
name: workflow-adapter
description: Analyze a user-supplied ComfyUI API-format workflow and produce the image_map / video_map contract for project.json. Use when mapping user-provided image or video workflows; never invent node IDs.
---

# workflow-adapter —— 用户自带图/视频工作流 → 映射契约

分析**用户提供的** API 格式工作流 JSON，产出 `project.json` 的 `image_map` / `video_map`。与 H3-Dance 的 cf-workflow-analyzer 同源经验，但只需映射，不生成独立执行脚本（执行脚本只有一个固定的 run_all.py）。

## 必做

1. **格式守门**：`{nodes:[…],links:[…]}` 界面格式 → 交给 run_all.py 自动转换（会打警告），或让用户在 Dev Mode 重导 API 格式；无输出节点则叫停。
2. **沿连线验证**：不能因名字像输入就认定生效——prompt/seed/时长/尺寸/参考图必须确认其节点到达采样/输出节点。
3. **输出节点**：确认 SaveImage（图）/ SaveVideo 或 VHS_VideoCombine（视频）节点 ID；VAEDecode 终端无消费者=输出不可用，如实留空并告知用户补节点。
4. **多参考图**：若视频工作流用 Ref2VA 多槽（`ref_image_0..8`），在 `image_input` 映射里写 `{"node": "<id>", "field": "ref_image_{i}", "placeholder_field": "ref_image_{i}"}`；单槽 LoadImage 直接写 `{"node":"<id>","field":"image"}`。
5. **时长/帧数**：如果工作流时长是帧数而非秒，映射写 `{"node":"<id>","field":"value","source":"seconds","transform":"seconds_to_frames_17k5"}`（脚本自动 17k+5 对齐）；否则 `transform` 省略。
6. **不确定就留空**：映射字段必须真实存在；脚本 `--check` 会把指向不存在节点的映射当场报错。**编造映射是本 skill 唯一死罪。**

## 参考

真实踩坑经验在 `D:/ComfyExe/workbench/docs/WORKFLOW-ADAPT-PLAYBOOK.md §6`：子图 widget 槽位错位、bypass 死边、object_info 双层 combo、bypass 的 LoadImage 不产生可用参考槽位。
