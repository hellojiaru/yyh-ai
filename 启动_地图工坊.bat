@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ===================================================================
echo   幽游白书 · 魔强统一战 — 地图工坊 (YYH Stage Studio v1.0)
echo ===================================================================
if exist "%~dp0runtime\python.exe" (
    "%~dp0runtime\python.exe" "%~dp0stage_studio\run_stage_studio.py" %*
) else (
    python "%~dp0stage_studio\run_stage_studio.py" %*
)
pause
