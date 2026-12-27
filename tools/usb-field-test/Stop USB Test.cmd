@echo off
setlocal
pushd "%~dp0..\.."
"backend\.venv\Scripts\python.exe" -B "tools\usb-field-test\stop.py"
popd
pause
