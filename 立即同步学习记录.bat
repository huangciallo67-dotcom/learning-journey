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
echo [提示] 部分来源未完成。请查看上方结果并核对已写入的记录，失败来源保留原位置。
pause
exit /b 1
:done
echo.
echo 已刷新看板。等待数据的来源请查看上方说明。
pause
exit /b 0
