@echo off
rem One-click start: ComfyUI server (hidden) + H3 pipeline runner
rem Arguments are passed through to run_all.py, e.g. --config project_s01_preview.json
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_gen.ps1" %*
pause
