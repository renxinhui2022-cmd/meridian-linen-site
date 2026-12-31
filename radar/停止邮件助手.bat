@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo paused>"data\mailer.paused"
powershell -NoProfile -Command "Get-CimInstance Win32_Process ^| Where-Object { $_.CommandLine -like '*reddit-buyer-radar\mailer.py*' } ^| ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Gmail 开发信中心已停止；采购雷达不受影响。
pause
