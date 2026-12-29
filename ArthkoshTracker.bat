@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "VENV_DIR="
set "SYS_PYTHON="
set "PYTHON_EXE="

:: 1. Auto-detect common virtual environment locations
if exist ".venv\Scripts\python.exe" (
    set "VENV_DIR=.venv"
) else if exist "venv\Scripts\python.exe" (
    set "VENV_DIR=venv"
) else if exist "..\..\.mlenv313\Scripts\python.exe" (
    set "VENV_DIR=..\..\.mlenv313"
)

:: 2. If no default virtual environment was found, ask if the user has one
if "!VENV_DIR!"=="" (
    echo No default virtual environment found ^(.venv or venv^).
    :ask_has_venv
    set "HAS_VENV="
    set /p "HAS_VENV=Do you have a virtual environment? (y/n): "
    if /i "!HAS_VENV!"=="n" goto :use_system_python
    if /i "!HAS_VENV!"=="no" goto :use_system_python
    if /i "!HAS_VENV!"=="y" goto :prompt_venv_path
    if /i "!HAS_VENV!"=="yes" goto :prompt_venv_path
    echo Please enter y or n.
    goto :ask_has_venv
)

goto :set_python_exe

:prompt_venv_path
set "USER_VENV="
set /p "USER_VENV=Enter virtual environment path (or press Enter to use system Python): "
if not "!USER_VENV!"=="" (
    set "USER_VENV=!USER_VENV:"=!"
    if exist "!USER_VENV!\Scripts\python.exe" (
        set "VENV_DIR=!USER_VENV!"
    ) else (
        echo [WARNING] Could not find Scripts\python.exe inside "!USER_VENV!".
        echo Automatically selecting installed system Python...
    )
)
goto :set_python_exe

:use_system_python
echo Automatically selecting installed Python from the system...
py -3 -c "import sys; sys.exit(0)" >nul 2>&1
if not errorlevel 1 (
    set "SYS_PYTHON=py -3"
) else (
    py -c "import sys; sys.exit(0)" >nul 2>&1
    if not errorlevel 1 (
        set "SYS_PYTHON=py"
    ) else (
        for /f "delims=" %%P in ('where python 2^>nul') do (
            if not defined SYS_PYTHON (
                echo "%%P" | findstr /i "WindowsApps\python.exe" >nul
                if errorlevel 1 set "SYS_PYTHON="%%P""
            )
        )
        if not defined SYS_PYTHON set "SYS_PYTHON=python"
    )
)

:set_python_exe
:: 3. Set Python executable path
if not "!VENV_DIR!"=="" (
    echo Using virtual environment: !VENV_DIR!
    set "PYTHON_EXE="!VENV_DIR!\Scripts\python.exe""
) else (
    if not defined SYS_PYTHON set "SYS_PYTHON=python"
    echo Using system Python: !SYS_PYTHON!
    set "PYTHON_EXE=!SYS_PYTHON!"
)

:: 4. Locate Streamlit app entry point directly
set "APP_PATH="
if exist "src\streamlit_app.py" (
    set "APP_PATH=src\streamlit_app.py"
) else if exist "app.py" (
    set "APP_PATH=app.py"
) else (
    echo [ERROR] Could not find src\streamlit_app.py or app.py in "%~dp0".
    pause
    endlocal
    exit /b 1
)

:: 5. Check for requirements.txt and install only if new or changed
set "REQ_PATH="
if exist "requirements.txt" (
    set "REQ_PATH=requirements.txt"
) else if exist "src\requirements.txt" (
    set "REQ_PATH=src\requirements.txt"
)

if not "!REQ_PATH!"=="" (
    set "STATE_DIR=%~dp0.launcher_state"
    if not exist "!STATE_DIR!" mkdir "!STATE_DIR!" >nul 2>&1
    set "HASH_FILE=!STATE_DIR!\requirements.sha256"
    set "NEW_HASH="

    for /f "skip=1 tokens=1" %%H in ('certutil -hashfile "!REQ_PATH!" SHA256 2^>nul') do (
        if not defined NEW_HASH set "NEW_HASH=%%H"
    )

    set "OLD_HASH="
    if exist "!HASH_FILE!" set /p "OLD_HASH="<"!HASH_FILE!"

    if defined NEW_HASH if "!NEW_HASH!"=="!OLD_HASH!" (
        echo Dependencies unchanged ^(!REQ_PATH!^). Skipping pip install.
    ) else (
        echo Checking and installing packages from !REQ_PATH!...
        call !PYTHON_EXE! -m pip install -r "!REQ_PATH!"
        if errorlevel 1 (
            echo.
            echo [ERROR] Failed to install dependencies from "!REQ_PATH!".
            pause
            endlocal
            exit /b 1
        )
        if defined NEW_HASH >"!HASH_FILE!" echo !NEW_HASH!
    )
) else (
    echo [INFO] No requirements.txt found. Skipping dependency install.
)

:: 6. Launch Streamlit app directly on port 8501
echo Starting Personal Finance ^& Budget Tracker on http://localhost:8501...
call !PYTHON_EXE! -m streamlit run "!APP_PATH!" --server.port 8501 %*

if errorlevel 1 (
    echo.
    echo Launcher exited with an error.
    pause
    endlocal
    exit /b 1
)

endlocal
exit /b 0