#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把单入口打包成 H3AutoVideo.exe（可选，需要本机已装 PyInstaller）。

    python tools/build_launcher_exe.py [--onefile|--onedir] [--out DIST] [--skip-selftest]

生成物只是启动壳：无参数打开工程台（windowed，无 cmd 黑框），带参数转成 CLI（AI 可直接调用）。
CLI 模式在 windowed 程序里重建 stdout/stderr（launcher/entry.py 的 _ensure_cli_stdio），
所以下面的自检能照常用 capture_output 读到输出。
CLI、构建脚本、Runner 仍从磁盘上的 Skillpack 读，不内嵌成黑盒；EXE 解析
`H3_SKILLPACK_ROOT` / 所在目录得到仓库根，再找真实 Python（`H3AV_PYTHON` > PATH）
去执行 `scripts/h3av.py` / `scripts/h3av_ui.py`。EXE 本身不是 Python 解释器，
也不内嵌 Python 运行时，因此升级 Skillpack 不用重打 EXE。

打包后做三项运行时自检（不是只看窗口弹出）：
1. `H3AutoVideo.exe __runtime` 能找到根、Python、CLI / project_cli / Runner；
2. `H3AutoVideo.exe --version` 能经真实 Python 跑通外部 CLI；
3. `H3AutoVideo.exe project list --json` 能加载外部 tools/project_cli.py。
任一项失败都算打包失败，不输出“已成功”的假结论。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _exe_path(out: Path, onefile: bool) -> Path:
    name = "H3AutoVideo.exe" if os.name == "nt" else "H3AutoVideo"
    return out / name if onefile else out / "H3AutoVideo" / name


def _selftest(exe: Path) -> list[str]:
    """真实调用冻结壳：定位根/Python → 执行外部 CLI → 加载外部 project_cli。"""
    env = dict(os.environ)
    env["H3_SKILLPACK_ROOT"] = str(REPO)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    errs: list[str] = []
    with tempfile.TemporaryDirectory(prefix="h3av_home_") as home:
        env["H3AV_HOME"] = home
        try:
            r = subprocess.run([str(exe), "__runtime"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", env=env, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as e:
            return [f"__runtime 跑不起来：{e}"]
        if r.returncode != 0:
            return [f"__runtime 退出码 {r.returncode}：{(r.stderr or r.stdout)[-800:]}"]
        try:
            doc = json.loads(r.stdout[r.stdout.index("{"):r.stdout.rindex("}") + 1])
        except ValueError:
            return [f"__runtime 输出不是 JSON：{r.stdout[-600:]}"]
        for key in ("cli_exists", "project_cli_exists", "runner_exists"):
            if not doc.get(key):
                errs.append(f"__runtime 报告 {key}=false（EXE 没找到 Skillpack 文件）")
        if Path(doc.get("root") or "").resolve() != REPO:
            errs.append(f"__runtime 根不对：{doc.get('root')}，期望 {REPO}")
        if not doc.get("python"):
            errs.append("__runtime 没找到真实 Python：" + str(doc.get("python_error") or ""))

        for label, argv in (
                ("外部 CLI --version", [str(exe), "--version"]),
                ("project list --json", [str(exe), "project", "list", "--json"])):
            try:
                r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", env=env, timeout=180)
            except (OSError, subprocess.TimeoutExpired) as e:
                errs.append(f"{label} 跑不起来：{e}")
                continue
            if r.returncode != 0:
                errs.append(f"{label} 退出码 {r.returncode}：{(r.stderr or r.stdout)[-800:]}")
            elif label.endswith("--json") and not (r.stdout or "").lstrip().startswith("{"):
                errs.append(f"{label} 没有输出 JSON：{r.stdout[-400:]}")
    return errs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="打包 H3AutoVideo.exe（启动壳）")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--onefile", dest="onefile", action="store_true", default=True,
                      help="单文件模式（缺省；拷一个 exe 到 Skillpack 根即可用）")
    mode.add_argument("--onedir", dest="onefile", action="store_false",
                      help="目录模式（dist/H3AutoVideo/ 整个目录分发）")
    ap.add_argument("--out", default=str(REPO / "dist"), help="输出目录")
    ap.add_argument("--skip-selftest", action="store_true", help="只打不验（不推荐）")
    a = ap.parse_args(argv)
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("FAIL 缺 PyInstaller。先装：python -m pip install pyinstaller", file=sys.stderr)
        return 2
    entry = REPO / "launcher" / "entry.py"
    if not entry.is_file():
        print(f"FAIL 缺少入口：{entry}", file=sys.stderr)
        return 2
    out = Path(a.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--name", "H3AutoVideo", "--distpath", str(out),
           "--workpath", str(out / "build"), "--specpath", str(out),
           "--noconsole",                       # GUI 子系统：双击不开 cmd 黑框
           "--onefile" if a.onefile else "--onedir",
           str(entry)]
    print("运行：", " ".join(cmd))
    code = subprocess.call(cmd, cwd=str(REPO))
    if code != 0:
        print("FAIL PyInstaller 打包失败（看上面的日志）", file=sys.stderr)
        return code
    exe = _exe_path(out, a.onefile)
    if not exe.is_file():
        print(f"FAIL 打包结束但没找到产物：{exe}", file=sys.stderr)
        return 2
    if not a.skip_selftest:
        errs = _selftest(exe)
        if errs:
            print("FAIL 运行时自检未通过：", file=sys.stderr)
            for e in errs:
                print("  - " + e, file=sys.stderr)
            return 1
        print("自检通过：根定位 / 真实 Python / 外部 CLI / project_cli 加载均正常。")
    print(f"OK 已输出到 {exe}")
    print("   把 exe 放在 Skillpack 根目录（或设置 H3_SKILLPACK_ROOT）；"
          "执行仍由本机 Python 跑 Skillpack 的 CLI / 构建 / Runner。"
          if a.onefile else
          f"   分发整个目录 {exe.parent}；EXE 在 dist 下时按上级目录找 Skillpack 根，"
          "移走后需设置 H3_SKILLPACK_ROOT。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
