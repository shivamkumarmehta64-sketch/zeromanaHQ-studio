@echo off
title ZeroManaHQ AI YT Studio
cd /d D:\youtubechannel
if exist "D:\youtubechannel\dist\ZeroManaHQ_Studio\ZeroManaHQ_Studio.exe" (
    start "" "D:\youtubechannel\dist\ZeroManaHQ_Studio\ZeroManaHQ_Studio.exe" %*
    exit /b 0
)
"D:\youtubechannel\.venv\Scripts\python.exe" "D:\youtubechannel\studio_desktop.py" %*
if %errorlevel% neq 0 pause
