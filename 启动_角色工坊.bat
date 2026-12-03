@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ===================================================================
echo   幽游白书 · 魔强统一战 — 角色工坊 (YYH Character Studio)
echo ===================================================================
if exist "%~dp0runtime\python.exe" (
    "%~dp0runtime\python.exe" "%~dp0character_studio\run_studio.py" %*
) else (
    python "%~dp0character_studio\run_studio.py" %*
)
pause
