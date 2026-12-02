@echo off
title FraudShield Launcher
cd /d "%~dp0"

set "FRAUDSHIELD_AUTO_DRIFT=1"

echo Automatic Drift Monitoring Enabled.

echo Starting FraudShield Backend...
start "FraudShield Backend" cmd /k "python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"

echo Starting FraudShield Frontend...
start "FraudShield Frontend" cmd /k "cd /d ""%~dp0frontend"" && npm run dev"

echo Waiting for startup...
timeout /t 8 /nobreak >nul

echo Opening FraudShield...
start "" "http://127.0.0.1:5173"

exit