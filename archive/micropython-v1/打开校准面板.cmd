@echo off
setlocal
cd /d "%~dp0"
if exist "D:\shujuwajue\pythonw.exe" (
    start "" "D:\shujuwajue\pythonw.exe" -B "%~dp0calibration_panel.pyw"
) else (
    py -3 -B "%~dp0calibration_panel.pyw"
    if errorlevel 1 pause
)
