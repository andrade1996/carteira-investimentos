"""Leitura e gravação dos arquivos da pasta dados (CSV simples, fáceis de copiar)."""
from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

TIPOS = [
    "Ação", "FII", "ETF Brasil", "Renda fixa", "Tesouro Direto", "Fundo Brasil",
    "Ação exterior", "ETF exterior", "Fundo exterior", "Renda fixa exterior", "Outro",
]
MOEDAS = ["BRL", "USD"]
CALCULOS = ["mercado", "manual", "cdi", "selic", "pre", "ipca"]
OPERACOES = ["Compra", "Venda"]

COLS_ATIVOS = ["codigo", "nome", "emissor", "tipo", "moeda", "calculo", "ticker", "taxa", "isin"]
COLS_MOVS = ["data", "ativo", "operacao", "quantidade", "preco", "origem"]
COLS_COTAS = ["data", "fundo", "cota"]
COLS_POS = ["data", "ativo", "quantidade", "origem"]  # posição informada nos extratos (para conferência)

ARQ = {"ativos": "ativos.csv", "movimentacoes": "movimentacoes.csv", "cotas": "cotas.csv", "posicoes": "posicoes_extrato.csv"}


def pasta_dados() -> Path:
    """Pasta onde ficam os dados. No .exe, ao lado do executável; no código, na raiz do projeto."""
    env = os.environ.get("CARTEIRA_DADOS")
    if env:
        p = Path(env)
    elif getattr(sys, "frozen", False):
        p = Path(sys.executable).resolve().parent / "dados"
    else:
        p = Path(__file__).resolve().parent.parent / "dados"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ler(nome: str, cols: list[str]) -> pd.DataFrame:
    arq = pasta_dados() / ARQ[nome]
    if not arq.exists():
        return pd.DataFrame(columns=cols)
    df = pd.read_csv(arq, dtype=str, keep_default_na=False, encoding="utf-8")
    for c in cols:
        if c not in df.columns:
            df[c] = ""
    return df[cols]


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.strip().str.replace(",", ".", regex=False), errors="coerce")


def _data(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce", format="mixed", dayfirst=False).dt.normalize()


def ler_ativos() -> pd.DataFrame:
    df = _ler("ativos", COLS_ATIVOS)
    df["taxa"] = _num(df["taxa"])
    for c in ["codigo", "ticker", "isin"]:
        df[c] = df[c].astype(str).str.strip()
    return df


def ler_movimentacoes() -> pd.DataFrame:
    df = _ler("movimentacoes", COLS_MOVS)
    df["data"] = _data(df["data"])
    df["quantidade"] = _num(df["quantidade"])
    df["preco"] = _num(df["preco"])
    df["ativo"] = df["ativo"].astype(str).str.strip()
    return df


def ler_cotas() -> pd.DataFrame:
    df = _ler("cotas", COLS_COTAS)
    df["data"] = _data(df["data"])
    df["cota"] = _num(df["cota"])
    df["fundo"] = df["fundo"].astype(str).str.strip()
    return df


def _gravar(nome: str, df: pd.DataFrame, cols: list[str]) -> None:
    out = df.copy()
    for c in cols:
        if c not in out.columns:
            out[c] = ""
    out = out[cols]
    if "data" in out.columns:
        d = pd.to_datetime(out["data"], errors="coerce")
        out["data"] = d.dt.strftime("%Y-%m-%d").fillna("")
    out = out.fillna("")
    arq = pasta_dados() / ARQ[nome]
    tmp = arq.with_suffix(".tmp")
    out.to_csv(tmp, index=False, encoding="utf-8")
    tmp.replace(arq)


def ler_posicoes() -> pd.DataFrame:
    df = _ler("posicoes", COLS_POS)
    df["data"] = _data(df["data"])
    df["quantidade"] = _num(df["quantidade"])
    df["ativo"] = df["ativo"].astype(str).str.strip()
    return df.dropna(subset=["data", "quantidade"]).reset_index(drop=True)


def gravar_posicoes(df: pd.DataFrame) -> None:
    df = df[df["ativo"].astype(str).str.strip() != ""]
    df = df.sort_values(["ativo", "data"], kind="stable").drop_duplicates(["ativo", "data"], keep="last")
    _gravar("posicoes", df, COLS_POS)


def apagar_tudo() -> Path:
    """Faz cópia de segurança e apaga os dados (para recomeçar a importação do zero)."""
    destino = fazer_backup()
    for arq in ARQ.values():
        (pasta_dados() / arq).unlink(missing_ok=True)
    return destino


def gravar_ativos(df: pd.DataFrame) -> None:
    df = df[df["codigo"].astype(str).str.strip() != ""]
    _gravar("ativos", df, COLS_ATIVOS)


def gravar_movimentacoes(df: pd.DataFrame) -> None:
    df = df[df["ativo"].astype(str).str.strip() != ""]
    df = df.sort_values("data", kind="stable")
    _gravar("movimentacoes", df, COLS_MOVS)


def gravar_cotas(df: pd.DataFrame) -> None:
    df = df[df["fundo"].astype(str).str.strip() != ""]
    df = df.sort_values(["fundo", "data"], kind="stable")
    _gravar("cotas", df, COLS_COTAS)


def fazer_backup() -> Path:
    """Copia os CSVs atuais para dados/backup/AAAA-MM-DD_HHMMSS antes de uma importação."""
    origem = pasta_dados()
    destino = origem / "backup" / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    destino.mkdir(parents=True, exist_ok=True)
    for arq in ARQ.values():
        if (origem / arq).exists():
            shutil.copy2(origem / arq, destino / arq)
    return destino
