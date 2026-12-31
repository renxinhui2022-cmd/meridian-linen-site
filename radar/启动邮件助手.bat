@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "data\mailer.paused" del "data\mailer.paused" >nul 2>nul
set "PY=C:\Users\Administrator\AppData\Local\Doubao\User Data\sandbox_runtime\bases\ca52cca8393ceb2a8741a52854fa7fa0\python\pythonw.exe"
start "" "%PY%" "mailer.py"
timeout /t 2 >nul
start "" "http://127.0.0.1:8778/"
