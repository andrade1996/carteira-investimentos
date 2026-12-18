@echo off
REM Abre a Carteira de Investimentos usando o Python instalado no computador.
REM Quem baixou o Carteira.exe nao precisa deste arquivo.
cd /d "%~dp0"
if not exist .venv (
  echo Preparando na primeira vez, aguarde alguns minutos...
  py -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -q --disable-pip-version-check -r requirements.txt
python launcher.py
pause
