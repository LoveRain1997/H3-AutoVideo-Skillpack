# 生成连续性政策（Generation Continuity Policy）

> 2026-12-09 定稿。舞蹈与短剧共用这一份规则，不再各自解释“段间怎么接”。
>
> 一句话：**普通连续性走正常图片参考；超过锁定引擎单窗上限、且导演明确要求同一不中断镜头时，按引擎走两条路：ComfyUI 拆 Job + `MiniMaxH3AddGuide`，Tela 在同一 Job 内 `windowed_long_video`。三者不能互相替代。**

---

## 1. 两条路线，只选一条

### 情况 A：普通场景 / 普通舞蹈连续性（默认）

适用：

- 同一支舞的相邻段落，但下一段换机位、换景别、换观察侧；
- 同一场戏的相邻 Job，但中间有剪辑、反应镜头、视线切换、空间切换；
- 时间跳跃、地点变化、硬切；
- 任何“观众应该感觉到一次剪切”的边界。

做法：

1. 从上一段视频的**前部**截取不超过 **2 张**画面。建议取时长的 10% 与 30% 附近，不要取最后一帧。可直接用 `python tools/extract_early_refs.py segments/S01.mp4 --out-dir reference/continuity`。
2. 这 2 张图与人物图、场景图一起，按普通 `<Picture N>` 送进 Ref2VA。
3. AI 导演在 `reference-map.json` / 提示词里说明每张图负责什么：人物身份、服装、场景陈设、光线、颜色关系、空间方向。
4. 不指定首帧、尾帧；不要求精确身体姿态、支撑脚、机位、构图连续。
5. 段间关系用 `handoff_in` / `handoff_out` 与 `edit_relation` 写：人物位置、视线、朝向、道具、情绪、声音状态。画面怎么接由剪辑设计决定。

禁止：

- 把上一段最后一帧当首帧；
- 把上一段 `segments/*.mp4` 自动写成 `chain_last_frame`；
- 用“从上一段最后一帧开始”这类文字代替真实参考图；
- 因为“都是同一支舞”就自动认定必须视频续接。动作链连续不等于摄影机连续。

#### 参考继承（配置继承，不是视频继承）

同一组人物/服装/场景参考图要在每一段都做全参考时，用**配置继承**而不是视频续接：

- 写在 `task/reference-map.json` 的 `per_segment`：`inherit_from`（段 id 或 `null` 解除继承）、
  `add`、`remove`。**没有声明的段默认自动继承上一段**的清单。
- 继承只发生在配置层：上游改图 → 下游继承结果跟着变；但下游段**不依赖**上游的视频产物，
  可以任意单独重跑、乱序重跑。
- 构建期展开成 `reference-resolution.json`（每段最终图片、`<Picture N>` 编号、真实输入槽、
  `inherited_from`），并把继承来的图写进该段 `ref_files`；Runner 只消费这份清单，不再二次推断。
- 继承的是图片与权责，**不是**上一段的视频、末帧或 latent；`previous_segment_frame` 角色已从
  schema 移除。

### 情况 B：超过单次生成上限的真正连续长镜头（例外）

适用：

- 导演明确设计了一个**不中断**的镜头；
- 该镜头总时长超过已锁定引擎的单次生成上限（CF 15 秒；Tela `single_pass` 651 帧≈27.1 秒）；
- 必须让观众感觉摄影机、人物、空间没有断。

**Tela 做法（同一任务内窗口化）**：

1. 段级写 `render_strategy=windowed_long_video`，由 `tools/tela_window_plan.py` 按 `17j+5` 网格算窗口、overlap、`expected_windows`。
2. 提示词用 ` || ` 一窗一块，块数必须等于窗口数；`rope=global` 保留同一连续时间轴，`blend` 用 `warmup:4:5` 或 `pin`。
3. 窗口参数由 Runner 逐 Job 追加到 `tela render`；第一阶段只允许 `tela_transport=cli`，server 只支持 single_pass。
4. 窗口日志 `windows=N` 必须等于 `expected_windows`，否则中止并把产物改名 `*.badwindows.mp4`。这不是跨 Job 的 AV latent 延续；跨 Job 仍要 ComfyUI。

**ComfyUI 做法（跨 Job AddGuide）**：

1. 把长镜头拆成多个 ≤15 秒的 Job，共享同一个 `shot_id`。
2. 前一个 Job 正常生成；后一个 Job 通过 `MiniMaxH3AddGuide` 接收前一段视频/引导帧。
3. 工作流必须同时满足：
   - 存在 `MiniMaxH3AddGuide` 节点；
   - 该节点不是 bypass（UI `mode=0`，API 中存在）；
   - 它的 `CONDITIONING` 输出确实接到 `BasicGuider.conditioning`；
   - `BasicGuider` 的 `GUIDER` 输出接到实际采样器；
   - 前一段视频确实进入 AddGuide 的引导链。
4. 只有以上全部成立，才允许在提示词里写 `CONTINUOUS HANDOFF` 或“同一不中断镜头”。

构建期强制项（`templates/build.py`，与接线检查同一处）：

- 写了 `addguide: true` 的段**必须**写 `shot_id`；同一不中断镜头拆出的各 Job 共用一个值。
- 该 `shot_id` 下所有段的 `seconds` 之和必须 **>15 秒**；不足 15 秒不许用 AddGuide。
- `video_ref` 指向的上一段必须存在，且 `shot_id` 与本段一致；跨 `shot_id` 用 AddGuide 直接失败。
- 接线（节点未 bypass、CONDITIONING→BasicGuider→采样器、image 来自视频）另由
  `addguide_wiring_errors()` 校验；两者都过才算这条长镜头成立。

禁止：

- 只在文档里写 AddGuide，实际工作流节点仍 bypass；
- 只因为节点存在就宣称支持；
- 用 `chain_last_frame` 图片输入冒充“视频引导”；
- 在 AddGuide 段再挂同一张尾帧图片；
- 不写 `shot_id`、或让不同镜头共用 AddGuide 硬凑“连续”；
- 连续超过 3 段还在续接（除非用户明确要求并接受风险）。

---

## 2. 旧字段处理

新舞蹈 / 短剧项目不再要求、也不默认生成以下字段：

```text
tail_frame_chain
chain_last_frame
keyframe_reconstruction
previous_tail_frame
previous_near_tail_frame
motion_start_anchor
seam_method
```

处理原则：

- **不自动转换**：看到 `segments/*.mp4` 或旧 `chain_last_frame`，不得自动当成尾帧参考。
- **报告迁移**：构建或预检发现旧字段，给出 `LEGACY_CONTINUITY_FIELD` 提示，要求改成普通参考图或显式 `addguide`。
- **保留引擎能力**：FL2VA / L2VA / Tela `chain_last_frame` 的技术说明可以留在引擎参考里，供明确使用这些模式的独立工作流查询；不能作为舞蹈/短剧导演的默认连续性方案。
- **旧项目迁移**：旧计划先迁移字段，再进入构建；迁移不等于自动续接，迁移后仍按 A/B 两条路线重新判断。

---

## 3. 字段映射

### 普通连续性（默认）

```json
{
  "id": "S02",
  "ref_files": [
    "reference/character_front.png",
    "reference/scene_master.png",
    "reference/continuity/s01_early01.png",
    "reference/continuity/s01_early02.png"
  ],
  "video_ref": null
}
```

提示词里正常写：

```text
<Picture 3> is an early frame from S01, used only for spatial layout, set dressing,
light direction and color relationship. It is not this segment's first or last frame;
do not inherit its camera, framing, pose or body support.
```

### ComfyUI 真正连续长镜头（跨 Job，显式 AddGuide）

```json
{
  "id": "S02",
  "addguide": true,
  "video_ref": "segments/S01.mp4",
  "video_map": {
    "video_input": {"node": "193", "field": "video", "source": "source_video"}
  }
}
```

要求：

- `addguide: true` 只写在需要连续长镜头的后段；
- `video_ref` 指向前一段的真实产物；
- `video_map.video_input` 指向 AddGuide 链上的视频加载节点（不是 `chain_last_frame` 图片槽）；
- 构建/预检会核对 AddGuide 是否真实接通。

---

## 4. 导演判断清单

写分镜前逐条问：

- [ ] 这个接缝两侧是不是同一个机位、同一段动作、同一个不中断镜头？
- [ ] 总时长是否真的超过锁定引擎的单窗上限（CF 15 秒；Tela `single_pass` 27.125 秒）？
- [ ] 观众在这里应该“感觉不到中断”，还是应该“感觉到一次剪辑”？
- [ ] 如果只是动作主题相同、服装相同、场景相同，是否其实应该换机位独立生成？
- [ ] 如果用 Tela 且超过 27.125 秒，是否在同一 Job 内写 `render_strategy=windowed_long_video`，提示词按 `||` 分块，块数等于 `expected_windows`？
- [ ] 如果用 ComfyUI AddGuide，工作流是否真的接通，而不是节点旁路？
- [ ] 如果用普通参考，是否只取了前部最多 2 张，而不是尾帧？
- [ ] 提示词是否明确说明这些参考图“不继承机位 / 构图 / 姿态”？

---

## 5. 验收标准

| 场景 | 预期 |
|---|---|
| 舞蹈两个 Job，同一舞台、不同机位 | 普通参考图，不产生末帧续接 |
| 舞蹈两个 Job，动作链连续但镜头剪切 | 动作设计连续，摄影机允许重新设计 |
| 短剧同一房间切换机位 | 前段视频前部最多两张普通参考图 |
| 短剧同一人物的反应镜头 | 普通参考图 + 视线和表演状态交接 |
| 20 秒同一个不中断镜头（ComfyUI） | 拆 Job，显式启用 AddGuide |
| 20 秒同一个不中断镜头（Tela） | 同一 Job，`render_strategy=windowed_long_video`，构建期算窗口 |
| 47 秒同一个不中断舞蹈镜头（Tela） | 同一 Job、同一段；`windowed_long_video`，约 4 窗；不是 4 个 12 秒段 |
| AddGuide 节点不存在或未连接 | 明确报告当前工作流不支持，不能伪称连续引导 |
| 普通任务带有旧 `chain_last_frame` | 不自动转成尾帧参考，报告旧字段需要迁移 |

---

## 6. 一句话总结

**普通连续性是“参考图 + 剪辑设计”；真正连续长镜头按引擎：ComfyUI 是“AddGuide 视频引导”，Tela 是“同一 Job 内窗口化”。不要把三者混成同一个默认动作。**
