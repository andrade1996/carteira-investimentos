"""Posições, preço médio, valor atual e evolução da carteira.

Ativos com cálculo `mercado` ou `manual` são controlados por quantidade e preço médio.
Renda fixa (`cdi`, `selic`, `pre`, `ipca`) é controlada por valor aplicado, aplicação por
aplicação; resgates saem da aplicação mais antiga primeiro.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

RF = {"cdi", "selic", "pre", "ipca"}
TOL = 1e-9


@dataclass
class Fontes:
    """Séries de mercado já baixadas. Todas indexadas por data (Timestamp normalizado)."""
    precos: dict[str, pd.Series] = field(default_factory=dict)  # código do ativo -> preço na moeda do ativo
    ptax: pd.Series | None = None   # R$ por US$
    cdi: pd.Series | None = None    # % ao dia
    selic: pd.Series | None = None  # % ao dia
    ipca: pd.Series | None = None   # % ao mês (data = 1º dia do mês)


def asof(s: pd.Series | None, d: pd.Timestamp):
    """Último valor da série em ou antes de `d` (com a data), ou (None, None)."""
    if s is None or s.empty:
        return None, None
    s = s[s.index <= d]
    if s.empty:
        return None, None
    return float(s.iloc[-1]), s.index[-1]


# ---------------------------------------------------------------- renda fixa

def fator_rf(calculo: str, taxa: float, d0: pd.Timestamp, d1: pd.Timestamp, f: Fontes) -> float | None:
    """Quanto R$ 1 aplicado em d0 vale em d1. None se faltar o indicador."""
    if d1 <= d0:
        return 1.0
    taxa = 0.0 if taxa is None or pd.isna(taxa) else float(taxa)
    if calculo in ("cdi", "selic"):
        s = f.cdi if calculo == "cdi" else f.selic
        if s is None or s.empty:
            return None
        pct = (taxa if calculo == "cdi" else 100.0) / 100.0
        if calculo == "cdi" and taxa == 0:
            pct = 1.0
        dias = s[(s.index >= d0) & (s.index < d1)]
        return float(np.prod(1.0 + dias.values / 100.0 * pct))
    du = int(np.busday_count(d0.date(), d1.date()))
    if calculo == "pre":
        return (1 + taxa / 100.0) ** (du / 252.0)
    if calculo == "ipca":
        if f.ipca is None or f.ipca.empty:
            return None
        dias = pd.bdate_range(d0, d1 - pd.Timedelta(days=1))
        if len(dias) == 0:
            return 1.0
        ipca = f.ipca.copy()
        ipca.index = ipca.index.to_period("M")
        fator = 1.0
        for mes, n in pd.Series(1, index=dias.to_period("M")).groupby(level=0).sum().items():
            if mes in ipca.index:
                v = float(ipca.loc[mes])
            else:  # mês ainda sem IPCA divulgado: repete o último conhecido
                ant = ipca[ipca.index <= mes]
                v = float(ant.iloc[-1]) if len(ant) else 0.0
            du_mes = len(pd.bdate_range(mes.start_time, mes.end_time))
            fator *= (1 + v / 100.0) ** (n / du_mes)
        return fator * (1 + taxa / 100.0) ** (du / 252.0)
    return None


# ---------------------------------------------------------------- posições

def _ptax_em(f: Fontes, moeda: str, d: pd.Timestamp) -> float | None:
    if moeda != "USD":
        return 1.0
    v, _ = asof(f.ptax, d)
    return v


def posicao_ativo(ativo: dict, movs: pd.DataFrame, f: Fontes, ate: pd.Timestamp) -> dict:
    """Situação de um ativo na data `ate`, usando só as movimentações até essa data."""
    moeda = ativo.get("moeda") or "BRL"
    calc = (ativo.get("calculo") or "mercado").strip().lower()
    m = movs[(movs["ativo"] == ativo["codigo"]) & (movs["data"] <= ate)].sort_values("data", kind="stable")
    avisos: list[str] = []
    r = dict(codigo=ativo["codigo"], nome=ativo.get("nome", ""), tipo=ativo.get("tipo", ""), moeda=moeda,
             calculo=calc, quantidade=0.0, custo=0.0, custo_brl=0.0, preco=None, data_preco=None,
             valor=0.0, valor_brl=0.0, avisos=avisos)
    ptax_hoje = _ptax_em(f, moeda, ate)
    nan = float("nan")

    if calc in RF:
        lotes: list[list] = []  # [data, aplicado (R$ ou moeda), custo_brl]
        for _, mv in m.iterrows():
            valor = float(mv["quantidade"] or 0)
            px = _ptax_em(f, moeda, mv["data"])
            px = nan if px is None else px
            if mv["operacao"] == "Compra":
                lotes.append([mv["data"], valor, valor * px])
            else:
                resto = valor
                while resto > TOL and lotes:
                    d0, ap, cb = lotes[0]
                    fat = fator_rf(calc, ativo.get("taxa"), d0, mv["data"], f) or 1.0
                    atual = ap * fat
                    if atual <= resto + TOL:
                        resto -= atual
                        lotes.pop(0)
                    else:
                        frac = resto / atual
                        lotes[0] = [d0, ap * (1 - frac), cb * (1 - frac)]
                        resto = 0
        faltou = False
        for d0, ap, cb in lotes:
            fat = fator_rf(calc, ativo.get("taxa"), d0, ate, f)
            if fat is None:
                fat, faltou = 1.0, True
            r["custo"] += ap
            r["custo_brl"] += cb
            r["valor"] += ap * fat
        if faltou:
            avisos.append(f"Sem dados do indicador ({calc.upper()}); valor mostrado sem rendimento")
        r["quantidade"] = r["valor"]
    else:
        qtd = custo = custo_brl = 0.0
        ultimo_preco = None
        ultima_data = None
        for _, mv in m.iterrows():
            q = float(mv["quantidade"] or 0)
            p = float(mv["preco"] or 0) if not pd.isna(mv["preco"]) else 0.0
            ultimo_preco, ultima_data = p, mv["data"]
            if mv["operacao"] == "Compra":
                px = _ptax_em(f, moeda, mv["data"])
                if px is None:  # compra anterior à série: usa a primeira PTAX conhecida
                    px = float(f.ptax.iloc[0]) if f.ptax is not None and len(f.ptax) else nan
                qtd += q
                custo += q * p
                custo_brl += q * p * px
            else:
                if qtd <= TOL:
                    avisos.append(f"Venda em {mv['data']:%d/%m/%Y} maior que a quantidade em carteira")
                    continue
                frac = min(q / qtd, 1.0)
                if q > qtd * (1 + 1e-4):
                    avisos.append(f"Venda em {mv['data']:%d/%m/%Y} maior que a quantidade em carteira")
                custo *= 1 - frac
                custo_brl *= 1 - frac
                qtd -= min(q, qtd)
        if abs(qtd) < 1e-6:
            qtd = custo = custo_brl = 0.0
        preco, dpreco = asof(f.precos.get(ativo["codigo"]), ate)
        if preco is None and qtd > 0:
            preco, dpreco = ultimo_preco, ultima_data
            if calc == "mercado":
                avisos.append("Sem cotação do Yahoo; usando o último preço lançado")
            else:
                avisos.append("Sem cota lançada; usando o preço da última movimentação")
        r.update(quantidade=qtd, custo=custo, custo_brl=custo_brl, preco=preco, data_preco=dpreco,
                 valor=qtd * (preco or 0.0))
    r["valor_brl"] = r["valor"] * (ptax_hoje if ptax_hoje is not None else nan) if moeda == "USD" else r["valor"]
    return r


def posicoes(ativos: pd.DataFrame, movs: pd.DataFrame, f: Fontes, ate: pd.Timestamp | None = None,
             incluir_zeradas: bool = False) -> pd.DataFrame:
    ate = (ate or pd.Timestamp.today()).normalize()
    linhas = [posicao_ativo(a, movs, f, ate) for a in ativos.to_dict("records") if a.get("codigo")]
    df = pd.DataFrame(linhas)
    if df.empty:
        return df
    if not incluir_zeradas:
        df = df[(df["quantidade"].abs() > 1e-9) | (df["valor"].abs() > 1e-9)]
    df = df.copy()
    df["resultado"] = df["valor"] - df["custo"]
    df["rentab"] = np.where(df["custo"] > 0, df["valor"] / df["custo"] - 1, np.nan)
    df["resultado_brl"] = df["valor_brl"] - df["custo_brl"]
    df["rentab_brl"] = np.where(df["custo_brl"] > 0, df["valor_brl"] / df["custo_brl"] - 1, np.nan)
    total = df["valor_brl"].sum(min_count=1)
    df["pct"] = df["valor_brl"] / total if total and not pd.isna(total) else np.nan
    return df.sort_values("valor_brl", ascending=False).reset_index(drop=True)


def evolucao(ativos: pd.DataFrame, movs: pd.DataFrame, f: Fontes, hoje: pd.Timestamp | None = None) -> pd.DataFrame:
    """Patrimônio e valor aplicado (R$) no fim de cada mês, desde a primeira movimentação."""
    hoje = (hoje or pd.Timestamp.today()).normalize()
    if movs.empty or movs["data"].isna().all():
        return pd.DataFrame(columns=["data", "patrimonio", "aplicado"])
    ini = movs["data"].min()
    datas = list(pd.date_range(ini, hoje, freq="ME"))
    if not datas or datas[-1] < hoje:
        datas.append(hoje)
    linhas = []
    for d in datas:
        p = posicoes(ativos, movs, f, d)
        linhas.append(dict(data=d, patrimonio=float(p["valor_brl"].sum(min_count=1)) if len(p) else 0.0,
                           aplicado=float(p["custo_brl"].sum(min_count=1)) if len(p) else 0.0))
    return pd.DataFrame(linhas)


def divergencias(movs: pd.DataFrame, posicoes: pd.DataFrame, tol: float = 0.005) -> list[dict]:
    """Compara a quantidade calculada com a do extrato mais recente de cada ativo.

    Devolve uma lista de dicts (ativo, data, calculada, extrato) só dos ativos que não batem.
    """
    out = []
    if posicoes is None or not len(posicoes):
        return out
    m = movs.dropna(subset=["data", "quantidade"])
    for ativo, g in posicoes.dropna(subset=["data", "quantidade"]).groupby("ativo"):
        ult = g.sort_values("data").iloc[-1]
        d = pd.Timestamp(ult["data"])
        mm = m[(m["ativo"] == ativo) & (m["data"] <= d)]
        calc = float((mm["quantidade"] * mm["operacao"].map(lambda o: -1.0 if o == "Venda" else 1.0)).sum())
        ext = float(ult["quantidade"])
        if abs(calc - ext) > max(0.011, tol * max(abs(ext), abs(calc))):
            out.append(dict(ativo=ativo, data=d, calculada=calc, extrato=ext))
    return out
