@echo off
setlocal
set "TARGET=%LOCALAPPDATA%\Programs\LUMIX LUT Manager"
del "%USERPROFILE%\Desktop\LUMIX LUT Manager.lnk" >nul 2>nul
del "%APPDATA%\Microsoft\Windows\Start Menu\Programs\LUMIX LUT Manager.lnk" >nul 2>nul
if exist "%TARGET%" rmdir /S /Q "%TARGET%"
echo LUMIX LUT Manager has been uninstalled.
echo Your LUT catalog data is kept at %LOCALAPPDATA%\LuminolAssistant
pause
endlocal
