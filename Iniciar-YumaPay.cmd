@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File "%~dp005_Monitoreo\abrir_auditoria_lab.ps1" %*
set "YUMA_RESULTADO=%ERRORLEVEL%"
echo.
if "%YUMA_RESULTADO%"=="0" (
    echo OK: laboratorio listo.
) else (
    echo ERROR: el arranque devolvio el codigo %YUMA_RESULTADO%.
    echo Registro del supervisor: "%LOCALAPPDATA%\YumaPay\auditoria-lab\ultimo-arranque.log"
)
pause
exit /b %YUMA_RESULTADO%
