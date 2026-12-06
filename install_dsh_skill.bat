@echo off
chcp 65001 >nul
title Install H3-AutoVideo skills into DeepSeek Harness
setlocal enabledelayedexpansion

rem Install ALL skills by scanning skills\*\SKILL.md (no hardcoded list).
rem NOTE: skill docs only; runner/tools/schemas stay in this repo.

set "SRC=%~dp0"
set "DST=%USERPROFILE%\.dsh\skills"

if not exist "%DST%" mkdir "%DST%"
echo Installing DSH skills to: %DST%
echo.

set COUNT=0
set CONFLICTS=0
if not exist "%DST%\h3-autovideo-skillpack" mkdir "%DST%\h3-autovideo-skillpack"
call :INSTALL_SKILL "%SRC%SKILL.md" "%DST%\h3-autovideo-skillpack\SKILL.md" "h3-autovideo-skillpack (root)"
if errorlevel 2 goto FAIL

rem Record repo root so installed skills resolve references/schemas/tools.
> "%DST%\h3-autovideo-skillpack\SKILLPACK_ROOT" echo %SRC:~0,-1%

for /d %%D in ("%SRC%skills\*") do (
  if exist "%%D\SKILL.md" (
    if not exist "%DST%\%%~nxD" mkdir "%DST%\%%~nxD"
    call :INSTALL_SKILL "%%D\SKILL.md" "%DST%\%%~nxD\SKILL.md" "%%~nxD"
    if errorlevel 2 goto FAIL
    set /a COUNT+=1
  )
)

rem Install tools/ audio splitter as a first-class skill (has scripts+refs).
if exist "%SRC%tools\audio-lyric-splitter\SKILL.md" (
  if not exist "%DST%\audio-lyric-splitter" mkdir "%DST%\audio-lyric-splitter"
  call :INSTALL_SKILL "%SRC%tools\audio-lyric-splitter\SKILL.md" "%DST%\audio-lyric-splitter\SKILL.md" "audio-lyric-splitter (tools/)"
  if errorlevel 2 goto FAIL
  set /a COUNT+=1
)

echo.
if !CONFLICTS! GTR 0 echo Conflicts kept: !CONFLICTS! (user edits never overwritten).
echo Done: !COUNT! skills installed (auto-discovered). Restart DSH to load.
echo Repo root recorded in SKILLPACK_ROOT.
echo NOTE: skill docs only; Python runner / tools / schemas stay in this repo.
echo.
pause
exit /b 0

REM --- Install one skill file, never overwriting user edits ---
:INSTALL_SKILL
set "S_SRC=%~1"
set "S_DST=%~2"
set "S_LBL=%~3"
if not exist "%S_SRC%" (
  echo   [FAIL] %S_LBL%: source missing
  exit /b 2
)
if exist "%S_DST%" (
  fc /B "%S_SRC%" "%S_DST%" >nul 2>&1
  if errorlevel 1 (
    echo   [CONFLICT] %S_LBL% - installed skill differs from official; kept your version.
    echo      Compare: fc /B "%S_DST%" "%S_SRC%"
    set /a CONFLICTS+=1
    exit /b 0
  )
)
copy /Y "%S_SRC%" "%S_DST%" >nul
if errorlevel 1 exit /b 2
if not exist "%S_DST%" exit /b 2
echo   [OK] %S_LBL%
exit /b 0

:FAIL
echo.
echo [FAIL] Installation failed at: %CD%
echo Check source files and write permissions, then re-run.
echo.
pause
exit /b 1
