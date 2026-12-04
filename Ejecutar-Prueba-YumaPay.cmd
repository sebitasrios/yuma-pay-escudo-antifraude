@echo off
powershell.exe -NoProfile -File "%~dp0Generar-Verificar-YumaPay.ps1"
set "codigo=%ERRORLEVEL%"
echo.
echo Codigo de salida: %codigo%
pause
exit /b %codigo%
