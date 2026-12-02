@echo off
title ZeroManaHQ AI YT Studio
cd /d D:\youtubechannel
"D:\youtubechannel\.venv\Scripts\python.exe" "D:\youtubechannel\studio_desktop.py"
if %errorlevel% neq 0 pause
