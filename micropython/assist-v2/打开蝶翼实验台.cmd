@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist "D:\shujuwajue\python.exe" (
    "D:\shujuwajue\python.exe" -B "%~dp0desk.py"
) else (
    py -3 -B "%~dp0desk.py"
)
if errorlevel 1 pause
