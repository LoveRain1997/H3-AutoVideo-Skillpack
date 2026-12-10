#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动脚本的唯一权威：生成并自检「打开工程台 UI」的两个 bat。

为什么集中到这里：以前在 project_cli.py 里用 Python 字符串拼接生成 bat，
拼错过引号（`%%~nxP"==python.exe"`）——bat 语法错只能双击时才发现。
现在模板是真实的 .bat 文件，本模块负责复制/替换 + 自检，确保：
  1. 无参数 = pythonw 打开 UI（无 cmd 黑框），并 --project 指向工程自己；
  2. 带参数 = 普通 python 透传 CLI（stdout 可用）；
  3. 安装根在生成时注入（@@H3_SKILLPACK_ROOT@@ 占位符）：模板本身不含任何
     本机路径（selfcheck 验证），生成的 bat 在生成它的机器上开箱即用；
     安装目录移动后用环境变量 H3_SKILLPACK_ROOT 覆盖即可；
  4. 每个 bat 都能被 selfcheck() 静态验证（不靠双击碰运气）。
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
TEMPLATES = REPO / "templates"

PROJECT_BAT_TEMPLATE = TEMPLATES / "H3AutoVideo.bat.template"
PROJECT_UI_BAT_TEMPLATE = TEMPLATES / "启动工程台-工程内.bat.template"
ROOT_BAT_TEMPLATE = TEMPLATES / "启动工程台.bat.template"
ROOT_BAT = REPO / "启动工程台.bat"

# 模板里的安装根占位符：生成时替换为本机 skillpack 根目录（环境变量可覆盖）。
GEN_ROOT_TOKEN = "@@H3_SKILLPACK_ROOT@@"


def launcher_bats_enabled() -> bool:
    """工程内双 bat 是否生成：默认停用。

    占位符注入机制问题未清零前不进主流程（2026-12-11 决定）；需要时设
    H3AV_LAUNCHER_BATS=1 显式开启。开关唯一出处在此，其它地方只引用本函数。
    """
    return os.environ.get("H3AV_LAUNCHER_BATS", "").strip().lower() in ("1", "true", "yes", "on")


def _render(text: str) -> str:
    """注入生成时的安装根；替换失败说明模板缺占位符，直接报错而不是产出坏 bat。"""
    if GEN_ROOT_TOKEN not in text:
        raise RuntimeError(f"模板缺占位符 {GEN_ROOT_TOKEN}，无法注入安装根")
    rendered = text.replace(GEN_ROOT_TOKEN, str(REPO))
    if GEN_ROOT_TOKEN in rendered:
        raise RuntimeError("安装根注入失败：替换后仍残留占位符")
    return rendered


def _write_bat(target: Path, text: str) -> Path:
    # 先归一到 LF 再转 CRLF：模板经 git checkout 可能已是 CRLF，直接替换会出 \r\r\n
    text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    # bat 用 UTF-8 BOM：Windows cmd 对中文与换行最稳
    target.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    return target


def _template_text() -> str:
    if not PROJECT_BAT_TEMPLATE.is_file():
        raise FileNotFoundError(f"缺少启动脚本模板：{PROJECT_BAT_TEMPLATE}")
    # UTF-8 with BOM 写 bat，中文提示在 cmd 里不乱码
    return PROJECT_BAT_TEMPLATE.read_text(encoding="utf-8-sig")


def render_project_bat() -> str:
    """工程内 H3AutoVideo.bat 的内容：模板无路径，安装根由生成时注入。"""
    return _render(_template_text())


def ensure_project_bat(project: Path) -> Path:
    """在新建工程目录写出 H3AutoVideo.bat；已存在时不覆盖用户改过的版本。"""
    project = Path(project).resolve()
    target = project / "H3AutoVideo.bat"
    if not target.exists():
        _write_bat(target, render_project_bat())
    return target


def ensure_project_ui_bat(project: Path) -> Path:
    """工程内的「启动工程台.bat」：无参数打开 UI 并选中本工程（pythonw 无黑框）。"""
    project = Path(project).resolve()
    target = project / "启动工程台.bat"
    if not target.exists():
        if not PROJECT_UI_BAT_TEMPLATE.is_file():
            raise FileNotFoundError(f"缺少工程 UI 启动模板：{PROJECT_UI_BAT_TEMPLATE}")
        _write_bat(target, _render(PROJECT_UI_BAT_TEMPLATE.read_text(encoding="utf-8-sig")))
    return target


def ensure_root_bat() -> Path:
    """按根模板生成 skillpack 根目录的「启动工程台.bat」（可被模板更新覆盖）。

    根 bat 与安装同目录，用 %~dp0 自定位即可，无需占位符注入。
    """
    if not ROOT_BAT_TEMPLATE.is_file():
        raise FileNotFoundError(f"缺少根启动脚本模板：{ROOT_BAT_TEMPLATE}")
    _write_bat(ROOT_BAT, ROOT_BAT_TEMPLATE.read_text(encoding="utf-8-sig"))
    return ROOT_BAT


def selfcheck() -> dict:
    """静态自检：不执行 bat，只读模板确认关键约束成立。"""
    issues: list[str] = []

    def _read(p: Path) -> str:
        return p.read_text(encoding="utf-8-sig") if p.is_file() else ""

    def _no_hardcode(text: str) -> bool:
        return not any(line.strip().startswith('set "H3_SKILLPACK_ROOT=')
                       and ("D:\\" in line or "C:\\" in line)
                       for line in text.splitlines())

    run_bat = _read(PROJECT_BAT_TEMPLATE)       # 工程执行入口：无参 = 构建+生成
    if not all(x in run_bat for x in ("project run", "launcher\\entry.py", "%*")):
        issues.append("工程执行 bat 契约（无参 project run / 带参透传）")
    if GEN_ROOT_TOKEN not in run_bat:
        issues.append("工程执行 bat 缺安装根占位符（生成时无法注入）")
    if not _no_hardcode(run_bat):
        issues.append("工程执行 bat 写死了安装路径")

    ui_bat = _read(PROJECT_UI_BAT_TEMPLATE)     # 工程 UI 入口：无参 = 开 UI
    ui_checks = {
        "工程 UI bat 开 UI": "--gui" in ui_bat and "--project" in ui_bat,
        "工程 UI bat 用 pythonw": "pythonw.exe" in ui_bat and "!PYW!" in ui_bat,
        "工程 UI bat 延迟展开": "EnableDelayedExpansion" in ui_bat
                                and 'start "" "%PYW%' not in ui_bat,
        "工程 UI bat 相对路径": "%~dp0" in ui_bat,
    }
    for name, ok in ui_checks.items():
        if not ok:
            issues.append(name)
    if GEN_ROOT_TOKEN not in ui_bat:
        issues.append("工程 UI bat 缺安装根占位符（生成时无法注入）")
    if not _no_hardcode(ui_bat):
        issues.append("工程 UI bat 写死了安装路径")

    root_bat = _read(ROOT_BAT_TEMPLATE)         # skillpack 根 UI 入口
    if not all(x in root_bat for x in ("--gui", "pythonw.exe", "!PYW!", "%~dp0")):
        issues.append("根 UI bat 契约（pythonw 无黑框 / 相对路径）")

    return {"ok": not issues, "issues": issues,
            "templates": [str(PROJECT_BAT_TEMPLATE), str(PROJECT_UI_BAT_TEMPLATE),
                          str(ROOT_BAT_TEMPLATE)]}
