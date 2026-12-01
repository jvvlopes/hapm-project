@echo off
title HAPM - 2_CARREGAR_DEMO
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0load_demo_windows.ps1" %*
echo.
pause
