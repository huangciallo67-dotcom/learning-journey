@echo off
setlocal
where python >nul 2>&1
if errorlevel 1 goto trylauncher
python -B "%~dp0scripts\journey.py" dashboard --open
if not errorlevel 1 exit /b 0
goto failed
:trylauncher
py -3.12 -B "%~dp0scripts\journey.py" dashboard --open
if not errorlevel 1 exit /b 0
:failed
echo Check Python 3.12 and the data folder. No existing records were deleted.
pause
exit /b 1
