@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo [HUST DRL Radar] Khoi dong 1 cham...

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo [INFO] Da tao file .env tu .env.example (PIN mac dinh: 2026)
)

if not exist "backend\.venv\Scripts\python.exe" (
  echo [INFO] Tao moi truong ao Python...
  python -m venv backend\.venv
  backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
)

if not exist "frontend\dist\index.html" (
  echo [INFO] Build giao dien PWA...
  pushd frontend
  call npm install
  call npm run build
  popd
)

echo [INFO] Mo server tai http://localhost:8000
start "" http://localhost:8000
backend\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
