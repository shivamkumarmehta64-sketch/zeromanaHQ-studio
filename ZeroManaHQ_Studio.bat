@echo off
title ZeroManaHQ Control Center
cd /d D:\youtubechannel

powershell -NoProfile -Command "if ((Test-NetConnection -ComputerName 127.0.0.1 -Port 8766 -InformationLevel Quiet)) { $edge = @('C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe','C:\Program Files\Microsoft\Edge\Application\msedge.exe','C:\Program Files\Google\Chrome\Application\chrome.exe') | Where-Object { Test-Path $_ } | Select-Object -First 1; if ($edge) { Start-Process $edge '--app=http://127.0.0.1:8766/' } else { Start-Process 'http://127.0.0.1:8766/' }; exit 0 } else { exit 1 }"
if %errorlevel%==0 exit /b 0

"D:\youtubechannel\.venv\Scripts\python.exe" "D:\youtubechannel\studio_control.py" --port 8766 --open
pause
