@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title Yu Yu Hakusho: Makyou Toitsusen — YYH-AI 3.0 Desktop Client
cd /d "%~dp0"

set "ELEC_EXE=%~dp0electron_client\node_modules\electron\dist\electron.exe"

if not exist "%ELEC_EXE%" (
    echo [Error] Electron 3.0 runtime not found: %ELEC_EXE%
    echo Please extract the entire ZIP archive to a normal folder before double-clicking Launch_YYH_AI.bat.
    echo.
    pause
    exit /b 1
)

if not exist "scripts\launcher_api.py" (
    echo [Error] scripts\launcher_api.py not found! Please verify the archive was extracted cleanly.
    echo.
    pause
    exit /b 1
)

start "" /D "%~dp0electron_client" "%ELEC_EXE%" "%~dp0electron_client" --lang en %*
exit /b 0
