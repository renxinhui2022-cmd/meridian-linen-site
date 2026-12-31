@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [%date% %time%] 每日增量开始 >> data\radar.log
python pallet_buyers.py 40 >> data\pallet_run.txt 2>&1
python cis_buyers.py 60 >> data\cis_run.txt 2>&1
echo [%date% %time%] 每日增量结束 >> data\radar.log
