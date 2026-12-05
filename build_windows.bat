@echo off
chcp 65001 >nul
python -m pip install --upgrade -r requirements.txt
python -m PyInstaller --noconfirm --clean --onefile --windowed --name DakhlKharj DakhlKharj.py
if not exist dist\Data\Backups mkdir dist\Data\Backups
echo Build complete. Keep your existing Data folder when replacing the EXE.
pause
