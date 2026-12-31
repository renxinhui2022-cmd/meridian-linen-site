@echo off
chcp 65001 >nul
cd /d "%~dp0"
schtasks /create /tn "采购意向雷达" /tr "\"%~dp0启动雷达.bat\"" /sc onlogon /rl limited /f
echo.
echo 已设置开机自动启动。如需取消，运行 卸载开机自启.bat
pause
