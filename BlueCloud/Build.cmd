@echo off
cd /d "%~dp0"
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
%PY% -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
%PY% test_core.py
if errorlevel 1 exit /b 1
%PY% test_agent.py
if errorlevel 1 exit /b 1
%PY% -m PyInstaller --noconfirm --clean BlueCloud.spec
if errorlevel 1 exit /b 1
copy /y dist\BlueCloud.exe BlueCloud.exe >nul
echo Built: BlueCloud.exe
pause
