@echo off
REM Creates a "Gym System" shortcut on the desktop that starts the gym server (start_gym.bat).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Gym System.lnk');" ^
  "$s.TargetPath='%~dp0start_gym.bat'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%SystemRoot%\System32\shell32.dll,137';" ^
  "$s.Description='Start the gym management system'; $s.Save()"
echo Shortcut "Gym System" created on the desktop.
