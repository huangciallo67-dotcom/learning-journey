@echo off
chcp 65001 >nul
setlocal
echo ============================================
echo   学习旅程 · 剪贴板一键导入学习小结 / 对话
echo ============================================
where python >nul 2>&1
if errorlevel 1 goto trylauncher
python -B "%~dp0scripts\import_clipboard.py" --open
if not errorlevel 1 goto done
goto failed
:trylauncher
py -3.12 -B "%~dp0scripts\import_clipboard.py" --open
if not errorlevel 1 goto done
:failed
echo.
echo [提示] 导入未完成。请先复制包含学科/知识点的学习小结或对话片段后重试，历史记录未受影响。
pause
exit /b 1
:done
echo.
echo 导入成功，已刷新离线仪表盘。
pause
exit /b 0
