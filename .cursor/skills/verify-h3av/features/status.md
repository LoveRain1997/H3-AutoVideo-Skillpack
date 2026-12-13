# 读状态

## Sub-features

- `inspect --project <dir> [--json]`：路线、路线来源、建议阶段、计划文件、提示词数量、`project.json`/`run_all.py` 是否存在
- 末尾给一条 `NEXT_ACTION`，直接可复制执行

## How to get to it (user POV)

用户接手一个别人给的工程，第一件事是问"这是什么工程、走到哪一步了、我下一步该敲什么"。`inspect` 就是回答这三个问题的只读入口。

## Driving it with scripts/h3av.py

```powershell
& $py scripts/h3av.py inspect --project $projDir --json
```

只读：不改盘、不建目录、不写 gate-status。

## Gotchas

- 没声明路线的工程会得到 `Route: (未声明)` 与 `DECLARE_ROUTE`，这不是错误，是"还没选业务线"。
- 建议阶段是探测出来的（按产物存在链），不是权威状态；权威状态在 `check` 的结论里。
- `--json` 输出字段比文字版少（没有 NEXT_ACTION 段落），要下一步动作就读文字版，要机器判断就读 JSON。
