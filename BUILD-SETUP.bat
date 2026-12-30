@echo off
cd /d "%~dp0"
echo [1/2] Build exe...
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --onedir --name AlonhadatAutoUp --icon "%~dp0installer\app.ico" --collect-all selenium --add-data "%~dp0nhac-captcha.wav;." --distpath "%~dp0installer\dist" --workpath "%TEMP%\aau-build" --specpath "%TEMP%\aau-build" AlonhadatAutoUp.pyw || goto :err
echo [2/2] Build file cai dat...
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
"%ISCC%" "installer\AlonhadatAutoUp.iss" || goto :err
echo.
echo XONG: installer\output\AlonhadatAutoUp-Setup-1.5.0.exe
pause
exit /b
:err
echo LOI khi build!
pause
