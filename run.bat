@echo off
cd /d "%~dp0"
if exist "cs2afk.exe" (
    set "CS2AFK_EXE=%CD%\cs2afk.exe"
    set "CS2AFK_DIR=%CD%"
    echo Requesting administrator permission to run cs2afk...
    powershell -NoProfile -Command "try { Start-Process -FilePath $env:CS2AFK_EXE -ArgumentList '--hide-console' -WorkingDirectory $env:CS2AFK_DIR -Verb RunAs -ErrorAction Stop } catch { Write-Error $_; exit 1 }"
    if errorlevel 1 (
        echo Could not start cs2afk as administrator. Approve the UAC prompt and try again.
        pause
        exit /b 1
    )
    exit /b 0
)
if not exist "venv\Scripts\python.exe" (
    python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
    if errorlevel 1 (
        echo Python 3.11 or newer is required for running from source.
        pause
        exit /b 1
    )
    echo Creating an isolated Python environment...
    python -m venv venv
    if errorlevel 1 (
        echo Could not create the virtual environment. Install Python 3 and try again.
        pause
        exit /b 1
    )
)
"venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo The existing virtual environment needs Python 3.11 or newer. Delete venv and try again.
    pause
    exit /b 1
)
"venv\Scripts\python.exe" -c "import qrcode, cryptography, pystray, PIL; assert int(PIL.__version__.split('.')[0]) >= 13" >nul 2>&1
if errorlevel 1 (
    echo Installing dependencies...
    "venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Installation failed. Install Python and pip, then try again.
        pause
        exit /b 1
    )
)
set "CS2AFK_PYTHON=%CD%\venv\Scripts\python.exe"
set "CS2AFK_SCRIPT=%CD%\cs2afk.py"
set "CS2AFK_DIR=%CD%"
echo Requesting administrator permission to run cs2afk...
powershell -NoProfile -Command "try { Start-Process -FilePath $env:CS2AFK_PYTHON -ArgumentList ('\"' + $env:CS2AFK_SCRIPT + '\" --hide-console') -WorkingDirectory $env:CS2AFK_DIR -Verb RunAs -ErrorAction Stop } catch { Write-Error $_; exit 1 }"
if errorlevel 1 (
    echo Could not start cs2afk as administrator. Approve the UAC prompt and try again.
    pause
    exit /b 1
)
