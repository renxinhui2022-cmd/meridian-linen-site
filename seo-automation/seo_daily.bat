@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [%date% %time%] SEO daily run start >> logs\daily.log
python seo_health.py >> logs\health_run.txt 2>&1
echo [%date% %time%] health exit=%ERRORLEVEL% >> logs\daily.log
python draft_journal.py >> logs\draft_run.txt 2>&1
echo [%date% %time%] draft exit=%ERRORLEVEL% >> logs\daily.log
echo [%date% %time%] SEO daily run end >> logs\daily.log
