# 建工程

## Sub-features

- `project create <dir>`：按模板生成骨架（`project.json`、启动器、任务目录）
- `--template dance|drama|motion_transfer`：选业务线模板
- `--engine auto|comfyui|tela`：`auto` 只在创建时按本机能力探测一次并落盘为具体引擎；显式 `tela` 仍要过四道能力门；创建后写入 `engine_lock`，运行时不切换、不自动回退
- `--no-register`：只落盘，不写全局登记（验证时必须带，否则污染用户的工程列表）

## How to get to it (user POV)

用户想开一个新片子：在目标目录下跑一次 create，此后这个目录就是"工程"，`check`、`inspect`、`build` 都认它。

## Driving it with scripts/h3av.py

```powershell
& $py tools/project_cli.py project create $projDir --template drama --engine auto --no-register --json
```

成功的判据：退出码 0，且 `$projDir\project.json` 真的落在盘上（不能只看 stdout 里那句 created）。

## Gotchas

- 不带 `--no-register` 会改写全局登记文件，验证时属于副作用污染。
- `--engine auto` 依赖本机探测：没有模型/引擎的机器上可能选到 `comfyui` 之外的结果，别把引擎字段当成断言依据，只断言"创建成功且 project.json 存在"。
- 目录已存在且非空时不加 `--force` 会失败，这是预期的，不要在验证里绕过它。
