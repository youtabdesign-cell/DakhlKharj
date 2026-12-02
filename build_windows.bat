@echo off
chcp 65001 >nul
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed --name DakhlKharj DakhlKharj.py
if not exist dist\Data\Backups mkdir dist\Data\Backups
echo Build complete. Copy dist\DakhlKharj.exe and keep Data folder beside it.
pause
