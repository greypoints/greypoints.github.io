@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "%~dp0sync_sifu.py" %*
set "sync_exit=%errorlevel%"
pause
exit /b %sync_exit%
