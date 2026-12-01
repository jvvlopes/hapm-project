@echo off
title HAPM - 3_INICIAR_HAPM
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_windows.ps1" %*
echo.
pause
