@echo off
rem Lenslie Select dla Windows - uruchamia program (kod w folderze app, sam sie aktualizuje)
if not "%~1"=="min" (start "" /min "%~f0" min & exit /b)
setlocal
set "DIR=%~dp0app"
set "SELF=%~f0"
set "UV=%USERPROFILE%\.local\bin\uv.exe"
if not exist "%UV%" (
  echo Pierwsze uruchomienie: pobieram dodatki, to potrwa okolo minuty...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
)
if not exist "%USERPROFILE%\Desktop\Lenslie Select.lnk" powershell -NoProfile -ExecutionPolicy Bypass -File "%DIR%\skrot.ps1"
set LS_LAUNCHER=1
cd /d "%DIR%"
:loop
"%UV%" run --quiet --script selekcja.py
if %ERRORLEVEL%==75 goto loop
exit /b
