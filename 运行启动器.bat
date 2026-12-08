@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title 幽游白书 · 魔强统一战 — YYH-AI 3.0 统一客户端
cd /d "%~dp0"

set "ELEC_EXE=%~dp0electron_client\node_modules\electron\dist\electron.exe"

if not exist "%ELEC_EXE%" (
    echo [错误] 找不到 Electron 3.0 运行时：%ELEC_EXE%
    echo 请先将整个压缩包完整解压到一个普通文件夹，再双击「运行启动器.bat」。
    echo.
    pause
    exit /b 1
)

if not exist "scripts\launcher_api.py" (
    echo [错误] 找不到 scripts\launcher_api.py ！请确认压缩包已完整解压。
    echo.
    pause
    exit /b 1
)

start "" /D "%~dp0electron_client" "%ELEC_EXE%" "%~dp0electron_client" %*
exit /b 0
