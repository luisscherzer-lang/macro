@echo off
REM ============================================================
REM  Baut macro.exe (eine eigenstaendige Datei, kein Python noetig)
REM  Voraussetzung: Python 3 + "pip install -r requirements.txt"
REM ============================================================
cd /d "%~dp0"
echo Installiere Abhaengigkeiten ...
python -m pip install -r requirements.txt pyinstaller

echo.
echo Baue macro.exe ...
python -m PyInstaller --noconfirm --onefile --noconsole --name macro ^
  --add-data "ui.html;." ^
  --hidden-import keyboard ^
  --hidden-import pystray._win32 ^
  --hidden-import PIL.Image ^
  --hidden-import PIL.ImageDraw ^
  --collect-all webview ^
  --collect-all clr_loader ^
  --hidden-import clr ^
  keymapper.py

echo.
echo Fertig. Die Datei liegt unter:  dist\macro.exe
pause
