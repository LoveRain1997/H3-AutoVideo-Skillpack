@echo off
setlocal
set "PS1=%~dp0start_gen.ps1"
if not exist "%PS1%" (
  echo [H3] start_gen.ps1 not found next to this launcher.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%" %*
set "runCode=%ERRORLEVEL%"
if /I not "%~1"=="--preview" if /I not "%~1"=="--silent" if /I not "%~1"=="--detach" pause
exit /b %runCode%