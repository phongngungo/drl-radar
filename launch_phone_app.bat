@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [HUST DRL Radar] Khoi dong Server + HTTPS Tunnel cho dien thoai...
start "HUST DRL Radar Server" cmd /k "call start.bat"
timeout /t 4 /nobreak >nul
call start_tunnel.bat
