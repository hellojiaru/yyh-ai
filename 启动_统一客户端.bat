@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title 幽游白书 · 魔强统一战 — 统一桌面客户端
cd /d "%~dp0"

set "ELEC_EXE=%~dp0electron_client\node_modules\electron\dist\electron.exe"

if not exist "%ELEC_EXE%" (
    echo [提示] 尚未检测到 Electron 运行时，正在自动安装依赖...
    pushd "%~dp0electron_client"
    call npm install --no-audit --no-fund
    set "NPM_ERR=%ERRORLEVEL%"
    popd
    if not "%NPM_ERR%"=="0" (
        echo [错误] npm install 失败，请检查 Node.js 与网络连接。
        echo.
        pause
        exit /b 1
    )
)

if not exist "%ELEC_EXE%" (
    echo [错误] 找不到 Electron 可执行文件：%ELEC_EXE%
    echo.
    pause
    exit /b 1
)

start "" /D "%~dp0electron_client" "%ELEC_EXE%" "%~dp0electron_client" %*
if errorlevel 1 (
    echo [错误] 启动 Electron 客户端失败！
    echo.
    pause
    exit /b 1
)
exit /b 0
