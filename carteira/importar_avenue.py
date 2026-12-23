"""Importação de arquivos da corretora Avenue.

Formatos aceitos:
  * Extrato mensal em PDF (Statement): posições do fim do mês e compras/vendas do mês.
  * Relatório de movimentações em CSV (Data transação, Data liquidação, Descrição, Valor, Saldo).
  * Relatório auxiliar de Imposto de Renda em PDF: posição e custo em dólar em 31/12.

O resultado é uma prévia (`Lote`) que o app mostra antes de gravar.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

# ------------------------------------------------------------------ utilidades

MESES_EN = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}

PALAVRAS_ETF = re.compile(r"\b(ETF|Trust|iShares|Vanguard|SPDR|Invesco|Select Sector|Index)\b", re.I)


def num_br(s: str) -> float:
    """'1.234,56' -> 1234.56"""
    return float(s.strip().replace(".", "").replace(",", "."))


def num_us(s: str) -> float:
    """'1,234.56' -> 1234.56"""
    return float(s.strip().replace("$", "").replace(",", "").strip())


def limpar(s: str) -> str:
    return s.replace("\xa0", " ").replace("\u202f", " ")


def eh_isin(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", s or ""))


ETFS_CONHECIDOS = set("""
SPY IVV VOO VTI VT VEA VWO IEMG EFA EEM QQQ QQQM DIA IWM VUG VTV SCHD VYM DGRO VIG VNQ XLK XLF XLE XLV XLY XLP
XLI XLU XLB XLRE XLC SMH SOXX ARKK GLD IAU SLV GDX BND AGG BNDX TLT TLH IEF IEI SHY SHV BIL SGOV VCLT VCIT VCSH
LQD HYG JNK EMB TIP SCHP MUB USHY IGSB IGIB JEPI JEPQ
""".split())


def tipo_por_nome(nome: str, padrao: str = "Ação exterior", simbolo: str = "") -> str:
    if simbolo.upper() in ETFS_CONHECIDOS or PALAVRAS_ETF.search(nome or ""):
        return "ETF exterior"
    return padrao


@dataclass
class Lote:
    ativos: dict = field(default_factory=dict)        # codigo -> dict de campos
    movimentacoes: list = field(default_factory=list)  # dicts: data, ativo, operacao, quantidade, preco, valor, origem
    cotas: list = field(default_factory=list)          # dicts: data, fundo, cota, origem
    posicoes: list = field(default_factory=list)       # dicts: data, ativo, quantidade (conferência)
    avisos: list = field(default_factory=list)
    arquivos: list = field(default_factory=list)

    def add_ativo(self, codigo, **campos):
        """Registra um ativo; a primeira informação preenchida de cada campo prevalece."""
        atual = self.ativos.setdefault(codigo, {"codigo": codigo})
        for k, v in campos.items():
            if v not in (None, "") and not atual.get(k):
                atual[k] = v
        return atual

    def juntar(self, outro: "Lote"):
        for c, a in outro.ativos.items():
            self.add_ativo(c, **{k: v for k, v in a.items() if k != "codigo"})
        self.movimentacoes += outro.movimentacoes
        self.cotas += outro.cotas
        self.posicoes += outro.posicoes
        self.avisos += outro.avisos
        self.arquivos += outro.arquivos


# ------------------------------------------------------------------ CSV de movimentações

RX_NEG = re.compile(r"^(Compra|Venda) de ([\d\.,]+) (\S+) a \$\s*([\d\.,]+) cada$")
RX_FUNDO = re.compile(r"^(Compra|Venda|Resgate) de fundos? (\S+)$", re.I)
RX_TAXA = re.compile(r"^Cobran[cç]a de taxa de corretagem de (\S+)$", re.I)


def ler_csv(conteudo: str, nome_arq: str = "CSV") -> Lote:
    lote = Lote(arquivos=[nome_arq])
    leitor = csv.DictReader(io.StringIO(limpar(conteudo).lstrip("\ufeff")))
    taxas = []
    for linha in leitor:
        desc = (linha.get("Descrição") or linha.get("Descricao") or "").strip()
        try:
            valor = float(str(linha.get("Valor", "")).replace(",", ""))
            data = datetime.strptime(linha.get("Data transação") or linha.get("Data transacao"), "%d/%m/%Y")
        except (TypeError, ValueError):
            continue
        m = RX_NEG.match(desc)
        if m:
            op, qtd_txt, sym, preco_txt = m.groups()
            preco = num_br(preco_txt)
            qtd = abs(valor) / preco if preco else num_br(qtd_txt)  # o texto arredonda a quantidade em 2 casas
            lote.add_ativo(sym)
            lote.movimentacoes.append(dict(data=data, ativo=sym, operacao=op, quantidade=qtd, preco=preco,
                                           valor=abs(valor), fonte="csv", origem=f"{nome_arq}: {desc}"))
            continue
        m = RX_FUNDO.match(desc)
        if m:
            op, ident = m.groups()
            op = "Compra" if op.lower() == "compra" else "Venda"
            lote.add_ativo(ident, isin=ident if eh_isin(ident) else "", tipo="Fundo exterior", calculo="manual",
                           ticker="")
            lote.movimentacoes.append(dict(data=data, ativo=ident, operacao=op, quantidade=None, preco=None,
                                           valor=abs(valor), fonte="csv", origem=f"{nome_arq}: {desc}"))
            continue
        m = RX_TAXA.match(desc)
        if m:
            taxas.append((data, m.group(1), abs(valor)))
    for data, sym, v in taxas:  # corretagem entra no custo da compra do mesmo dia
        alvo = [mv for mv in lote.movimentacoes if mv["ativo"] == sym and mv["data"] == data and mv["operacao"] == "Compra"]
        if alvo:
            mv = alvo[0]
            mv["preco_cota"] = mv["preco"]
            mv["valor"] += v
            mv["preco"] = mv["valor"] / mv["quantidade"] if mv["quantidade"] else None
            mv["origem"] += f" + corretagem US$ {v:.2f}"
        else:
            lote.avisos.append(f"Taxa de corretagem de US$ {v:.2f} ({sym}, {data:%d/%m/%Y}) sem compra no mesmo dia; ignorada.")
    if not lote.movimentacoes:
        lote.avisos.append(f"{nome_arq}: nenhuma compra ou venda encontrada.")
    return lote


# ------------------------------------------------------------------ PDF: extrato mensal

RX_PERIODO = re.compile(r"([A-Z][a-z]+) (\d{1,2}), (\d{4}) - ([A-Z][a-z]+) (\d{1,2}), (\d{4})")
NUM = r"[\d,]*\d(?:\.\d+)?"
RX_POS = re.compile(rf"^(?P<desc>\S.*?)\s{{2,}}(?P<sym>[A-Z0-9\.\-]+)\s+[A-Z]\s+(?P<qtd>{NUM})\s+(?P<preco>{NUM})\s+\$?\s*(?P<valor>{NUM})")
RX_ATIV = re.compile(rf"^(?P<op>BOUGHT|SOLD)\s+(?P<data>\d{{2}}/\d{{2}}/\d{{4}})\s+[A-Z]\s+.*?\s{{2,}}(?P<qtd>{NUM})\s+(?P<preco>{NUM})\s+\$?\s*(?P<valor>{NUM})")


def ler_extrato_pdf_texto(texto: str, nome_arq: str = "Extrato PDF") -> Lote:
    lote = Lote(arquivos=[nome_arq])
    texto = limpar(texto)
    m = RX_PERIODO.search(texto)
    fim = None
    if m:
        fim = datetime(int(m.group(6)), MESES_EN[m.group(4).lower()], int(m.group(5)))
    linhas = [l.rstrip() for l in texto.splitlines()]
    secao = None
    for i, l in enumerate(linhas):
        s = l.strip()
        if "PORTFOLIO SUMMARY" in s:
            secao = "pos"
        elif "ACCOUNT ACTIVITY" in s:
            secao = "ativ"
        elif s.startswith(("CASH & CASH", "DISCLOSURES")):
            secao = None
        if secao == "pos":
            if s.startswith(("EQUITIES", "OPTIONS")):
                classe = "acao"
                continue
            if s.startswith("MUTUAL FUND"):
                classe = "fundo"
                continue
            mp = RX_POS.match(s)
            if mp and not s.startswith(("Total", "TOTAL")):
                sym, desc = mp["sym"], mp["desc"].strip()
                qtd, preco = num_us(mp["qtd"]), num_us(mp["preco"])
                fundo = eh_isin(sym) or locals().get("classe") == "fundo"
                if fundo:
                    prox = linhas[i + 1].strip() if i + 1 < len(linhas) else ""
                    if prox and not RX_POS.match(prox) and len(prox) < 30 and not prox.startswith(("Mutual", "Total")):
                        desc = f"{desc} {prox}"
                    lote.add_ativo(sym, nome=desc, tipo="Fundo exterior", calculo="manual", ticker="",
                                   isin=sym if eh_isin(sym) else "")
                    if fim:
                        lote.cotas.append(dict(data=fim, fundo=sym, cota=preco, origem=nome_arq))
                else:
                    lote.add_ativo(sym, nome=desc, tipo=tipo_por_nome(desc, simbolo=sym), ticker=sym)
                if fim:
                    lote.posicoes.append(dict(data=fim, ativo=sym, quantidade=qtd, origem=f"{nome_arq}: posição em {fim:%d/%m/%Y}"))
        elif secao == "ativ":
            ma = RX_ATIV.match(s)
            if ma:
                sym = ""
                for prox in linhas[i + 1:i + 3]:
                    p = prox.strip()
                    if re.fullmatch(r"[A-Z0-9\.\-]{1,12}", p):
                        sym = p
                        break
                if not sym:
                    lote.avisos.append(f"{nome_arq}: operação de {ma['data']} sem símbolo; ignorada.")
                    continue
                qtd, preco, valor = num_us(ma["qtd"]), num_us(ma["preco"]), num_us(ma["valor"])
                op = "Compra" if ma["op"] == "BOUGHT" else "Venda"
                lote.add_ativo(sym)
                lote.movimentacoes.append(dict(data=datetime.strptime(ma["data"], "%d/%m/%Y"), ativo=sym, operacao=op,
                                               quantidade=qtd, preco=preco, valor=valor, fonte="pdf",
                                               origem=f"{nome_arq}: {ma['op']} {qtd} {sym} a {preco}"))
    if not lote.posicoes and not lote.movimentacoes:
        lote.avisos.append(f"{nome_arq}: não encontrei posições nem operações no extrato.")
    return lote


# ------------------------------------------------------------------ PDF: relatório de IR

RX_IR_ANO = re.compile(r"Ano-Calend[aá]rio\s+(\d{4})")
RX_IR = re.compile(r"^\d{2}-\d{2}\s+(?:\S+\s+)?(?P<tipo>[A-Z]{2,})\s+(?P<sym>[A-Z0-9\.\-]+)\s+(?P<nome>.*?)\s{2,}"
                   r"(?P<qtd>[\d\.]*\d(?:,\d+)?)\s+\$?\s*(?P<custo>[\d,]*\d\.\d{2})")


def ler_ir_pdf_texto(texto: str, nome_arq: str = "Relatório IR") -> Lote:
    lote = Lote(arquivos=[nome_arq])
    texto = limpar(texto)
    m = RX_IR_ANO.search(texto)
    if not m:
        lote.avisos.append(f"{nome_arq}: não achei o ano-calendário.")
        return lote
    data = datetime(int(m.group(1)), 12, 31)
    linhas = [l.strip() for l in texto.splitlines()]
    for i, s in enumerate(linhas):
        mi = RX_IR.match(s)
        if not mi:
            continue
        sym, qtd, custo = mi["sym"], num_br(mi["qtd"]), num_us(mi["custo"])
        if sym == "ALUGUEL" or qtd <= 0:
            continue
        ant = linhas[i - 1] if i else ""
        ant = re.sub(r"^\d{3}\s*-\s*", "", ant)
        ant = re.sub(r"(\s+(R\$|\$))+\s*$", "", ant).strip()
        nome = f"{ant} {mi['nome']}".strip() if ant else mi["nome"].strip()
        tipo = {"STOCK": "Ação exterior", "ETF": "ETF exterior"}.get(mi["tipo"], "Fundo exterior" if "FUND" in mi["tipo"] else "Ação exterior")
        lote.add_ativo(sym, nome=nome, tipo=tipo, ticker=sym)
        lote.movimentacoes.append(dict(data=data, ativo=sym, operacao="Compra", quantidade=qtd, preco=custo / qtd,
                                       valor=custo, abertura=True, fonte="ir",
                                       origem=f"{nome_arq}: posição em {data:%d/%m/%Y}, custo US$ {custo:,.2f}"))
        lote.posicoes.append(dict(data=data, ativo=sym, quantidade=qtd, origem=f"{nome_arq}: posição em {data:%d/%m/%Y}"))
    if not lote.movimentacoes:
        lote.avisos.append(f"{nome_arq}: nenhum ativo com posição em 31/12.")
    return lote


# ------------------------------------------------------------------ leitura de arquivos

def texto_pdf(dados: bytes) -> str:
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(dados))
    return "\n".join(p.extract_text(extraction_mode="layout") or "" for p in r.pages)


def ler_arquivo(nome: str, dados: bytes) -> Lote:
    if nome.lower().endswith(".csv"):
        for enc in ("utf-8-sig", "latin-1"):
            try:
                return ler_csv(dados.decode(enc), nome)
            except UnicodeDecodeError:
                continue
    if nome.lower().endswith(".pdf"):
        t = texto_pdf(dados)
        if "Relatório auxiliar" in t or RX_IR_ANO.search(t):
            return ler_ir_pdf_texto(t, nome)
        if "PORTFOLIO SUMMARY" in t or "ACCOUNT ACTIVITY" in t:
            return ler_extrato_pdf_texto(t, nome)
        return Lote(arquivos=[nome], avisos=[f"{nome}: não reconheci este PDF como extrato ou relatório de IR da Avenue."])
    return Lote(arquivos=[nome], avisos=[f"{nome}: formato não suportado (use PDF ou CSV da Avenue)."])


# ------------------------------------------------------------------ conciliação com o que já existe

def _codigo_existente(sym: str, existentes: pd.DataFrame) -> str | None:
    if existentes is None or existentes.empty:
        return None
    for col in ("codigo", "ticker", "isin"):
        hit = existentes[existentes[col].astype(str).str.upper() == sym.upper()]
        if len(hit):
            return hit.iloc[0]["codigo"]
    return None


RX_ABERTURA = re.compile(r"posição em \d{2}/\d{2}/\d{4}")


def _fonte(m: dict) -> str:
    if m.get("fonte"):
        return m["fonte"]
    o = str(m.get("origem", "")).lower()
    return "pdf" if ".pdf" in o else "csv" if ".csv" in o else ""


def _movs_lista(movs: pd.DataFrame | None) -> list:
    """Movimentações já gravadas, no formato usado pela conciliação."""
    out = []
    if movs is None or not len(movs):
        return out
    for r in movs.to_dict("records"):
        if pd.isna(r["data"]):
            continue
        origem = "" if pd.isna(r.get("origem")) else str(r.get("origem"))
        out.append(dict(data=pd.Timestamp(r["data"]).to_pydatetime(), ativo=r["ativo"], operacao=r["operacao"],
                        quantidade=None if pd.isna(r["quantidade"]) else float(r["quantidade"]), origem=origem,
                        abertura=bool(RX_ABERTURA.search(origem))))
    return out


def _posicao(movs: list, ativo: str, ate) -> float:
    q = 0.0
    for m in movs:
        if m["ativo"] == ativo and m["data"] <= ate and m.get("quantidade") is not None:
            q += m["quantidade"] if m["operacao"] == "Compra" else -m["quantidade"]
    return q


def preparar(lote: Lote, ativos: pd.DataFrame, movs: pd.DataFrame, cotas: pd.DataFrame,
             posicoes_salvas: pd.DataFrame | None = None) -> dict:
    """Concilia o lote com os dados atuais e devolve tabelas prontas para a prévia.

    Retorna dict com DataFrames: ativos (novos), movimentacoes, cotas, conferencia; e lista avisos.
    """
    avisos = list(lote.avisos)
    novos_mov = [dict(m) for m in sorted(lote.movimentacoes, key=lambda m: (m["data"], m["operacao"] != "Compra"))]
    posicoes_novas = [dict(p) for p in lote.posicoes]
    posicoes = list(posicoes_novas)
    if posicoes_salvas is not None and len(posicoes_salvas):
        chaves = {(p["ativo"], p["data"].date()) for p in posicoes}
        for r in posicoes_salvas.to_dict("records"):
            d = pd.Timestamp(r["data"]).to_pydatetime()
            if (r["ativo"], d.date()) not in chaves:
                posicoes.append(dict(data=d, ativo=r["ativo"], quantidade=float(r["quantidade"]), salva=True))
    posicoes.sort(key=lambda p: p["data"])
    cotas_n = [dict(c) for c in lote.cotas]

    # 1) símbolos da Avenue que são fundos (ex.: FITDZ) -> ISIN do extrato, pela quantidade
    isins_fundo = {c for c, a in lote.ativos.items() if a.get("tipo") == "Fundo exterior" and eh_isin(c)}
    if ativos is not None and len(ativos):
        isins_fundo |= {c for c in ativos.loc[ativos["tipo"] == "Fundo exterior", "codigo"] if eh_isin(c)}
    simbolos = {m["ativo"] for m in novos_mov}
    alias = {}
    ja_gravadas = _movs_lista(movs)
    if ativos is not None and len(ativos):
        # ativo gravado com o símbolo da Avenue numa importação anterior (arquivos importados separados)
        simbolos |= {c for c in set(ativos["codigo"]) if not eh_isin(c) and any(m["ativo"] == c for m in ja_gravadas)}
    for sym in simbolos - isins_fundo:
        if any(p["ativo"] == sym for p in posicoes):
            continue
        for isin in isins_fundo:
            ps = [p for p in posicoes if p["ativo"] == isin]
            if not ps:
                continue
            alvo = ps[-1]
            q = _posicao(novos_mov + ja_gravadas, sym, alvo["data"])
            if q > 0 and abs(q - alvo["quantidade"]) <= max(0.02, 0.005 * alvo["quantidade"]):
                alias[sym] = isin
    for m in novos_mov:
        if m["ativo"] in alias:
            avisos.append(f"{m['ativo']} é o símbolo da Avenue para o fundo {alias[m['ativo']]}; lançado no fundo.")
            m["ativo"] = alias[m["ativo"]]
    for sym, isin in alias.items():
        lote.ativos.pop(sym, None)
        if isin in lote.ativos:
            lote.ativos[isin].setdefault("ticker", sym)
            if not lote.ativos[isin].get("ticker"):
                lote.ativos[isin]["ticker"] = sym
    renomear = {sym: isin for sym, isin in alias.items() if any(m["ativo"] == sym for m in ja_gravadas)}
    avisos[:] = list(dict.fromkeys(avisos))

    # 2) códigos já cadastrados (por código, ticker ou ISIN)
    mapa = {}
    for c in list(lote.ativos):
        ex = _codigo_existente(c, ativos)
        if ex:
            mapa[c] = ex
    for m in novos_mov:
        m["ativo"] = mapa.get(m["ativo"], m["ativo"])
    for p in posicoes:
        p["ativo"] = mapa.get(alias.get(p["ativo"], p["ativo"]), alias.get(p["ativo"], p["ativo"]))
    for c in cotas_n:
        c["fundo"] = mapa.get(c["fundo"], c["fundo"])
    novos_ativos = []
    for c, a in lote.ativos.items():
        if c in mapa:
            continue
        a = dict(a)
        a.setdefault("tipo", tipo_por_nome(a.get("nome", ""), simbolo=c))
        fundo = a["tipo"] == "Fundo exterior" or eh_isin(c)
        if fundo:
            a["tipo"] = "Fundo exterior"
        a.setdefault("calculo", "manual" if fundo else "mercado")
        a.setdefault("nome", c)
        a.setdefault("moeda", "USD")
        a.setdefault("ticker", "" if a["calculo"] != "mercado" else c)
        if eh_isin(c):
            a.setdefault("isin", c)
        novos_ativos.append(a)

    existentes = [dict(e, ativo=renomear.get(e["ativo"], e["ativo"])) for e in ja_gravadas]

    # 3) duplicadas (já lançadas ou repetidas entre arquivos)
    def mesma(a, b):
        if a["ativo"] != b["ativo"] or a["operacao"] != b["operacao"] or bool(a.get("abertura")) != bool(b.get("abertura")):
            return False
        dias = abs((a["data"].date() - b["data"].date()).days)
        qa, qb = a.get("quantidade"), b.get("quantidade")
        if dias == 0:
            return qa is None or qb is None or abs(qa - qb) <= max(0.011, 0.01 * max(qa, qb))
        # o extrato em PDF e o CSV podem trazer a mesma operação com datas diferentes (pregão x liquidação)
        fontes = {_fonte(a), _fonte(b)}
        if dias <= 5 and fontes == {"pdf", "csv"} and qa is not None and qb is not None:
            return abs(qa - qb) <= max(0.011, 0.01 * max(qa, qb))
        return False

    def coberta_por_ir(m, lista):
        """A posição do IR em 31/12 já inclui tudo o que aconteceu até essa data."""
        return any(o is not m and o.get("abertura") and o["ativo"] == m["ativo"] and m["data"] <= o["data"] for o in lista)

    finais = []
    for m in novos_mov:
        m["importar"] = True
        m["situacao"] = "Nova"
        if any(mesma(m, e) for e in existentes):
            m["importar"], m["situacao"] = False, "Já lançada"
        elif any(mesma(m, f) for f in finais if f["importar"]):
            m["importar"], m["situacao"] = False, "Repetida em outro arquivo"
        elif m.get("abertura") and any(e["ativo"] == m["ativo"] and e["data"] <= m["data"] for e in existentes):
            m["importar"], m["situacao"] = False, "Já há lançamentos antes desta data"
        elif not m.get("abertura") and (coberta_por_ir(m, existentes) or coberta_por_ir(m, novos_mov)):
            m["importar"], m["situacao"] = False, "Já incluída na posição do IR"
        finais.append(m)
    ativos_mov = [m for m in finais if m["importar"]]
    base = existentes + ativos_mov

    # 4) fundos sem quantidade: usa a posição do extrato quando é a única movimentação
    for m in ativos_mov:
        if m.get("quantidade") is None:
            ps = sorted([p for p in posicoes if p["ativo"] == m["ativo"] and p["data"] >= m["data"]], key=lambda p: p["data"])
            outras = [o for o in base if o is not m and o["ativo"] == m["ativo"] and o["data"] <= (ps[0]["data"] if ps else m["data"])]
            if ps and not outras:
                m["quantidade"] = ps[0]["quantidade"]
                m["preco"] = m["valor"] / m["quantidade"]
                m["origem"] += f" (quantidade {m['quantidade']} do extrato de {ps[0]['data']:%d/%m/%Y})"
            else:
                m["importar"] = False
                m["situacao"] = "Falta a quantidade: preencha e marque Importar"

    # 5) vendas que zeram a posição: usa a quantidade exata em carteira
    for m in sorted(ativos_mov, key=lambda x: x["data"]):
        if m["operacao"] == "Venda" and m["importar"] and m.get("quantidade") is not None:
            antes = _posicao([b for b in base if b is not m], m["ativo"], m["data"])
            if antes > 0 and abs(antes - m["quantidade"]) <= max(0.011, 0.005 * antes):
                m["quantidade"] = antes
                if m.get("valor"):
                    m["preco"] = m["valor"] / antes

    # 6) acerto fino pela posição do extrato (o CSV arredonda a quantidade)
    for p in posicoes:
        calc = _posicao(base, p["ativo"], p["data"])
        dif = p["quantidade"] - calc
        if abs(dif) < 1e-6 or abs(dif) > max(0.02, 0.005 * p["quantidade"]):
            continue
        cand = [m for m in ativos_mov if m["ativo"] == p["ativo"] and m["operacao"] == "Compra" and m["importar"]
                and m["data"] <= p["data"] and m.get("fonte") == "csv" and m.get("quantidade") is not None]
        if cand:
            m = cand[-1]
            m["quantidade"] += dif
            if m.get("valor"):
                m["preco"] = m["valor"] / m["quantidade"]

    # 7) conferência: posição calculada x extrato
    conf = []
    vistos = set()
    nos_arquivos = {p["ativo"] for p in posicoes_novas} | {m["ativo"] for m in ativos_mov}
    for p in sorted(posicoes, key=lambda x: x["data"], reverse=True):
        if p["ativo"] in vistos or p["ativo"] not in nos_arquivos:
            continue
        vistos.add(p["ativo"])
        calc = _posicao(base, p["ativo"], p["data"])
        conf.append(dict(ativo=p["ativo"], data=p["data"], extrato=p["quantidade"], calculada=round(calc, 6),
                         diferenca=round(calc - p["quantidade"], 6)))
    for c in conf:
        if abs(c["calculada"]) < 1e-9 and c["extrato"] > 0:
            avisos.append(f"{c['ativo']} aparece no extrato, mas não há compras dele nos arquivos. Envie junto o CSV de "
                          "movimentações (ou o relatório de IR) que tem essa compra.")
    # ativos que zeraram
    datas_ref = [p["data"] for p in posicoes]
    if datas_ref:
        ref = max(datas_ref)
        no_extrato_ref = {p["ativo"] for p in posicoes if p["data"] == ref}
        for a in ({m["ativo"] for m in base} & nos_arquivos) - vistos - no_extrato_ref:
            calc = _posicao(base, a, ref)
            if abs(calc) > 1e-4:
                conf.append(dict(ativo=a, data=ref, extrato=0.0, calculada=round(calc, 6), diferenca=round(calc, 6)))
    for c in conf:
        if abs(c["diferenca"]) > 1e-4:
            avisos.append(f"{c['ativo']}: posição calculada ({c['calculada']}) difere do extrato ({c['extrato']}) em "
                          f"{c['data']:%d/%m/%Y}. Pode faltar algum extrato desse período.")

    # 8) cotas novas
    cotas_ok = []
    for c in cotas_n:
        dup = False
        if cotas is not None and len(cotas):
            dup = bool(((cotas["fundo"] == c["fundo"]) & (cotas["data"] == pd.Timestamp(c["data"]))).any())
        dup = dup or any(x["fundo"] == c["fundo"] and x["data"] == c["data"] for x in cotas_ok)
        if not dup:
            cotas_ok.append(c)
    # cota na data da compra dos fundos (ajuda o gráfico de evolução)
    for m in ativos_mov:
        if m["importar"] and m.get("preco") and (lote.ativos.get(m["ativo"], {}).get("tipo") == "Fundo exterior"
                                                 or eh_isin(m["ativo"])):
            if not any(x["fundo"] == m["ativo"] and x["data"] == m["data"] for x in cotas_ok):
                cotas_ok.append(dict(data=m["data"], fundo=m["ativo"], cota=m.get("preco_cota") or m["preco"],
                                     origem="Preço da compra"))

    df_mov = pd.DataFrame(finais, columns=["importar", "situacao", "data", "ativo", "operacao", "quantidade", "preco",
                                           "valor", "origem"]) if finais else pd.DataFrame(
        columns=["importar", "situacao", "data", "ativo", "operacao", "quantidade", "preco", "valor", "origem"])
    if len(df_mov):
        df_mov["quantidade"] = df_mov["quantidade"].astype(float).round(6)
        df_mov["preco"] = df_mov["preco"].astype(float).round(6)
        df_mov["data"] = pd.to_datetime(df_mov["data"])
    return dict(
        ativos=pd.DataFrame(novos_ativos, columns=["codigo", "nome", "emissor", "tipo", "moeda", "calculo", "ticker",
                                                   "taxa", "isin"]).fillna(""),
        movimentacoes=df_mov,
        cotas=pd.DataFrame(cotas_ok, columns=["data", "fundo", "cota", "origem"]),
        conferencia=pd.DataFrame(conf, columns=["ativo", "data", "extrato", "calculada", "diferenca"]),
        avisos=avisos,
        renomear=renomear,
        posicoes=pd.DataFrame([dict(data=p["data"], ativo=p["ativo"], quantidade=p["quantidade"],
                                    origem=p.get("origem", "")) for p in posicoes_novas],
                              columns=["data", "ativo", "quantidade", "origem"]),
    )


def aplicar(prev: dict, ativos: pd.DataFrame, movs: pd.DataFrame, cotas: pd.DataFrame):
    """Junta a prévia (já revisada pelo usuário) aos dados atuais. Devolve (ativos, movs, cotas, resumo)."""
    ren = prev.get("renomear") or {}
    if ren:
        movs = movs.copy()
        movs["ativo"] = movs["ativo"].replace(ren)
        ativos = ativos[~ativos["codigo"].isin(list(ren))].reset_index(drop=True)
    novos_a = prev["ativos"].copy()
    novos_a = novos_a[~novos_a["codigo"].isin(ativos["codigo"])] if len(ativos) else novos_a
    m = prev["movimentacoes"]
    m = m[m["importar"].fillna(False).astype(bool)].copy()
    m = m[m["quantidade"].notna() & (m["quantidade"] > 0)]
    novos_m = pd.DataFrame(dict(data=pd.to_datetime(m["data"]).dt.normalize(), ativo=m["ativo"], operacao=m["operacao"],
                                quantidade=m["quantidade"], preco=m["preco"], origem=m["origem"]))
    c = prev["cotas"]
    novos_c = pd.DataFrame(dict(data=pd.to_datetime(c["data"]).dt.normalize(), fundo=c["fundo"], cota=c["cota"]))

    def unir(a, b):
        if a is None or a.empty:
            return b.reset_index(drop=True)
        if b.empty:
            return a
        return pd.concat([a, b], ignore_index=True)

    ativos2 = unir(ativos, novos_a)
    movs2 = unir(movs, novos_m)
    cotas2 = unir(cotas, novos_c)
    resumo = dict(ativos=len(novos_a), movimentacoes=len(novos_m), cotas=len(novos_c))
    return ativos2, movs2, cotas2, resumo


def juntar_posicoes(prev: dict, salvas: pd.DataFrame | None) -> pd.DataFrame:
    """Posições dos extratos já gravadas + as dos arquivos novos (as novas prevalecem na mesma data)."""
    novas = prev.get("posicoes")
    ren = prev.get("renomear") or {}
    base = salvas.copy() if salvas is not None and len(salvas) else pd.DataFrame(columns=["data", "ativo", "quantidade", "origem"])
    if ren and len(base):
        base["ativo"] = base["ativo"].replace(ren)
    if novas is None or not len(novas):
        return base
    if not len(base):
        return novas.copy()
    return pd.concat([base, novas], ignore_index=True)
