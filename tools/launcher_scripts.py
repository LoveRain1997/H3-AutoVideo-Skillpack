#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动脚本的唯一权威：生成并自检工程内 `H3AutoVideo.bat`。

H3 工程台（Tkinter UI）已于 0.21.0 移除。现在只保留两个人类入口：

- 工程根/工程内 `一键启动.bat`：交互式 CLI 菜单（`templates/start_gen.ps1`）；
- 工程内 `H3AutoVideo.bat`：无参数 = `project run`，带参数 = 透传 CLI。

本模块只负责后者：模板是真实的 .bat 文件，复制时注入安装根并做静态自检，
避免 Python 字符串拼接把引号拼错、只能双击时才发现。
"""
from __future__ import annotations

import os
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
TEMPLATES = REPO / "templates"

PROJECT_BAT_TEMPLATE = TEMPLATES / "H3AutoVideo.bat.template"

# 模板里的安装根占位符：生成时替换为本机 skillpack 根目录（环境变量可覆盖）。
GEN_ROOT_TOKEN = "@@H3_SKILLPACK_ROOT@@"


def launcher_bats_enabled() -> bool:
    """工程内 `H3AutoVideo.bat` 是否生成：默认停用。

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

    return {"ok": not issues, "issues": issues,
            "templates": [str(PROJECT_BAT_TEMPLATE)]}
