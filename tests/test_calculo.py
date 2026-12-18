import pandas as pd
import pytest

from carteira import calculo

T = pd.Timestamp


def ativos(*linhas):
    cols = ["codigo", "nome", "emissor", "tipo", "moeda", "calculo", "ticker", "taxa", "isin"]
    return pd.DataFrame([dict(zip(cols, l)) for l in linhas])


def movs(*linhas):
    return pd.DataFrame([dict(data=T(d), ativo=a, operacao=o, quantidade=q, preco=p, origem="")
                         for d, a, o, q, p in linhas])


def test_preco_medio_venda_parcial_e_dolar():
    a = ativos(("VOO", "", "", "ETF exterior", "USD", "mercado", "VOO", None, ""))
    m = movs(("2026-01-02", "VOO", "Compra", 10, 100.0), ("2026-02-02", "VOO", "Compra", 10, 120.0),
             ("2026-03-02", "VOO", "Venda", 5, 130.0))
    f = calculo.Fontes(precos={"VOO": pd.Series([150.0], index=[T("2026-04-01")])},
                       ptax=pd.Series([5.0, 6.0, 5.5], index=[T("2026-01-02"), T("2026-02-02"), T("2026-04-01")]))
    p = calculo.posicoes(a, m, f, T("2026-04-10")).iloc[0]
    assert p["quantidade"] == pytest.approx(15)
    assert p["custo"] == pytest.approx(2200 * 0.75)          # preço médio 110 x 15
    assert p["custo_brl"] == pytest.approx((1000 * 5 + 1200 * 6) * 0.75)
    assert p["valor"] == pytest.approx(15 * 150)
    assert p["valor_brl"] == pytest.approx(15 * 150 * 5.5)
    assert p["rentab"] == pytest.approx(2250 / 1650 - 1)


def test_zerada_some_do_resumo():
    a = ativos(("X", "", "", "Ação", "BRL", "mercado", "X.SA", None, ""))
    m = movs(("2026-01-02", "X", "Compra", 3, 10.0), ("2026-01-05", "X", "Venda", 3, 12.0))
    assert calculo.posicoes(a, m, calculo.Fontes(), T("2026-02-01")).empty


def test_sem_cotacao_usa_ultimo_preco_com_aviso():
    a = ativos(("X", "", "", "Ação", "BRL", "mercado", "X.SA", None, ""))
    m = movs(("2026-01-02", "X", "Compra", 3, 10.0))
    p = calculo.posicoes(a, m, calculo.Fontes(), T("2026-02-01")).iloc[0]
    assert p["valor"] == 30 and any("Yahoo" in x for x in p["avisos"])


def test_cdi_e_resgate():
    a = ativos(("CDB", "", "", "Renda fixa", "BRL", "cdi", "", 100, ""))
    dias = pd.bdate_range("2026-01-02", "2026-01-30")
    cdi = pd.Series(0.05, index=dias)  # 0,05% ao dia
    m = movs(("2026-01-02", "CDB", "Compra", 1000, None))
    f = calculo.Fontes(cdi=cdi)
    p = calculo.posicoes(a, m, f, T("2026-01-09")).iloc[0]  # 5 dias úteis
    assert p["valor"] == pytest.approx(1000 * 1.0005 ** 5)
    m2 = movs(("2026-01-02", "CDB", "Compra", 1000, None), ("2026-01-09", "CDB", "Venda", 500, None))
    p2 = calculo.posicoes(a, m2, f, T("2026-01-09")).iloc[0]
    assert p2["valor"] == pytest.approx(1000 * 1.0005 ** 5 - 500)
    assert p2["custo"] == pytest.approx(1000 * (1 - 500 / (1000 * 1.0005 ** 5)))


def test_prefixado():
    f = calculo.Fontes()
    fat = calculo.fator_rf("pre", 12.0, T("2026-01-05"), T("2026-01-12"), f)
    assert fat == pytest.approx(1.12 ** (5 / 252))


def test_evolucao_mensal():
    a = ativos(("X", "", "", "Ação", "BRL", "mercado", "X.SA", None, ""))
    m = movs(("2026-01-02", "X", "Compra", 10, 10.0))
    f = calculo.Fontes(precos={"X": pd.Series([11.0, 12.0], index=[T("2026-01-30"), T("2026-02-27")])})
    ev = calculo.evolucao(a, m, f, T("2026-03-10"))
    assert list(ev["patrimonio"].round(2)) == [110.0, 120.0, 120.0]
    assert (ev["aplicado"] == 100).all()
