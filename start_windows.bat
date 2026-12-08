@echo off
chcp 65001 >nul
title H3 工作流启动器
cd /d "%~dp0"
if /I "%~1"=="--check" goto :env_check
if /I "%~1"=="--serve" goto :env_serve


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

:env_check
python "%~dp0tools\media_env.py" doctor
goto :end

:env_serve
python "%~dp0tools\media_env.py" serve
goto :end

:end
if %errorlevel% neq 0 pause
