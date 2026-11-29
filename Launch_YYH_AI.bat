@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
title Yu Yu Hakusho: Makyou Toitsusen - Live AI Launcher
cd /d "%~dp0"

if not exist "emulator\EmuHawk.exe" (
    echo [Error] emulator\EmuHawk.exe not found!
    echo Please extract the entire ZIP archive to a folder before double-clicking Launch_YYH_AI.bat.
    echo.
    pause
    exit /b 1
)

if not exist "scripts\play_vs_ai.py" (
    echo [Error] scripts\play_vs_ai.py not found!
    echo Please verify that the entire ZIP archive was extracted cleanly.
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
    echo [Error] Python runtime not found!
    echo Please verify runtime\pythonw.exe exists, or install Python 3.12.
    echo.
    pause
    exit /b 1
)

if not "%~1"=="" (
    "%PY_EXE%" -u "scripts\play_vs_ai.py" --default-lang en %*
    exit /b %ERRORLEVEL%
)

if defined PYW_EXE (
    start "" "%PYW_EXE%" "scripts\play_vs_ai.py" --default-lang en
    exit /b 0
)

"%PY_EXE%" -u "scripts\play_vs_ai.py" --default-lang en
if errorlevel 1 pause
exit /b %ERRORLEVEL%
