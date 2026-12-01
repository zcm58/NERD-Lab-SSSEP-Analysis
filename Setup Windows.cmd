@echo off
setlocal DisableDelayedExpansion

"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set "sssep_setup_exit=%ERRORLEVEL%"
if not "%sssep_setup_exit%"=="0" echo Setup failed. Correct the error above and run Setup Windows.cmd again.
if not defined SSSEP_SETUP_NO_PAUSE pause
exit /b %sssep_setup_exit%
