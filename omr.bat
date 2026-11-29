@echo off
title OMR - Optical Music Recognition API

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

if not exist "mi_entorno\Scripts\Activate.bat" (
    echo [ERROR] No se encontro el entorno virtual mi_entorno
    pause
    exit /b 1
)

call mi_entorno\Scripts\Activate.bat
"%SCRIPT_DIR%mi_entorno\Scripts\python.exe" start_api.py %*

pause
