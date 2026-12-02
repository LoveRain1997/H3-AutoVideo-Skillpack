@echo off
chcp 65001 >nul
title H3 工作流启动器
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "%~dp0h3_launcher.py"
    goto :end
)

where python >nul 2>nul
if %errorlevel%==0 (
    python "%~dp0h3_launcher.py"
    goto :end
)

echo 未找到 Python。请先安装 Python 3.9+（勾选 Add Python to PATH），或使用 python.org 官方安装包（自带 tkinter）。
pause

:end
if %errorlevel% neq 0 pause
