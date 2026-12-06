# 机检结果汇总（收尾）

| 路线 | 机检 | 结果 |
|---|---|---|
| dance | analyze_audio.py 实测 BPM | 121.50 vs 真值 120（误差 1.25%）PASS |
| dance | 分段 ≤15s | 14s + 10s PASS |
| mt | 场景检测切点 | 合成源切点 = 预期 8/16/24 PASS |
| mt | 段长 ≤15.05s | 4 × 8s PASS |
| mt | 反推覆盖 | PARTIAL（合成源无人体动作，如实标注） |
| drama | validate_drama_plan check | 第一轮 2 error（台词容量/枚举）→ 按 AI 迭代修复 → **0 error 0 warning → --finalize OK** |
| galgame | --check | 第一轮 7 处背景引用错（锚点 vs 变体）→ 修复 → **检查通过** |
| galgame | --check --check-filled | 填充质量门通过 PASS |

## 迭代记录（AI 驱动的真实过程，不修饰）

- Drama 第一轮被 validator 抓 2 error + 8 review 缺失 → 按 drama-director 规则补
  rhythm_role 枚举、锁定台词 lines、10 项中文评审段 → 第二轮容量不平衡 2 error →
  重平衡 → 第三轮全绿并 finalize。共 3 次校验 2 次迭代。
- Galgame 第一轮被抓 7 处 background 引用锚点违规 → 按两阶段视觉生产契约补 background
  变体 → 第二轮全绿。共 2 次校验 1 次迭代。
