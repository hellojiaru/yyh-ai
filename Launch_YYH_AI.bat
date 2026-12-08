@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title Yu Yu Hakusho: Makyou Toitsusen — YYH-AI 3.0 Desktop Client
cd /d "%~dp0"

set "ELEC_EXE=%~dp0electron_client\node_modules\electron\dist\electron.exe"

if exist "%ELEC_EXE%" (
    if not exist "scripts\launcher_api.py" (
        echo [Error] scripts\launcher_api.py not found! Please extract the entire ZIP archive to a folder first.
        echo.
        pause
        exit /b 1
    )
    start "" /D "%~dp0electron_client" "%ELEC_EXE%" "%~dp0electron_client" --lang en %*
    exit /b 0
)

echo [Info] Electron 3.0 runtime not found; falling back to classic Tk launcher...
call "%~dp0启动_经典启动器_Tk.bat" --default-lang en %*
exit /b %ERRORLEVEL%
