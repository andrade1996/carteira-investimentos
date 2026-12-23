"""Testes do importador com arquivos fictícios no formato da Avenue (nenhum dado real)."""
import pandas as pd
import pytest

from carteira import dados
from carteira import importar_avenue as ia

NBSP = "\xa0"

CSV = f"""\ufeffData transação,Data liquidação,Descrição,Valor,Saldo
05/10/2026,05/10/2026,Compra de fundos LU0000000001,-1000.00,0.00
02/10/2026,05/10/2026,"Compra de 2,50 QQQ a ${NBSP}600,00 cada",-1500.00,1000.00
24/09/2026,24/09/2026,Cobrança de taxa de corretagem de FUNDX,-20.00,2500.00
24/09/2026,24/09/2026,"Compra de 10,00 FUNDX a ${NBSP}100,00 cada",-1000.00,2520.00
21/09/2026,22/09/2026,"Venda de 3,33 ABC a ${NBSP}30,00 cada",100.00,3520.00
07/09/2026,08/09/2026,Dividendos de ABC,5.00,3420.00
08/06/2026,09/06/2026,"Compra de 0,36 XYZ a ${NBSP}244,49 cada",-87.99,-0.00
"""

EXTRATO = """
November 01, 2026 - November 30, 2026
FULANO DE TAL
   PORTFOLIO SUMMARY - AVENUE ACCOUNT NUMBER: 000000000
DESCRIPTION                                    CUSIP              TYPE       QUANTITY        PRICE       VALUE
EQUITIES / OPTIONS
Invesco QQQ Trust Series 1                     QQQ                    C         2.5        650.00    $ 1,625.00     $ 1,600.00
Xyz Corp.                                      XYZ                    C      0.35990       250.00        89.98
New Company Inc.                               NEW                    C      1.00000        52.00        52.00
MUTUAL FUND
Fundo Teste Ultra Short Duration Income        IE0000000002           C           10.0     105.99 $ 1,059.90       $ 1,050.00
Fund
Fundo Money Market Teste                       LU0000000001           C          0.060 16,823.30     1,009.40      1,000.00
Total Cash (Net Portfolio Balance)                                                                        $ 0.01
   ACCOUNT ACTIVITY - AVENUE ACCOUNT NUMBER: 000000000
TRANSACTION           DATE                TYPE           DESCRIPTION              QUANTITY        PRICE            DEBIT     CREDIT
BUY / SELL TRANSACTIONS
BOUGHT                09/11/2026         C               Débito compra de ativo   1.00000        50.00      $ 50.00
                                                         NEW
   CASH & CASH EQUIVALENTS - AVENUE ACCOUNT NUMBER: 000000000
"""

IR = """
Relatório auxiliar para declaração de Imposto de Renda
Exercício 2026, Ano-Calendário 2025
              249 -                                     Abc Holdings -                                   R$       R$
 03-01        ESTADOS           STOCK      ABC          Class A                          3,33300       $ 90.00   5,4564   490,00
              UNIDOS
              249 -                                                                                       R$
 03-01        ESTADOS           STOCK      ALUGUEL     Aluguel de ações                 0             $ 0.00   0,0000   R$ 0,00
              249 -                                                                                       R$
 03-01        ESTADOS           STOCK      OLD        Old Corp.                        0             $ 0.00   0,0000   R$ 0,00
"""


def vazio():
    return dados.ler_ativos(), dados.ler_movimentacoes(), dados.ler_cotas()


def test_csv_quantidade_recalculada_e_corretagem():
    lote = ia.ler_csv(CSV, "mov.csv")
    xyz = next(m for m in lote.movimentacoes if m["ativo"] == "XYZ")
    assert xyz["quantidade"] == pytest.approx(87.99 / 244.49)  # o texto dizia 0,36
    fundx = next(m for m in lote.movimentacoes if m["ativo"] == "FUNDX")
    assert fundx["valor"] == pytest.approx(1020.0)
    assert fundx["preco"] == pytest.approx(102.0)
    assert fundx["preco_cota"] == pytest.approx(100.0)
    fundo = next(m for m in lote.movimentacoes if m["ativo"] == "LU0000000001")
    assert fundo["quantidade"] is None and fundo["valor"] == 1000.0
    assert not any("Dividendos" in m["origem"] for m in lote.movimentacoes)


def test_extrato_pdf_posicoes_operacoes_cotas():
    lote = ia.ler_extrato_pdf_texto(EXTRATO, "nov.pdf")
    pos = {p["ativo"]: p["quantidade"] for p in lote.posicoes}
    assert pos == {"QQQ": 2.5, "XYZ": 0.3599, "NEW": 1.0, "IE0000000002": 10.0, "LU0000000001": 0.06}
    assert lote.ativos["QQQ"]["tipo"] == "ETF exterior"
    assert lote.ativos["XYZ"]["tipo"] == "Ação exterior"
    assert lote.ativos["IE0000000002"]["tipo"] == "Fundo exterior"
    assert lote.ativos["IE0000000002"]["nome"].endswith("Income Fund")
    cotas = {c["fundo"]: c["cota"] for c in lote.cotas}
    assert cotas == {"IE0000000002": 105.99, "LU0000000001": 16823.30}
    (op,) = lote.movimentacoes
    assert (op["ativo"], op["operacao"], op["quantidade"], op["preco"]) == ("NEW", "Compra", 1.0, 50.0)


def test_relatorio_ir():
    lote = ia.ler_ir_pdf_texto(IR, "ir.pdf")
    (m,) = lote.movimentacoes
    assert m["ativo"] == "ABC" and m["data"].strftime("%d/%m/%Y") == "31/12/2025"
    assert m["quantidade"] == pytest.approx(3.333) and m["preco"] == pytest.approx(90 / 3.333)
    assert lote.ativos["ABC"]["nome"] == "Abc Holdings - Class A"


def lote_completo():
    lote = ia.Lote()
    lote.juntar(ia.ler_ir_pdf_texto(IR, "ir.pdf"))
    lote.juntar(ia.ler_csv(CSV, "mov.csv"))
    lote.juntar(ia.ler_extrato_pdf_texto(EXTRATO, "nov.pdf"))
    return lote


def test_preparar_concilia_tudo():
    prev = ia.preparar(lote_completo(), *vazio())
    m = prev["movimentacoes"]
    # FUNDX é o símbolo da corretora para o fundo IE0000000002 (mesma quantidade)
    assert "FUNDX" not in set(m["ativo"]) and "IE0000000002" in set(m["ativo"])
    assert "FUNDX" not in set(prev["ativos"]["codigo"])
    # fundo sem quantidade no CSV recebe a do extrato
    lu = m[m["ativo"] == "LU0000000001"].iloc[0]
    assert lu["quantidade"] == pytest.approx(0.06) and lu["preco"] == pytest.approx(1000 / 0.06)
    # venda arredondada que zera a posição vira a quantidade exata
    venda = m[(m["ativo"] == "ABC") & (m["operacao"] == "Venda")].iloc[0]
    assert venda["quantidade"] == pytest.approx(3.333)
    # quantidade arredondada do CSV acertada pela posição do extrato
    xyz = m[m["ativo"] == "XYZ"].iloc[0]
    assert xyz["quantidade"] == pytest.approx(0.3599)
    assert (prev["conferencia"]["diferenca"].abs() < 1e-6).all(), prev["conferencia"]
    assert m["importar"].all()
    # cota da compra do fundo sem a corretagem
    c = prev["cotas"]
    assert c[(c["fundo"] == "IE0000000002") & (c["origem"] == "Preço da compra")]["cota"].iloc[0] == pytest.approx(100.0)


def test_importar_duas_vezes_nao_duplica():
    prev = ia.preparar(lote_completo(), *vazio())
    a, m, c, resumo = ia.aplicar(prev, *vazio())
    dados.gravar_ativos(a)
    dados.gravar_movimentacoes(m)
    dados.gravar_cotas(c)
    assert resumo["movimentacoes"] == len(prev["movimentacoes"])

    prev2 = ia.preparar(lote_completo(), *vazio())
    assert not prev2["movimentacoes"]["importar"].any()
    assert set(prev2["movimentacoes"]["situacao"]) <= {"Já lançada", "Já há lançamentos antes desta data"}
    assert prev2["ativos"].empty and prev2["cotas"].empty
    # o FUNDX continua reconhecido pelo ISIN já cadastrado
    assert "FUNDX" not in set(prev2["movimentacoes"]["ativo"])


def test_usa_codigo_ja_cadastrado_pelo_isin():
    dados.gravar_ativos(pd.DataFrame([dict(codigo="MEU_FUNDO", nome="x", emissor="", tipo="Fundo exterior",
                                           moeda="USD", calculo="manual", ticker="", taxa="", isin="LU0000000001")]))
    prev = ia.preparar(lote_completo(), *vazio())
    assert "MEU_FUNDO" in set(prev["movimentacoes"]["ativo"])
    assert "LU0000000001" not in set(prev["ativos"]["codigo"])
    assert set(prev["cotas"]["fundo"]) >= {"MEU_FUNDO"}


def test_arquivo_desconhecido():
    lote = ia.ler_arquivo("planilha.xlsx", b"123")
    assert lote.avisos and not lote.movimentacoes


def gravar(prev):
    a, m, c, _ = ia.aplicar(prev, *vazio())
    pos = ia.juntar_posicoes(prev, dados.ler_posicoes())
    dados.gravar_ativos(a)
    dados.gravar_movimentacoes(m)
    dados.gravar_cotas(c)
    dados.gravar_posicoes(pos)


def importar(*lotes):
    lote = ia.Lote()
    for l in lotes:
        lote.juntar(l)
    prev = ia.preparar(lote, *vazio(), dados.ler_posicoes())
    gravar(prev)
    return prev


def qtd(ativo):
    m = dados.ler_movimentacoes()
    m = m[m["ativo"] == ativo]
    return float((m["quantidade"] * m["operacao"].map({"Compra": 1, "Venda": -1})).sum())


CSV_2025 = f"""\ufeffData transação,Data liquidação,Descrição,Valor,Saldo
10/03/2025,11/03/2025,"Compra de 3,33 ABC a ${NBSP}27,00 cada",-90.00,0.00
"""


@pytest.mark.parametrize("junto", [True, False])
def test_posicao_do_ir_nao_soma_com_compras_anteriores(junto):
    """CSV com histórico de 2025 + IR de 31/12/2025: a compra de 2025 já está dentro da posição do IR."""
    ir, csv25, csv = ia.ler_ir_pdf_texto(IR, "ir.pdf"), ia.ler_csv(CSV_2025, "h2025.csv"), ia.ler_csv(CSV, "mov.csv")
    if junto:
        prev = importar(csv25, ir, csv)
        sit = prev["movimentacoes"].set_index("origem")["situacao"]
        assert any("Já incluída na posição do IR" == v for v in sit.values)
    else:
        importar(ir)
        importar(csv25)
        importar(csv)
    assert qtd("ABC") == pytest.approx(0.0, abs=1e-6)  # 3,333 do IR vendidas em 2026


def test_mesma_operacao_no_pdf_e_no_csv_com_datas_diferentes():
    csv = f"""\ufeffData transação,Data liquidação,Descrição,Valor,Saldo
11/11/2026,12/11/2026,"Compra de 1,00 NEW a ${NBSP}50,00 cada",-50.00,0.00
"""
    importar(ia.ler_extrato_pdf_texto(EXTRATO, "nov.pdf"))
    prev = importar(ia.ler_csv(csv, "mov.csv"))
    assert not prev["movimentacoes"]["importar"].any()
    assert qtd("NEW") == pytest.approx(1.0)


def test_arquivos_importados_um_por_vez_extrato_primeiro():
    importar(ia.ler_extrato_pdf_texto(EXTRATO, "nov.pdf"))
    importar(ia.ler_ir_pdf_texto(IR, "ir.pdf"))
    prev = importar(ia.ler_csv(CSV, "mov.csv"))
    # FUNDX reconhecido como o fundo já cadastrado pelo ISIN, mesmo vindo depois do extrato
    assert "FUNDX" not in set(dados.ler_movimentacoes()["ativo"])
    assert qtd("IE0000000002") == pytest.approx(10.0)
    assert qtd("LU0000000001") == pytest.approx(0.06)
    assert (prev["conferencia"]["diferenca"].abs() < 1e-6).all(), prev["conferencia"]


def test_arquivos_importados_um_por_vez_extrato_por_ultimo():
    importar(ia.ler_csv(CSV, "mov.csv"))
    importar(ia.ler_ir_pdf_texto(IR, "ir.pdf"))
    importar(ia.ler_extrato_pdf_texto(EXTRATO, "nov.pdf"))
    ativos = dados.ler_ativos()
    assert "FUNDX" not in set(ativos["codigo"]) and "FUNDX" not in set(dados.ler_movimentacoes()["ativo"])
    assert qtd("IE0000000002") == pytest.approx(10.0)


def test_resumo_avisa_quando_nao_bate_com_extrato():
    from carteira import calculo
    importar(lote_completo())
    assert calculo.divergencias(dados.ler_movimentacoes(), dados.ler_posicoes()) == []
    m = dados.ler_movimentacoes()
    dup = m[m["ativo"] == "QQQ"]
    dados.gravar_movimentacoes(pd.concat([m, dup]))  # compra lançada duas vezes à mão
    (d,) = calculo.divergencias(dados.ler_movimentacoes(), dados.ler_posicoes())
    assert d["ativo"] == "QQQ" and d["calculada"] == pytest.approx(5.0) and d["extrato"] == pytest.approx(2.5)


def test_apagar_tudo_faz_backup():
    importar(lote_completo())
    destino = dados.apagar_tudo()
    assert (destino / "movimentacoes.csv").exists()
    assert dados.ler_movimentacoes().empty and dados.ler_posicoes().empty
