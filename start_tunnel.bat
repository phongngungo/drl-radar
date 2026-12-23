@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "CF=cloudflared"
where cloudflared >nul 2>nul
if errorlevel 1 (
  if exist "tools\cloudflared.exe" (
    set "CF=%~dp0tools\cloudflared.exe"
  ) else if exist "C:\Program Files (x86)\cloudflared\cloudflared.exe" (
    set "CF=C:\Program Files (x86)\cloudflared\cloudflared.exe"
  ) else (
    echo [LOI] Chua tim thay cloudflared.exe trong PATH hoac tools\cloudflared.exe
    pause
    exit /b 1
  )
)

echo [HUST DRL Radar] Mo Cloudflare Quick Tunnel HTTPS cho dien thoai...
echo Nhan Ctrl+C de dung tunnel.
"%CF%" tunnel --url http://127.0.0.1:8000 --protocol http2 --no-autoupdate
