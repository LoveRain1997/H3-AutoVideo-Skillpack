# Ren'Py 工程脚手架模板（galgame-renpy）

本目录是 `h3av galgame init` / `tools/galgame_renpy.py init` 使用的固定脚手架模板：

- `game/options.rpy`、`game/gui.rpy`、`game/screens.rpy`、`game/guisupport.rpy`、`game/gui/*.png`、`game/libs/libs.txt`
  来自 Ren'Py SDK 8.6 默认 GUI 模板（Ren'Py 以 MIT 许可证发布），初始化时复制到工程的 `game/`，
  `options.rpy` 的 `config.name` 与 `build.name` 按工程标题改写。
- `game/characters.rpy` 与 `game/script.rpy` 由脚手架按 `task/galgame/story-master.json` 生成初始版本，之后由导演/AI 直接改写。

运行、`lint`、`distribute`、`web_build` 由本机 Ren'Py SDK 提供（`RENPY_SDK` 环境变量或 PATH 中的 `renpy`）。
