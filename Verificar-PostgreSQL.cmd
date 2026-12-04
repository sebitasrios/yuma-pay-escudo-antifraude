@echo off
powershell.exe -NoProfile -File "%~dp0Verificar-PostgreSQL.ps1"
set "codigo=%ERRORLEVEL%"
echo.
echo Codigo de salida: %codigo%
pause
exit /b %codigo%
