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

if not exist "%DST%\h3-autovideo-skillpack" mkdir "%DST%\h3-autovideo-skillpack"
copy /Y "%SRC%SKILL.md" "%DST%\h3-autovideo-skillpack\SKILL.md" >nul
echo   [OK] h3-autovideo-skillpack (root)

rem Record repo root so installed skills resolve references/schemas/tools.
> "%DST%\h3-autovideo-skillpack\SKILLPACK_ROOT" echo %SRC:~0,-1%

set COUNT=0
for /d %%D in ("%SRC%skills\*") do (
  if exist "%%D\SKILL.md" (
    set NAME=%%~nxD
    if not exist "%DST%\%%~nxD" mkdir "%DST%\%%~nxD"
    copy /Y "%%D\SKILL.md" "%DST%\%%~nxD\SKILL.md" >nul
    echo   [OK] %%~nxD
    set /a COUNT+=1
  )
)

echo.
echo Done: !COUNT! sub-skills installed (auto-discovered). Restart DSH to load.
echo Repo root recorded in SKILLPACK_ROOT.
echo NOTE: skill docs only; Python runner / tools / schemas stay in this repo.
echo.
pause
