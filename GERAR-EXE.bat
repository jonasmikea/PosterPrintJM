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
    --icon "assets\icon.ico" ^
    --add-data "assets\icon.ico;assets" ^
    --collect-all customtkinter ^
    main.py

if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao gerar o executavel.
    pause
    exit /b 1
)

echo.
echo Executavel portatil gerado em: %~dp0dist\PosterPrintJM.exe

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" (
    echo Compilando instalador Windows (PosterPrintJM-Setup.exe)...
    "%ISCC%" "installer\PosterPrintJM.iss"
    if not errorlevel 1 (
        echo Instalador gerado em: %~dp0dist\PosterPrintJM-Setup.exe
    )
) else (
    echo [Aviso] Inno Setup 6 nao encontrado localmente; o instalador e compilado automaticamente no GitHub Actions.
)

echo.
echo ==============================================
echo   CONCLUIDO!
echo ==============================================
pause
