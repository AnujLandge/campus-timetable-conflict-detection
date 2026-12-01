@echo off
REM Double-click to start the Campus Timetable app (Windows).
REM Keep the window that opens; close it to stop the app.
cd /d "%~dp0"

".venv\Scripts\python.exe" -c "import streamlit, pandas, plotly" 2>nul
if errorlevel 1 (
  echo First-time setup: installing libraries ^(about 1 minute^)...
  python -m venv .venv || (echo Python is not installed. Get it from python.org, then try again. & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || (echo Install failed - check your internet and try again. & pause & exit /b 1)
)

REM use the first free port from 8501 (an older copy of the app may still be running)
set PORT=8501
:findport
netstat -ano | findstr /R /C:":%PORT% .*LISTENING" >nul && (set /a PORT+=1 & goto findport)

echo Starting the app... your browser will open at http://localhost:%PORT%
start "" /b ".venv\Scripts\python.exe" -m streamlit run dashboard\app.py --server.headless true --server.port %PORT%
timeout /t 5 /nobreak >nul
start "" http://localhost:%PORT%
echo.
echo App is running. Close this window to stop it.
pause >nul
