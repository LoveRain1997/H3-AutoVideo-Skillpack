@echo off
chcp 65001 >nul
title Motion Transfer H3 - progress window
cd /d "%~dp0"
echo ==================================================
echo   动作迁移 H3 - 请保持本窗口开启：
echo   窗口里是真实采样进度（节点/步数/上限）。
echo   常用参数（命令行直传，不弹交互）：
echo   --segments S01,S05 ^| --from-seg S01 --to-seg S05
echo   --rest-every 3 --rest-minutes 10 ^| --shutdown
echo   给 AI 静默跑：start.bat --silent（跳过提示，从已完成段续跑）
echo --------------------------------------------------
echo   Motion transfer H3 - keep this window open:
echo   real CF sampling progress (WS node/step/max).
echo   Run options are CLI flags (no interactive prompts):
echo   --segments S01,S05 | --from-seg S01 --to-seg S05
echo   --rest-every 3 --rest-minutes 10 | --shutdown
echo   Silent mode for AI: start.bat --silent
echo   (skips all prompts, resumes from existing segments).
echo ==================================================
echo.
where python >nul 2>nul
if %errorlevel%==0 (
    python "%~dp0run_all.py" %*
    goto :end
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "%~dp0run_all.py" %*
    goto :end
)
echo Python not found. Install Python 3.9+ (python.org).
:end
echo.
pause
