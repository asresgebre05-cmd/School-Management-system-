@echo off
setlocal
cd /d "%~dp0"
title Beata School Management System
where py >nul 2>nul
if errorlevel 1 (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python 3.10 or newer was not found. Install Python and enable Add to PATH.
    pause
    exit /b 1
  )
  set PYTHON=python
) else (
  set PYTHON=py -3
)
if not exist .venv\Scripts\python.exe (
  %PYTHON% -m venv .venv
  if errorlevel 1 goto failed
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
if errorlevel 1 goto failed
python -m pip install -r requirements.txt
if errorlevel 1 goto failed
if not exist uploads mkdir uploads
echo.
echo Beata School Management System is starting...
echo Open http://127.0.0.1:5000 in your browser.
echo Default admin: admin  Password: Admin@12345
echo Change the default password immediately after first login.
echo Press CTRL+C to stop the server.
echo.
python app.py
pause
exit /b 0
:failed
echo.
echo Setup failed. Check your internet connection and Python installation.
pause
exit /b 1
