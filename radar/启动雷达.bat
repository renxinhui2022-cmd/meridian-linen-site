@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "data\radar.paused" del "data\radar.paused" >nul 2>nul

if exist "data\radar.lock" del "data\radar.lock" >nul 2>nul

set "PY=C:\Users\Administrator\AppData\Local\Doubao\User Data\sandbox_runtime\bases\ca52cca8393ceb2a8741a52854fa7fa0\python\pythonw.exe"
start "" "%PY%" "monitor.py"