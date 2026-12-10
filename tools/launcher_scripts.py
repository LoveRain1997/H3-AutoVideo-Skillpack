#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动脚本的唯一权威：生成并自检「打开工程台 UI」的两个 bat。

为什么集中到这里：以前在 project_cli.py 里用 Python 字符串拼接生成 bat，
拼错过引号（`%%~nxP"==python.exe"`）——bat 语法错只能双击时才发现。
现在模板是真实的 .bat 文件，本模块负责复制/替换 + 自检，确保：
  1. 无参数 = pythonw 打开 UI（无 cmd 黑框），并 --project 指向工程自己；
  2. 带参数 = 普通 python 透传 CLI（stdout 可用）；
  3. 路径全用 %~dp0 相对定位，不把本机安装绝对路径写进工程（分发不失效）；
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


def _template_text() -> str:
    if not PROJECT_BAT_TEMPLATE.is_file():
        raise FileNotFoundError(f"缺少启动脚本模板：{PROJECT_BAT_TEMPLATE}")
    # UTF-8 with BOM 写 bat，中文提示在 cmd 里不乱码
    return PROJECT_BAT_TEMPLATE.read_text(encoding="utf-8-sig")


def render_project_bat() -> str:
    """工程内 H3AutoVideo.bat 的内容：完全相对化，不含任何本机路径。"""
    return _template_text()


def ensure_project_bat(project: Path) -> Path:
    """在新建工程目录写出 H3AutoVideo.bat；已存在时不覆盖用户改过的版本。"""
    project = Path(project).resolve()
    target = project / "H3AutoVideo.bat"
    if not target.exists():
        text = render_project_bat()
        # bat 用 CRLF + BOM：Windows cmd 对中文与换行最稳
        target.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
    return target


def ensure_project_ui_bat(project: Path) -> Path:
    """工程内的「启动工程台.bat」：无参数打开 UI 并选中本工程（pythonw 无黑框）。"""
    project = Path(project).resolve()
    target = project / "启动工程台.bat"
    if not target.exists():
        if not PROJECT_UI_BAT_TEMPLATE.is_file():
            raise FileNotFoundError(f"缺少工程 UI 启动模板：{PROJECT_UI_BAT_TEMPLATE}")
        text = PROJECT_UI_BAT_TEMPLATE.read_text(encoding="utf-8-sig")
        target.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
    return target


def ensure_root_bat() -> Path:
    """按根模板生成 skillpack 根目录的「启动工程台.bat」（可被模板更新覆盖）。"""
    if not ROOT_BAT_TEMPLATE.is_file():
        raise FileNotFoundError(f"缺少根启动脚本模板：{ROOT_BAT_TEMPLATE}")
    text = ROOT_BAT_TEMPLATE.read_text(encoding="utf-8-sig")
    ROOT_BAT.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode("utf-8"))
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
    if not _no_hardcode(ui_bat):
        issues.append("工程 UI bat 写死了安装路径")

    root_bat = _read(ROOT_BAT_TEMPLATE)         # skillpack 根 UI 入口
    if not all(x in root_bat for x in ("--gui", "pythonw.exe", "!PYW!", "%~dp0")):
        issues.append("根 UI bat 契约（pythonw 无黑框 / 相对路径）")

    return {"ok": not issues, "issues": issues,
            "templates": [str(PROJECT_BAT_TEMPLATE), str(PROJECT_UI_BAT_TEMPLATE),
                          str(ROOT_BAT_TEMPLATE)]}
