@echo off
rem One-click stop: interrupt + clear queue + stop server/runner processes
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_gen.ps1"
pause
