@echo off
setlocal EnableDelayedExpansion
set "HERE=%~dp0"
if not defined H3_SKILLPACK_ROOT set "H3_SKILLPACK_ROOT=%HERE%."
if not defined H3AV_PYTHON set "H3AV_PYTHON=python"

rem 无参数 = 打开工程台 UI：换成 pythonw 启动，不弹命令行黑框。
rem 带参数 = CLI：普通 python，保留 stdout（AI / 脚本调用）。
if "%~1"=="" (
  set "PYW=%H3AV_PYTHON%"
  for %%P in ("%H3AV_PYTHON%") do if /i "%%~nxP"=="python.exe" if exist "%%~dpPpythonw.exe" set "PYW=%%~dpPpythonw.exe"
  start "" !PYW! "%H3_SKILLPACK_ROOT%\launcher\entry.py" --gui
) else (
  "%H3AV_PYTHON%" "%H3_SKILLPACK_ROOT%\launcher\entry.py" %*
  exit /b %errorlevel%
)
exit /b 0
