@echo off
REM One-time setup (Windows). Requires Python 3.10-3.12 from python.org (tick "Add to PATH").
python -m venv venv || goto :err
call venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt || goto :err
python generate_sample_videos.py
python -m database.init_db
echo.
echo Setup complete. Start the system with run_windows.bat
pause
exit /b 0
:err
echo Setup failed - see messages above.
pause
