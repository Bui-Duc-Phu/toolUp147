@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul || (echo Chua cai Python. Tai tai https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^) & pause & exit /b)
python -c "import selenium" 2>nul || python -m pip install -r requirements.txt
start "" pythonw "AlonhadatAutoUp.pyw"
exit
