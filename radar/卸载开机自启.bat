@echo off
chcp 65001 >nul
schtasks /delete /tn "采购意向雷达" /f
echo.
echo 已取消开机自启。
pause
