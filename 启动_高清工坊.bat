@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ===================================================================
echo   幽游白书 · 魔强统一战 — 高清工坊 (YYH HD Pack Studio v1.1)
echo ===================================================================
if exist "%~dp0runtime\python.exe" (
    "%~dp0runtime\python.exe" "%~dp0hd_studio\run_hd_studio.py" %*
) else (
    python "%~dp0hd_studio\run_hd_studio.py" %*
)
pause
