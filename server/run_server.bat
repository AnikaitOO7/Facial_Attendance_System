@echo off
echo ============================================
echo   QantAI Attendance — Admin Server
echo ============================================
echo.

:: Navigate to project root (parent of server/)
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
echo [Info] Starting Admin Server on http://localhost:8000
echo.
python -m uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --reload

pause
