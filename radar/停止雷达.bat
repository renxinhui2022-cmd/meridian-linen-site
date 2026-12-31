@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo paused>"data\radar.paused"

echo 正在停止采购意向雷达...
powershell -NoProfile -Command "try{Invoke-WebRequest -Uri 'http://127.0.0.1:8777/api/quit' -Method POST -TimeoutSec 3 -UseBasicParsing | Out-Null; Write-Output '  已发送退出指令'}catch{Write-Output '  看板未响应，尝试直接结束进程'}" 2>nul

timeout /t 2 >nul

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8777" ^| findstr LISTENING') do (
    taskkill /f /pid %%a >nul 2>nul
)
echo 已停止。
timeout /t 2 >nul