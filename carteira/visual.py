"""Estilo visual do app: CSS, cartões, cores por categoria e nomes curtos."""
from __future__ import annotations

import html
import re

TINTA = "#16202B"
SUAVE = "#5B6773"
LINHA = "#E3E7EC"
GANHO = "#0E7C5A"
PERDA = "#C23B32"
MARCA = "#0F5C73"

CORES_TIPO = {
    "Ação exterior": "#2F6690",
    "ETF exterior": "#5D9BC9",
    "Fundo exterior": "#0F5C73",
    "Renda fixa exterior": "#7FB7BE",
    "Ação": "#C4572C",
    "FII": "#E09A3E",
    "ETF Brasil": "#D9774A",
    "Renda fixa": "#6B4FA0",
    "Tesouro Direto": "#9A7CCB",
    "Fundo Brasil": "#A0522D",
    "Outro": "#8A949E",
}

CSS = f"""
<style>
  .block-container {{ padding-top: 2.2rem; max-width: 1400px; }}
  h1 {{ font-weight: 700; letter-spacing: -0.02em; color: {TINTA}; }}
  h2, h3 {{ color: {TINTA}; letter-spacing: -0.01em; }}
  [data-testid="stSidebar"] {{ border-right: 1px solid {LINHA}; }}
  .cab-sub {{ color: {SUAVE}; margin: -0.6rem 0 1.4rem 0; font-size: 0.95rem; }}
  .cartoes {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }}
  @media (max-width: 900px) {{ .cartoes {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
  .cartao {{ min-width: 0; background: #FFFFFF; border: 1px solid {LINHA}; border-radius: 14px; padding: 16px 18px;
            box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04); }}
  .cartao.destaque {{ background: linear-gradient(135deg, {MARCA} 0%, #13405A 100%); border: none; }}
  .cartao .rot {{ font-size: 0.8rem; color: {SUAVE}; text-transform: uppercase; letter-spacing: 0.04em; font-weight: 600; }}
  .cartao .val {{ font-size: clamp(1.15rem, 1.65vw, 1.75rem); font-weight: 700; color: {TINTA}; margin-top: 4px;
                 line-height: 1.2; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .cartao .det {{ font-size: 0.88rem; margin-top: 6px; color: {SUAVE}; font-variant-numeric: tabular-nums; }}
  .cartao.destaque .rot, .cartao.destaque .det {{ color: rgba(255,255,255,0.78); }}
  .cartao.destaque .val {{ color: #FFFFFF; }}
  .ganho {{ color: {GANHO} !important; font-weight: 600; }}
  .perda {{ color: {PERDA} !important; font-weight: 600; }}
  .cartao.destaque .ganho {{ color: #8EF0C5 !important; }}
  .cartao.destaque .perda {{ color: #FFB4AC !important; }}
  .barra-div {{ display: flex; height: 10px; border-radius: 6px; overflow: hidden; margin: 10px 0 6px 0; background: {LINHA}; }}
  .barra-div span {{ display: block; height: 100%; }}
  .leg {{ display: flex; gap: 14px; flex-wrap: wrap; font-size: 0.82rem; color: {SUAVE}; }}
  .leg i {{ display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 5px; }}
  .secao {{ display: flex; align-items: baseline; justify-content: space-between; margin: 18px 0 6px 0; }}
  .secao h3 {{ margin: 0; font-size: 1.15rem; }}
  .secao .tot {{ color: {SUAVE}; font-size: 0.92rem; font-variant-numeric: tabular-nums; }}
  .passos {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-top: 8px; }}
  .passo {{ background: #FFFFFF; border: 1px solid {LINHA}; border-radius: 14px; padding: 18px; }}
  .passo .n {{ width: 28px; height: 28px; border-radius: 50%; background: {MARCA}; color: #fff; display: flex;
              align-items: center; justify-content: center; font-weight: 700; margin-bottom: 10px; }}
  .passo b {{ color: {TINTA}; }}
  .passo p {{ color: {SUAVE}; margin: 6px 0 0 0; font-size: 0.92rem; }}
  .avisos {{ background: #FFF8E6; border: 1px solid #F5DFA6; border-radius: 12px; padding: 10px 16px; margin: 4px 0 14px 0;
            color: #6B4E00; font-size: 0.9rem; }}
  .avisos ul {{ margin: 4px 0 0 0; padding-left: 18px; }}
  .marca {{ display: flex; align-items: center; gap: 10px; margin: 0 0 6px 0; }}
  .marca .logo {{ width: 34px; height: 34px; border-radius: 10px; background: linear-gradient(135deg, {MARCA}, #13405A);
                 color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 800; }}
  .marca b {{ font-size: 1.05rem; color: {TINTA}; }}
  .marca small {{ display: block; color: {SUAVE}; font-size: 0.78rem; }}
</style>
"""


def esc(s) -> str:
    return html.escape(str(s))


def cartao(rotulo: str, valor: str, detalhe: str = "", destaque: bool = False) -> str:
    return (f'<div class="cartao{" destaque" if destaque else ""}"><div class="rot">{esc(rotulo)}</div>'
            f'<div class="val">{esc(valor)}</div><div class="det">{detalhe}</div></div>')


def sinal_html(texto: str, valor) -> str:
    if valor is None or valor != valor:
        return esc(texto)
    return f'<span class="{"ganho" if valor >= 0 else "perda"}">{esc(texto)}</span>'


def eh_isin(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", s or ""))


_RUIDO = re.compile(r"\b(Fund|Inc\.?|Ltd\.?|Corp\.?|Corporation|Holding|Holdings|Group|plc|S\.?A\.?|Class [A-Z]|"
                    r"\(acc\.\)|acc|Series \d+|- ADR|ADR|Trust)\b", re.I)


def rotulo_ativo(codigo: str, nome: str) -> str:
    """Nome curto para mostrar: o próprio código, exceto quando é um ISIN (fundos)."""
    if not eh_isin(codigo) or not nome or nome == codigo:
        return codigo
    limpo = _RUIDO.sub("", nome)
    limpo = re.sub(r"\s{2,}", " ", limpo).strip(" -")
    palavras = limpo.split()
    return " ".join(palavras[:3]) if palavras else codigo
