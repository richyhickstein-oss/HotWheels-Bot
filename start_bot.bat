@echo off
title HotWheels Radar Terminal Dashboard
chcp 65001 >nul
cd /d "%~dp0"

echo ===================================================
echo     Starte HotWheels Radar Discord Bot...
echo ===================================================

if exist "%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe" (
    set "PY_EXE=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
) else if exist "%LOCALAPPDATA%\Python\bin\python.exe" (
    set "PY_EXE=%LOCALAPPDATA%\Python\bin\python.exe"
) else (
    set "PY_EXE=python"
)

%PY_EXE% main.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo Bot wurde mit Fehler beendet. Druecke eine Taste...
    pause
)

