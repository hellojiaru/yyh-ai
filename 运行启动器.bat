@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title 幽游白书 · 魔强统一战 — YYH-AI 3.0 统一客户端
cd /d "%~dp0"

set "ELEC_EXE=%~dp0electron_client\node_modules\electron\dist\electron.exe"

if exist "%ELEC_EXE%" (
    if not exist "scripts\launcher_api.py" (
        echo [错误] 找不到 scripts\launcher_api.py ！请确认压缩包已完整解压到一个普通文件夹。
        echo.
        pause
        exit /b 1
    )
    start "" /D "%~dp0electron_client" "%ELEC_EXE%" "%~dp0electron_client" %*
    exit /b 0
)

echo [提示] 未检测到 Electron 3.0 运行时，自动回退经典启动器...
call "%~dp0启动_经典启动器_Tk.bat" %*
exit /b %ERRORLEVEL%
