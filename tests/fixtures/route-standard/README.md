# 三条路线标准测试文案（route-standard）

> 校验口径（2026-12-09）：脚本只约束产出格式，唯一入口 `tools/gate.py` → `tools/final_format.py`；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

这是一套**合同测试**，不是作品评分。每个用例只问一件事：脚本该拦的有没有拦、该当事实的有没有当成错误、该放行的有没有被艺术判断卡住。

运行：

```bash
python tools/gate.py
python dance-quality-system/selfcheck.py --quick   # 已包含上面这一项
```

## 用例矩阵

| # | 路线 | 输入 | 期望 | 实际断言 |
|---|---|---|---|---|
| R1 | 短剧 | `examples/drama/director-plan-v1.example.json` | 通过 | exit 0，无 ERROR / WARN，仅有 NOTE |
| R2 | 短剧 | 同一方案，首个 Job `duration_seconds=0` | 拦下 | exit 1，`E_TIME_BEYOND_JOB` |
| R3 | Galgame | `pilot/task/creative_project.json`（含 5 份权威文档 + 资产） | 通过 | exit 0，`project state valid` |
| R4 | 动作迁移 | `pilot/task/common/asset-registry.json` + 参考登记 | 通过 | exit 0，含 refs 解析与哈希比对 |
| R5 | 动作迁移 | 资产 `sha256` 篡改为全 0 | 拦下 | exit 1，`E_HASH_MISMATCH` |
| R6 | 动作迁移 | 变体 `variant_of` 指向不存在的父资产 | 拦下 | exit 1，`E_REF_UNRESOLVED` |
| R7 | 动作迁移 | 资产 `status=stale` | 放行但留痕 | exit 0，`N_STALE_ASSET`（是事实，不是错误） |

## 标准工程 `pilot/`

结构按 `final_format.py` 的真实读取路径摆，不要改目录层级：

```text
pilot/
├── task/
│   ├── creative_project.json        # schema creative-project/v1
│   ├── common/
│   │   ├── user-contract.json       # VR/HC/QG/P + contract_version
│   │   ├── source-manifest.json     # 来源与哈希
│   │   ├── canon.json               # 事实需 source_refs
│   │   ├── reference-registry.json  # 15 个 authority 维度必须全声明
│   │   └── asset-registry.json      # 资产 + refs + sha256
│   ├── decisions.json
│   ├── reviews/  feedback/
├── exec/galgame.json
└── assets/char_ref_red.png
```

`brief.md` 是这套测试的"标准文案"：30 秒雨夜巷口追逐、两名角色、无对白。它只用来证明文案 → canon → reference → asset 的链路能走通，不参与任何评分。

## 改这套测试的规矩

1. **只加不删**。R1–R7 的期望是协议的一部分，删用例等于删检查。
2. **新增用例必须能指到错误码**，不能只断言"失败了"。断言 `exit code + code` 两者。
3. **不要把艺术判断塞进来**。节奏紧不紧、动作好不好看，属于 `reviews/`，不属于这里。
4. **资产文件用仓库内已有 fixture**，不要新增大二进制；哈希由 `sha256` 现算后写入。
5. 改动校验器后，R1–R7 与 `tests/` 必须同时绿；只绿一边说明协议和实现已经分叉。

