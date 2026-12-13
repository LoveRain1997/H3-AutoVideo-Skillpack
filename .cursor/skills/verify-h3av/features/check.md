# 跑门禁

## Sub-features

- `check --project <dir> [--stage ...] [--route ...] [--json] [--no-write]`
- 三层结论：合同层（产物/schema）→ 格式层（提示词）→ 骨架层（编译后）
- 退出码即结论：`PASS=0`、`BLOCKED=1`、`NOT_RUN=3`
- `next_action` 必须自解释：空目录 `CREATE_PROJECT`、缺路线 `RESOLVE_DEPENDENCIES`、有缺陷 `REPAIR_AND_RERUN`、通过 `PROCEED_TO_NEXT_STAGE`

## How to get to it (user POV)

用户改完提示词或产物，想知道"现在能不能进下一阶段"。`check` 是唯一公开的阶段判定入口，脚本不参与艺术判断，只回答合同与格式过不过。

## Driving it with scripts/h3av.py

```powershell
& $py scripts/h3av.py check --project $projDir --json
$LASTEXITCODE
```

三种输入三种结论，验证时三种都要跑到：

1. 空目录 → `NOT_RUN` + `CREATE_PROJECT`
2. 有骨架没路线（存在 `task/` 但没有 `mode`）→ `NOT_RUN` + `RESOLVE_DEPENDENCIES`，且 `hints` 说明缺的是路线声明
3. 有 `project.json` 的工程 → `BLOCKED`/`PASS` 按产物给 `E_ARTIFACT_MISSING` 等逐条 issue

## Gotchas

- `NOT_RUN` 永远不等于 `PASS`：退出码 3 是"没跑成"，别当成功。
- `--json` 只输出一个 JSON 对象；如果有额外提示会放在 `hints` 里，早期版本把提示只打在文字版，机器看不到。
- `--no-write` 只读复核，不落 `gate-status.json`；写回时要确认你不是在验证里改用户工程的状态。
- 缺 gate 依赖时会给 `E_GATE_DEPS_MISSING`，`action` 里带安装命令；先装依赖再解读其它 issue，否则结论不可信。
