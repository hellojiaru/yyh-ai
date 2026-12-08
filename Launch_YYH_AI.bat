@echo off
setlocal EnableExtensions
title Yu Yu Hakusho: Makyou Toitsusen - YYH-AI 3.0 Desktop Client
cd /d "%~dp0"

set "ELEC_EXE=%~dp0electron_client\node_modules\electron\dist\electron.exe"
if not exist "%ELEC_EXE%" goto :err_electron
if not exist "%~dp0scripts\launcher_api.py" goto :err_api

start "" /D "%~dp0electron_client" "%ELEC_EXE%" "%~dp0electron_client" --lang en %*
exit /b 0

:err_electron
echo [ERROR] Electron 3.0 runtime not found.
echo Please extract the entire ZIP archive to a normal folder first,
echo then double-click Launch_YYH_AI.bat again.
echo.
pause
exit /b 1

:err_api
echo [ERROR] scripts\launcher_api.py not found.
echo Please extract the entire ZIP archive cleanly to a normal folder first.
echo.
pause
exit /b 1
