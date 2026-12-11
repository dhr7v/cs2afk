@echo off
cd /d "%~dp0"
python -c "import qrcode, cryptography" >nul 2>&1
if errorlevel 1 (
    echo Installing the QR code and encryption dependencies...
    python -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Installation failed. Install Python and pip, then try again.
        pause
        exit /b 1
    )
)
python cs2afk.py
pause
