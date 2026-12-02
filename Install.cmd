@echo off
setlocal
set "TARGET=%LOCALAPPDATA%\Programs\LUMIX LUT Manager"
if not exist "%TARGET%" mkdir "%TARGET%"
copy /Y "%~dp0LUMIX LUT Manager.exe" "%TARGET%\" >nul
copy /Y "%~dp0README.txt" "%TARGET%\" >nul
copy /Y "%~dp0LICENSE" "%TARGET%\" >nul
if exist "%~dp0Uninstall.cmd" copy /Y "%~dp0Uninstall.cmd" "%TARGET%\" >nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=New-Object -ComObject WScript.Shell; $desk=[Environment]::GetFolderPath('Desktop'); $menu=[Environment]::GetFolderPath('Programs'); $a=$s.CreateShortcut($desk+'\LUMIX LUT Manager.lnk'); $a.TargetPath='%TARGET%\LUMIX LUT Manager.exe'; $a.WorkingDirectory='%TARGET%'; $a.IconLocation='%TARGET%\LUMIX LUT Manager.exe,0'; $a.Save(); $b=$s.CreateShortcut($menu+'\LUMIX LUT Manager.lnk'); $b.TargetPath='%TARGET%\LUMIX LUT Manager.exe'; $b.WorkingDirectory='%TARGET%'; $b.IconLocation='%TARGET%\LUMIX LUT Manager.exe,0'; $b.Save()"
start "" "%TARGET%\LUMIX LUT Manager.exe"
endlocal
