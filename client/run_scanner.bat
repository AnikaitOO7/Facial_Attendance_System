@echo off
echo ============================================
echo   QantAI Attendance — Scanner Kiosk
echo ============================================
echo.

:: Navigate to project root (parent of client/)
cd /d "%~dp0.."

where conda >nul 2>nul
if %errorlevel% neq 0 (
    echo [Error] Conda not found. Open Anaconda Prompt.
    pause
    exit /b
)

call conda info --envs | findstr "attendance_env" >nul
if %errorlevel% neq 0 (
    echo [Info] Creating environment...
    call conda env create -f environment.yml
    if %errorlevel% neq 0 ( echo [Error] Failed. & pause & exit /b )
    echo [Success] Environment created.
)

echo [Info] Activating environment...
call conda activate attendance_env

echo [Info] Working directory: %cd%
echo [Info] Starting Scanner Kiosk on http://localhost:5000
echo [Info] Server must be running on http://localhost:8000
echo.
python -m uvicorn client.app.main:app --host 127.0.0.1 --port 5000 --reload

pause
