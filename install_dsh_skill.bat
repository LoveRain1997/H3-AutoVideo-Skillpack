@echo off
chcp 65001 >nul
title Install H3-AutoVideo skills into DeepSeek Harness
setlocal

rem Install this skillpack's SKILL.md files into DSH skills directory.
rem IMPORTANT: DSH auto-discovers skills from ~/.dsh/skills/<name>/SKILL.md.
rem It does NOT need a TS plugin, npm package or cordis patch.
rem Safe to re-run: overwrites only the h3-* / dance-* / novel-to-assets /
rem intent-router / music-analysis / workflow-* / cf-workflow-* / video-segment-* / python-script-* folders.

set "SRC=%~dp0"
set "DST=%USERPROFILE%\.dsh\skills"

if not exist "%DST%" mkdir "%DST%"
echo Installing DSH skills to: %DST%
echo.

for %%D in (
  root
  cf-workflow-analyzer
  dance-choreography
  dance-director
  h3-camera-director
  h3-multimodal-prompt
  intent-router
  music-analysis
  novel-to-assets
  python-script-generator
  video-segment-planner
  workflow-adapter
) do (
  if "%%D"=="root" (
    if not exist "%DST%\h3-autovideo-skillpack" mkdir "%DST%\h3-autovideo-skillpack"
    copy /Y "%SRC%SKILL.md" "%DST%\h3-autovideo-skillpack\SKILL.md" >nul
    echo   [OK] h3-autovideo-skillpack
  ) else (
    if not exist "%DST%\%%D" mkdir "%DST%\%%D"
    copy /Y "%SRC%skills\%%D\SKILL.md" "%DST%\%%D\SKILL.md" >nul
    echo   [OK] %%D
  )
)

echo.
echo Done. Restart DeepSeek Harness to load the skills.
echo NOTE: This copies skill docs only. The Python runner, tools and schemas
echo stay in this repository; DSH skills reference them by absolute path.
echo.
pause
