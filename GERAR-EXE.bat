@echo off
setlocal
cd /d "%~dp0"

echo ==============================================
echo   PosterPrintJM - Gerador de Executavel (.exe)
echo ==============================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente virtual...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)

echo Verificando PyInstaller...
.venv\Scripts\pip.exe show pyinstaller >nul 2>&1
if errorlevel 1 (
    echo Instalando PyInstaller...
    .venv\Scripts\pip.exe install pyinstaller
)

echo.
echo Compilando PosterPrintJM.exe (aguarde alguns segundos)...
.venv\Scripts\pyinstaller.exe ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "PosterPrintJM" ^
    --collect-all customtkinter ^
    main.py

if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao gerar o executavel.
    pause
    exit /b 1
)

echo.
echo ==============================================
echo   SUCESSO! Executavel gerado em:
echo   %~dp0dist\PosterPrintJM.exe
echo ==============================================
pause
