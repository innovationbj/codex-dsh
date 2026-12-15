@echo off
setlocal
wsl.exe --cd "%~dp0." --exec python3 -B bj-ai-monitor/server.py --local --open %*
if errorlevel 1 pause
