@echo off
chcp 65001 >nul
cd /d "%~dp0"

if "%STATE_ENCRYPTION_KEY%"=="" (
  set /p STATE_ENCRYPTION_KEY="Dan STATE_ENCRYPTION_KEY (bo trong neu chi cap nhat local): "
)

backend\.venv\Scripts\python.exe -m backend.tools.refresh_datve_token
pause
