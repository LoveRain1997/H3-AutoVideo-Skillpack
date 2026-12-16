@echo off
chcp 65001 >nul
setlocal
rem Shared installer: never overwrite user-edited files; nonzero on conflicts.
set "SRC=%~dp0"
if not defined H3AV_PYTHON set "H3AV_PYTHON=python"
"%H3AV_PYTHON%" "%SRC%scripts\h3av.py" install-dsh
set "RC=%ERRORLEVEL%"
echo.
pause
exit /b %RC%
