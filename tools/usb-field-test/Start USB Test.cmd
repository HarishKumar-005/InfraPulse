@echo off
setlocal
pushd "%~dp0..\.."
echo Starting InfraPulse USB Test. Keep this window open.
echo Building the app may take several minutes. Connect one phone and approve USB debugging.
"backend\.venv\Scripts\python.exe" -B "tools\usb-field-test\run.py"
if errorlevel 1 echo Check whether another USB test is running, Docker Desktop is ready, and the phone is unlocked.
popd
pause
