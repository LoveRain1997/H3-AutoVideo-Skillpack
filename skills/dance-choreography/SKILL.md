---
name: dance-choreography
description: Design H3 dance motion chains with the ten-element contract (source, entry, peak, recovery, exit). Use when composing dance segments for an H3 dance MV, before prompt assembly; requires the Rev.1.14 motion library or degrades honestly to generic choreography.
---

# dance-choreography —— 动作链编排（十要素合同）

> **知识完整性声明（2026-12-04 更正）**：完整动作库
> `references/source-library/dance-motion-chain-h3-Rev1.14.md`（约 636 KB）**已随包导入**。
> 本 skill 提供**使用合同**；具体动作链须从该原文检索真实条目（入态/分解/H3/来源齐全）
> 并写真实 `source_id`（如 `Rev1.14-A3`）。注意：D 系案例报告库仅首批约 30/57 份入库，
> **不可假定全部报告可检索**；条目缺失时如实告知用户，不得假称完整引用。

## 职责

把"选哪些动作链、怎么连"从自由发挥变成可审计的结构化决策，产出
`choreography.json`（schema：`schemas/choreography.schema.json`）。

**前置门（写编排前必查）**：按 `FIXED_PIPELINE.md` P0 第 5 问确认用户是否启用私有资料层；若启用，按 `PRIVATE_LAYER.md` 加载本方向条目。涉及 LoRA 时，`task/lora_decision.json` 必须 `status=approved` 且各启用项 `user_confirmed=true`（`LORA_DECISION.md`，同名 json 取用途/触发词/强度），**未确认不得把触发词或 LoRA 风格写进编排**。编排写完才发现要换 LoRA 会整批返工。

## 全局动作台账（强制，2026-12-03 用户实锤：跨段重复动作）

1. **选链前先读 `task/choreography.json` 的 `used_chains`**，已用过的条目编号（A3/A6/A7…）不得再选。
2. **每条链必须来自 `references/source-library/dance-motion-chain-h3-Rev1.14.md` 的完整条目**（编号 + 来源曲 + 分解），禁止用摘要或自创动作词。
3. `floor_layer`（A1 类持续膝弹）是贯穿全片的物理律动，单独声明，不计入动链去重；但不得当作表演动作反复描述。
4. 段间 hand-off 用不同条目 + 局部细节钩子，不用"站好重新跳"。
5. 若某风格条目不足，诚实标 `downgrade` 并说明，不得假称来自动作库。

## 动作链十要素（每条链的展开合同）

1. **入口状态**（in_state）：支撑脚/重心、骨盆躯干朝向、手臂位置、头/视线、
   道具与地面接触、残余惯性（发/袖/裙摆）。
2. **来源与版本**：`source_id` + 来源版本（无库时写 "derived: <证据>"）。
3. **身体机制**：从支撑脚→重心→骨盆→躯干→肢体的因果链描述，可执行、可拍摄。
4. **力的来源**：这一拍的动力从哪来（蹬地/离心/旋转惯性）。
5. **路径**：末端与重心的空间轨迹。
6. **逐拍阶段**：2–8 拍，每拍相对位置（跨 BPM 网格可移植）。
7. **峰值**：主 accent 的拍位与物理形态。
8. **惯性**：峰值后的跟随运动（头发/袖/裙）。
9. **回收**：恢复到可衔接状态的动作。
10. **出口状态**（out_state）：与下一条链 `in_state` 物理一致——不一致必须加
    过渡链或改链，**禁止静默重置回中立位**。

> **边界（2026-12-06）**：这条禁令作用于**同一段内部的链与链之间**（chain→chain）。**段与段之间**的 `REFERENCE RESET` 是另一种合法模式——它明确声明"不继承上段姿态、从图片重建"，不属于"静默重置"： RESET 是显式声明且必须配新机位，静默重置是未声明地把身体悄悄归位。两者不矛盾，见 `h3-multimodal-prompt` §6.1 四态入段。

## 编排规则（来自 references/dance-motion-system.md）

- 三层同写：持续风格层（groove/呼吸）+ 动作链层 + 微表情层（反拍头/眼神/腕指）；
  微表情不得淹没主动作。
- 密度是参考不是配额：宅舞 2–3 链/8 拍 + 2 拍造型；快古典 4–6 动作/8 拍；
  慢古典 1–2 动作/8 拍（呼吸/眼神/服装跟随）。
- 旋转预算：全片完整旋转 ≤2 次（用户明确要求除外）；Hero 动作按起伏架构分布，
  不每段都放；区分旋转机制（转体/腾空交换/线平衡/地面轴转/揭示），不要只变圈数。
- 动作容量：0.3–0.6s=一个 crisp accent；0.6–1.2s=一个短链；1.2–2.5s=复合乐句
  （起手/峰值/回收）；更长=多阶段乐句或 Hero 动作。
- 时间线：有音频时按实测歌时（manifest beats）落秒；无音频时按动作容量定时长，
  不编 BPM。
- 产出进 H3 时**只写自然语言身体机制，不写库 ID**（ID 留在本文件/choreography
  供审计）。

## 质量门（自检后再交 prompt 组装）

- [ ] 每条链十要素齐全（缺哪项写明"证据不足，已降级为 X"）
- [ ] 链间 out==in 全部核对
- [ ] 旋转预算未超；Hero 分布有起伏
- [ ] 无音频时不出现 BPM/歌词/`<Audio N>`
