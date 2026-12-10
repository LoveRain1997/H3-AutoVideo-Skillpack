@echo off
setlocal
set "HERE=%~dp0"
if not defined H3AV_PYTHON set "H3AV_PYTHON=python"
if not defined H3_SKILLPACK_ROOT set "H3_SKILLPACK_ROOT=%HERE%."
"%H3AV_PYTHON%" "%H3_SKILLPACK_ROOT%\launcher\entry.py" %*
if errorlevel 1 pause
exit /b %errorlevel%
