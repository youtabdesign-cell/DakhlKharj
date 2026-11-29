@echo off
chcp 65001 >nul
title Build DakhlKharj
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name DakhlKharj DakhlKharj.py
if errorlevel 1 (
  echo Build failed. Please check the messages above.
  pause
  exit /b 1
)
if not exist "dist\Data\Backups" mkdir "dist\Data\Backups"
echo.> "dist\README.txt"
echo DakhlKharj v1.0.0>> "dist\README.txt"
echo Keep the Data folder beside DakhlKharj.exe.>> "dist\README.txt"
echo To update, close the app and replace only DakhlKharj.exe.>> "dist\README.txt"
echo Build complete: dist\DakhlKharj.exe
pause
