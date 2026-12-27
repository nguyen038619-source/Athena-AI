@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m teacher_model.harness.ask
) else (
    python -m teacher_model.harness.ask
)
if errorlevel 1 echo See teacher_model\harness\README.md for setup instructions.
pause
