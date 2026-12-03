@echo off
setlocal
where py.exe >nul 2>&1
if not errorlevel 1 (
    py -3 "%~dp0windows\windows_host_check.py" %*
    exit /b
)
where python.exe >nul 2>&1
if errorlevel 1 (
    echo Python 3 is required. Install it from https://www.python.org/downloads/windows/
    exit /b 2
)
python "%~dp0windows\windows_host_check.py" %*
exit /b
