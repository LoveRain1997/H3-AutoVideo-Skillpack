@echo off
chcp 65001 >nul
title H3 一键启动
rem 一键启动：引擎服务（隐藏窗口；ComfyUI 或 tela serve）+ H3 流水线 Runner
rem 参数原样传给 run_all.py，例如 --config project_s01_preview.json
echo ==================================================
echo   H3 一键启动
echo   - 双击运行：选择工程和段范围，沿用已锁定的引擎
echo   - 仅查看方案：一键启动.bat --preview
echo   - 命令行参数原样传给 Runner，例如 --config project_s01_preview.json
echo   - 参数给全时不再弹交互，适合脚本调用
echo   - 关闭本窗口 = 同时停止引擎服务与 Runner
echo ==================================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_gen.ps1" %*
set "runCode=%ERRORLEVEL%"
if /I not "%~1"=="--preview" pause
exit /b %runCode
