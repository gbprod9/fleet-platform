@echo off
REM Construction de fleet-platform.exe sur Windows.
REM A executer depuis la racine du depot (ce script s'y place tout seul).
REM Sortie : dist\fleet-platform.exe
REM Prerequis : Python 3.12 (python.exe dans le PATH).
setlocal
cd /d "%~dp0.."

python --version >nul 2>&1
if errorlevel 1 (
    echo Python est introuvable. Installez Python 3.12 depuis python.org
    echo (cochez "Add python.exe to PATH" pendant l'installation).
    exit /b 1
)

python -m pip install --upgrade pip
if errorlevel 1 exit /b 1
python -m pip install -r requirements.txt -r windows\requirements-windows.txt
if errorlevel 1 exit /b 1
python -m pip install pyinstaller
if errorlevel 1 exit /b 1

python -m PyInstaller --noconfirm --clean windows\fleet-platform.spec
if errorlevel 1 (
    echo ECHEC de la construction.
    exit /b 1
)

if exist dist\fleet-platform.exe (
    echo.
    echo OK : dist\fleet-platform.exe
    echo Double-cliquez dessus pour lancer l'application.
) else (
    echo ECHEC : dist\fleet-platform.exe introuvable.
    exit /b 1
)
