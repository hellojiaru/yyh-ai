@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title 幽游白书 · 魔强统一战 AI 启动器
cd /d "%~dp0"

if not exist "emulator\EmuHawk.exe" (
    echo [错误] 找不到 emulator\EmuHawk.exe ！
    echo 请先将整个压缩包完整解压到一个文件夹，再双击「运行启动器.bat」。
    echo.
    pause
    exit /b 1
)

if not exist "scripts\play_vs_ai.py" (
    echo [错误] 找不到 scripts\play_vs_ai.py ！
    echo 请确认压缩包已完整解压。
    echo.
    pause
    exit /b 1
)

set "PYW_EXE="
set "PY_EXE="
if exist "runtime\pythonw.exe" set "PYW_EXE=%~dp0runtime\pythonw.exe"
if exist "runtime\python.exe" set "PY_EXE=%~dp0runtime\python.exe"
if not defined PYW_EXE if exist "C:\Python312\pythonw.exe" set "PYW_EXE=C:\Python312\pythonw.exe"
if not defined PY_EXE if exist "C:\Python312\python.exe" set "PY_EXE=C:\Python312\python.exe"
if not defined PYW_EXE (
    for /f "delims=" %%I in ('where pythonw 2^>nul') do (
        if not defined PYW_EXE set "PYW_EXE=%%I"
    )
)
if not defined PY_EXE (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        if not defined PY_EXE set "PY_EXE=%%I"
    )
)

if not defined PYW_EXE if not defined PY_EXE (
    echo [错误] 未找到 Python 运行环境！
    echo 请确认 runtime\pythonw.exe 存在，或已安装 Python 3.12。
    echo.
    pause
    exit /b 1
)

if not "%~1"=="" (
    "%PY_EXE%" -u "scripts\play_vs_ai.py" %*
    exit /b %ERRORLEVEL%
)

if defined PYW_EXE (
    start "" "%PYW_EXE%" "scripts\play_vs_ai.py"
    exit /b 0
)

"%PY_EXE%" -u "scripts\play_vs_ai.py"
if errorlevel 1 pause
exit /b %ERRORLEVEL%
