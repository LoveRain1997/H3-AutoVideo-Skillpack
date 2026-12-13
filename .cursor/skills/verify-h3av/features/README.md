# verify-h3av 功能地图

驱动入口是 `scripts/h3av.py` 与 `tools/project_cli.py`。三条用户路径各有一份文件，新增子命令时在这里加一行，并补一份同名 md。

| 功能 | 文件 | 一句话 |
|---|---|---|
| 建工程 | [init.md](init.md) | `project create` 把空目录变成有 `project.json` 的工程 |
| 读状态 | [status.md](status.md) | `inspect` 告诉你路线、阶段、下一动作 |
| 跑门禁 | [check.md](check.md) | `check` 给 PASS/BLOCKED/NOT_RUN 与可执行的下一步 |

覆盖状态（2026-12-13）：三条路径都实跑过，证据见 `.h3-baseline/<时间戳>/`。
