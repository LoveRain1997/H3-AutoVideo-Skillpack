---
name: verify-h3av
description: Drive the H3 AutoVideo CLI (scripts/h3av.py) the way a user does and capture proof — create a project, read status, run the deterministic gate. Use when you need to prove a change to the CLI, the gate, or the project scaffold actually works, rather than trusting a unit test.
---

# verify-h3av — 验证 H3 CLI 的真实行为

这个仓库的"用户界面"是命令行，不是网页。验证的意思就是：真的建一个工程、真的读一次状态、真的跑一次门禁，把 stdout 的 JSON 和退出码留下来。

不要用单元测试冒充这个技能：单元测试证明函数对，这里证明**入口对**。

## Launch

没有常驻进程，所以"启动"= 准备好解释器。

```powershell
powershell -ExecutionPolicy Bypass -File scripts/setup-dev.ps1
```

它打印解释器绝对路径。之后所有命令都用这个解释器，典型是 `runner\.venv\Scripts\python.exe`。

一次完整的证据链要一条命令跑完四项（全量测试 + doctor + 空目录 check + 最小工程 check）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify_baseline.ps1
```

产物在 `.h3-baseline/<时间戳>/`，`latest.json` 指向最近一次。

## Doctor

跑任何东西之前先问一句"这个实例值不值得驱动"：

```powershell
& $py scripts/h3av.py doctor
```

判据：输出里有 `DOCTOR OK` 且退出码 0。出现 `FAIL` 或 issue 数大于 0 就先修环境，不要继续驱动——用坏实例得到的证据是假证据。

`doctor` 报的版本号必须等于 `h3av version` 报的版本号。两个不一致说明生成物没同步，先跑 `& $py scripts/h3av.py manifest`。

## Drive

三条用户路径，全部只读或只写临时目录，不碰真实工程：

```powershell
# 1. 空目录：应该告诉你"还没有工程"
& $py scripts/h3av.py check --project $emptyDir --json

# 2. 建一个最小工程（--no-register 不污染全局登记）
& $py tools/project_cli.py project create $projDir --template drama --engine auto --no-register --json

# 3. 读状态 + 跑门禁
& $py scripts/h3av.py inspect --project $projDir --json
& $py scripts/h3av.py check   --project $projDir --json
```

`check` 的退出码就是结论：`PASS=0`、`BLOCKED=1`、`NOT_RUN=3`。不要只看 stdout 文字，先把退出码记下来。

## Evidence

每跑一条，留下三样东西：命令本身、stdout 的完整 JSON、退出码。落到 `.h3-baseline/<时间戳>/`（已被 git 忽略），不要贴到仓库里。

合格的证据标准：

- 驱动的是公开入口（`scripts/h3av.py`、`tools/project_cli.py`），不是内部模块函数。
- 同时给"动作"和"结果状态"：不能只贴最后一段 JSON，还要能看出是哪条命令、在哪个目录、什么退出码产生的。
- 副作用要核对：建工程之后 `project.json` 真在盘上；`--no-register` 之后全局登记没被改。
- 空目录必须得到 `next_action: CREATE_PROJECT`，不是 `RESOLVE_DEPENDENCIES`；这条是"入口自解释"的护栏，退化了就说明有人把语义改回去了。

## Cleanup

```powershell
Remove-Item -Recurse -Force $emptyDir, $projDir
```

没有进程要杀：这个 CLI 不常驻、不起端口。只删你自己建的那两个临时目录，不要按名字批量删 `h3v-*`——可能是别的会话正在用。

清理不删证据：`.h3-baseline/` 里的 JSON 和日志要在清理之后仍然存在，它是这次验证的唯一凭据。

## Helpers

- `scripts/setup-dev.ps1` —— 幂等装齐 gate 依赖，打印解释器路径。
- `scripts/verify_baseline.ps1` —— 一次跑完四项并写 `baseline.json`；`-PytestArgs` 可只跑子集做冒烟，`-KeepScratch` 保留临时工程供复查。
