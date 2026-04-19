@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

echo.
echo === SSH Remote Directory Backup ===
echo.

set "PY_CMD="
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY_CMD=py -3"

if not defined PY_CMD (
    python --version >nul 2>nul
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [ERROR] Python 3 was not found.
    echo.
    echo Install Python 3.11 or newer from:
    echo https://www.python.org/downloads/
    echo.
    echo During installation enable:
    echo - Add python.exe to PATH
    echo - py launcher
    echo.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating local virtual environment: .venv
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo.
        echo [ERROR] Could not create virtual environment.
        echo Possible reasons:
        echo - Python installation is broken or incomplete.
        echo - The current folder is read-only.
        echo - Antivirus blocked venv creation.
        echo.
        echo Try reinstalling Python 3.11+ and run this file again.
        echo.
        pause
        exit /b 1
    )
)

set "VENV_PY=.venv\Scripts\python.exe"

"%VENV_PY%" -m pip --version >nul 2>nul
if errorlevel 1 (
    echo [INFO] pip was not found in venv. Trying ensurepip...
    "%VENV_PY%" -m ensurepip --upgrade
    if errorlevel 1 (
        echo.
        echo [ERROR] Could not install pip inside virtual environment.
        echo Try reinstalling Python with pip support enabled.
        echo.
        pause
        exit /b 1
    )
)

echo [INFO] Installing/updating dependencies...
"%VENV_PY%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
    echo.
    echo [ERROR] Dependencies were not installed.
    echo.
    echo Most common reasons:
    echo - No internet connection.
    echo - Firewall, proxy or antivirus blocks pip.
    echo - Python/pip cannot access pypi.org.
    echo.
    echo You can try manually:
    echo "%VENV_PY%" -m pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo.
echo [INFO] Starting backup tool...
echo.
"%VENV_PY%" backup_remote_directory.py %*
set "APP_EXIT=%ERRORLEVEL%"

echo.
if not "%APP_EXIT%"=="0" (
    echo [ERROR] Backup tool exited with code %APP_EXIT%.
) else (
    echo [OK] Finished.
)
echo.
pause
exit /b %APP_EXIT%
