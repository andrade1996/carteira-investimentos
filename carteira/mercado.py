"""Busca de cotações (Yahoo Finance) e indicadores do Banco Central (PTAX, CDI, Selic, IPCA).

Cada série baixada é guardada em dados/cache. Sem internet, o app usa a última cópia salva.
"""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

import pandas as pd
import requests

from .dados import pasta_dados

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CarteiraInvestimentos/1.0"}
TIMEOUT = 20

SGS = {"ptax": 1, "selic": 11, "cdi": 12, "ipca": 433}


class SemDados(Exception):
    pass


def _cache_path(nome: str):
    p = pasta_dados() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    seguro = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in nome)
    return p / f"{seguro}.csv"


def _salvar_cache(nome: str, s: pd.Series) -> None:
    s.rename("valor").to_frame().to_csv(_cache_path(nome), index_label="data")


def _ler_cache(nome: str) -> pd.Series | None:
    arq = _cache_path(nome)
    if not arq.exists():
        return None
    df = pd.read_csv(arq, parse_dates=["data"])
    return df.set_index("data")["valor"].astype(float)


def _get_json(url: str, params: dict | None = None):
    """GET com até 3 tentativas só para falhas passageiras (429/5xx). Sem conexão, desiste na hora."""
    ultimo = None
    for tentativa in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=TIMEOUT)
        except requests.RequestException as e:  # sem internet, DNS, proxy, timeout
            raise SemDados(str(e)) from e
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError as e:
                raise SemDados("resposta inválida") from e
        ultimo = f"HTTP {r.status_code}"
        if r.status_code != 429 and r.status_code < 500:
            break
        time.sleep(1 + tentativa)
    raise SemDados(ultimo)


def _com_cache(nome: str, baixar) -> tuple[pd.Series, bool]:
    """Retorna (série, veio_do_cache)."""
    try:
        s = baixar()
        if s is not None and len(s):
            _salvar_cache(nome, s)
            return s, False
    except SemDados:
        pass
    s = _ler_cache(nome)
    if s is None:
        raise SemDados(nome)
    return s, True


# ---------------------------------------------------------------- Yahoo

def yahoo_historico(ticker: str, inicio: date) -> tuple[pd.Series, bool]:
    """Fechamentos diários desde `inicio` (em moeda do ativo)."""

    def baixar():
        p1 = int(datetime.combine(inicio - timedelta(days=7), datetime.min.time()).timestamp())
        p2 = int(time.time()) + 86400
        js = _get_json(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
            {"period1": p1, "period2": p2, "interval": "1d", "events": "div,splits"},
        )
        res = (js.get("chart") or {}).get("result")
        if not res:
            raise SemDados(ticker)
        r0 = res[0]
        ts = r0.get("timestamp") or []
        closes = ((r0.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        if not ts:
            raise SemDados(ticker)
        idx = pd.to_datetime(ts, unit="s").normalize()
        s = pd.Series(closes, index=idx, dtype=float).dropna()
        s = s[~s.index.duplicated(keep="last")]
        return s

    return _com_cache(f"yahoo_{ticker}", baixar)


# ---------------------------------------------------------------- Banco Central (SGS)

def _sgs(serie: int, inicio: date, fim: date) -> pd.Series:
    partes = []
    ini = inicio
    while ini <= fim:  # o SGS limita consultas diárias a 10 anos
        f = min(fim, date(ini.year + 9, 12, 31))
        js = _get_json(
            f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{serie}/dados",
            {"formato": "json", "dataInicial": ini.strftime("%d/%m/%Y"), "dataFinal": f.strftime("%d/%m/%Y")},
        )
        if isinstance(js, list) and js:
            df = pd.DataFrame(js)
            partes.append(pd.Series(
                pd.to_numeric(df["valor"], errors="coerce").values,
                index=pd.to_datetime(df["data"], format="%d/%m/%Y"),
            ))
        ini = f + timedelta(days=1)
    if not partes:
        raise SemDados(f"SGS {serie}")
    s = pd.concat(partes).dropna().sort_index()
    return s[~s.index.duplicated(keep="last")]


def serie_bcb(nome: str, inicio: date) -> tuple[pd.Series, bool]:
    """ptax (R$/US$ venda), cdi e selic (% ao dia), ipca (% ao mês, indexado no 1º dia do mês)."""
    ini = inicio - timedelta(days=15)
    return _com_cache(f"bcb_{nome}", lambda: _sgs(SGS[nome], ini, date.today()))
