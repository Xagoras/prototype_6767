@echo off
chcp 65001 >nul
cd /d %~dp0
title Legal Annotation System
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto setup_failed
call .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
if errorlevel 1 goto setup_failed
pushd frontend-vue
if not exist "node_modules" call npm install
if errorlevel 1 goto setup_failed
popd
.venv\Scripts\python.exe start_manager.py
goto finished
:setup_failed
echo Dependency installation failed. Please ensure Python 3 and Node.js/npm are installed.
:finished
echo.
pause
