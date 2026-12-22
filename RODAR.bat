@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Ambiente virtual nao encontrado. Criando ambiente e instalando dependencias...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" main.py
