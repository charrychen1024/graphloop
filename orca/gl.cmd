@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHONPATH=%ROOT%;%PYTHONPATH%"
python -m graphloop.cli %*
exit /b %ERRORLEVEL%