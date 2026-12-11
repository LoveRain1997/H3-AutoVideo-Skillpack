# 用开源 Ren'Py 项目验证 galgame 合同

> 校验口径（2026-12-11 修订）：创作阶段脚本不参与创意与艺术判断；阶段交付边界（设计/提示词/编译/执行前）必须经唯一公开入口 `python scripts/h3av.py check` 做确定性合同检查——格式 PASS 不等于阶段 PASS，没通过不得宣布阶段完成；内部模块 `tools/gate.py`、`tools/final_format.py` 由 h3av 调度，AI 不直接调用；H3 格式规则在 `tools/h3_rules/` 复用。评审只跑一轮、只提改进建议，不拦不轮回，由用户确认（见仓库根目录 REVIEW_POLICY.md）。

Ren'Py 是开源视觉小说的通用格式（`.rpy` 脚本 + `game/` 目录），大量开源 VN 都以它发布。本目录的 `galgame-story-master/v1` 不另造一套“只能自己用”的格式：先用导入器把标准项目映射成设计合同，再用同一个门检查。

## 实测：Ren'Py 官方示例 `the_question`

```bash
# 只取脚本，不在仓库里转存第三方内容
python - <<'PY'
import urllib.request
from pathlib import Path
url = "https://raw.githubusercontent.com/renpy/renpy/master/the_question/game/script.rpy"
Path("the_question/script.rpy").parent.mkdir(parents=True, exist_ok=True)
Path("the_question/script.rpy").write_bytes(urllib.request.urlopen(url, timeout=20).read())
PY

python tools/import_renpy_story.py the_question --out the_question/story-master.json --title "The Question"
python scripts/h3av.py check --project the_question --stage design
```

结果：

```text
imported 6 scenes / 6 nodes / 2 endings -> the_question/story-master.json
FORMAT_OK
  fact: scenes=6 nodes=6 endings=2 assets=7
No artistic judgement was performed.
```

映射核对：`start` 为入口且是 choice 节点（两个选项分别指向 `rightaway` / `later`）；`rightaway` 的第二个 menu 指向 `game` / `book`；`game`、`book` 汇合到 `marry`；`marry` 与 `later` 各自 `return` 成两个结局；背景标签 `bg lecturehall / bg uni / bg meadow / bg club / black` 成为地点，说话人 `sylvie` 成为人物并按 `show sylvie <variant>` 分配立绘资产。

## 导入的边界（结构可映射 ≠ 作品可交付）

`tools/import_renpy_story.py` 只搬结构：

| 导入 | 不导入 |
|---|---|
| `define … Character("名字")` → 人物 | 身份锚点（脸/发型/服装） |
| `scene <tag>` → 地点 | 场景锚点（空间/材质/光向） |
| label → 场景 + 路线节点 | 画风声明与配色约束 |
| `menu` + `jump` → choices / next | 资产 prompt（导入只写“待写提示词”） |
| `return` → end + endings | canon ledger（`source_fact / safe_inference / adaptation_proposal`） |
| `default x = …` → route_graph.flags | CG 与演出设计 |

因此导入稿先过 G11 只说明**结构合法**；补完设计字段、过独立评审之后才算能往下走。第三方示例仅用于本地验证，不转存进仓库。

