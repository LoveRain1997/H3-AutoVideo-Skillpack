@echo off
setlocal
rem Thin wrapper around start_gen.ps1 (forwards all arguments via %%*; contains no generation logic).
rem Modes:
rem   (default) / --submit / --resume : submit generation (continue unfinished segments; skip completed ones).
rem                                     Add --regenerate to force rerun (--force-rerun; combine with --segments).
rem   --serve-only (--service-only)   : start locked engine service ONLY, do NOT submit any generation.
rem   --stop                          : stop managed processes from run.pid / server.pid and exit.
rem   --preview                       : preview project config only (no service, no generation).
set "PS1=%~dp0start_gen.ps1"
if not exist "%PS1%" (
  echo [H3] start_gen.ps1 not found next to this launcher.
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%PS1%" %*
set "runCode=%ERRORLEVEL%"
set "noPause="
for %%A in (%*) do (
  if /I "%%~A"=="--preview" set "noPause=1"
  if /I "%%~A"=="--dry-run" set "noPause=1"
  if /I "%%~A"=="--silent" set "noPause=1"
  if /I "%%~A"=="--no-interactive" set "noPause=1"
  if /I "%%~A"=="--detach" set "noPause=1"
  if /I "%%~A"=="--stop" set "noPause=1"
)
if not defined noPause pause
exit /b %runCode%
