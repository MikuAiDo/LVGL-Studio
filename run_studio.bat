@echo off
setlocal
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    echo Python 3 was not found on PATH. Install Python and the project requirements, then retry.
    pause
    exit /b 1
)
python -c "import PySide6, PIL" >nul 2>nul
if errorlevel 1 (
    echo Missing dependencies. Run: python -m pip install -r requirements.txt
    pause
    exit /b 1
)
python -m studio.app %*
if errorlevel 1 pause
endlocal
