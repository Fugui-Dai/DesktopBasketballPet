@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m desktop_basketball_pet %*
    exit /b %errorlevel%
)

where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python -m desktop_basketball_pet %*
    exit /b %errorlevel%
)

python -m desktop_basketball_pet %*
exit /b %errorlevel%