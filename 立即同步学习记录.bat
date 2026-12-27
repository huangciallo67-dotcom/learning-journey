@echo off
chcp 65001 >nul
setlocal
echo ============================================
echo   学习旅程 · 立即同步学习记录并刷新仪表盘
echo ============================================
where python >nul 2>&1
if errorlevel 1 goto trylauncher
python -B "%~dp0scripts\auto_sync.py"
if not errorlevel 1 goto done
goto failed
:trylauncher
py -3.12 -B "%~dp0scripts\auto_sync.py"
if not errorlevel 1 goto done
:failed
echo.
echo [提示] 同步未能完成，历史记录和游标均已保留未改动。请检查 Python 3.12 或私有数据目录配置。
pause
exit /b 1
:done
echo.
echo 同步与看板刷新已完成。
pause
exit /b 0
