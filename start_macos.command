#!/bin/bash
cd "$(dirname "$0")" || exit 1

# 优先 python3（python.org 官方包自带 tkinter），其次 Homebrew / 系统 Python
if command -v python3 >/dev/null 2>&1; then
    PY=python3
elif command -v python >/dev/null 2>&1; then
    PY=python
else
    echo "未找到 Python 3。请安装 python.org 官方 Python 3.9+（自带 tkinter）。"
    echo "按回车键关闭..."
    read
    exit 1
fi

"$PY" h3_launcher.py
STATUS=$?
if [ $STATUS -ne 0 ]; then
    echo "启动失败（退出码 $STATUS）。若提示缺少 tkinter，请改用 python.org 官方安装包。"
    echo "按回车键关闭..."
    read
fi
