"""Ponto de entrada do Carteira.exe: sobe o app Streamlit e abre o navegador.

A janela preta que fica aberta é o app funcionando. Para fechar o app, feche essa janela.
"""
import sys

print("Carteira de Investimentos")
print("Carregando... Na primeira vez pode levar 1 a 2 minutos (o Windows verifica os arquivos).", flush=True)

import os  # noqa: E402
import socket  # noqa: E402
import threading
import time
import urllib.request
import webbrowser

# Importados aqui para o PyInstaller incluir no executável (o app.py é lido pelo Streamlit em tempo de execução).
import altair  # noqa: F401,E402
import pandas  # noqa: F401,E402
import pypdf  # noqa: F401,E402
import requests  # noqa: F401,E402

PORTAS = range(8501, 8511)


def app_ja_aberto(porta: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://localhost:{porta}/_stcore/health", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def porta_livre(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", porta)) != 0


def abrir_quando_pronto(porta: int):
    for _ in range(120):
        if app_ja_aberto(porta):
            if os.environ.get("BROWSER") != "none":
                webbrowser.open(f"http://localhost:{porta}")
            return
        time.sleep(0.5)


def main():
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
        pasta_exe = os.path.dirname(sys.executable)
    else:
        base = pasta_exe = os.path.dirname(os.path.abspath(__file__))
    os.environ.setdefault("CARTEIRA_DADOS", os.path.join(pasta_exe, "dados"))
    os.chdir(base)  # para o Streamlit achar .streamlit/config.toml
    if base not in sys.path:
        sys.path.insert(0, base)

    porta = next((p for p in PORTAS if porta_livre(p)), None)
    if app_ja_aberto(8501) or porta is None:
        print("O app já está aberto. Abrindo o navegador...")
        webbrowser.open("http://localhost:8501")
        time.sleep(2)
        return
    print("Abrindo no navegador... Deixe esta janela aberta enquanto usa o app; feche-a para encerrar.", flush=True)
    print(f"Endereço: http://localhost:{porta}")
    print(f"Seus dados ficam em: {os.environ['CARTEIRA_DADOS']}\n", flush=True)
    threading.Thread(target=abrir_quando_pronto, args=(porta,), daemon=True).start()

    from streamlit.web import cli as stcli
    sys.argv = ["streamlit", "run", os.path.join(base, "app.py"),
                "--global.developmentMode=false", "--server.headless=true", f"--server.port={porta}",
                "--server.address=localhost", "--browser.gatherUsageStats=false"]
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
